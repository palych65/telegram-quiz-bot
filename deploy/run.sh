#!/bin/bash
# Wrapper launchd invokes. Keeps the working directory right and trims the
# launchd capture logs, which nothing else rotates.
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$HERE" || exit 1

for f in logs/launchd.out logs/launchd.err; do
    if [ -f "$f" ] && [ "$(wc -c < "$f")" -gt 2000000 ]; then
        mv -f "$f" "$f.1"
    fi
done

exec .venv/bin/python -m bot.main
