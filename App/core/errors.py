from fastapi import Request
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
import structlog

logger = structlog.get_logger(__name__)


class GAPError(Exception):
    """Base domain exception for Guardian Agent Protocol."""
    def __init__(self, message: str, status_code: int = 400):
        self.message = message
        self.status_code = status_code
        super().__init__(self.message)


class AgentNotFoundError(GAPError):
    def __init__(self, agent_id: str):
        super().__init__(f"Agent '{agent_id}' not found.", status_code=404)


class ComplianceBadgeError(GAPError):
    def __init__(self, detail: str):
        super().__init__(detail, status_code=422)


class CircuitBreakerTrippedError(GAPError):
    def __init__(self, agent_id: str, reason: str):
        super().__init__(
            f"Circuit breaker tripped for agent '{agent_id}': {reason}",
            status_code=403,
        )


class HederaServiceError(GAPError):
    def __init__(self, detail: str):
        super().__init__(f"Hedera network error: {detail}", status_code=502)


async def gap_error_handler(request: Request, exc: GAPError) -> JSONResponse:
    logger.warning(
        "domain_error",
        path=request.url.path,
        message=exc.message,
        status_code=exc.status_code,
    )
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": exc.message, "type": type(exc).__name__},
    )


async def validation_error_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    logger.warning("validation_error", path=request.url.path, detail=exc.errors())
    return JSONResponse(
        status_code=422,
        content={"error": "Validation failed", "detail": exc.errors()},
    )


async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.error("unhandled_error", path=request.url.path, exc_info=exc)
    return JSONResponse(
        status_code=500,
        content={"error": "Internal server error"},
    )