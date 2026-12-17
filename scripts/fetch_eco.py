"""Download Lichess chess-openings TSV files (a.tsv to e.tsv, CC0) into data/eco/."""

from pathlib import Path
import sys
import urllib.error
import urllib.request

BASE_URL = "https://raw.githubusercontent.com/lichess-org/chess-openings/master"
FILES = ("a.tsv", "b.tsv", "c.tsv", "d.tsv", "e.tsv")


def fetch_eco_files(target_dir: Path) -> None:
    """Download a.tsv through e.tsv into target_dir."""
    target_dir.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        url = f"{BASE_URL}/{name}"
        dest = target_dir / name
        print(f"Downloading {url} -> {dest}")
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "blunderproof-eco-fetcher/0.1"},
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            content = resp.read()
        dest.write_bytes(content)
    print(f"Downloaded {len(FILES)} ECO TSV files to {target_dir}")


def main() -> int:
    repo_root = Path(__file__).resolve().parents[1]
    target_dir = repo_root / "data" / "eco"
    try:
        fetch_eco_files(target_dir)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        print(f"Failed to download ECO files: {exc}", file=sys.stderr)
        print(
            "Manual download: fetch a.tsv..e.tsv from "
            "https://github.com/lichess-org/chess-openings into data/eco/",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
