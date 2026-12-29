"""Read-only final audit of an approved, private recording manifest. Python 3.9+."""
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

PLACES = {"archive": "keep", "evidence": "keep", "review": "review", "hold": "hold"}
QUALITY = ("readable", "partial", "empty")


def require(condition, code):
    if not condition:
        raise ValueError(code)


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate-key")
    return obj


def digest(value):
    require(isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value), "digest")
    return value


def verify(root, name, expected):
    require(isinstance(name, str) and name and not any(c in name for c in ":\\\x00"),
            "path")
    parts = name.split("/")
    require(len(parts) <= 64 and not set(parts) & {"", ".", ".."}, "path")
    file = root
    for part in parts:
        file = file / part
        require(not file.is_symlink(), "link")
    require(root in file.resolve(strict=True).parents and file.is_file(), "outside")
    h = hashlib.sha256()
    with file.open("rb") as stream:
        before = file.stat()
        require(before.st_size > 0, "zero-byte")
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
        after = file.stat()
        require(before == after and before.st_mtime_ns == after.st_mtime_ns and
                h.hexdigest() == digest(expected), "changed")
    return before.st_dev, before.st_ino


def audit(doc, roots):
    sources, rows = doc["sources"], doc["items"]
    require(type(sources) is dict and sources and type(rows) is list, "manifest")
    require(type(doc["expected"]) is int and doc["expected"] == len(sources), "source-count")
    require(all(re.fullmatch("[A-Za-z0-9_-]{1,64}", k) for k in sources), "source-id")
    wanted = {digest(h) for h in sources.values()}
    seen, used, counts, issues = set(), set(), Counter(), []

    def check_file(zone, name, sha):
        require(zone in roots, "root")
        key = verify(roots[zone], name, sha)
        require(key not in used, "file-reused")
        used.add(key)

    for n, row in enumerate(rows, 1):
        try:
            sha = digest(row["sha"])
            require(sha in wanted, "unknown")
            require(sha not in seen, "duplicate")
            seen.add(sha)
            place = row["place"]
            require(place in PLACES and row["decision"] == PLACES[place], "decision")
            require(isinstance(row["audio"], str) and isinstance(row["note"], str), "path")
            require(row["quality"] in QUALITY and row["read"] in ("full", "excerpt", "none"),
                    "coverage")
            require(row["quality"] != "empty" or row["read"] == "none", "empty-read")
            require(isinstance(row["reason"], str) and row["reason"].strip(), "reason")
            if place == "hold":
                require(row["basis"] in ("no-value", "user-override"), "basis")
                if row["basis"] == "user-override":
                    require(row.get("previous") == "review" and
                            re.fullmatch("[A-Za-z0-9_-]{1,64}", row["receipt"]), "override")
            check_file(place, row["audio"], sha)
            note_zone = "archive" if place == "evidence" else place
            require(row["note"].lower().endswith(".md"), "note")
            if place != "evidence":
                require(Path(row["audio"]).with_suffix(".md") == Path(row["note"]), "pair")
            check_file(note_zone, row["note"], row["note_sha"])
            drafts = row["drafts"]
            require(type(drafts) is list and drafts and len(drafts) == 1 + len(row["recovered"]),
                    "draft-count")
            require(type(row["recovered"]) is list and
                    all(type(k) is int and k > 0 for k in row["recovered"]), "segment-id")
            ids = [d["part"] for d in drafts]
            require(all(type(k) is int for k in ids) and
                    len(set(ids)) == len(ids) and set(ids) == {0, *row["recovered"]}, "parts")
            for d in drafts:
                for zone in ("raw", "backup"):
                    check_file(zone, d[zone], d["sha"])
            counts.update([place, row["quality"], row["read"]])
            counts["supplements"] += len(drafts) - 1
        except ValueError as exc:
            issues.append([n, str(exc) if type(exc) is ValueError and
                           re.fullmatch("[a-z-]+", str(exc)) else "invalid"])
        except (TypeError, AttributeError, KeyError, OSError, RuntimeError, OverflowError):
            issues.append([n, "read-or-format"])
    missing = len(wanted - seen)
    return dict(ok=not issues and not missing, sources=len(sources), unique=len(wanted),
                missing=missing, checked=sum(counts[k] for k in PLACES),
                kept=counts["archive"] + counts["evidence"],
                counts={k: counts[k] for k in (*PLACES, *QUALITY, "full", "excerpt", "none",
                                               "supplements")}, issues=issues)


if __name__ == "__main__":
    try:
        zones = (*PLACES, "raw", "backup")
        require(len(sys.argv) == len(zones) + 1, "args")
        roots = {z: Path(p).resolve(strict=True) for z, p in zip(zones, sys.argv[1:]) if p != "-"}
        require(all(p.is_dir() and p.parent != p for p in roots.values()), "root")
        for a, p in roots.items():
            for b, q in roots.items():
                require(a == b or (not p.samefile(q) and p not in q.parents), "overlap")
        data = sys.stdin.buffer.read(16777217)
        require(len(data) <= 16777216, "size")
        result = audit(json.loads(data.decode("utf-8"), object_pairs_hook=unique), roots)
    except (ValueError, TypeError, KeyError, OSError, RuntimeError, OverflowError):
        result = {"ok": False, "error": "check-roots-or-manifest"}
    print(json.dumps(result, ensure_ascii=True))
    sys.exit(0 if result["ok"] else 1)
