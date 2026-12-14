#!/usr/bin/env python3
"""Repository hygiene check: no bulk data or archives in Git."""
import subprocess
import sys

MAX_BYTES = 5 * 1024 * 1024
BLOCKED_SUFFIXES = (".zim", ".pmtiles", ".mbtiles", ".iso")
BLOCKED_DIRS = ("data/", "downloads/", "packs/")


def main() -> int:
    files = subprocess.run(
        ["git", "ls-files", "-z"], check=True, capture_output=True, text=True
    ).stdout.split("\0")
    errors = []
    for path in filter(None, files):
        lower = path.lower()
        if lower.endswith(BLOCKED_SUFFIXES):
            errors.append(f"{path}: archive/tile files are not allowed in Git")
        if lower.startswith(BLOCKED_DIRS):
            errors.append(f"{path}: bulk data directories are not allowed in Git")
        try:
            size = int(
                subprocess.run(
                    ["git", "cat-file", "-s", f":{path}"],
                    check=True, capture_output=True, text=True,
                ).stdout
            )
        except subprocess.CalledProcessError:
            continue
        if size > MAX_BYTES:
            errors.append(f"{path}: {size} bytes exceeds {MAX_BYTES} byte limit")
    for e in errors:
        print(f"ERROR {e}")
    print(f"checked {len([f for f in files if f])} files, {len(errors)} problem(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
