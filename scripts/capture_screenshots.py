"""Capture 1440x900 Midnight steel screenshots against the anonymized demo database.

Requires optional Playwright (`pip install playwright && playwright install chromium`).
Starts uvicorn on data/demo.db and Vite dev server, captures every route, then cleans up.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = REPO_ROOT / "docs" / "screenshots"
BACKEND_DIR = REPO_ROOT / "backend"
FRONTEND_DIR = REPO_ROOT / "frontend"


def _wait_for_http(url: str, timeout_s: float = 20.0) -> None:
    import urllib.error
    import urllib.request

    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2):
                return
        except (urllib.error.URLError, TimeoutError, OSError):
            time.sleep(0.4)
    raise RuntimeError(f"Timed out waiting for {url}")


def main() -> int:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print(
            "Playwright is not installed. Run: pip install playwright && playwright install chromium",
            file=sys.stderr,
        )
        return 1

    demo_db = REPO_ROOT / "data" / "demo.db"
    if not demo_db.is_file():
        print(
            "data/demo.db not found. Run: cd backend && python -m app.cli seed-demo",
            file=sys.stderr,
        )
        return 1

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    py_exe = (
        str(BACKEND_DIR / ".venv" / "Scripts" / "python.exe")
        if os.name == "nt"
        else str(BACKEND_DIR / ".venv" / "bin" / "python")
    )
    npm_cmd = "npm.cmd" if os.name == "nt" else "npm"

    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite:///{demo_db.as_posix()}"
    env["STOCKFISH_PATH"] = ""

    be = subprocess.Popen(
        [py_exe, "-m", "uvicorn", "app.main:app", "--port", "8000"],
        cwd=BACKEND_DIR,
        env=env,
    )
    fe = subprocess.Popen([npm_cmd, "run", "dev"], cwd=FRONTEND_DIR)

    try:
        _wait_for_http("http://127.0.0.1:8000/api/health")
        _wait_for_http("http://localhost:5173/")

        pages_to_capture = [
            ("games.png", "/games"),
            ("review.png", "/games/1"),
            ("focus-mode.png", "/games/1?focus=1"),
            ("patterns.png", "/patterns"),
            ("drills.png", "/drills"),
            ("openings.png", "/openings"),
            ("practice.png", "/practice"),
            ("settings.png", "/settings"),
        ]

        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 1440, "height": 900})
            page = ctx.new_page()
            for filename, route in pages_to_capture:
                page.goto(f"http://localhost:5173{route}", wait_until="networkidle")
                page.wait_for_timeout(500)
                page.screenshot(path=str(OUT_DIR / filename), full_page=False)
                print(f"Saved docs/screenshots/{filename}")
            browser.close()
    finally:
        for proc in (fe, be):
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
