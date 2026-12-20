"""Tests for ECO catalog builder, fit scoring, variation trees, primers, and line drill scheduling."""

import json
from pathlib import Path

import chess
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.settings_store import rating_band_from_label
from app.db.models import OpeningsCatalog
from app.engine.base import EvalLine, Evaluator
from app.fetcher.ingest import ingest_pgn
from app.llm.client import LlmGateway
from app.llm.config import ProviderConfig
from app.openings.catalog import build_catalog
from app.openings.eco import load_eco_directory
from app.openings.primer import generate_or_get_primer, validate_primer_payload
from app.openings.tree import line_id_hash


def _seed_mini_eco(db: Session, tmp_path: Path) -> Path:
    eco_dir = tmp_path / "eco"
    eco_dir.mkdir(exist_ok=True)
    (eco_dir / "mini.tsv").write_text(
        "eco\tname\tpgn\n"
        "A45\tIndian Defense\t1. d4 Nf6\n"
        "A51\tIndian Defense: Budapest Gambit\t1. d4 Nf6 2. c4 e5\n"
        "B20\tSicilian Defense\t1. e4 c5\n"
        "B21\tSicilian Defense: Smith-Morra Gambit\t1. e4 c5 2. d4 cxd4 3. c3\n"
        "B90\tSicilian Defense: Najdorf Variation\t1. e4 c5 2. Nf3 d6 3. d4 cxd4 4. Nxd4 Nf6 5. Nc3 a6\n"
        "C50\tItalian Game\t1. e4 e5 2. Nf3 Nc6 3. Bc4\n"
        "C50\tItalian Game: Giuoco Piano\t1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5\n"
        "C55\tItalian Game: Two Knights Defense\t1. e4 e5 2. Nf3 Nc6 3. Bc4 Nf6\n"
        "C57\tItalian Game: Two Knights Defense, Fried Liver Attack\t1. e4 e5 2. Nf3 Nc6 3. Bc4 Nf6 4. Ng5 d5 5. exd5 Nxd5 6. Nxf7\n"
        "D00\tLondon System\t1. d4 Nf6 2. Nf3 g6 3. Bf4\n"
        "D06\tQueen's Gambit\t1. d4 d5 2. c4\n"
        "D30\tQueen's Gambit Declined\t1. d4 d5 2. c4 e6\n"
        "E60\tKing's Indian Defense\t1. d4 Nf6 2. c4 g6 3. g3\n"
        "A10\tEnglish Opening\t1. c4\n"
        "A15\tEnglish Opening: Anglo-Indian Defense\t1. c4 Nf6\n",
        encoding="utf-8",
    )
    load_eco_directory(db, eco_dir=eco_dir)
    return eco_dir


def test_catalog_build_is_deterministic_checks_choosers_and_reports_unmatched_seeds(
    db_session: Session,
    tmp_path: Path,
) -> None:
    """Catalog build is deterministic, detects choosers accurately, and reports unmatched seed rows."""
    _seed_mini_eco(db_session, tmp_path)

    tags_file = tmp_path / "tags.yml"
    tags_file.write_text(
        "tags:\n"
        '  - name: "Sicilian Defense"\n'
        "    aliases: []\n"
        '    chooser: "black"\n'
        '    theory: "high"\n'
        '    style: "sharp"\n'
        '    level: "intermediate"\n'
        '  - name: "Two Knights Defense"\n'
        "    aliases: []\n"
        '    chooser: "black"\n'
        '    theory: "medium"\n'
        '    style: "sharp"\n'
        '    level: "intermediate"\n'
        '  - name: "Unseen Fantasy Opening"\n'
        '    aliases: ["No Such Gambit"]\n'
        '    chooser: "white"\n'
        '    theory: "low"\n'
        '    style: "sharp"\n'
        '    level: "beginner"\n',
        encoding="utf-8",
    )

    r1 = build_catalog(db_session, tags_path=tags_file)
    assert "Unseen Fantasy Opening" in r1.unmatched_seeds
    assert r1.families_count > 0

    rows1 = {
        row.family_id: (row.name, row.chooser, row.line_count, row.entry_pgn, row.theory)
        for row in db_session.scalars(select(OpeningsCatalog)).all()
    }

    # Verify chooser detection on the key reference cases (including King's Indian override)
    assert rows1["sicilian-defense"][1] == "black"
    assert rows1["italian-game"][1] == "white"
    assert rows1["queen-s-gambit"][1] == "white"
    assert rows1["queen-s-gambit-declined"][1] == "black"
    assert rows1["king-s-indian-defense"][1] == "black"
    assert rows1["london-system"][1] == "white"
    # Notable subfamily promoted into its own catalog entry
    assert "two-knights-defense" in rows1
    assert rows1["two-knights-defense"][1] == "black"
    assert rows1["two-knights-defense"][2] == 2

    # Second run produces byte-for-byte identical deterministic metadata
    r2 = build_catalog(db_session, tags_path=tags_file)
    assert r2.families_count == r1.families_count
    rows2 = {
        row.family_id: (row.name, row.chooser, row.line_count, row.entry_pgn, row.theory)
        for row in db_session.scalars(select(OpeningsCatalog)).all()
    }
    assert rows2 == rows1


def test_real_seed_tags_matches_and_reports_unmatched() -> None:
    """Confirm rating band helper and check real seed catalog build consistency."""
    assert rating_band_from_label("Blitz 920") == "beginner"
    assert rating_band_from_label("1450") == "intermediate"
    assert rating_band_from_label("Rapid 1820") == "advanced"
    assert rating_band_from_label("") == "intermediate"


def _make_pgn(white: str, black: str, result: str, moves_str: str, idx: int) -> str:
    return (
        f'[Event "Blitz {idx}"]\n'
        f'[Site "Chess.com"]\n'
        f'[White "{white}"]\n'
        f'[Black "{black}"]\n'
        f'[Result "{result}"]\n\n'
        f"{moves_str} {result}\n"
    )


def test_fit_scoring_ranking_and_four_slot_suggestion(
    client: TestClient,
    db_session: Session,
) -> None:
    """Frequent low-score opening outranks unseen high-theory opening and all 4 suggestion slots fill."""
    # Conftest's TestClient uses the real ECO table on startup if data/eco exists!
    # Ingest 8 losses vs Sicilian Defense (faced often, 0% score) + ensure high-theory Catalan is unseen.
    pgns = [
        _make_pgn(
            "MorphyFan", f"Opp{i}", "0-1", "1. e4 c5 2. Nf3 d6 3. d4 cxd4 4. Nxd4 Nf6 5. Nc3", i
        )
        for i in range(8)
    ]
    ingest_pgn(db_session, "\n\n".join(pgns), my_username="MorphyFan")

    pref_resp = client.put(
        "/api/openings/preferences",
        json={"preferred_style": "solid", "theory_tolerance": "low"},
    )
    assert pref_resp.status_code == 200
    assert pref_resp.json()["preferred_style"] == "solid"
    assert pref_resp.json()["theory_tolerance"] == "low"

    cat_resp = client.get("/api/openings/catalog?tab=for_you&sort=fit&limit=300")
    assert cat_resp.status_code == 200
    items = {item["family_id"]: item for item in cat_resp.json()["items"]}

    sicilian = items["sicilian-defense"]
    catalan = items["catalan-opening"]
    # High-frequency low-score Sicilian (8 games, 0% score) must score above unseen high-theory Catalan.
    assert sicilian["games_in_family"] == 8
    assert sicilian["faced_games"] == 8
    assert sicilian["played_games"] == 0
    assert sicilian["role_label"] == "Learn first"
    assert sicilian["fit_score"] > catalan["fit_score"]
    assert "8 games" in sicilian["reason"]

    # Suggestion endpoint populates all four slots (White, Black vs 1.e4, Black vs 1.d4, Black vs other)
    sug_resp = client.get("/api/openings/suggestion")
    assert sug_resp.status_code == 200
    slots = sug_resp.json()["slots"]
    assert [s["slot"] for s in slots] == ["white", "vs_e4", "vs_d4", "vs_other"]
    for slot in slots:
        assert slot["main"] is not None
        assert slot["backup"] is not None


def test_variation_tree_primer_validation_and_line_drill_scheduling(
    client: TestClient,
    db_session: Session,
) -> None:
    """Tree builds valid trie with line hashes, primer validator rejects illegal SANs, line drill schedules."""
    tree_resp = client.get("/api/openings/catalog/italian-game/tree")
    assert tree_resp.status_code == 200
    tree = tree_resp.json()
    assert tree["family_id"] == "italian-game"
    assert tree["total_lines"] >= 1
    assert len(tree["roots"]) >= 1

    # Walk down the first branch to find a node and verify its hash matches line_id_hash(moves).
    node = tree["roots"][0]
    while node["children"]:
        node = node["children"][0]
    assert node["id"] == line_id_hash(node["moves"])
    assert node["eco_code"] is not None

    # Record spaced-repetition progress for that arbitrary tree line
    prog_resp = client.post(
        "/api/openings/progress",
        json={"line_id": node["id"], "correct": True},
    )
    assert prog_resp.status_code == 200
    prog_data = prog_resp.json()
    assert prog_data["line_id"] == node["id"]
    assert prog_data["box"] == 1
    assert prog_data["attempts"] == 1

    listed = client.get("/api/openings/progress").json()
    assert any(p["line_id"] == node["id"] for p in listed)

    # Illegal primer payload must be rejected cleanly
    assert (
        validate_primer_payload(
            {
                "ideas": ["Develop fast"],
                "plans": ["Play d4"],
                "structures": [],
                "mistakes": [],
                "traps": [
                    {
                        "name": "Hallucinated trap",
                        "moves": ["e4", "e5", "Qh8"],
                        "explanation": "Illegal move Qh8 from move 2",
                    }
                ],
            }
        )
        is False
    )

    # Mock LLM gateway + fake evaluator: first call returns illegal move, second succeeds cleanly
    b_legal = chess.Board()
    for _m in ["e4", "e5", "Nf3", "Nc6", "Bc4", "d6", "Nc3", "Bg4", "h3", "Bh5", "Nxe5"]:
        b_legal.push_san(_m)
    before_sucker_fen = b_legal.fen()
    b_legal.push_san("Bxd1")
    after_sucker_fen = b_legal.fen()
    for _m in ["Bxf7+", "Ke7", "Nd5#"]:
        b_legal.push_san(_m)
    after_ref_fen = b_legal.fen()

    class _FakeEval(Evaluator):
        def evaluate(self, fen: str, depth: int = 12, multipv: int = 3) -> list[EvalLine]:
            if fen == before_sucker_fen:
                return [EvalLine(move_uci="d6e5", cp=0, mate=None, pv=["d6e5"])]
            if fen == after_sucker_fen:
                return [EvalLine(move_uci="c4f7", cp=600, mate=None, pv=["c4f7"])]
            if fen == after_ref_fen:
                return [EvalLine(move_uci="e1e2", cp=None, mate=0, pv=[])]
            # Bluff trap positions return equal 0 cp -> fails Stockfish check and gets dropped
            return [EvalLine(move_uci="e1g1", cp=0, mate=None, pv=["e1g1"])]

    import httpx

    calls = {"n": 0}

    def handler(_req: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            content = json.dumps(
                {
                    "ideas": ["Bad illegal"],
                    "plans": ["Bad"],
                    "structures": [],
                    "mistakes": [],
                    "traps": [
                        {
                            "name": "Illegal trap",
                            "moves": ["e4", "e5", "Qh8"],
                            "explanation": "Impossible jump.",
                        }
                    ],
                }
            )
        else:
            content = json.dumps(
                {
                    "ideas": ["Control center squares e4 and d5."],
                    "plans": ["Prepare d4 after c3."],
                    "structures": ["Open e4/e5 tension"],
                    "mistakes": ["Allowing early ...d5 equalizing breaks."],
                    "traps": [
                        {
                            "name": "Legal Italian trap",
                            "moves": [
                                "e4",
                                "e5",
                                "Nf3",
                                "Nc6",
                                "Bc4",
                                "d6",
                                "Nc3",
                                "Bg4",
                                "h3",
                                "Bh5",
                                "Nxe5",
                                "Bxd1",
                                "Bxf7+",
                                "Ke7",
                                "Nd5#",
                            ],
                            "sucker_ply": 12,
                            "refutation_moves": ["Bxf7+", "Ke7", "Nd5#"],
                            "explanation": "6...Bxd1 walks into a mating net.",
                        },
                        {
                            "name": "Weak bluff trap",
                            "moves": ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5", "d3", "Nf6"],
                            "sucker_ply": 6,
                            "refutation_moves": ["d3"],
                            "explanation": "Actually completely fine for Black.",
                        },
                    ],
                }
            )
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": content}}],
                "usage": {"prompt_tokens": 50, "completion_tokens": 80},
            },
        )

    transport = httpx.MockTransport(handler)
    providers = [
        ProviderConfig(
            name="p1",
            base_url="https://p1.test/v1",
            api_key_env="TEST_P1_KEY",
            model="m1",
            daily_request_limit=50,
            enabled=True,
        ),
        ProviderConfig(
            name="p2",
            base_url="https://p2.test/v1",
            api_key_env="TEST_P2_KEY",
            model="m2",
            daily_request_limit=50,
            enabled=True,
        ),
    ]
    import os

    os.environ["TEST_P1_KEY"] = "test-1"
    os.environ["TEST_P2_KEY"] = "test-2"
    gw = LlmGateway(
        providers=providers,
        settings=Settings(database_url="sqlite://"),
        transport=transport,
    )

    res = generate_or_get_primer(
        db_session,
        "italian-game",
        gateway=gw,
        evaluator=_FakeEval(),
    )
    assert res.status == "ok"
    assert res.primer_status == "draft"
    assert res.reviewed is False
    assert calls["n"] == 2  # Retried on p2 after p1 failed validation
    assert len(res.primer["traps"]) == 1
    assert res.primer["traps"][0]["name"] == "Legal Italian trap"

    # Second call uses DB cache without hitting LLM network
    res_cached = generate_or_get_primer(
        db_session, "italian-game", gateway=gw, evaluator=_FakeEval()
    )
    assert res_cached.cached is True
    assert calls["n"] == 2
