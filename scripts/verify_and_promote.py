#!/usr/bin/env python3
"""Validate freshly generated profile SVGs in an isolated dir and promote them.

Modes:
  - snake : validate & promote only snake-*.svg (never touches stats/lang cards)
  - stats : validate & promote stats-*.svg, langs-*.svg and stats.json only
  - all   : validate & promote everything

Guards:
1. Rejects missing, tiny, non-XML, or error-message SVGs (and snake grids with <340 cells).
2. Rejects suspicious downward drops in totals vs existing stats.json (protects
   against an expired PROFILE_TOKEN silently returning public-only data).
3. On any failure, exits non-zero and leaves ./profile completely untouched.
"""

from __future__ import annotations

import json
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

NEW_DIR = Path(sys.argv[1])
DEST_DIR = Path(sys.argv[2])
MODE = sys.argv[3] if len(sys.argv) > 3 else "all"

STAT_FILES = ["stats-dark.svg", "stats-light.svg", "langs-dark.svg", "langs-light.svg"]
SNAKE_FILES = ["snake-dark.svg", "snake-light.svg"]

if MODE == "stats":
    TARGET_FILES = list(STAT_FILES)
elif MODE == "snake":
    TARGET_FILES = list(SNAKE_FILES)
else:
    TARGET_FILES = STAT_FILES + SNAKE_FILES

ERROR_MARKERS = ("Something went wrong", "Could not fetch", "badge not found", "Error")


def check_svg(path: Path) -> list[str]:
    if not path.exists():
        return [f"missing {path.name}"]
    raw = path.read_text(encoding="utf-8", errors="replace")
    errs: list[str] = []
    min_size = 15000 if path.name.startswith("snake") else 1000
    if len(raw) < min_size:
        errs.append(f"{path.name} too small ({len(raw)} bytes, expected >= {min_size})")
    for marker in ERROR_MARKERS:
        if marker in raw:
            errs.append(f"{path.name} contains error marker: {marker!r}")
    try:
        root = ET.fromstring(raw)
        if not root.tag.endswith("svg"):
            errs.append(f"{path.name} root is not <svg>")
        if path.name.startswith("snake"):
            rect_count = sum(1 for el in root.iter() if el.tag.endswith("rect"))
            if rect_count < 340:
                errs.append(f"{path.name} has only {rect_count} rects (expected >=340 grid cells)")
    except ET.ParseError as e:
        errs.append(f"{path.name} invalid XML: {e}")
    return errs


def count_food_cells(path: Path) -> int:
    """Count contribution grid rects that have a non-zero contribution class ('c c*')."""
    root = ET.parse(path).getroot()
    cells = [
        el
        for el in root.iter()
        if el.tag.endswith("rect") and el.attrib.get("class", "").split()[:1] == ["c"]
    ]
    return sum(1 for el in cells if len(el.attrib.get("class", "").split()) > 1)


def main() -> int:
    errors: list[str] = []
    for name in TARGET_FILES:
        errors.extend(check_svg(NEW_DIR / name))

    # Guard snake food cells against collapsing to an almost-empty grid
    if MODE in ("snake", "all"):
        for name in SNAKE_FILES:
            new_p, old_p = NEW_DIR / name, DEST_DIR / name
            if new_p.exists() and old_p.exists():
                try:
                    nf, of = count_food_cells(new_p), count_food_cells(old_p)
                    if of > 20 and nf < of * 0.5:
                        errors.append(
                            f"{name} food cells dropped suspiciously: {of} -> {nf}"
                        )
                except ET.ParseError:
                    pass

    if MODE != "snake":
        new_stats_path = NEW_DIR / "stats.json"
        if not new_stats_path.exists():
            errors.append("stats.json missing in new output")
        else:
            new_s = json.loads(new_stats_path.read_text(encoding="utf-8"))
            old_stats_path = DEST_DIR / "stats.json"
            if old_stats_path.exists():
                old_s = json.loads(old_stats_path.read_text(encoding="utf-8"))
                rules = [
                    ("total_commits", 0.60),
                    ("nonfork_total", 0.80),
                    ("year_contributions", 0.50),
                    ("active_days", 0.50),
                ]
                for key, ratio in rules:
                    old_v = old_s.get(key, 0)
                    new_v = new_s.get(key, 0)
                    if old_v > 0 and new_v < old_v * ratio:
                        errors.append(
                            f"{key} dropped suspiciously: {old_v} -> {new_v} "
                            f"(min {old_v * ratio:.0f}); possible expired PROFILE_TOKEN"
                        )

    if errors:
        print("::error::Profile card validation failed — keeping existing cards unchanged:")
        for e in errors:
            print(f"::error::  - {e}")
        return 1

    DEST_DIR.mkdir(parents=True, exist_ok=True)
    to_copy = list(TARGET_FILES) + (["stats.json"] if MODE != "snake" else [])
    for name in to_copy:
        shutil.copy2(NEW_DIR / name, DEST_DIR / name)

    print(f"[ok] Mode '{MODE}': validated and promoted {len(to_copy)} files.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
