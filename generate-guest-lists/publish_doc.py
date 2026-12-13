#!/usr/bin/env python3
"""Replace the contents of the published Google Doc with output/guest_lists.md.

The ONLY write this project makes to Google. It is kept separate from fetch_sheets.py,
whose token stays spreadsheets.readonly. Here:
  - the target is the single file in publish.json; any other id is refused;
  - the only writes are one Drive media upload (PATCH) of that file's content, then one
    Docs batchUpdate on the same file that styles its tables;
  - Drive converts the Markdown into Docs headings/tables, and the Doc keeps its URL.

Needs: Drive API enabled on the service account's GCP project, and the Doc shared
with the service account as Editor. Must be a native Google Doc (not an uploaded .docx).
"""
import json, re, sys, urllib.error, urllib.request
from pathlib import Path

from fetch_sheets import CREDS, get_token, sheet_id

ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / "publish.json"
SOURCE = ROOT / "output/guest_lists.md"
SCOPE = "https://www.googleapis.com/auth/drive"  # needed to edit a file the app didn't create
GDOC = "application/vnd.google-apps.document"


def call(token, method, url, body=None, ctype=None):
    req = urllib.request.Request(url, data=body, method=method, headers={"Authorization": f"Bearer {token}"})
    if ctype:
        req.add_header("Content-Type", ctype)
    try:
        with urllib.request.urlopen(req) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        sys.exit(f"Drive API error {e.code} ({method}): {e.read().decode()[:500]}")


def doc_markdown() -> bytes:
    md = SOURCE.read_text()
    md = re.sub(r"\[([^\]]+)\]\((#[^)]*|review\.md)\)", r"\1", md)  # in-page/local links don't work in Docs
    return md.encode()


def main():
    if not SOURCE.exists():
        sys.exit(f"{SOURCE} not found; run build_lists.py first")
    doc_id = sheet_id(json.loads(CONFIG.read_text())["guest_lists_doc"])
    token = get_token(json.loads(CREDS.read_text()), SCOPE)
    base = f"https://www.googleapis.com/drive/v3/files/{doc_id}"
    meta = call(token, "GET", base + "?fields=name,mimeType,capabilities(canEdit)&supportsAllDrives=true")
    if meta["mimeType"] != GDOC:
        sys.exit(f"{meta['name']!r} is {meta['mimeType']}, not a native Google Doc. "
                 "Open it in Docs and use File > Save as Google Docs, then put the new URL in publish.json.")
    if not meta.get("capabilities", {}).get("canEdit"):
        sys.exit(f"The service account can't edit {meta['name']!r}. Share it with the service account as Editor.")
    upload = f"https://www.googleapis.com/upload/drive/v3/files/{doc_id}?uploadType=media&supportsAllDrives=true"
    assert doc_id in upload  # the one and only write target
    res = call(token, "PATCH", upload, doc_markdown(), "text/markdown")
    print(f"Updated Google Doc {meta['name']!r} ({res.get('id')}) from {SOURCE.name}")
    n = style_tables(token, doc_id)
    print(f"Formatted {n} table(s)")


# ---------------------------------------------------------------- table styling (Docs API)
DOCS = "https://docs.googleapis.com/v1/documents/"
HEADER_BG = {"red": 0.93, "green": 0.93, "blue": 0.93}
WHITE = {"red": 1, "green": 1, "blue": 1}
GRID = {"color": {"color": {"rgbColor": {"red": 0.75, "green": 0.75, "blue": 0.75}}},
        "width": {"magnitude": 0.5, "unit": "PT"}, "dashStyle": "SOLID"}
# The Docs API has no double-line border style; a heavy dark rule is the closest equivalent.
FAMILY_RULE = {"color": {"color": {"rgbColor": {"red": 0.25, "green": 0.25, "blue": 0.25}}},
               "width": {"magnitude": 2.25, "unit": "PT"}, "dashStyle": "SOLID"}
NUMERIC = {"Adults", "Children 3-15", "Under 3", "Total", "Families"}


def cell_text(cell):
    return "".join(e.get("textRun", {}).get("content", "") for c in cell["content"] if "paragraph" in c
                   for e in c["paragraph"]["elements"]).strip()


def style_tables(token, doc_id) -> int:
    """Pageless document; uniform white body with thin grid; bold, lightly shaded, pinned header rows; right-aligned
    number columns; a heavy rule between families in name lists."""
    doc = call(token, "GET", DOCS + doc_id)
    # Pageless: no page breaks, so long tables never split a family across pages.
    reqs, count = [{"updateDocumentStyle": {"documentStyle": {"documentFormat": {"documentMode": "PAGELESS"}},
                                            "fields": "documentFormat"}}], 0
    for el in doc["body"]["content"]:
        if "table" not in el:
            continue
        count += 1
        tbl, start = el["table"], el["startIndex"]
        rows, ncols = tbl["tableRows"], tbl["columns"]
        loc = {"index": start}
        cell_range = lambda r, c=0, cs=ncols: {"tableCellLocation": {"tableStartLocation": loc, "rowIndex": r, "columnIndex": c},
                                               "rowSpan": 1, "columnSpan": cs}
        reqs.append({"pinTableHeaderRows": {"tableStartLocation": loc, "pinnedHeaderRowsCount": 1}})
        whole = {"tableCellLocation": {"tableStartLocation": loc, "rowIndex": 0, "columnIndex": 0},
                 "rowSpan": len(rows), "columnSpan": ncols}
        reqs.append({"updateTableCellStyle": {"tableRange": whole, "fields": "backgroundColor,borderTop,borderBottom,borderLeft,borderRight",
                                              "tableCellStyle": {"backgroundColor": {"color": {"rgbColor": WHITE}},
                                                                 "borderTop": GRID, "borderBottom": GRID, "borderLeft": GRID, "borderRight": GRID}}})
        reqs.append({"updateTableCellStyle": {"tableRange": cell_range(0), "tableCellStyle": {"backgroundColor": {"color": {"rgbColor": HEADER_BG}}},
                                              "fields": "backgroundColor"}})
        hdr = rows[0]["tableCells"]
        reqs.append({"updateTextStyle": {"range": {"startIndex": hdr[0]["startIndex"], "endIndex": hdr[-1]["endIndex"] - 1},
                                         "textStyle": {"bold": True}, "fields": "bold"}})
        heads = [cell_text(c) for c in hdr]
        for ci, h in enumerate(heads):
            if h in NUMERIC:
                for row in rows:
                    c = row["tableCells"][ci]
                    reqs.append({"updateParagraphStyle": {"range": {"startIndex": c["startIndex"], "endIndex": c["endIndex"] - 1},
                                                          "paragraphStyle": {"alignment": "END"}, "fields": "alignment"}})
        if heads[:2] == ["Family", "Guest"]:  # name lists: heavy rule above each new family
            for ri, row in enumerate(rows[2:], start=2):
                if cell_text(row["tableCells"][0]):
                    reqs.append({"updateTableCellStyle": {"tableRange": cell_range(ri - 1), "fields": "borderBottom",
                                                          "tableCellStyle": {"borderBottom": FAMILY_RULE}}})
                    reqs.append({"updateTableCellStyle": {"tableRange": cell_range(ri), "fields": "borderTop",
                                                          "tableCellStyle": {"borderTop": FAMILY_RULE}}})
    if reqs:
        assert doc_id in DOCS + doc_id  # same single target as the upload
        call(token, "POST", DOCS + doc_id + ":batchUpdate", json.dumps({"requests": reqs}).encode(), "application/json")
    return count


if __name__ == "__main__":
    main()
