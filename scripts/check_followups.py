"""Review already structured, pseudonymous events. No storage, network or delivery."""
import json
import re
import sys
from datetime import datetime, timezone


def require(condition):
    if not condition:
        raise ValueError("invalid metadata")


def stamp(value):
    require(isinstance(value, str) and not value.endswith('-00:00') and re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}(?::[0-9]{2})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])", value))
    return datetime.fromisoformat(value.replace('Z', '+00:00')).astimezone(timezone.utc)


def key(parts, size):
    require(type(parts) is list and len(parts) == size and parts[0] in ("life", "work"))
    for value in parts[1:min(size, 3)]:
        require(isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,32}", value))
    if size == 4:
        require(type(parts[3]) is int and parts[3] >= 1)
    return tuple(parts)


def status(row, at, quiet, seen):
    state, start, due, end = row
    if state not in ("mine", "contact"):
        return state, None
    if state == "contact" and quiet:
        return "quiet", None
    if state == "contact" and at >= end:
        return "expired", None
    when = start or due
    if when is None:
        return "no_time", None
    if when > at:
        return "later", when
    if seen:
        return "seen", when
    if quiet:
        return "internal_only", when
    return ("review_self" if state == "mine" else "window_open"), when


def review(data):
    require(type(data) is dict and set(data) == {"at", "quiet", "seen", "rows"})
    at = stamp(data["at"])
    require(all(type(data[f]) is list for f in ("quiet", "seen", "rows")))
    quiet = {key(item, 2) for item in data["quiet"]}
    seen = {key(item, 4) for item in data["seen"]}
    last_seen = {}
    for ident in seen:
        last_seen[ident[:3]] = max(last_seen.get(ident[:3], 0), ident[3])
    groups = {}
    for obj in data["rows"]:
        required = {"space", "person", "case", "rev", "state"}
        require(type(obj) is dict and required <= set(obj) <= required | {"review", "due", "end"})
        k = key([obj[f] for f in ("space", "person", "case", "rev")], 4)
        state = obj["state"]
        require(state in ("mine", "contact", "wait", "stop", "done", "check"))
        start, due, end = [stamp(obj[f]) if f in obj else None for f in ("review", "due", "end")]
        if state == "contact":
            require(start and end and start < end and due is None)
        elif state == "mine":
            require(end is None and (not start or not due or start <= due))
        else:
            require(not (start or due or end))
        group = groups.setdefault(k[:3], {})
        group.setdefault(k[3], set()).add((state, start, due, end))
    ordered = []
    for base, versions in groups.items():
        revision = max(versions)
        ident = base + (revision,)
        latest = versions[revision]
        if len(latest) != 1 or last_seen.get(base, 0) > revision:
            code, when = "conflict", None
        else:
            code, when = status(next(iter(latest)), at, base[:2] in quiet, ident in seen)
        item = {"key": list(ident), "status": code}
        ordered.append((when or datetime.max.replace(tzinfo=timezone.utc), ident, item))
    return [item for _, _, item in sorted(ordered)]


def self_test():
    at = "2026-04-16T10:00+08:00"
    start = "2026-04-16T09:00+08:00"
    end = "2026-04-16T15:00+08:00"
    item = dict(space="work", person="p1", case="c1", rev=1)
    mine = dict(item, state="mine", review=start, due=end)
    appointment = dict(item, state="contact", review=start, end=end)
    closed = dict(item, state="done", rev=2)
    blocked = [["work", "p1"]]
    seen = [["work", "p1", "c1", 1]]
    def run(*rows, **opts):
        return [r["status"] for r in review(dict(dict(at=at, quiet=[], seen=[], rows=list(rows)), **opts))]
    tests = [
        (run(), []),
        (run(mine, mine), ["review_self"]),
        (run(closed, mine), ["done"]),
        (run(mine, closed, dict(item, state="wait", rev=2)), ["conflict"]),
        (run(appointment, quiet=blocked), ["quiet"]),
        (run(mine, quiet=blocked), ["internal_only"]),
        (run(appointment, at=start), ["window_open"]),
        (run(appointment, at=end), ["expired"]),
        (run(appointment, at="2026-04-16T00:59Z"), ["later"]),
        (run(dict(mine, review="2026-04-16T02:00Z")), ["review_self"]),
        (run(mine, seen=seen), ["seen"]),
        (run(mine, seen=[["work", "p1", "c1", 2]]), ["conflict"]),
        (run(appointment, quiet=blocked, seen=seen), ["quiet"]),
        (run(mine, dict(mine, rev=2), seen=seen), ["review_self"]),
        (run(mine, dict(mine, rev=2, review=end), seen=seen), ["later"]),
        (run(dict(item, state="mine")), ["no_time"]),
        (run(dict(item, state="check")), ["check"]),
        (run(dict(item, state="wait")), ["wait"]),
        (run(appointment, dict(item, state="stop", rev=2)), ["stop"]),
        (run(mine, dict(appointment, space="life"), quiet=blocked), ["window_open", "internal_only"]),
        (run(closed, dict(mine, case="c2")), ["review_self", "done"]),
        (run(dict(item, state="mine", due=end)), ["later"]),
        (run(dict(item, state="mine", due=start)), ["review_self"]),
    ]
    for got, expected in tests:
        require(got == expected)
    invalid = [dict(mine, review=end, due=start), dict(appointment, end=start),
               dict(mine, text="unexpected"), dict(mine, state="sent"),
               dict(mine, rev=True), dict(mine, person=""), dict(mine, due='2026-04-16'),
               dict(mine, review='2026-04-16T08:00+08:60'), dict(mine, due='2026-04-16T15:00-26:00')]
    for bad in invalid:
        try:
            run(bad)
        except ValueError:
            continue
        raise ValueError("accepted bad metadata")
    return {"checks_passed": len(tests)+len(invalid)}


def unique_keys(pairs):
    result = {}
    for k, v in pairs:
        require(k not in result)
        result[k] = v
    return result


if __name__ == "__main__":
    try:
        require(sys.argv[1:] in ([], ["--test"]))
        result = self_test() if sys.argv[1:] else review(json.load(sys.stdin, object_pairs_hook=unique_keys))
        print(json.dumps(result, ensure_ascii=True, indent=2))
    except (ValueError, KeyError, TypeError, OverflowError, RecursionError):
        print("Cannot verify these records. Check fields, identifiers and time zones.", file=sys.stderr)
        sys.exit(2)
