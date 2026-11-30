"""Bound and serve help requests on Signova's API."""

from functools import cache

from fastapi import APIRouter, Request
from langsmith import tracing_context
from pydantic import SecretStr
from starlette.concurrency import run_in_threadpool

from app.services.rate_limits import CreationRateLimiter
from app.utilities.errors import ApiError
from app.utilities.time import Clock

from .service import Answer, AskRequest, build_chatbot


def create_router(
    clock: Clock, model: str | None, base_url: str | None, api_key: SecretStr | None
) -> APIRouter:
    router = APIRouter(prefix="/api/v1/chatbot", tags=["chatbot"])
    rate = CreationRateLimiter(clock, limit=24)

    @cache
    def chatbot():
        return build_chatbot(model, base_url, api_key)

    @router.post("/ask", response_model=Answer)
    async def ask(request: Request, body: AskRequest) -> Answer:
        retry_after = rate.take(request.client.host if request.client else "unknown")
        if retry_after is not None:
            raise ApiError(
                429,
                "CHAT_RATE_LIMIT",
                "Too many questions. Try again in a moment.",
                retryable=True,
                headers={"Retry-After": str(retry_after)},
            )
        with tracing_context(enabled=False):
            return await run_in_threadpool(chatbot().invoke, body)

    return router
