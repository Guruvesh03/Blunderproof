"""Background worker queue for non-blocking post-analysis LLM explanations."""

from collections import deque
import logging
import threading

from sqlalchemy.orm import Session, sessionmaker

from app.db.session import get_session_factory
from app.explain.service import generate_game_explanations

logger = logging.getLogger(__name__)


class ExplanationWorker:
    """Single daemon thread generating batched LLM move notes and summaries in the background."""

    def __init__(self, *, session_factory: sessionmaker[Session] | None = None) -> None:
        self._session_factory = session_factory
        self._queue: deque[int] = deque()
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def _get_factory(self) -> sessionmaker[Session]:
        return self._session_factory or get_session_factory()

    def start(self) -> None:
        """Start the background explanation thread."""
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(
                target=self._run,
                name="blunderproof-explain-worker",
                daemon=True,
            )
            self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        """Stop the background explanation thread."""
        with self._lock:
            thread = self._thread
            if thread is None:
                return
            self._stop.set()
            self._wake.set()
        thread.join(timeout=timeout)
        with self._lock:
            self._thread = None

    def enqueue_game(self, game_id: int) -> None:
        """Queue a game ID for background LLM explanation generation."""
        with self._lock:
            if game_id not in self._queue:
                self._queue.append(game_id)
        self._wake.set()

    def _run(self) -> None:
        while not self._stop.is_set():
            game_id: int | None = None
            with self._lock:
                if self._queue:
                    game_id = self._queue.popleft()
            if game_id is None:
                self._wake.wait(timeout=1.0)
                self._wake.clear()
                continue

            try:
                with self._get_factory()() as db:
                    generate_game_explanations(db, game_id)
            except Exception:
                logger.exception(
                    "Background explanation generation failed",
                    extra={"game_id": game_id},
                )


_worker_lock = threading.Lock()
_explain_worker: ExplanationWorker | None = None


def get_explanation_worker() -> ExplanationWorker:
    """Return the process-wide ExplanationWorker singleton."""
    global _explain_worker
    with _worker_lock:
        if _explain_worker is None:
            _explain_worker = ExplanationWorker()
        return _explain_worker
