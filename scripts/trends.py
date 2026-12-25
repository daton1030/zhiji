"""Count complete local days from prefiltered private metadata."""
import json
import sys
from collections import defaultdict
from datetime import date


def summarize(lines, report):
    seen = {}
    groups = defaultdict(lambda: defaultdict(set))
    for n, line in enumerate(lines, 1):
        try:
            obj = json.loads(line)
            key = tuple(obj[k] for k in ("account", "contact", "id"))
            if not all(isinstance(v, str) and v.strip() for v in key):
                raise ValueError
            side = obj["side"]
            if side not in ("me", "other"):
                raise ValueError
            age = (report - date.fromisoformat(obj["day"])).days
            if seen.setdefault(key, (age, side)) != (age, side):
                raise ValueError
        except (ValueError, KeyError, TypeError):
            raise ValueError(f"Invalid or conflicting metadata at line {n}") from None
    for (account, contact, mid), (age, side) in seen.items():
        if 1 <= age <= 180:
            groups[account, contact][age].add((mid, side))
    for (account, contact), days in sorted(groups.items()):
        counts = {}
        for label, lo, hi in [("yesterday",1,1), ("week",1,7), ("previous",8,14),
                              ("month30",1,30), ("previous30",31,60),("quarter90",1,90),("previous90",91,180)]:
            rows = [v for k,v in days.items() if lo <= k <= hi]
            counts[label] = dict(peak_day=max(map(len, rows), default=0),messages=sum(map(len, rows)), active=len(rows),
                                 mutual=sum(len({s for _,s in v}) == 2 for v in rows))
        yield dict(account=account, contact=contact, periods=counts)


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8-sig") as stream:
        for item in summarize(stream, date.fromisoformat(sys.argv[2])):
            print(json.dumps(item))

