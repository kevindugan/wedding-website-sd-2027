#!/usr/bin/env python3
"""Build event guest lists by cross-referencing the guest list and RSVP snapshots.

Inputs (from fetch_sheets.py):
  data/families/guest-list.csv     one row per invited person; families = runs of same row colour
  data/rsvps/Form_Responses_1.csv  one row per RSVP form submission
  overrides.json                   human decisions (free-text exceptions, extra guests, name fixes)

Outputs (output/):
  guests.csv                 master table: every invited person + RSVP-only extras
  reception.csv              names, Wedding Reception
  park_tickets.csv           names, park tickets (reception + overrides)
  welcome_dinner.csv         head counts per family
  brunch.csv                 head counts per family
  review.md                  things needing a human decision
  guest_lists.md             all event lists in one formatted document
"""
import csv, json, re
from datetime import datetime
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FAM_CSV = ROOT / "data/families/guest-list.csv"
RSVP_CSV = ROOT / "data/rsvps/Form_Responses_1.csv"
OVERRIDES = ROOT / "overrides.json"
OUT = ROOT / "output"

EVENTS = {"Welcome Dinner": "welcome_dinner", "Wedding Reception": "reception", "Brunch": "brunch"}
ALL_EVENTS = ["welcome_dinner", "reception", "brunch", "park"]
AGE_LABEL = {"adult": "Adult", "child": "Child (3-15)", "infant": "Under 3"}
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def norm(s):
    return re.sub(r"[^a-z]", "", s.lower())


# ---------------------------------------------------------------- load guest list
def load_families():
    rows = list(csv.DictReader(open(FAM_CSV)))
    people, families = [], {}
    fam, prev_bg = None, None
    for r in rows:
        first, last = r["first name"].strip(), r["last name"].strip()
        email = r["email"].strip()
        if not (first or last) and email and "@" not in email:
            last, email = email, ""  # placeholder like 'Peyton +1' typed in the email column
        if r["_bg"] in ("#ffffff", "") or not (first or last):
            prev_bg = None
            continue
        if r["_bg"] != prev_bg:  # a colour change starts a new family unit
            fam = f"F{int(r['_row']):03d}"
            families[fam] = {"id": fam, "members": []}
        prev_bg = r["_bg"]
        age = "infant" if r["Is <3"].strip() else "child" if r["Is <10"].strip() else "adult"
        p = {"row": int(r["_row"]), "family": fam, "first": first, "last": last,
             "email": email.lower(), "age": age,
             "age_flag": r["Is <3"].strip() or r["Is <10"].strip(),
             "rsvp_sent": r["RSVP Sent"], "rsvp_received": r["RSVP Received"]}
        people.append(p)
        families[fam]["members"].append(p)
    for f in families.values():
        lead = f["members"][0]
        f["label"] = f"{lead['last'] or lead['first']} ({lead['first']})" if lead["first"] else lead["last"]
    return people, families


# ---------------------------------------------------------------- load RSVPs
def load_rsvps():
    rows = list(csv.reader(open(RSVP_CSV)))
    hdr = rows[0]
    col = lambda prefix: next(i for i, h in enumerate(hdr) if h.startswith(prefix))
    c = {k: col(p) for k, p in {
        "ts": "Timestamp", "email": "Email Address", "attend": "Can you attend",
        "events": "What events", "names": "Who will be attending", "adults": "How many people will be attending in your group? [Adults]",
        "kids": "How many people will be attending in your group? [Children ages 3", "infants": "How many people will be attending in your group? [Children ages <3",
        "everyone": "Will everyone in the group", "alt": "Is there another email"}.items()}
    out = []
    for r in rows[1:]:
        r = r + [""] * (len(hdr) - len(r))
        if not r[c["email"]].strip():  # summary/blank rows at the bottom
            continue
        num = lambda k: int(r[c[k]]) if r[c[k]].strip().isdigit() else 0
        out.append({
            "row": int(r[hdr.index("_row")]),
            "ts": r[c["ts"]], "email": r[c["email"]].strip().lower(),
            "alt_emails": [e.lower() for e in EMAIL_RE.findall(r[c["alt"]])],
            "attending": r[c["attend"]].lower().startswith("yes"),
            "events": [EVENTS[e.strip()] for e in r[c["events"]].split(",") if e.strip() in EVENTS],
            "names_raw": r[c["names"]].strip(),
            "counts": {"adult": num("adults"), "child": num("kids"), "infant": num("infants")},
            "everyone": r[c["everyone"]].strip(),
        })
    return out


def parse_names(raw):
    """'Randall, Stefanie, & David Krauskopf' -> [('Randall','Krauskopf'), ...]"""
    parts = re.split(r",|&|\band\b|\n|\.\s+|;", raw)
    parts = [p.strip(" .") for p in parts if p.strip(" .")]
    names = [p.split() for p in parts]
    last = next((n[-1] for n in reversed(names) if len(n) > 1), "")
    return [(" ".join(n[:-1]), n[-1]) if len(n) > 1 else (n[0], last) for n in names]


def first_match(a, b):
    a, b = norm(a), norm(b)
    return bool(a and b) and (a == b or a.startswith(b) or b.startswith(a)
                              or (min(len(a), len(b)) >= 4 and (a.endswith(b) or b.endswith(a))))


# ---------------------------------------------------------------- main
def main():
    people, families = load_families()
    rsvps = load_rsvps()
    ov = json.loads(OVERRIDES.read_text()) if OVERRIDES.exists() else {}
    issues = defaultdict(list)  # family/rsvp key -> messages
    by_name = {(norm(p["first"]), norm(p["last"])): p for p in people}
    email_fam = {p["email"]: p["family"] for p in people if p["email"]}

    for p in people:
        p.update(status="no response", rsvp=None, events=set(), name=f"{p['first']} {p['last']}".strip(), note="")

    fam_rsvp = {}
    extras = []
    for rs in rsvps:
        key = rs["email"]
        parsed = parse_names(rs["names_raw"]) if rs["attending"] else []
        # 1) family by email, 2) by exact names, 3) override
        fam = ov.get("rsvp_family", {}).get(key)
        if fam is None:
            fam = next((email_fam[e] for e in [rs["email"]] + rs["alt_emails"] if e in email_fam), None)
        if fam is None:
            hits = {by_name[(norm(f), norm(l))]["family"] for f, l in parsed if (norm(f), norm(l)) in by_name}
            fam = hits.pop() if len(hits) == 1 else None
        if fam is None:
            issues[key].append(f"RSVP from {key} ({rs['names_raw']!r}) matches no family. Add it to overrides.json → rsvp_family.")
            continue
        if fam in fam_rsvp:
            issues[key].append(f"Family {families[fam]['label']} has more than one RSVP ({fam_rsvp[fam]['email']}, {key}); using the latest.")
        fam_rsvp[fam] = rs
        rs["family"] = fam
        members = families[fam]["members"]
        for p in members:
            p["rsvp"] = key
            p["status"] = "attending" if rs["attending"] else "declined"
        if not rs["attending"]:
            continue

        # Match each named person to a family member.
        name_map = ov.get("name_map", {}).get(key, {})
        named = set()
        for f, l in parsed:
            full = f"{f} {l}".strip()
            if full in name_map:
                tgt = next((m for m in members if m["row"] == name_map[full]), None)
            else:
                cands = [m for m in members if first_match(f, m["first"])]
                if len(cands) > 1:
                    cands = [m for m in cands if norm(m["last"]) == norm(l)] or cands
                if not cands:  # fallback: same surname + first initial (Steve -> Stephen)
                    cands = [m for m in members if norm(m["last"]) == norm(l) and norm(m["first"])[:1] == norm(f)[:1]]
                tgt = cands[0] if len(cands) == 1 else None
            if tgt is None:
                issues[key].append(f"Named guest {full!r} isn't on the guest list for {families[fam]['label']}; added as an extra guest. "
                                   f"Map it in overrides.json → name_map if it is a guest-list row.")
                extras.append({"row": "", "family": fam, "first": f, "last": l, "email": "", "age": "adult",
                               "age_flag": "", "rsvp": key, "status": "attending", "name": full,
                               "events": set(rs["events"]), "note": "on RSVP, not on guest list"})
                continue
            named.add(tgt["row"])
            tgt["events"] = set(rs["events"])
            if not tgt["first"] or "+1" in tgt["last"]:
                tgt["name"] = full  # placeholder row like 'Peyton +1' -> real name from RSVP
        pstat = ov.get("person_status", {})
        for m in members:
            if m["row"] not in named:
                st = pstat.get(m["name"], {}).get("status")
                if st == "not attending":
                    m["status"], m["note"] = "not attending (confirmed)", pstat[m["name"]].get("note", "")
                elif st == "tbd":
                    m["status"], m["note"] = "TBD", pstat[m["name"]].get("note", "")
                    issues[key].append(f"{m['name']}: attendance TBD (overrides.json → person_status). Off all lists until confirmed.")
                else:
                    m["status"] = "not attending (not named on RSVP)"
                    issues[key].append(f"{m['name'] or '(blank)'} is in family {families[fam]['label']} but not named on the RSVP, so is treated as not attending.")

    everyone = people + extras
    for p in everyone:
        p["age_source"] = "guest list"

    # Ages: the RSVP's adult / 3-15 / under-3 counts are the source of truth. The form only gives
    # counts, so rank the named people youngest-first (guest-list flag, then sheet order: later rows
    # are usually children) and fill under-3 slots, then 3-15 slots; everyone else is an adult.
    rank = {"infant": 0, "child": 1, "adult": 2}
    fmt = lambda d: ", ".join(f"{AGE_LABEL[k]} {d[k]}" for k in AGE_LABEL)
    for rs in rsvps:
        if not rs["attending"] or "family" not in rs:
            continue
        att = [p for p in everyone if p["rsvp"] == rs["email"] and p["status"] == "attending"]
        att.sort(key=lambda p: (rank[p["age"]], -(p["row"] if p["row"] != "" else 0)))
        c = rs["counts"]
        slots = ["infant"] * c["infant"] + ["child"] * c["child"] + ["adult"] * c["adult"]
        if len(slots) != len(att):
            issues[rs["email"]].append(f"RSVP counts ({fmt(c)}) total {len(slots)}, but {len(att)} named people matched "
                                       f"({', '.join(p['name'] for p in att)}). Ages beyond the counts fall back to the guest-list flags.")
        old = [p["age"] for p in att]
        for p, a in zip(att, slots):
            p["age"], p["age_source"] = a, "rsvp"
        # Ambiguous if two people with the same guest-list flag ended up in different age groups.
        groups = defaultdict(set)
        for p, o in zip(att, old):
            groups[o].add(p["age"])
        if any(len(v) > 1 for v in groups.values()):
            rs["age_guess"] = ", ".join(f"{p['name']}: {AGE_LABEL[p['age']]}" for p in att)
            for p in att:
                p["age_source"] = "rsvp (order guessed)"

    # Park tickets start as the reception list.
    for p in everyone:
        if "reception" in p["events"]:
            p["events"].add("park")

    # Overrides: extra guests and per-person event changes.
    for x in ov.get("extra_guests", []):
        rs = next((r for r in rsvps if r["email"] == x["rsvp"]), None)
        fam = rs.get("family") if rs else None
        everyone.append({"row": "", "family": fam, "first": x["name"], "last": "", "email": "", "age": x.get("age", "adult"),
                         "age_flag": "", "rsvp": x["rsvp"], "status": "attending", "name": x["name"],
                         "events": set(x["events"]), "note": x.get("note", ""), "age_source": "override"})
    for ch in ov.get("event_changes", []):
        p = next((p for p in everyone if p["name"] == ch["person"]), None)
        if p is None:
            issues[ch.get("rsvp", "overrides")].append(f"overrides.json event_changes: no guest named {ch['person']!r}.")
            continue
        p["events"] -= set(ch.get("remove", []))
        p["events"] |= set(ch.get("add", []))
        p["note"] = "; ".join(filter(None, [p["note"], ch.get("note", "")]))
    for a in ov.get("age", []):
        p = next((p for p in everyone if p["name"] == a["person"]), None)
        if p:
            p["age"], p["age_source"] = a["age"], "override"
        else:
            issues["overrides"].append(f"overrides.json age: no guest named {a['person']!r}.")

    # Free-text exceptions and count mismatches.
    handled = {c.get("rsvp") for c in ov.get("event_changes", []) + ov.get("extra_guests", [])} | set(ov.get("reviewed", {}))
    for rs in rsvps:
        if not rs["attending"] or "family" not in rs:
            continue
        txt = rs["everyone"]
        if txt and txt.lower() != "yes":
            state = "handled in overrides.json" if rs["email"] in handled else "NOT YET HANDLED"
            issues[rs["email"]].append(f"Free text, 'will everyone attend every event?': {txt!r} → {state}")
        if rs.get("age_guess"):
            overridden = {a["person"] for a in ov.get("age", [])}
            if not any(p["name"] in overridden for p in everyone if p["rsvp"] == rs["email"]):
                issues[rs["email"]].append(f"The RSVP counts don't say which child is which; assigned by sheet order: {rs['age_guess']}. "
                                           f"Confirm, or set the right ages in overrides.json → age.")

    write_outputs(everyone, families, rsvps, issues)


def write_outputs(everyone, families, rsvps, issues):
    OUT.mkdir(exist_ok=True)
    flabel = lambda f: families[f]["label"] if f in families else ""
    order = lambda p: (p["family"] or "", p["row"] if p["row"] != "" else 9999)
    everyone.sort(key=order)

    with open(OUT / "guests.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["family_id", "family", "sheet_row", "name", "age_group", "age_source", "email", "rsvp_email", "status", *ALL_EVENTS, "note"])
        for p in everyone:
            w.writerow([p["family"], flabel(p["family"]), p["row"], p["name"], AGE_LABEL[p["age"]], p["age_source"], p["email"], p["rsvp"] or "",
                        p["status"], *["Y" if e in p["events"] else "" for e in ALL_EVENTS], p["note"]])

    for ev, fname in [("reception", "reception.csv"), ("park", "park_tickets.csv")]:
        att = [p for p in everyone if p["status"] == "attending" and ev in p["events"]]
        with open(OUT / fname, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["family", "name", "age_group", "note"])
            for p in att:
                w.writerow([flabel(p["family"]), p["name"], AGE_LABEL[p["age"]], p["note"]])
            w.writerow([])
            w.writerow(["TOTAL", len(att), ", ".join(f"{AGE_LABEL[k]}: {sum(p['age'] == k for p in att)}" for k in AGE_LABEL)])

    for ev in ("welcome_dinner", "brunch"):
        rows = defaultdict(lambda: {k: 0 for k in AGE_LABEL})
        for p in everyone:
            if p["status"] == "attending" and ev in p["events"]:
                rows[p["family"]][p["age"]] += 1
        with open(OUT / f"{ev}.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["family", "adults", "children_3_15", "under_3", "total"])
            tot = {k: 0 for k in AGE_LABEL}
            for fam, c in sorted(rows.items()):
                w.writerow([flabel(fam), c["adult"], c["child"], c["infant"], sum(c.values())])
                for k in c:
                    tot[k] += c[k]
            w.writerow(["TOTAL", tot["adult"], tot["child"], tot["infant"], sum(tot.values())])

    write_markdown(everyone, families, rsvps, issues, flabel)

    # Review file.
    lines = ["# Guest list review", ""]
    summary = defaultdict(int)
    for fam in families:
        st = {p["status"] for p in families[fam]["members"]}
        summary["responded" if any(s != "no response" for s in st) else "no response"] += 1
    lines.append(f"- Families: {len(families)} ({summary['responded']} responded, {summary['no response']} not yet)")
    lines.append(f"- RSVPs: {len(rsvps)} ({sum(r['attending'] for r in rsvps)} yes, {sum(not r['attending'] for r in rsvps)} no)")
    for ev in ALL_EVENTS:
        lines.append(f"- {ev}: {sum(1 for p in everyone if p['status'] == 'attending' and ev in p['events'])} people")
    lines += ["", "## Needs attention", ""]
    for key, msgs in issues.items():
        lines.append(f"### {key}")
        lines += [f"- {m}" for m in msgs] + [""]
    if not issues:
        lines.append("Nothing outstanding.")
    (OUT / "review.md").write_text("\n".join(lines))
    print("\n".join(lines[:3 + len(ALL_EVENTS) + 2]))
    print(f"\n{sum(len(m) for m in issues.values())} item(s) to review in {OUT / 'review.md'}")


EVENT_TITLE = {"reception": "Wedding Reception", "park": "Park Tickets",
               "welcome_dinner": "Welcome Dinner", "brunch": "Brunch"}


def write_markdown(everyone, families, rsvps, issues, flabel):
    """output/guest_lists.md: every event list in one readable document."""
    cell = lambda x: str(x).replace("|", "\\|")
    att = {ev: [p for p in everyone if p["status"] == "attending" and ev in p["events"]] for ev in ALL_EVENTS}
    count = lambda ps: {k: sum(p["age"] == k for p in ps) for k in AGE_LABEL}
    snap = datetime.fromtimestamp(RSVP_CSV.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
    responded = {p["family"] for p in everyone if p["status"] != "no response"}
    open_items = sum(len(m) for m in issues.values())

    L = ["# Wedding Guest Lists", "",
         f"_Built {datetime.now():%Y-%m-%d %H:%M} from sheet snapshots taken {snap}. "
         f"{len(responded & set(families))} of {len(families)} families have responded. "
         f"{open_items} item(s) in [review.md](review.md)._", "",
         "## Summary", "",
         "| Event | Adults | Children 3-15 | Under 3 | Total | Families |",
         "|---|--:|--:|--:|--:|--:|"]
    for ev in ALL_EVENTS:
        c = count(att[ev])
        L.append(f"| [{EVENT_TITLE[ev]}](#{EVENT_TITLE[ev].lower().replace(' ', '-')}) | {c['adult']} | {c['child']} | {c['infant']} "
                 f"| **{len(att[ev])}** | {len({p['family'] for p in att[ev]})} |")

    def name_list(ev, intro=None):
        ps, c = att[ev], count(att[ev])
        L.extend(["", f"## {EVENT_TITLE[ev]}", ""])
        if intro:
            L.extend(intro + [""])
        L.extend([f"**{len(ps)} guests**: {c['adult']} adults, {c['child']} children 3-15, {c['infant']} under 3", "",
                  "| Family | Guest | Age | Note |", "|---|---|---|---|"])
        prev = None
        for p in ps:
            fam = flabel(p["family"]) if p["family"] != prev else ""
            prev = p["family"]
            age = "" if p["age"] == "adult" else AGE_LABEL[p["age"]]
            L.append(f"| {cell(fam)} | {cell(p['name'])} | {age} | {cell(p['note'])} |")

    def head_counts(ev):
        rows = defaultdict(list)
        for p in att[ev]:
            rows[p["family"]].append(p)
        c = count(att[ev])
        L.extend(["", f"## {EVENT_TITLE[ev]}", "",
                  f"**{len(att[ev])} guests** from {len(rows)} families", "",
                  "| Family | Adults | Children 3-15 | Under 3 | Total |", "|---|--:|--:|--:|--:|"])
        for fam in sorted(rows):
            fc = count(rows[fam])
            L.append(f"| {cell(flabel(fam))} | {fc['adult']} | {fc['child'] or ''} | {fc['infant'] or ''} | {len(rows[fam])} |")
        L.append(f"| **Total** | **{c['adult']}** | **{c['child']}** | **{c['infant']}** | **{len(att[ev])}** |")

    name_list("reception")
    rec, park = {id(p) for p in att["reception"]}, {id(p) for p in att["park"]}
    diff = [f"- Park only: {p['name']}, {flabel(p['family'])} family{' (' + p['note'] + ')' if p['note'] else ''}"
            for p in att["park"] if id(p) not in rec]
    diff += [f"- Reception only: {p['name']}, {flabel(p['family'])} family" for p in att["reception"] if id(p) not in park]
    name_list("park", ["Same as the reception list, except:", ""] + (diff or ["- (no differences)"]))
    head_counts("welcome_dinner")
    head_counts("brunch")

    declined = sorted(flabel(f) for f in families if all(p["status"] == "declined" for p in families[f]["members"]))
    waiting = sorted(flabel(f) for f in families if f not in responded)
    tbd = [p for p in everyone if p["status"] == "TBD"]
    L.extend(["", "## Not on any list", ""])
    if tbd:
        L.append("**Attendance TBD:** " + ", ".join(f"{p['name']}, {flabel(p['family'])} family" for p in tbd))
        L.append("")
    L.append(f"**Declined ({len(declined)} families):** " + (", ".join(declined) or "none"))
    L.append("")
    L.append(f"**Awaiting RSVP ({len(waiting)} families):** " + (", ".join(waiting) or "none"))
    (OUT / "guest_lists.md").write_text("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
