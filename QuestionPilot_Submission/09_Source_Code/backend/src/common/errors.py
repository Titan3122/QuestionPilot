"""API error type. Every error response has the shape {"error": {"code", "message", "details"}}."""


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details or {}


def bad_request(message, **details):
    return ApiError(400, "VALIDATION_ERROR", message, details)


def forbidden(message="You do not have permission to do this"):
    return ApiError(403, "FORBIDDEN", message)


def not_found(what="Resource"):
    return ApiError(404, "NOT_FOUND", f"{what} not found")


def conflict(message, code="CONFLICT"):
    return ApiError(409, code, message)
