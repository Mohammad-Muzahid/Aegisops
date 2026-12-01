"""Repository intelligence: structure, languages, key files, text search and bounded file reading.

Deterministic: plain file walking and regular expressions. No LLM.
"""

import re
from collections import Counter
from pathlib import Path
from typing import Any

from aegisops_mcp.core.config import McpSettings
from aegisops_mcp.core.errors import ToolError
from aegisops_mcp.core.sandbox import resolve_file, walk

LANGUAGES = {
    ".py": "Python", ".ts": "TypeScript", ".tsx": "TypeScript", ".js": "JavaScript", ".jsx": "JavaScript",
    ".mjs": "JavaScript", ".go": "Go", ".rs": "Rust", ".java": "Java", ".kt": "Kotlin", ".rb": "Ruby",
    ".php": "PHP", ".cs": "C#", ".sql": "SQL", ".sh": "Shell", ".yml": "YAML", ".yaml": "YAML",
    ".toml": "TOML", ".json": "JSON", ".md": "Markdown", ".html": "HTML", ".css": "CSS",
}  # fmt: skip
KEY_FILES = (
    "README.md", "pyproject.toml", "requirements.txt", "package.json", "Dockerfile", "docker-compose.yml",
    "Makefile", ".github/workflows", "alembic.ini", "tsconfig.json", "go.mod", "Cargo.toml",
)  # fmt: skip


def structure(repo: Path, settings: McpSettings) -> dict[str, Any]:
    files = walk(repo, settings.max_files)
    langs = Counter(LANGUAGES.get(f.suffix, "other") for f in files)
    top = Counter(f.relative_to(repo).parts[0] for f in files if len(f.relative_to(repo).parts) > 1)
    return {
        "repository": repo.name,
        "files": len(files),
        "truncated": len(files) >= settings.max_files,
        "languages": dict(langs.most_common()),
        "top_level_folders": dict(top.most_common()),
        "key_files": [k for k in KEY_FILES if (repo / k).exists()],
    }


def search(
    repo: Path, settings: McpSettings, pattern: str, regex: bool = False, suffix: str | None = None
) -> dict[str, Any]:
    if not pattern or len(pattern) > 300:
        raise ToolError("Give a search pattern of 1 to 300 characters")
    try:
        rx = re.compile(pattern if regex else re.escape(pattern))
    except re.error as exc:
        raise ToolError(f"Invalid regular expression: {exc}") from None
    suffixes = (suffix,) if suffix else tuple(LANGUAGES)
    hits: list[dict[str, Any]] = []
    for path in walk(repo, settings.max_files, suffixes):
        if path.stat().st_size > settings.max_file_bytes:
            continue
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for number, line in enumerate(lines, 1):
            if rx.search(line):
                hits.append({"file": str(path.relative_to(repo)), "line": number, "text": line.strip()[:240]})
                if len(hits) >= settings.max_results:
                    return {"matches": hits, "truncated": True}
    return {"matches": hits, "truncated": False}


def read_file(
    repo: Path, settings: McpSettings, relative: str, start: int = 1, end: int | None = None
) -> dict[str, Any]:
    path = resolve_file(repo, relative)
    if not path.is_file():
        raise ToolError(f"{relative} is not a file")
    if path.stat().st_size > settings.max_file_bytes:
        raise ToolError(f"{relative} is larger than {settings.max_file_bytes} bytes")
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    start = max(start, 1)
    stop = min(end or len(lines), start + 499, len(lines))  # at most 500 lines per call
    return {
        "file": relative,
        "start": start,
        "end": stop,
        "total_lines": len(lines),
        "content": "\n".join(f"{n:>5}  {lines[n - 1]}" for n in range(start, stop + 1)),
    }
