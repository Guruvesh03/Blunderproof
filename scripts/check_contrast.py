"""Check WCAG 2.1 contrast ratios for Midnight steel and Frost tokens."""

from __future__ import annotations

import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TOKENS_PATH = REPO_ROOT / "frontend" / "src" / "styles" / "tokens.css"


def _hex_to_rgb(value: str) -> tuple[int, int, int]:
    cleaned = value.strip().lstrip("#")
    if len(cleaned) == 3:
        cleaned = "".join(ch * 2 for ch in cleaned)
    if len(cleaned) != 6:
        raise ValueError(f"Unsupported color token value: {value!r}")
    return int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16)


def _linearize(channel: int) -> float:
    srgb = channel / 255.0
    if srgb <= 0.03928:
        return srgb / 12.92
    return ((srgb + 0.055) / 1.055) ** 2.4


def relative_luminance(hex_color: str) -> float:
    r, g, b = _hex_to_rgb(hex_color)
    return 0.2126 * _linearize(r) + 0.7152 * _linearize(g) + 0.0722 * _linearize(b)


def contrast_ratio(fg: str, bg: str) -> float:
    l1 = relative_luminance(fg)
    l2 = relative_luminance(bg)
    lighter = max(l1, l2)
    darker = min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def _parse_block_vars(block: str) -> dict[str, str]:
    vars_map: dict[str, str] = {}
    for match in re.finditer(r"(--[a-z0-9-]+)\s*:\s*([^;]+);", block):
        name = match.group(1).strip()
        val = match.group(2).strip()
        if val.startswith("#"):
            vars_map[name] = val
    return vars_map


def parse_themes(css_text: str) -> dict[str, dict[str, str]]:
    midnight_match = re.search(
        r':root,\s*\[data-theme="midnight"\]\s*\{([^}]*)\}', css_text, re.DOTALL
    )
    frost_match = re.search(
        r'\[data-theme="frost"\]\s*\{([^}]*)\}', css_text, re.DOTALL
    )
    root_match = re.search(r"\n:root\s*\{([^}]*)\}", css_text, re.DOTALL)

    if not midnight_match or not frost_match:
        raise RuntimeError(
            "Could not locate [data-theme='midnight'] and [data-theme='frost'] blocks."
        )

    shared = _parse_block_vars(root_match.group(1)) if root_match else {}
    return {
        "midnight": {**shared, **_parse_block_vars(midnight_match.group(1))},
        "frost": {**shared, **_parse_block_vars(frost_match.group(1))},
    }


def evaluate_theme(
    name: str, tokens: dict[str, str]
) -> tuple[list[tuple[str, str, str, float, float, bool]], bool]:
    rows: list[tuple[str, str, str, float, float, bool]] = []
    all_ok = True

    def check(fg_key: str, bg_key: str, minimum: float) -> None:
        nonlocal all_ok
        fg = tokens[fg_key]
        bg = tokens[bg_key]
        ratio = contrast_ratio(fg, bg)
        passed = ratio >= minimum
        if not passed:
            all_ok = False
        rows.append((fg_key, bg_key, f"{fg} on {bg}", ratio, minimum, passed))

    for fg_key in ("--ink", "--ink-muted", "--ink-faint"):
        for bg_key in ("--bg", "--surface", "--surface-2"):
            check(fg_key, bg_key, 4.5)

    check("--accent", "--bg", 4.5)
    check("--accent-ink", "--accent", 4.5)

    for cls_name in (
        "best",
        "excellent",
        "good",
        "book",
        "inaccuracy",
        "mistake",
        "blunder",
        "missed-win",
        "great",
        "brilliant",
    ):
        check(f"--class-{cls_name}-text", "--surface", 4.5)

    # Dots & chart lines (>= 3:1)
    for cls_name in (
        "best",
        "excellent",
        "good",
        "book",
        "inaccuracy",
        "mistake",
        "blunder",
        "missed-win",
        "great",
        "brilliant",
    ):
        check(f"--cls-{cls_name}", "--surface", 3.0)

    check("--ink", "--surface", 3.0)
    check("--ink-muted", "--surface", 3.0)

    return rows, all_ok


def main() -> int:
    css_text = TOKENS_PATH.read_text(encoding="utf-8")
    themes = parse_themes(css_text)

    overall_ok = True
    for theme_name in ("midnight", "frost"):
        rows, theme_ok = evaluate_theme(theme_name, themes[theme_name])
        overall_ok = overall_ok and theme_ok
        print(f"\n=== Theme: {theme_name} ===")
        print(
            f"{'Foreground':<24} {'Background':<12} {'Pair':<20} {'Ratio':>7} {'Min':>5} {'Status'}"
        )
        print("-" * 80)
        for fg_key, bg_key, pair_hex, ratio, minimum, passed in rows:
            status = "PASS" if passed else "FAIL"
            print(
                f"{fg_key:<24} {bg_key:<12} {pair_hex:<20} {ratio:>7.2f} {minimum:>5.1f} {status}"
            )

    print()
    if not overall_ok:
        print(
            "Contrast check FAILED: adjust failing tokens minimally.", file=sys.stderr
        )
        return 1
    print("Contrast check PASSED for both themes.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
