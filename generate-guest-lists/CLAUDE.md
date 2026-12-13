# Wedding guest lists: notes for Claude

Read `README.md` first: it covers the sheets, the update command, the outputs, and `overrides.json`.

## Rules

- **Sheets are read-only, always.** `fetch_sheets.py` uses the `spreadsheets.readonly` scope and GET only; never add a write scope there or try to edit the sheets. If the sheets need changing, tell the user what to change.
- **The one write:** `publish_doc.py` replaces the content of the single Google Doc in `publish.json` with `output/guest_lists.md` (Drive `drive` scope: one content PATCH, then one Docs batchUpdate styling its tables, both on that file id only). Don't write to any other Google file, and don't widen what it does without the user asking.
- **Never print `credentials.json`'s private key** (or the whole file). Inspect only `type`, `project_id`, `client_email` if needed.
- **Decisions go in `overrides.json`, not in code.** Don't hardcode guest names or special cases in `build_lists.py`.
- **Don't guess on free text.** When `review.md` shows NOT YET HANDLED, a new unmatched name, or an ambiguous age guess, tell the user and ask; record their answer in `overrides.json`. Offer your reading of the text, but let them confirm.
- Guest data is personal: keep `data/` and `output/` local; don't publish or send it anywhere unless the user asks.

## Running here

- The Bash sandbox blocks network by default. `fetch_sheets.py` needs `oauth2.googleapis.com` and `sheets.googleapis.com` in `allowed_domains`; `publish_doc.py` needs `oauth2.googleapis.com` and `www.googleapis.com`.
- No pip/venv (`python3-venv` missing). Stay on stdlib + `openssl`.
- Standard refresh: `./update.sh` (fetch → build → publish to the Doc), then summarise list totals and every item in `output/review.md` for the user.

## Context

- Events: Welcome Dinner, Wedding Reception, Brunch (from the RSVP form), plus Park tickets (= reception list adjusted by free-text exceptions; e.g. a caregiver who is at the park but not the reception).
- Reception and park lists need every guest's name, children included. Welcome Dinner and Brunch need head counts per family only.
- Child ages: RSVP counts are the source of truth; `age` overrides beat them (e.g. Fiona Ritchie is tagged 3-15 regardless).
- Family units = runs of the same gray in column A of the guest list. If a family looks merged with another, the colour is wrong in the sheet: ask the user to fix the sheet rather than overriding.
