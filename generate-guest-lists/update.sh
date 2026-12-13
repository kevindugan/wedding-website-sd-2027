#!/usr/bin/env bash
# Refresh everything: read sheets (read-only) -> build lists -> publish guest_lists.md to the Google Doc.
set -euo pipefail
cd "$(dirname "$0")"
python3 fetch_sheets.py
python3 build_lists.py
python3 publish_doc.py
