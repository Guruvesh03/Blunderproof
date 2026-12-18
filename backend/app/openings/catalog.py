"""Deterministic, idempotent ECO-to-catalog builder and seed tag matcher."""

from __future__ import annotations

from dataclasses import dataclass
import json
import logging
from pathlib import Path
import re
import unicodedata
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session
import yaml

from app.core.config import PROJECT_ROOT
from app.db.models import Eco, OpeningsCatalog, OpeningsCatalogEco, utc_now

logger = logging.getLogger(__name__)


def normalize_opening_key(text: str) -> str:
    """Normalize accents, punctuation spacing, and case for opening name matching."""
    decomposed = unicodedata.normalize("NFKD", text or "")
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", ascii_only).strip().lower()


def slugify_family_id(name: str) -> str:
    """Create a deterministic URL-safe slug from an opening family name."""
    decomposed = unicodedata.normalize("NFKD", name or "")
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_only.lower()).strip("-")
    return slug or "opening"


def parse_pgn_sans(pgn_line: str) -> list[str]:
    """Extract SAN move tokens in ply order from a short ECO PGN string."""
    moves: list[str] = []
    for tok in (pgn_line or "").strip().split():
        if tok.endswith(".") or tok in ("*", "1-0", "0-1", "1/2-1/2"):
            continue
        moves.append(tok)
    return moves


def derive_first_move_group(sans: list[str]) -> str:
    """Classify the opening's first ply into one of the five canonical buckets."""
    if not sans:
        return "other"
    first = sans[0]
    if first == "e4":
        return "1.e4"
    if first == "d4":
        return "1.d4"
    if first == "c4":
        return "1.c4"
    if first == "Nf3":
        return "1.Nf3"
    return "other"


@dataclass(slots=True)
class SeedTagRow:
    """Single row parsed from data/openings/tags.yml."""

    name: str
    aliases: list[str]
    chooser: str | None
    theory: str
    style: str
    level: str

    def all_keys(self) -> list[str]:
        return [normalize_opening_key(self.name)] + [
            normalize_opening_key(alias) for alias in self.aliases if alias.strip()
        ]


@dataclass(slots=True)
class CatalogBuildResult:
    """Summary returned after building the openings_catalog tables."""

    families_count: int
    links_count: int
    curated_count: int
    derived_count: int
    unmatched_seeds: list[str]


def default_tags_path() -> Path:
    return PROJECT_ROOT / "data" / "openings" / "tags.yml"


def default_overrides_path() -> Path:
    return PROJECT_ROOT / "data" / "openings" / "overrides.yml"


def load_seed_tags(path: Path | None = None) -> list[SeedTagRow]:
    """Load data/openings/tags.yml cleanly."""
    target = path or default_tags_path()
    if not target.is_file():
        return []
    raw = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
    items = raw.get("tags", []) if isinstance(raw, dict) else []
    rows: list[SeedTagRow] = []
    for item in items:
        if not isinstance(item, dict) or not item.get("name"):
            continue
        aliases = item.get("aliases") or []
        if isinstance(aliases, str):
            aliases = [a.strip() for a in aliases.split(",") if a.strip()]
        rows.append(
            SeedTagRow(
                name=str(item["name"]).strip(),
                aliases=[str(a).strip() for a in aliases if str(a).strip()],
                chooser=str(item["chooser"]).strip().lower() if item.get("chooser") else None,
                theory=str(item.get("theory") or "medium").strip().lower(),
                style=str(item.get("style") or "balanced").strip().lower(),
                level=str(item.get("level") or "intermediate").strip().lower(),
            )
        )
    return rows


def load_chooser_overrides(path: Path | None = None) -> dict[str, str]:
    """Load normalized chooser overrides keyed by family_id slug or normalized name."""
    target = path or default_overrides_path()
    if not target.is_file():
        return {}
    raw = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
    mapping = raw.get("chooser", {}) if isinstance(raw, dict) else {}
    overrides: dict[str, str] = {}
    if isinstance(mapping, dict):
        for key, side in mapping.items():
            side_norm = str(side or "").strip().lower()
            if side_norm in ("white", "black"):
                overrides[normalize_opening_key(str(key))] = side_norm
                overrides[slugify_family_id(str(key))] = side_norm
    return overrides


def _format_eco_range(codes: list[str]) -> str:
    unique = sorted({c.strip().upper() for c in codes if c.strip()})
    if not unique:
        return ""
    if len(unique) == 1:
        return unique[0]
    return f"{unique[0]}-{unique[-1]}"


def _derived_theory(line_count: int) -> str:
    if line_count < 15:
        return "low"
    if line_count <= 60:
        return "medium"
    return "high"


def _subfamily_matches_key(sub_part_norm: str, candidate_key: str) -> bool:
    if not sub_part_norm or not candidate_key:
        return False
    return (
        sub_part_norm == candidate_key
        or sub_part_norm.startswith(candidate_key + " accepted")
        or sub_part_norm.startswith(candidate_key + " declined")
    )


def build_catalog(
    db: Session,
    *,
    tags_path: Path | None = None,
    overrides_path: Path | None = None,
) -> CatalogBuildResult:
    """Group ECO rows into catalog families, assign curated/derived tags, and store idempotently."""
    eco_rows = list(db.scalars(select(Eco).order_by(Eco.code.asc(), Eco.name.asc(), Eco.epd.asc())).all())
    if not eco_rows:
        raise ValueError(
            "The eco table is empty. Run `python -m app.cli load-eco` before `build-catalog`."
        )

    seeds = load_seed_tags(tags_path)
    overrides = load_chooser_overrides(overrides_path)

    pre_colon_norm_set = {
        normalize_opening_key(row.name.split(":", 1)[0]) for row in eco_rows if row.name.strip()
    }

    # Subfamily seeds are curated seed rows that do NOT match any pre-colon family directly
    # (e.g., Evans Gambit, Two Knights Defense, Smith-Morra Gambit, Albin Countergambit, Budapest Defense).
    subfamily_specs: list[tuple[SeedTagRow, list[str]]] = []
    for seed in seeds:
        keys = seed.all_keys()
        if not any(k in pre_colon_norm_set for k in keys):
            subfamily_specs.append((seed, keys))

    grouped: dict[str, list[Eco]] = {}
    for row in eco_rows:
        name = row.name.strip()
        if not name:
            continue
        assigned_name: str | None = None
        if ":" in name:
            sub_raw = name.split(":", 1)[1].split(",", 1)[0].strip()
            sub_norm = normalize_opening_key(sub_raw)
            for seed, keys in subfamily_specs:
                if any(_subfamily_matches_key(sub_norm, k) for k in keys):
                    assigned_name = seed.name
                    break
        if assigned_name is None:
            assigned_name = name.split(":", 1)[0].strip()
        grouped.setdefault(assigned_name, []).append(row)

    # Preserve existing primers across idempotent catalog rebuilds.
    existing_rows = {
        row.family_id: row
        for row in db.scalars(select(OpeningsCatalog)).all()
    }

    seed_lookup: dict[str, SeedTagRow] = {}
    matched_seed_names: set[str] = set()
    for seed in seeds:
        for k in seed.all_keys():
            seed_lookup.setdefault(k, seed)

    catalog_objects: list[OpeningsCatalog] = []
    link_objects: list[OpeningsCatalogEco] = []
    used_slugs: set[str] = set()
    curated_count = 0
    derived_count = 0

    for family_name in sorted(grouped.keys(), key=lambda s: (normalize_opening_key(s), s)):
        lines = grouped[family_name]
        base_slug = slugify_family_id(family_name)
        family_id = base_slug
        suffix = 2
        while family_id in used_slugs:
            family_id = f"{base_slug}-{suffix}"
            suffix += 1
        used_slugs.add(family_id)

        sorted_lines = sorted(
            lines,
            key=lambda r: (len(parse_pgn_sans(r.pgn)), len(r.pgn), r.code, r.name, r.epd),
        )
        entry_row = sorted_lines[0]
        entry_sans = parse_pgn_sans(entry_row.pgn)
        first_move_group = derive_first_move_group(entry_sans)
        line_count = len(lines)
        codes = sorted({r.code.strip().upper() for r in lines if r.code.strip()})
        eco_range = _format_eco_range(codes)

        # Chooser from shortest ECO line parity, then overrides.yml exceptions.
        chooser = "white" if len(entry_sans) % 2 == 1 else "black"
        fam_norm = normalize_opening_key(family_name)
        if family_id in overrides:
            chooser = overrides[family_id]
        elif fam_norm in overrides:
            chooser = overrides[fam_norm]

        matched_seed = seed_lookup.get(fam_norm)
        if matched_seed is not None:
            matched_seed_names.add(matched_seed.name)
            theory = matched_seed.theory
            style = matched_seed.style
            level = matched_seed.level
            tags_source = "curated"
            curated_count += 1
        else:
            theory = _derived_theory(line_count)
            style = "balanced"
            level = "intermediate"
            tags_source = "derived"
            derived_count += 1

        has_gambit = ("gambit" in fam_norm) or any(
            "gambit" in r.name.lower() for r in lines
        )

        prev = existing_rows.get(family_id)
        catalog_objects.append(
            OpeningsCatalog(
                family_id=family_id,
                name=family_name,
                eco_codes_json=json.dumps(codes),
                eco_range=eco_range,
                entry_pgn=entry_row.pgn,
                line_count=line_count,
                first_move_group=first_move_group,
                chooser=chooser,
                theory=theory,
                style=style,
                level=level,
                tags_source=tags_source,
                rare=line_count < 5,
                has_gambit=has_gambit,
                primer_status=prev.primer_status if prev is not None else "none",
                primer_json=prev.primer_json if prev is not None else None,
                primer_provider=prev.primer_provider if prev is not None else None,
                primer_model=prev.primer_model if prev is not None else None,
                updated_at=utc_now(),
            )
        )
        for eco_row in sorted_lines:
            link_objects.append(OpeningsCatalogEco(epd=eco_row.epd, family_id=family_id))

    unmatched_seeds = [s.name for s in seeds if s.name not in matched_seed_names]

    db.execute(delete(OpeningsCatalogEco))
    db.execute(delete(OpeningsCatalog))
    db.flush()
    db.add_all(catalog_objects)
    db.flush()
    db.add_all(link_objects)
    db.commit()

    logger.info(
        "Built openings catalog",
        extra={
            "families": len(catalog_objects),
            "links": len(link_objects),
            "curated": curated_count,
            "derived": derived_count,
            "unmatched_seeds": len(unmatched_seeds),
        },
    )

    return CatalogBuildResult(
        families_count=len(catalog_objects),
        links_count=len(link_objects),
        curated_count=curated_count,
        derived_count=derived_count,
        unmatched_seeds=unmatched_seeds,
    )


def ensure_catalog_built(
    db: Session,
    *,
    tags_path: Path | None = None,
    overrides_path: Path | None = None,
) -> int:
    """Build openings_catalog automatically if empty while eco is populated."""
    if db.scalar(select(OpeningsCatalog.family_id).limit(1)) is not None:
        return 0
    if db.scalar(select(Eco.epd).limit(1)) is None:
        return 0
    res = build_catalog(db, tags_path=tags_path, overrides_path=overrides_path)
    return res.families_count
