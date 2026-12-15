"""Git intelligence: recent commits, changed files, one commit in detail, a file's history.

Read-only: only `log`, `show`, `diff`, `ls-files` and `rev-parse` are run. References are validated so they cannot be
passed as command-line options.
"""

from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from aegisops_mcp.adapters.git import check_ref, run

_SEP = "\x1f"
_FMT = _SEP.join(["%H", "%h", "%an", "%aI", "%s"])


def _commit(line: str) -> dict[str, str]:
    full, short, author, date, subject = line.split(_SEP, 4)
    return {"sha": full, "short": short, "author": author, "date": date, "subject": subject}


def recent_commits(repo: Path, timeout: float, limit: int = 20, path: str | None = None) -> list[dict[str, Any]]:
    args = ["log", f"-n{max(1, min(limit, 200))}", f"--format={_FMT}", "--numstat"]
    if path:
        args += ["--", path]
    out: list[dict[str, Any]] = []
    for line in run(repo, args, timeout).splitlines():
        if _SEP in line:
            out.append({**_commit(line), "files": 0, "added": 0, "deleted": 0})
        elif line.strip() and out:
            added, deleted, _ = line.split("\t", 2)
            out[-1]["files"] += 1
            out[-1]["added"] += int(added) if added.isdigit() else 0
            out[-1]["deleted"] += int(deleted) if deleted.isdigit() else 0
    return out


def changed_files(repo: Path, timeout: float, base: str, head: str = "HEAD") -> list[dict[str, Any]]:
    """Files changed between two references, with status (A added, M modified, D deleted, R renamed)."""
    diff = run(repo, ["diff", "--name-status", "-M", f"{check_ref(base)}...{check_ref(head)}"], timeout)
    stats = run(repo, ["diff", "--numstat", "-M", f"{base}...{head}"], timeout)
    lines = {}
    for row in stats.splitlines():
        added, deleted, name = row.split("\t", 2)
        lines[name.split(" => ")[-1].rstrip("}")] = (added, deleted)
    out = []
    for row in diff.splitlines():
        status, *names = row.split("\t")
        name = names[-1]
        added, deleted = lines.get(name, ("0", "0"))
        out.append({"file": name, "status": status[0], "added": added, "deleted": deleted})
    return out


def commits_per_day(repo: Path, timeout: float, days: int = 30) -> list[dict[str, Any]]:
    """Commits on each of the last `days` days, today last, days without a commit included."""
    out = run(repo, ["log", f"--since={days + 1} days ago", "--format=%cd", "--date=short-local"], timeout)
    counts = Counter(out.split())
    today = date.today()
    dates = [(today - timedelta(days=n)).isoformat() for n in range(days - 1, -1, -1)]
    return [{"date": d, "commits": counts[d]} for d in dates]


def uncommitted_files(repo: Path, timeout: float) -> list[str]:
    """Files changed since the last commit, new files included, relative to `repo`."""
    tracked = run(repo, ["diff", "--name-only", "--relative", "-z", "HEAD"], timeout)
    new = run(repo, ["ls-files", "--others", "--exclude-standard", "-z"], timeout)
    return sorted({f for f in (tracked + new).split("\0") if f})


def commit_detail(repo: Path, timeout: float, ref: str) -> dict[str, Any]:
    head = run(repo, ["show", "-s", f"--format={_FMT}", check_ref(ref)], timeout).strip()
    body = run(repo, ["show", "-s", "--format=%b", ref], timeout).strip()
    files = run(repo, ["show", "--format=", "--name-status", "-M", ref], timeout)
    return {
        **_commit(head),
        "body": body[:4000],
        "files": [{"status": r.split("\t")[0][0], "file": r.split("\t")[-1]} for r in files.splitlines() if r],
    }


def diff_text(repo: Path, timeout: float, ref: str, path: str | None = None, max_chars: int = 20_000) -> str:
    args = ["show", "--format=", "--unified=3", check_ref(ref)]
    if path:
        args += ["--", path]
    text = run(repo, args, timeout)
    return text if len(text) <= max_chars else text[:max_chars] + "\n… (truncated)"
