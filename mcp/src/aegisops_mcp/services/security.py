"""Security analysis: secrets in code (masked), Semgrep static analysis, dependency inventory and known
vulnerabilities (OSV database).

A secret is never returned: only its type, file, line and a masked preview such as `sk-a…(51 chars)`.
"""

import json
import re
import shutil
import subprocess
import tomllib
from pathlib import Path
from typing import Any

import httpx

from aegisops_mcp.core.config import McpSettings
from aegisops_mcp.core.errors import ToolError, UnavailableError
from aegisops_mcp.core.sandbox import walk

SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("AWS access key", re.compile(r"\b(AKIA|ASIA)[0-9A-Z]{16}\b")),
    (
        "GitHub token",
        re.compile(r"\b(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36}\b|\bgithub_pat_[A-Za-z0-9_]{60,}\b"),
    ),
    ("Anthropic API key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{30,}\b")),
    ("OpenAI API key", re.compile(r"\bsk-(proj-)?[A-Za-z0-9_-]{32,}\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b")),
    ("Private key", re.compile(r"-----BEGIN (RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
    (
        "Hard-coded password or secret",
        re.compile(r"""(?i)\b(password|passwd|secret|api_key|apikey|token)\s*[:=]\s*["']([^"'\s]{8,})["']"""),
    ),
]
_PLACEHOLDER = re.compile(r"(?i)change.?me|example|placeholder|dummy|xxx+|your[_-]|<.*>|\*{3,}|\$\{")
_TEXT = (
    ".py",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".json",
    ".yml",
    ".yaml",
    ".toml",
    ".cfg",
    ".ini",
    ".sh",
    ".md",
    ".txt",
)
RULES = Path(__file__).resolve().parent.parent / "rules" / "semgrep.yml"


def _mask(value: str) -> str:
    return f"{value[:4]}…({len(value)} chars)"


def find_secrets(repo: Path, settings: McpSettings) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    for path in walk(repo, settings.max_files, _TEXT):
        if path.stat().st_size > settings.max_file_bytes:
            continue
        rel = str(path.relative_to(repo))
        for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            for kind, rx in SECRET_PATTERNS:
                m = rx.search(line)
                if not m:
                    continue
                value = m.group(m.lastindex) if m.lastindex and kind.startswith("Hard-coded") else m.group(0)
                if _PLACEHOLDER.search(value):
                    continue
                findings.append({"type": kind, "file": rel, "line": number, "preview": _mask(value)})
                break
    return {"findings": findings[: settings.max_results], "count": len(findings)}


def semgrep(repo: Path, settings: McpSettings, config: str = "local") -> dict[str, Any]:
    """Runs Semgrep with the bundled offline rules (`local`) or a registry ruleset such as `p/python`.

    Semgrep's default ignore list applies (tests, vendored and generated folders are not scanned)."""
    binary = shutil.which("semgrep") or str(Path.home() / ".local/bin/semgrep")
    if not Path(binary).exists():
        raise UnavailableError("Semgrep is not installed (uv tool install semgrep)")
    if config != "local" and not re.fullmatch(r"p/[a-z0-9-]{2,40}", config):
        raise ToolError("config must be 'local' or a registry ruleset like p/python")
    rules = str(RULES) if config == "local" else config
    try:
        done = subprocess.run(  # noqa: S603
            [binary, "scan", "--config", rules, "--json", "--metrics=off", "--disable-version-check", "--quiet",
             "."],
            cwd=repo, capture_output=True, text=True, timeout=settings.command_timeout_s * 3, check=False,
        )  # fmt: skip
    except subprocess.TimeoutExpired:
        raise ToolError("Semgrep took too long") from None
    try:
        data = json.loads(done.stdout)
        results = data["results"]
    except (ValueError, KeyError):  # never report "no findings" for a scan that did not run
        raise ToolError(f"Semgrep did not run: {done.stderr.strip()[-300:] or 'no output'}") from None
    findings = [
        {
            "rule": r["check_id"].rsplit(".", 1)[-1],
            "severity": r["extra"].get("severity", "INFO").lower(),
            "file": r["path"].removeprefix("./"),
            "line": r["start"]["line"],
            "message": r["extra"].get("message", "")[:300],
        }
        for r in results
    ]
    return {"findings": findings[: settings.max_results], "count": len(findings), "ruleset": config,
            "errors": len(data.get("errors", []))}  # fmt: skip


def dependencies(repo: Path) -> list[dict[str, str]]:
    """Declared dependencies from pyproject.toml, requirements*.txt and package.json (top level of the repo)."""
    deps: list[dict[str, str]] = []
    py = re.compile(r"^\s*([A-Za-z0-9_.\-]+)(?:\[[^\]]*\])?\s*(?:==\s*([\w.\-]+)|([<>=!~].*))?")
    for path in [repo / "pyproject.toml", *sorted(repo.glob("*/pyproject.toml"))]:
        if path.is_file():
            data = tomllib.loads(path.read_text())
            for spec in data.get("project", {}).get("dependencies", []):
                if m := py.match(spec):
                    deps.append({"ecosystem": "PyPI", "name": m.group(1), "version": m.group(2) or "",
                                 "spec": spec, "file": str(path.relative_to(repo))})  # fmt: skip
    for path in sorted(repo.glob("requirements*.txt")):
        for line in path.read_text().splitlines():
            if line.strip() and not line.startswith(("#", "-")) and (m := py.match(line)):
                deps.append({"ecosystem": "PyPI", "name": m.group(1), "version": m.group(2) or "",
                             "spec": line.strip(), "file": path.name})  # fmt: skip
    for path in [repo / "package.json", *sorted(repo.glob("*/package.json"))]:
        if path.is_file():
            data = json.loads(path.read_text())
            for section in ("dependencies", "devDependencies"):
                for name, spec in data.get(section, {}).items():
                    version = re.sub(r"^[\^~>=<\s]+", "", spec)
                    exact = version if re.match(r"^\d", version) else ""
                    deps.append({"ecosystem": "npm", "name": name, "version": exact,
                                 "spec": spec, "file": str(path.relative_to(repo))})  # fmt: skip
    return deps


def vulnerabilities(deps: list[dict[str, str]], client: httpx.Client) -> dict[str, Any]:
    """Known vulnerabilities for pinned dependencies from the public OSV database (read-only HTTP query)."""
    pinned = [d for d in deps if d["version"]]
    if not pinned:
        return {
            "checked": 0,
            "vulnerable": [],
            "note": "No pinned versions to check (only exact versions are)",
        }
    queries = [{"package": {"name": d["name"], "ecosystem": d["ecosystem"]}, "version": d["version"]} for d in pinned]
    try:
        r = client.post("https://api.osv.dev/v1/querybatch", json={"queries": queries[:1000]}, timeout=30)
        r.raise_for_status()
    except httpx.HTTPError as exc:
        raise UnavailableError(f"The OSV vulnerability database could not be reached: {exc}") from None
    vulnerable = []
    for dep, result in zip(pinned, r.json().get("results", []), strict=False):
        ids = [v["id"] for v in result.get("vulns", [])]
        if ids:
            vulnerable.append({**dep, "advisories": ids[:20]})
    return {"checked": len(pinned), "vulnerable": vulnerable}
