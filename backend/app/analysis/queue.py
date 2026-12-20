"""In-process single-thread background analysis queue backed by analysis_jobs."""

from collections.abc import Callable
import logging
import threading

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.analysis.service import analyze_game
from app.db.models import AnalysisJob, Game, utc_now
from app.db.session import get_session_factory
from app.engine.base import Evaluator
from app.engine.stockfish import get_stockfish_evaluator
from app.explain.queue import get_explanation_worker

logger = logging.getLogger(__name__)


class AnalysisWorker:
    """Single background worker thread executing queued game analysis jobs."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session] | None = None,
        evaluator_factory: Callable[[], Evaluator] | None = None,
        poll_interval_s: float = 1.0,
    ) -> None:
        self._session_factory = session_factory
        self._evaluator_factory = evaluator_factory or get_stockfish_evaluator
        self._poll_interval_s = poll_interval_s
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._lifecycle_lock = threading.Lock()

    def _get_session_factory(self) -> sessionmaker[Session]:
        return self._session_factory or get_session_factory()

    def recover_interrupted_jobs(self) -> int:
        """Reset any jobs left in 'running' state back to 'queued' on startup."""
        factory = self._get_session_factory()
        with factory() as db:
            running_jobs = list(
                db.scalars(select(AnalysisJob).where(AnalysisJob.status == "running")).all()
            )
            for job in running_jobs:
                job.status = "queued"
                job.started_at = None
                job.progress = 0.0
                game = db.get(Game, job.game_id)
                if game is not None and game.analysis_status == "running":
                    game.analysis_status = "queued"
            db.commit()
            if running_jobs:
                logger.info(
                    "Recovered interrupted analysis jobs", extra={"count": len(running_jobs)}
                )
            return len(running_jobs)

    def start(self) -> None:
        """Recover interrupted jobs and start the background worker thread."""
        with self._lifecycle_lock:
            self.recover_interrupted_jobs()
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._wake_event.clear()
            self._thread = threading.Thread(
                target=self._run_loop,
                name="blunderproof-analysis-worker",
                daemon=True,
            )
            self._thread.start()
            logger.info("Analysis worker started")

    def stop(self, timeout: float = 5.0) -> None:
        """Signal the worker thread to exit and wait for completion."""
        with self._lifecycle_lock:
            thread = self._thread
            if thread is None:
                return
            self._stop_event.set()
            self._wake_event.set()
        thread.join(timeout=timeout)
        with self._lifecycle_lock:
            self._thread = None
        logger.info("Analysis worker stopped")

    def notify(self) -> None:
        """Wake the worker thread immediately when new jobs are queued."""
        self._wake_event.set()

    def enqueue_game(self, db: Session, game_id: int, *, depth: int) -> AnalysisJob:
        """Queue a game for background analysis unless already queued or running."""
        existing = db.scalar(
            select(AnalysisJob)
            .where(
                AnalysisJob.game_id == game_id,
                AnalysisJob.depth == depth,
                AnalysisJob.status.in_(("queued", "running")),
            )
            .order_by(AnalysisJob.id.desc())
        )
        if existing is not None:
            return existing

        game = db.get(Game, game_id)
        if game is None:
            raise ValueError(f"Game {game_id} not found.")

        job = AnalysisJob(
            game_id=game_id,
            depth=depth,
            status="queued",
            progress=0.0,
        )
        game.analysis_status = "queued"
        db.add(job)
        db.commit()
        db.refresh(job)
        self.notify()
        return job

    def process_next_job(self) -> bool:
        """Claim and execute the next queued analysis job. Return True if a job was processed."""
        factory = self._get_session_factory()
        with factory() as db:
            job = db.scalar(
                select(AnalysisJob)
                .where(AnalysisJob.status == "queued")
                .order_by(AnalysisJob.created_at.asc(), AnalysisJob.id.asc())
            )
            if job is None:
                return False

            job.status = "running"
            job.started_at = utc_now()
            job.progress = 0.0
            job.error = None
            game = db.get(Game, job.game_id)
            if game is not None:
                game.analysis_status = "running"
            db.commit()
            job_id = job.id
            game_id = job.game_id
            depth = job.depth

        try:
            evaluator = self._evaluator_factory()
            with factory() as db:

                def _on_progress(done: int, total: int) -> None:
                    active_job = db.get(AnalysisJob, job_id)
                    if active_job is not None and total > 0:
                        active_job.progress = round(done / total, 3)
                        db.commit()

                analyze_game(
                    db,
                    game_id,
                    evaluator,
                    depth=depth,
                    multipv=3,
                    progress_cb=_on_progress,
                )
                done_job = db.get(AnalysisJob, job_id)
                if done_job is not None:
                    done_job.status = "done"
                    done_job.progress = 1.0
                    done_job.finished_at = utc_now()
                    db.commit()
            get_explanation_worker().enqueue_game(game_id)
        except Exception as exc:
            logger.exception("Analysis job failed", extra={"job_id": job_id, "game_id": game_id})
            with factory() as db:
                failed_job = db.get(AnalysisJob, job_id)
                if failed_job is not None:
                    failed_job.status = "failed"
                    failed_job.error = str(exc)
                    failed_job.finished_at = utc_now()
                failed_game = db.get(Game, game_id)
                if failed_game is not None:
                    failed_game.analysis_status = "failed"
                db.commit()

        return True

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                processed = self.process_next_job()
            except Exception:
                logger.exception("Unexpected error in analysis worker loop")
                processed = False

            if not processed:
                self._wake_event.wait(timeout=self._poll_interval_s)
                self._wake_event.clear()


_worker_lock = threading.Lock()
_default_worker: AnalysisWorker | None = None


def get_analysis_worker() -> AnalysisWorker:
    """Return the process-wide AnalysisWorker singleton."""
    global _default_worker
    with _worker_lock:
        if _default_worker is None:
            _default_worker = AnalysisWorker()
        return _default_worker
