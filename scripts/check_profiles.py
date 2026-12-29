"""Read-only layout check for explicitly supplied private profile directories."""
import argparse
import json
import re
import sys
from pathlib import Path

MODULES = ("基础信息", "个人画像", "人物关系", "重大事件", "待办事项", "更新日志")
MONTH = re.compile(r"(?:[AB]-)?[0-9]{4}-(?:0[1-9]|1[012])\.md")


def readable(path):
    if path.is_symlink() or not path.is_file():
        return False
    in_comment = False
    with path.open(encoding="utf-8-sig") as stream:
        for line in stream:
            visible = []
            start = 0
            while start < len(line):
                marker = "-->" if in_comment else "<!--"
                end = line.find(marker, start)
                if not in_comment:
                    visible.append(line[start:] if end < 0 else line[start:end])
                if end < 0:
                    break
                start = end + len(marker)
                in_comment = not in_comment
            text = "".join(visible).strip()
            if not text or re.match(r"^#{1,6}(?:[ \t]|$)", text):
                continue
            compact = "".join(text.split())
            if re.fullmatch(r"-{3,}|\*{3,}|_{3,}|={3,}", compact):
                continue
            return True
    return False


def inspect(root, summary_only):
    """Check structure only. No traversal outside the named person directories."""
    issues = []
    if any(part.is_symlink() for part in (root, *root.parents)) or not root.is_dir():
        return ["root"]
    profile = root / "人物档案"
    if profile.is_symlink() or not profile.is_dir():
        issues.append("profile")
    else:
        for i, title in enumerate(MODULES, 1):
            if not readable(profile / f"{i:02d}-{title}.md"):
                issues.append(f"module-{i:02d}")
    if summary_only:
        return issues
    raw = root / "原始聊天记录"
    if raw.is_symlink() or not raw.is_dir():
        return issues + ["raw"]
    count = 0
    for base in [raw] + [p for p in raw.iterdir() if not p.is_symlink() and p.is_dir()]:
        for item in base.iterdir():
            if item.is_symlink():
                issues.append("link")
            elif item.suffix.lower() == ".md":
                if not MONTH.fullmatch(item.name) or not readable(item):
                    issues.append("month")
                else:
                    count += 1
            elif base != raw and item.is_dir():
                issues.append("depth")
    if not count:
        issues.append("no-month")
    return sorted(set(issues))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--summary-only", action="store_true")
    parser.add_argument("people", nargs="+", type=Path)
    args = parser.parse_args()
    seen = set()
    failed = False
    for index, root in enumerate(args.people, 1):
        try:
            issues = inspect(root, args.summary_only)
            if "root" not in issues:
                stat = root.stat()
                key = (stat.st_dev, stat.st_ino)
                if key in seen:
                    issues.append("duplicate")
                seen.add(key)
        except (OSError, UnicodeError, ValueError):
            issues = ["unreadable"]
        print(json.dumps({"index": index, "issues": issues}))
        failed |= bool(issues)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
