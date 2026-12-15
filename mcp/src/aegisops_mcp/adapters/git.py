"""Read-only Git client: runs `git` with a fixed argument list (never a shell) and a timeout."""

import re
import subprocess
from pathlib import Path

from aegisops_mcp.core.errors import ToolError, UnavailableError

_PATH = "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin"
_REF = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/~^@{}-]{0,199}$")  # no leading "-": cannot become an option


def check_ref(ref: str) -> str:
    if not _REF.match(ref) or ".." in ref.replace("...", ""):
        raise ToolError(f"Invalid Git reference: {ref!r}")
    return ref


def run(repo: Path, args: list[str], timeout: float) -> str:
    try:
        done = subprocess.run(  # noqa: S603
            ["git", "-C", str(repo), "--no-pager", *args],  # noqa: S607
            capture_output=True, text=True, timeout=timeout, check=False,
            # across filesystems: in a container each folder of the repository is its own read-only mount
            env={"GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0", "GIT_DISCOVERY_ACROSS_FILESYSTEM": "1", "PATH": _PATH},
        )  # fmt: skip
    except FileNotFoundError:
        raise UnavailableError("git is not installed") from None
    except subprocess.TimeoutExpired:
        raise ToolError(f"git {args[0]} took longer than {timeout:.0f}s") from None
    if done.returncode != 0:
        raise ToolError(done.stderr.strip().splitlines()[-1] if done.stderr.strip() else f"git {args[0]} failed")
    return done.stdout
