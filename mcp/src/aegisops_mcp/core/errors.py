"""Errors raised by tools. The MCP SDK turns them into tool errors the client can read."""


class ToolError(Exception):
    """A tool could not do what was asked; the message says why in plain words."""


class PathNotAllowedError(ToolError):
    """A path points outside the allowed roots (path traversal, symlink escape or a foreign folder)."""


class UnavailableError(ToolError):
    """A capability needs something that is not installed or not configured (Semgrep, a token…)."""
