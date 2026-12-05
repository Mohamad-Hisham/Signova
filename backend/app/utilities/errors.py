# Owner: Ali.

from typing import Any

from app.schemas.common import ErrorEnvelope
from app.utilities.ids import new_uuid


class ApiError(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        *,
        retryable: bool = False,
        details: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ):
        """Build an exception carrying a safe error envelope and optional HTTP headers.

        :param status_code: HTTP status for the error response.
        :param code: Machine-readable error code.
        :param message: Public error message.
        :param retryable: Whether a retry may succeed.
        :param details: Optional structured public details.
        :param headers: Optional HTTP response headers.
        """
        super().__init__(message)
        self.status_code = status_code
        self.envelope = build_error(code, message, retryable=retryable, details=details)
        self.headers = headers


def build_error(
    code: str,
    message: str,
    *,
    retryable: bool = False,
    details: dict[str, Any] | None = None,
    request_id: str | None = None,
) -> ErrorEnvelope:
    """Create the API error payload with a correlation ID.

    :param code: Machine-readable error code.
    :param message: Public message for the client.
    :param retryable: Whether the error is retryable.
    :param details: Optional structured context, defaulting to an empty dictionary.
    :param request_id: Existing correlation ID, or None to generate one.
    :returns: Validated public error envelope.
    """
    return ErrorEnvelope(
        error={
            "code": code,
            "message": message,
            "retryable": retryable,
            "details": details or {},
        },
        request_id=request_id or new_uuid(),
    )
