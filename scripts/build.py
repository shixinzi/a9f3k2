#!/usr/bin/env python3
"""Build rule files from upstream domain lists.

Reads names from categories.txt (one per line), expands `include:`
recursively, and writes .list files into rules/.
"""

import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

RAW_BASE = "https://raw.githubusercontent.com/v2fly/domain-list-community/master/data/"
ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "rules"
CATEGORIES_FILE = ROOT / "categories.txt"

_cache: dict[str, str] = {}


def fetch(name: str) -> str:
    """Fetch one upstream list, memoized."""
    if name in _cache:
        return _cache[name]
    url = RAW_BASE + urllib.parse.quote(name, safe="!-_.")
    with urllib.request.urlopen(url, timeout=30) as resp:
        text = resp.read().decode("utf-8")
    _cache[name] = text
    return text


def expand(name: str, seen: set[str], out: list[tuple[str, str]], depth: int = 0) -> None:
    """Recursively expand an upstream list into (type, value) pairs."""
    if name in seen or depth > 10:
        return
    seen.add(name)

    for raw_line in fetch(name).splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue

        if line.startswith("include:"):
            expand(line[len("include:"):].strip(), seen, out, depth + 1)
            continue

        # Attributes after the value (e.g. "@cn", "@telemetry") are dropped.
        value = line.split()[0]

        if line.startswith("full:"):
            out.append(("DOMAIN", value[len("full:"):]))
        elif line.startswith("keyword:"):
            out.append(("DOMAIN-KEYWORD", value[len("keyword:"):]))
        elif line.startswith(("regexp:", "ip:", "domain:")):
            # Not representable as a plain Surge domain rule; skip.
            continue
        else:
            out.append(("DOMAIN-SUFFIX", value))


def render(category: str, rules: list[tuple[str, str]]) -> str:
    """Render a Surge rule-set file."""
    seen: set[tuple[str, str]] = set()
    ordered = []
    for rule_type, value in rules:
        key = (rule_type, value.lower())
        if key in seen:
            continue
        seen.add(key)
        ordered.append((rule_type, value.lower()))

    # DOMAIN before DOMAIN-SUFFIX before DOMAIN-KEYWORD, then alphabetical.
    order = {"DOMAIN": 0, "DOMAIN-SUFFIX": 1, "DOMAIN-KEYWORD": 2}
    ordered.sort(key=lambda r: (order.get(r[0], 9), r[1]))

    counts: dict[str, int] = {}
    for rule_type, _ in ordered:
        counts[rule_type] = counts.get(rule_type, 0) + 1

    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    lines = [
        f"# NAME: {category}",
        f"# UPDATED: {stamp}",
        f"# TOTAL: {len(ordered)}",
        "",
    ]
    for rule_type, value in ordered:
        lines.append(f"{rule_type},{value}")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    if not CATEGORIES_FILE.exists():
        print(f"missing {CATEGORIES_FILE}", file=sys.stderr)
        return 1

    categories = [
        line.strip()
        for line in CATEGORIES_FILE.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]

    OUT_DIR.mkdir(exist_ok=True)
    failed = []

    for category in categories:
        try:
            rules: list[tuple[str, str]] = []
            expand(category, set(), rules)
            content = render(category, rules)
            (OUT_DIR / f"{category}.list").write_text(content, encoding="utf-8")
            print(f"ok   {category}: {len(rules)} rules")
        except Exception as exc:  # noqa: BLE001
            failed.append((category, exc))
            print(f"fail {category}: {exc}", file=sys.stderr)

    if failed:
        print(f"{len(failed)} category(ies) failed", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())