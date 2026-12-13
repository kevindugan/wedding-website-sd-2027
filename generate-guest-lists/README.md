# Wedding guest lists

Builds event guest lists from two Google Sheets, read-only, via a service account.

| Sheet | Config name | Contents |
|---|---|---|
| [guest-list](https://docs.google.com/spreadsheets/d/1-znKVjM_Fp8w2LH-0nVBNAnoc7L_MScmc4LW0yL_eSE/edit) | `families` | Every invited person. Rows alternate two grays; each run of one colour is a family unit. |
| [RSVP (Responses)](https://docs.google.com/spreadsheets/d/1sRuY5x-bvkLm948IjWLbwzxyJ0QjWD1Z_DotExFEq2I/edit) | `rsvps` | Google Form responses: events, names, age counts, free-text notes. |

## Update

```bash
./update.sh     # fetch sheets (read-only) -> build lists -> publish guest_lists.md to the Google Doc
```

The steps can also run alone: `python3 fetch_sheets.py`, `python3 build_lists.py`, `python3 publish_doc.py`.
Then open `output/review.md` and handle anything listed (see "Making decisions" below), and re-run `build_lists.py`.
`fetch_sheets.py` overwrites `data/` with fresh snapshots; `build_lists.py` only reads local files, so it can be re-run freely.

## Outputs (`output/`)

| File | Contents |
|---|---|
| `guest_lists.md` | **All event lists in one formatted document**: summary table, reception and park names by family, dinner and brunch head counts, declined / awaiting / TBD |
| `guests.csv` | Master table: one row per person: family, age group + where the age came from, RSVP status, Y per event |
| `reception.csv` | Wedding Reception: every guest by name, children included |
| `park_tickets.csv` | Park tickets: the reception list plus/minus free-text exceptions |
| `welcome_dinner.csv` | Welcome Dinner: head counts per family (adults / 3-15 / under 3) |
| `brunch.csv` | Brunch: head counts per family |
| `review.md` | Summary counts and anything needing a human decision |

## How the lists are built

- **Families**: consecutive rows with the same column-A background colour. White rows at the bottom are totals, ignored.
- **RSVP → family**: by the RSVP email or the "another email" answer matching any family member's email, else by exact names; else `rsvp_family` override.
- **RSVP names → people**: the free-text names are split and matched to family members (tolerates Theo/Theodore, Tricia/Patricia, Steve/Stephen). A guest-list placeholder like "Peyton +1" takes the name from the RSVP. Family members not named on the RSVP are treated as not attending and flagged.
- **Events**: each named person gets the events their RSVP ticked. Park tickets = reception attendees, then overrides.
- **Ages**: the RSVP's counts (adults / children 3-15 / under 3) are the source of truth. Since the form gives counts, not names, people are assigned youngest-first by guest-list age flag, then sheet order; ambiguous cases are flagged. `age` overrides always win.
- Families with no RSVP, and RSVPs that declined, appear on no list.

## Published Google Doc

`publish_doc.py` replaces the whole content of the [guest lists Doc](https://docs.google.com/document/d/1DKTWWxnkoIOf3OJe7fMXMfU0_1H49QJnYv0dbh5Yx1g/edit) (set in `publish.json`) with `output/guest_lists.md`; Drive converts the Markdown to headings and tables and the URL stays the same. Edits made by hand in the Doc are overwritten on every publish.
Requirements: Drive API enabled on GCP project `sd-wedding-site-9c0as`; the Doc shared with the service account as **Editor**; the Doc must be a native Google Doc (not an uploaded .docx).

## Making decisions: `overrides.json`

All human decisions live here (never in code), so they survive every rebuild. Names are as shown in `output/guests.csv`.

| Key | Use it when |
|---|---|
| `rsvp_family` | An RSVP can't be matched to a family: `{"rsvp email": "F<sheet row of first family member>"}` |
| `name_map` | A name on an RSVP doesn't match its guest-list row: `{"rsvp email": {"Name on RSVP": <sheet row>}}` |
| `extra_guests` | Someone not on the guest list, e.g. Yaya (park ticket only) |
| `event_changes` | Add/remove a person from specific events (`welcome_dinner`, `reception`, `brunch`, `park`) |
| `age` | Fix a person's age group (`adult`, `child` = 3-15, `infant` = under 3), e.g. Fiona will be 3 |
| `person_status` | A family member not named on their RSVP: `not attending` (stops flagging) or `tbd` (stays in review) |
| `reviewed` | A free-text answer was read and needs no list change |

Free-text "will everyone attend every event?" answers show in `review.md` as **NOT YET HANDLED** until an override references that RSVP email.

## Current open items (as of 2026-12-12)

- Adira Liu: attendance TBD (`person_status`).
- Ray Greenberg: attending "homework situation permitting"; kept on all lists.

## Setup notes

- `credentials.json`: service account `wedding-sheets-svc@sd-wedding-site-9c0as.iam.gserviceaccount.com`, shared read-only on both sheets. Keep it private.
- `sheets.json`: config name → sheet URL. Add a sheet by adding a line.
- No dependencies: Python 3 standard library plus the `openssl` CLI (signs the auth token). `python3-venv` isn't installed on this machine, so Google's Python client libraries aren't used.
- Sheets are read-only twice over: `fetch_sheets.py` requests the `spreadsheets.readonly` scope only and issues GET requests only. The only write anywhere is `publish_doc.py` to the one Doc.
- `data/` and `output/` contain guests' personal details (names, emails, phone numbers).
