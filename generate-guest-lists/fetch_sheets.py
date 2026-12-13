#!/usr/bin/env python3
"""Snapshot RSVP Google Sheets to local CSV/JSON (read-only).

Stdlib only; the JWT is signed with the `openssl` CLI.

Read-only is enforced twice:
  1. The OAuth token is requested with the spreadsheets.readonly scope only,
     so Google rejects any write even if one were attempted.
  2. The HTTP helper below only issues GET requests to the Sheets API.

Usage:
  python3 fetch_sheets.py            # uses sheets.json + credentials.json
Config (sheets.json):
  {"sheet_a": "<spreadsheet id or URL>", "sheet_b": "..."}
Output:
  data/<name>/<tab>.csv   one CSV per tab
  data/<name>/_raw.json   metadata + raw values, for debugging
"""
import base64, csv, json, os, re, subprocess, sys, tempfile, time
import urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CREDS = ROOT / "credentials.json"
CONFIG = ROOT / "sheets.json"
OUT = ROOT / "data"
SCOPE = "https://www.googleapis.com/auth/spreadsheets.readonly"
API = "https://sheets.googleapis.com/v4/spreadsheets/"


def b64url(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def get_token(creds: dict, scope: str = SCOPE) -> str:
    now = int(time.time())
    header = b64url(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    claims = b64url(json.dumps({
        "iss": creds["client_email"], "scope": scope,
        "aud": creds["token_uri"], "iat": now, "exp": now + 3600,
    }).encode())
    signing_input = f"{header}.{claims}".encode()
    # Write key to a private temp file just long enough for openssl to sign.
    fd, keypath = tempfile.mkstemp(suffix=".pem")
    try:
        os.chmod(keypath, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(creds["private_key"])
        sig = subprocess.run(["openssl", "dgst", "-sha256", "-sign", keypath],
                             input=signing_input, capture_output=True, check=True).stdout
    finally:
        os.remove(keypath)
    body = urllib.parse.urlencode({
        "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
        "assertion": f"{header}.{claims}.{b64url(sig)}",
    }).encode()
    with urllib.request.urlopen(urllib.request.Request(creds["token_uri"], data=body)) as r:
        return json.load(r)["access_token"]


def api_get(token: str, path: str, params=None) -> dict:
    """The only Sheets API call path: GET only."""
    url = API + path + ("?" + urllib.parse.urlencode(params, doseq=True) if params else "")
    req = urllib.request.Request(url, method="GET",
                                 headers={"Authorization": f"Bearer {token}"})
    assert req.get_method() == "GET"
    try:
        with urllib.request.urlopen(req) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise SystemExit(f"Sheets API error {e.code} for {path}: {e.read().decode()[:500]}")


def sheet_id(s: str) -> str:
    m = re.search(r"/d/([A-Za-z0-9_-]+)", s)
    return m.group(1) if m else s


def safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_") or "tab"


def row_colors(token: str, sid: str, tab: str, n: int) -> list:
    """Background colour (hex) of column A for each of the first n rows."""
    rng = "'" + tab.replace("'", "''") + f"'!A1:A{max(n, 1)}"
    d = api_get(token, sid, {"ranges": rng, "includeGridData": "true",
                             "fields": "sheets.data.rowData.values.effectiveFormat.backgroundColor"})
    rowdata = d["sheets"][0]["data"][0].get("rowData", [])
    out = []
    for i in range(n):
        cells = rowdata[i].get("values", []) if i < len(rowdata) else []
        c = cells[0].get("effectiveFormat", {}).get("backgroundColor", {}) if cells else {}
        out.append("#" + "".join(f"{round(c.get(k, 1) * 255):02x}" for k in ("red", "green", "blue")))
    return out


def snapshot(token: str, name: str, sid: str) -> None:
    meta = api_get(token, sid, {"fields": "properties.title,sheets.properties(title,gridProperties)"})
    tabs = [s["properties"]["title"] for s in meta["sheets"]]
    ranges = ["'" + t.replace("'", "''") + "'" for t in tabs]
    vals = api_get(token, f"{sid}/values:batchGet", {"ranges": ranges})
    dest = OUT / name
    dest.mkdir(parents=True, exist_ok=True)
    print(f"[{name}] {meta['properties']['title']!r}: {len(tabs)} tab(s)")
    for tab, vr in zip(tabs, vals.get("valueRanges", [])):
        rows = vr.get("values", [])
        colors = row_colors(token, sid, tab, len(rows))
        # Append sheet row number and column-A background colour (family grouping).
        out = [["_row", "_bg"] + (rows[0] if rows else [])]
        out += [[i + 2, colors[i + 1]] + r for i, r in enumerate(rows[1:])]
        with open(dest / f"{safe(tab)}.csv", "w", newline="") as f:
            csv.writer(f).writerows(out)
        print(f"   - {tab!r}: {len(rows)} rows (incl. header) -> {dest / (safe(tab) + '.csv')}")
    (dest / "_raw.json").write_text(json.dumps({"meta": meta, "values": vals}, indent=2))


def main() -> None:
    if not CONFIG.exists():
        sys.exit(f"Missing {CONFIG}; create it as {{\"name\": \"<sheet id or URL>\"}}")
    creds = json.loads(CREDS.read_text())
    token = get_token(creds)
    for name, ref in json.loads(CONFIG.read_text()).items():
        snapshot(token, safe(name), sheet_id(ref))


if __name__ == "__main__":
    main()
