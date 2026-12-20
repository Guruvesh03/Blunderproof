"""Native Stockfish UCI evaluator with thread-safe singleton management."""

import atexit
import logging
from pathlib import Path
import threading

import chess
import chess.engine

from app.core.config import Settings, get_settings
from app.engine.base import (
    STOCKFISH_UCI_ELO_MAX,
    STOCKFISH_UCI_ELO_MIN,
    EnginePlayResult,
    EvalLine,
    Evaluator,
    resolve_difficulty,
    search_limits_for_elo,
    validate_custom_elo,
)

logger = logging.getLogger(__name__)


class StockfishError(Exception):
    """Base error for Stockfish binary or UCI failures."""


class StockfishNotConfiguredError(StockfishError):
    """Raised when STOCKFISH_PATH is missing or does not point to a valid binary."""


def resolve_stockfish_binary(raw_path: str) -> Path:
    """Resolve a Stockfish binary path from a file path or containing directory."""
    cleaned = (raw_path or "").strip()
    if not cleaned:
        raise StockfishNotConfiguredError(
            "STOCKFISH_PATH is not configured. Set STOCKFISH_PATH in .env to your Stockfish binary."
        )

    candidate = Path(cleaned)
    if not candidate.exists():
        raise StockfishNotConfiguredError(
            f"STOCKFISH_PATH does not exist: {candidate}"
        )

    if candidate.is_dir():
        matches = sorted(candidate.glob("stockfish*.exe"))
        if not matches:
            matches = sorted(candidate.glob("*.exe"))
        if not matches:
            matches = sorted(
                p for p in candidate.iterdir() if p.is_file() and p.name.lower().startswith("stockfish")
            )
        if not matches:
            raise StockfishNotConfiguredError(
                f"No Stockfish executable found inside directory: {candidate}"
            )
        return matches[0]

    if not candidate.is_file():
        raise StockfishNotConfiguredError(
            f"STOCKFISH_PATH is not a file: {candidate}"
        )

    return candidate


class StockfishEvaluator(Evaluator):
    """Thread-safe UCI wrapper around a persistent Stockfish process."""

    def __init__(
        self,
        binary_path: Path | str,
        *,
        threads: int = 2,
        hash_mb: int = 128,
    ) -> None:
        self.binary_path = resolve_stockfish_binary(str(binary_path))
        self.threads = max(1, threads)
        self.hash_mb = max(16, hash_mb)
        self._lock = threading.RLock()
        self._engine: chess.engine.SimpleEngine | None = None
        self._version: str | None = None

    def _ensure_started(self) -> chess.engine.SimpleEngine:
        if self._engine is None:
            logger.info(
                "Starting Stockfish UCI engine",
                extra={
                    "path": str(self.binary_path),
                    "threads": self.threads,
                    "hash_mb": self.hash_mb,
                },
            )
            engine = chess.engine.SimpleEngine.popen_uci(str(self.binary_path))
            config_opts: dict[str, int] = {}
            if "Threads" in engine.options:
                config_opts["Threads"] = self.threads
            if "Hash" in engine.options:
                config_opts["Hash"] = self.hash_mb
            if config_opts:
                engine.configure(config_opts)
            self._engine = engine
            self._version = str(engine.id.get("name") or "Stockfish")
        return self._engine

    @property
    def version(self) -> str:
        """Return engine identification name, starting the engine if needed."""
        with self._lock:
            self._ensure_started()
            return self._version or "Stockfish"

    def evaluate(
        self,
        fen: str,
        depth: int = 14,
        multipv: int = 3,
    ) -> list[EvalLine]:
        """Evaluate a FEN using Stockfish multi-PV under the engine lock."""
        board = chess.Board(fen)

        if board.is_checkmate():
            return [EvalLine(move_uci="", cp=None, mate=0, pv=[])]
        if board.is_game_over(claim_draw=False):
            return [EvalLine(move_uci="", cp=0, mate=None, pv=[])]

        legal_count = board.legal_moves.count()
        effective_multipv = max(1, min(multipv, legal_count))
        effective_depth = max(1, depth)

        with self._lock:
            engine = self._ensure_started()
            try:
                raw_infos = engine.analyse(
                    board,
                    chess.engine.Limit(depth=effective_depth),
                    multipv=effective_multipv,
                )
            except chess.engine.EngineTerminatedError as exc:
                self._engine = None
                raise StockfishError(f"Stockfish process terminated unexpectedly: {exc}") from exc

        info_list = [raw_infos] if isinstance(raw_infos, dict) else list(raw_infos)
        lines: list[EvalLine] = []
        for info in info_list:
            score_obj = info.get("score")
            if score_obj is None:
                continue
            white_score = score_obj.white()
            if white_score.is_mate():
                mate_val = white_score.mate()
                cp_val = None
            else:
                mate_val = None
                cp_val = white_score.score()

            pv_moves = [move.uci() for move in (info.get("pv") or [])]
            move_uci = pv_moves[0] if pv_moves else ""
            lines.append(
                EvalLine(
                    move_uci=move_uci,
                    cp=cp_val,
                    mate=mate_val,
                    pv=pv_moves,
                )
            )
        return lines

    def get_elo_range(self) -> tuple[int, int]:
        """Return live Stockfish UCI_Elo bounds when started, else documented defaults."""
        with self._lock:
            if self._engine is not None and "UCI_Elo" in self._engine.options:
                opt = self._engine.options["UCI_Elo"]
                min_elo = int(opt.min if opt.min is not None else STOCKFISH_UCI_ELO_MIN)
                max_elo = int(opt.max if opt.max is not None else STOCKFISH_UCI_ELO_MAX)
                return (min_elo, max_elo)
        return (STOCKFISH_UCI_ELO_MIN, STOCKFISH_UCI_ELO_MAX)

    def play_move(
        self,
        fen: str,
        difficulty: str = "club",
        *,
        uci_elo: int | None = None,
    ) -> EnginePlayResult:
        """Play one legal move at the specified strength without leaking state to evals."""
        profile = resolve_difficulty(difficulty)
        board = chess.Board(fen)
        if board.is_game_over(claim_draw=False):
            raise ValueError("Game is already over.")

        with self._lock:
            engine = self._ensure_started()
            min_elo = STOCKFISH_UCI_ELO_MIN
            max_elo = STOCKFISH_UCI_ELO_MAX
            if "UCI_Elo" in engine.options:
                opt = engine.options["UCI_Elo"]
                min_elo = int(opt.min if opt.min is not None else STOCKFISH_UCI_ELO_MIN)
                max_elo = int(opt.max if opt.max is not None else STOCKFISH_UCI_ELO_MAX)

            validated_custom_elo = validate_custom_elo(
                uci_elo, min_elo=min_elo, max_elo=max_elo
            )
            use_limit_strength = validated_custom_elo is not None or profile.limit_strength
            target_elo = validated_custom_elo if validated_custom_elo is not None else profile.uci_elo
            if validated_custom_elo is not None:
                depth, time_s = search_limits_for_elo(validated_custom_elo)
            else:
                depth, time_s = profile.depth, profile.time_s

            applied: dict[str, int | bool] = {}
            restore: dict[str, int | bool] = {}
            if "UCI_LimitStrength" in engine.options:
                applied["UCI_LimitStrength"] = use_limit_strength
                restore["UCI_LimitStrength"] = False
            if use_limit_strength and target_elo is not None and "UCI_Elo" in engine.options:
                applied["UCI_Elo"] = max(min_elo, min(max_elo, int(target_elo)))
            if validated_custom_elo is None and "Skill Level" in engine.options:
                applied["Skill Level"] = profile.skill_level
                restore["Skill Level"] = 20

            try:
                if applied:
                    engine.configure(applied)
                play_result = engine.play(
                    board,
                    chess.engine.Limit(depth=depth, time=time_s),
                )
                if play_result.move is None or play_result.move not in board.legal_moves:
                    raise StockfishError("Stockfish returned no legal move.")
                move_uci = play_result.move.uci()
            except (chess.engine.EngineTerminatedError, chess.engine.EngineError, TimeoutError) as exc:
                self._engine = None
                raise StockfishError(f"Stockfish failed to play move: {exc}") from exc
            finally:
                if restore and self._engine is not None:
                    try:
                        self._engine.configure(restore)
                    except Exception:
                        logger.warning("Failed restoring default Stockfish strength options", exc_info=True)

        return EnginePlayResult(
            move_uci=move_uci,
            difficulty=profile.id,
            depth=depth,
            skill_level=profile.skill_level,
            uci_elo=applied.get("UCI_Elo") if use_limit_strength else None,
        )

    def close(self) -> None:
        """Quit the Stockfish subprocess cleanly."""
        with self._lock:
            if self._engine is not None:
                try:
                    self._engine.quit()
                except Exception:
                    logger.warning("Error quitting Stockfish engine", exc_info=True)
                finally:
                    self._engine = None


_singleton_lock = threading.Lock()
_singleton_evaluator: StockfishEvaluator | None = None


def get_stockfish_evaluator(settings: Settings | None = None) -> StockfishEvaluator:
    """Return the process-wide singleton StockfishEvaluator instance."""
    global _singleton_evaluator
    cfg = settings or get_settings()
    with _singleton_lock:
        if _singleton_evaluator is None:
            _singleton_evaluator = StockfishEvaluator(
                cfg.stockfish_path,
                threads=cfg.engine_threads,
                hash_mb=cfg.engine_hash_mb,
            )
        return _singleton_evaluator


def shutdown_stockfish_evaluator() -> None:
    """Shut down the singleton StockfishEvaluator if running."""
    global _singleton_evaluator
    with _singleton_lock:
        if _singleton_evaluator is not None:
            _singleton_evaluator.close()
            _singleton_evaluator = None


atexit.register(shutdown_stockfish_evaluator)
