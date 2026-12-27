"""Bounded, in-memory evidence check for one pseudonymous two-person chat.

Rows follow caller order. Results contain row numbers and status codes only.
The caller supplies the speaker, provenance and time of access. This tool
does not establish authenticity, knowledge, meaning, consent or causality.
"""
import json
import re
import sys
from datetime import datetime, timezone


def check(ok):
    if not ok:
        raise ValueError("bad input")


def token(value):
    check(type(value) is str and re.fullmatch("[A-Za-z0-9_-]{1,48}", value))


def timestamp(value):
    check(type(value) is str and re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}(?::[0-9]{2}(?:\.[0-9]{1,6})?)?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])",
        value) and not value.endswith("-00:00"))
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def fields(obj, schema):
    check(type(obj) is dict and set(obj) == set(schema.split()))


def unique(pairs):
    obj = {}
    for k, value in pairs:
        check(k not in obj)
        obj[k] = value
    return obj


def evidence(data):
    fields(data, "scope at reply messages claims")
    scope = data["scope"]
    check(type(scope) is list and len(scope) == 3 and scope[0] in ("life", "work"))
    token(scope[1])
    token(scope[2])
    at = timestamp(data["at"])
    token(data["reply"])
    check(type(data["messages"]) is list and 1 <= len(data["messages"]) <= 1000)
    check(type(data["claims"]) is list and 1 <= len(data["claims"]) <= 1000)
    by_id = {}
    for index, msg in enumerate(data["messages"], 1):
        fields(msg, "scope id speaker sent available text")
        check(msg["scope"] == scope and msg["speaker"] in ("me", "other"))
        mid = msg["id"]
        token(mid)
        check(mid not in by_id)
        body = msg["text"]
        check(type(body) is str and body.strip() and len(body) <= 16000)
        sent = timestamp(msg["sent"])
        available = timestamp(msg["available"]) if msg["available"] is not None else None
        check(available is None or sent <= available)
        by_id[mid] = (index, msg["speaker"], sent, available, body)

    check(data["reply"] in by_id)
    _, actor, cutoff, visible, _ = by_id[data["reply"]]
    check(actor == "me" and visible == cutoff and cutoff <= at)

    verdicts = []
    for n, claim in enumerate(data["claims"], 1):
        fields(claim, "view id speaker quote")
        mid, view = claim["id"], claim["view"]
        token(mid)
        check(view in ("then", "reply", "now") and claim["speaker"] in ("me", "other"))
        quote = claim["quote"]
        check(type(quote) is str and quote.strip() and len(quote) <= 500)
        matched = by_id.get(mid)
        row = None
        if matched is None:
            code = "missing"
        else:
            row, actor, sent, available, body = matched
            if actor != claim["speaker"]:
                code = "speaker"
            elif quote not in body:
                code = "not_literal"
            elif sent > at or (available is not None and available > at):
                code = "future"
            elif view == "reply":
                code = "ok" if mid == data["reply"] else "different_reply"
            elif view == "then" and mid == data["reply"]:
                code = "reply_itself"
            elif view == "then" and sent > cutoff:
                code = "sent_later"
            elif view == "then" and available is None:
                code = "unknown_time"
            elif view == "then" and available == cutoff:
                code = "same_time"
            elif view == "then" and available > cutoff:
                code = "available_later"
            else:
                code = "ok"
        verdicts.append({"claim": n, "row": row, "status": code})
    return {"passed": all(v["status"] == "ok" for v in verdicts), "checks": verdicts}


def main():
    if sys.argv[1:]:
        raise ValueError
    payload = sys.stdin.buffer.read(1048577)
    check(len(payload) <= 1048576)
    result = evidence(json.loads(payload.decode("utf-8-sig"), object_pairs_hook=unique))
    print(json.dumps(result, separators=(",", ":")))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, TypeError, OverflowError, RecursionError, OSError):
        print("Cannot check this input. Verify scope, fields, reply and times.", file=sys.stderr)
        sys.exit(2)
