class ApiError(Exception):
    status = 400
    code = "invalid"

    def __init__(self, message: str, fields: dict | None = None):
        super().__init__(message)
        self.message = message
        self.fields = fields


class NotFound(ApiError):
    status, code = 404, "not_found"


class Invalid(ApiError):
    status, code = 400, "invalid"


class Refused(ApiError):
    status, code = 403, "refused"


class NotDisplayable(ApiError):
    status, code = 403, "not_displayable"


class Busy(ApiError):
    status, code = 409, "busy"


class Conflict(ApiError):
    status, code = 409, "conflict"


class Failed(ApiError):
    status, code = 500, "failed"
