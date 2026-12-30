#!/usr/bin/env bash
# Rebuild the tests from your PDF folder, then publish them to GitHub Pages.
#   ./update.sh                       -> reads ~/Downloads/test series GK
#   ./update.sh --src "/other/folder" -> reads another folder
set -euo pipefail
cd "$(dirname "$0")"
python3 tools/build_tests.py "$@"
git add -A
if git diff --cached --quiet; then echo "No changes to publish."; exit 0; fi
git commit -m "Update tests ($(date +%F))"
git push
echo "Done. GitHub Pages refreshes in about a minute."
