"""Domain errors. Services raise these; the API layer turns them into HTTP responses (api/errors.py)."""


class AegisError(Exception):
    code = "error"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class NotFoundError(AegisError):
    code = "not_found"


class ConflictError(AegisError):
    """The request is valid but the current state does not allow it (wrong status, already decided…)."""

    code = "conflict"


class ForbiddenError(AegisError):
    code = "forbidden"
