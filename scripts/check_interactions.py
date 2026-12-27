"""Replay verified pseudonymous evidence from stdin. Python 3.10+.

Input contains no free text. Group only explicitly joined, adjacent fragments.
Keep the time something happened separate from the time it became available.
No inferred motives, opportunities to contact, writes, notifications or network.
"""
import json
import sys
from collections import Counter, defaultdict

from check_evidence import check, fields, timestamp, token, unique


PEOPLE = ("me", "other")
ACTIONS = ("invite", "option", "help")
STATES = ("invite", "option", "fixed", "met", "declined", "cancelled", "wait")
KINDS = STATES + ("talk", "help", "unclear")
LIMIT = 2 * 1024 * 1024


def read_rows(data):
    fields(data, "scope previous at coverage rows")
    scope = data["scope"]
    check(type(scope) is list and len(scope) == 3 and scope[0] in ("life", "work"))
    token(scope[1])
    token(scope[2])
    check(data["coverage"] in ("complete", "partial"))
    at = timestamp(data["at"])
    previous = None if data["previous"] is None else timestamp(data["previous"])
    check(previous is None or previous < at)
    check(type(data["rows"]) is list and 0 < len(data["rows"]) <= 4000)
    index = {}
    duplicates = []
    for number, item in enumerate(data["rows"], 1):
        check(type(item) is dict)
        base = {"scope", "id", "case", "sent", "known", "speaker", "kind"}
        check(base <= item.keys() <= base | {"actor", "join", "order"})
        check(item["scope"] == scope)
        for k in ("id", "case"):
            token(item[k])
        sent, known = timestamp(item["sent"]), timestamp(item["known"])
        check(sent <= known)
        speaker, kind = item["speaker"], item["kind"]
        check(speaker in PEOPLE + ("record",) and kind in KINDS)
        if kind in ACTIONS:
            check(item.get("actor") in PEOPLE)
        else:
            check("actor" not in item)
        if "order" in item:
            check(type(item["order"]) is int and 0 < item["order"] < 2**53)
        if "join" in item:
            token(item["join"])
            check(item["join"] != item["id"] and speaker in PEOPLE and kind == "talk")
        row = dict(item, sent=sent, known=known)
        mid = item["id"]
        if mid in index:
            check(row == index[mid][0])
            duplicates.append(number)
        else:
            index[mid] = (row, number)

    rows = [dict(row, n=n) for row, n in index.values()]
    rows.sort(key=lambda r: (r["sent"], r.get("order", 0)))
    for a, b in zip(rows, rows[1:]):
        if a["sent"] == b["sent"]:
            check("order" in a and "order" in b and a["order"] < b["order"])
    for row in rows:
        if "join" not in row:
            continue
        check(row["join"] in index)
        earlier = index[row["join"]][0]
        check(earlier["case"] == row["case"] and earlier["speaker"] == row["speaker"])
        check(earlier["kind"] != "unclear")
        check((earlier["sent"], earlier.get("order", 0)) <
              (row["sent"], row.get("order", 0)))
    return rows, previous, at, duplicates


def blocks(rows):
    """Only join fragments that are adjacent in this particular snapshot."""
    result, skipped = [], []
    prev = None
    for row in rows:
        if "join" in row and prev and prev["id"] == row["join"]:
            result[-1]["rows"].append(row["n"])
        else:
            if "join" in row:
                skipped.append(row["n"])
            result.append({"speaker": row["speaker"], "rows": [row["n"]]})
        prev = row
    return result, skipped


def describe(rows):
    """One independent occasion. More than one initial invitation needs review."""
    by_kind = defaultdict(list)
    for r in rows:
        by_kind[r["kind"]].append(r)
    issues = [r["n"] for r in by_kind["unclear"]]
    if len(by_kind["invite"]) > 1:
        issues.extend(r["n"] for r in by_kind["invite"])
    history = [r for r in rows if r["kind"] in STATES]
    if history:
        latest = history[-1]
        for earlier in history[:-1]:
            if earlier["kind"] == "met":
                issues += [earlier["n"], latest["n"]]
        if by_kind["invite"] and history[0]["kind"] != "invite":
            issues.extend([history[0]["n"], by_kind["invite"][0]["n"]])
    if issues:
        return {"review": sorted(set(issues))}
    result = {"initial": None, "options": {}, "helped": {}, "latest": None}
    if by_kind["invite"]:
        first = by_kind["invite"][0]
        result["initial"] = {"by": first["actor"], "row": first["n"]}
    for key, out in (("option", "options"), ("help", "helped")):
        for r in by_kind[key]:
            result[out].setdefault(r["actor"], []).append(r["n"])
    if history:
        result["latest"] = {"kind": latest["kind"], "row": latest["n"]}
    return result


def snapshot(rows, cutoff):
    visible = [r for r in rows if r["known"] <= cutoff]
    groups, skipped = blocks(visible)
    cases = defaultdict(list)
    for r in visible:
        cases[r["case"]].append(r)
    summaries = {key: describe(parts) for key, parts in cases.items()}
    counts = {k: Counter(me=0, other=0) for k in ("initial", "options", "helped")}
    met, needs_review = 0, 0
    for s in summaries.values():
        if "review" in s:
            needs_review += 1
            continue
        if s["initial"]:
            counts["initial"][s["initial"]["by"]] += 1
        for key in ("options", "helped"):
            counts[key].update(s[key].keys())
        if s["latest"] and s["latest"]["kind"] == "met":
            met += 1
    public = {"blocks": groups, "split": skipped, "counts": counts,
              "met": met, "review_cases": needs_review}
    return summaries, public, cases


def review(data):
    rows, previous, at, duplicates = read_rows(data)
    now, current, by_case = snapshot(rows, at)
    past, before = {}, None
    if previous is not None:
        past, before, _ = snapshot(rows, previous)
    cases = []
    for k, entry in now.items():
        item = {"rows": [r["n"] for r in by_case[k]], "now": entry}
        if previous is not None:
            item["previous"] = past.get(k)
            item["changed"] = item["previous"] != entry
        cases.append(item)
    return {
        "coverage": data["coverage"], "duplicate_rows": duplicates,
        "not_yet_known": [r["n"] for r in rows if r["known"] > at],
        "late_rows": [r["n"] for r in rows if previous is not None and
                      r["sent"] <= previous < r["known"] <= at],
        "before": before, "now": current, "cases": cases
    }


def main():
    try:
        check(len(sys.argv) == 1)
        content = sys.stdin.buffer.read(LIMIT + 1)
        check(len(content) <= LIMIT)
        payload = json.loads(content.decode("utf-8-sig"), object_pairs_hook=unique)
        print(json.dumps(review(payload), ensure_ascii=True, separators=(",", ":")))
    except (ValueError, TypeError, KeyError, RecursionError, OverflowError):
        print("Cannot review. Check scope, metadata, source order and times.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
