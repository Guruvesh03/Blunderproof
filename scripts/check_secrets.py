"""Pre-public security audit scanning tracked files and git history for leaked secrets."""

import re
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

FORBIDDEN_FILE_PATTERNS = (
    re.compile(r"(^|/)\.env($|\.)"),
    re.compile(r"(^|/)providers\.toml$"),
    re.compile(r"\.(db|sqlite3)$", re.IGNORECASE),
    re.compile(r"\.exe$", re.IGNORECASE),
)

ALLOWED_ENV_FILES = {".env.example", ".env.production.example"}

SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("Google AI API key", re.compile(r"AIza[0-9A-Za-z_-]{30,}")),
    ("Google AI Studio token", re.compile(r"AQ\.[0-9A-Za-z_-]{20,}")),
    ("Groq API key", re.compile(r"gsk_[0-9A-Za-z]{20,}")),
    ("OpenRouter API key", re.compile(r"sk-or-v1-[0-9A-Za-z]{20,}")),
    ("Cerebras API key", re.compile(r"csk-[0-9A-Za-z]{20,}")),
    ("OpenAI-style secret key", re.compile(r"sk-(?:proj-|live-)?[0-9A-Za-z]{24,}")),
    (
        "Private key header",
        re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    ),
]

ENV_ASSIGNMENT_RE = re.compile(
    r"^\s*(?:[+-]\s*)?(GROQ_API_KEY|CEREBRAS_API_KEY|GEMINI_API_KEY|OPENROUTER_API_KEY|APP_TOKEN)\s*=\s*(.+?)\s*$"
)
PLACEHOLDER_SUBSTRINGS = (
    "replace-with",
    "your-",
    "example",
    "<",
    "secret",
    "test-token",
    "top-secret",
    "dummy",
    "fake",
)


def _git_output(*args: str) -> str:
    res = subprocess.run(
        ["git", *args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    return res.stdout


def _is_placeholder_value(val: str) -> bool:
    cleaned = val.strip().strip("\"'")
    if not cleaned:
        return True
    lower = cleaned.lower()
    if lower in ("none", "null", "changeme", "todo"):
        return True
    return any(p in lower for p in PLACEHOLDER_SUBSTRINGS)


def scan_repository() -> list[str]:
    """Return a list of security findings across tracked files and git history."""
    findings: list[str] = []

    tracked = [
        line.strip() for line in _git_output("ls-files").splitlines() if line.strip()
    ]
    for rel_path in tracked:
        name = Path(rel_path).name
        if name in ALLOWED_ENV_FILES:
            continue
        for pat in FORBIDDEN_FILE_PATTERNS:
            if pat.search(rel_path.replace("\\", "/")):
                findings.append(f"Forbidden tracked file: {rel_path}")
                break

        full_path = REPO_ROOT / rel_path
        if (
            not full_path.is_file()
            or rel_path.endswith(".py")
            and rel_path == "scripts/check_secrets.py"
        ):
            continue
        try:
            text = full_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for line_no, line in enumerate(text.splitlines(), start=1):
            for label, regex in SECRET_PATTERNS:
                if regex.search(line):
                    findings.append(f"{rel_path}:{line_no} matched {label}")
            assign = ENV_ASSIGNMENT_RE.match(line)
            if assign and not _is_placeholder_value(assign.group(2)):
                findings.append(
                    f"{rel_path}:{line_no} non-empty {assign.group(1)} assignment"
                )

    # Also check git commit history for forbidden committed files or leaked keys
    history_files = [
        line.strip()
        for line in _git_output(
            "log", "--all", "--name-only", "--pretty=format:"
        ).splitlines()
        if line.strip()
    ]
    for rel_path in sorted(set(history_files)):
        name = Path(rel_path).name
        if name in ALLOWED_ENV_FILES:
            continue
        for pat in FORBIDDEN_FILE_PATTERNS:
            if pat.search(rel_path.replace("\\", "/")):
                findings.append(f"Forbidden file appears in git history: {rel_path}")
                break

    history_patch = _git_output(
        "log", "--all", "-p", "--no-color", "--", ":(exclude)scripts/check_secrets.py"
    )
    current_commit = "unknown"
    for line in history_patch.splitlines():
        if line.startswith("commit "):
            current_commit = line.split(" ", 1)[1][:10]
            continue
        if not line.startswith("+") or line.startswith("+++"):
            continue
        for label, regex in SECRET_PATTERNS:
            if regex.search(line):
                findings.append(f"Git commit {current_commit} added {label}")
        assign = ENV_ASSIGNMENT_RE.match(line[1:])
        if assign and not _is_placeholder_value(assign.group(2)):
            findings.append(
                f"Git commit {current_commit} added non-empty {assign.group(1)}"
            )

    return sorted(set(findings))


def main() -> int:
    findings = scan_repository()
    if findings:
        print("Secret check FAILED:")
        for item in findings:
            print(f"  - {item}")
        return 1
    print(
        "[PASS] No secrets or forbidden files detected in tracked files or git history."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
