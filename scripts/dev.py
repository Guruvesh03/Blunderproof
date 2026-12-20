"""One-command launcher starting the FastAPI backend and Vite frontend together."""

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
FRONTEND_DIR = REPO_ROOT / "frontend"


def _resolve_backend_python() -> str:
    if os.name == "nt":
        candidate = BACKEND_DIR / ".venv" / "Scripts" / "python.exe"
    else:
        candidate = BACKEND_DIR / ".venv" / "bin" / "python"
    return str(candidate) if candidate.is_file() else sys.executable


def _resolve_npm() -> str:
    return "npm.cmd" if os.name == "nt" else "npm"


def main() -> int:
    py_exe = _resolve_backend_python()
    npm_cmd = _resolve_npm()
    demo_mode = (
        os.environ.get("DEMO", "").strip().lower() in ("1", "true", "yes")
        or "--demo" in sys.argv
    )

    backend_env = os.environ.copy()
    if demo_mode:
        demo_db = REPO_ROOT / "data" / "demo.db"
        backend_env["DATABASE_URL"] = f"sqlite:///{demo_db.as_posix()}"
        backend_env["STOCKFISH_PATH"] = ""

    print(
        "Starting Blunderproof..." + (" (DEMO mode: data/demo.db)" if demo_mode else "")
    )
    print("  Backend API : http://127.0.0.1:8000  (docs: http://127.0.0.1:8000/docs)")
    print("  Frontend UI : http://127.0.0.1:5173")

    backend_proc = subprocess.Popen(
        [py_exe, "-m", "uvicorn", "app.main:app", "--reload", "--port", "8000"],
        cwd=BACKEND_DIR,
        env=backend_env,
    )
    frontend_proc = subprocess.Popen(
        [npm_cmd, "run", "dev"],
        cwd=FRONTEND_DIR,
    )

    try:
        while True:
            b_rc = backend_proc.poll()
            f_rc = frontend_proc.poll()
            if b_rc is not None:
                print(
                    f"Backend exited with code {b_rc}. Stopping frontend.",
                    file=sys.stderr,
                )
                return b_rc
            if f_rc is not None:
                print(
                    f"Frontend exited with code {f_rc}. Stopping backend.",
                    file=sys.stderr,
                )
                return f_rc
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\nShutting down Blunderproof...")
        return 0
    finally:
        for proc in (frontend_proc, backend_proc):
            if proc.poll() is None:
                try:
                    if os.name == "nt":
                        proc.terminate()
                    else:
                        proc.send_signal(signal.SIGTERM)
                except OSError:
                    pass
        for proc in (frontend_proc, backend_proc):
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())
