"""Single-process FastAPI application and model lifecycle."""

import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.catalog import router as catalogue_router
from app.api.health import router as health_router
from app.api.http import (
    ApiRequestMiddleware,
    api_error_handler,
    validation_error_handler,
)
from app.api.sessions import router as sessions_router
from app.api.sign_library import MEDIA_DIR, SIGN_LIBRARY_MEDIA_PREFIX
from app.api.sign_library import router as sign_library_router
from app.api.transcript import router as transcript_router
from app.config import (
    LOCAL_ALPHABET_CHECKPOINT,
    LOCAL_ALPHABET_CHECKPOINT_SHA256,
    LOCAL_ALPHABET_HAND_MODEL,
    LOCAL_ALPHABET_HAND_MODEL_SHA256,
    LOCAL_HAND_MODEL,
    LOCAL_HAND_MODEL_SHA256,
    LOCAL_WORD_POSE_MODEL,
    LOCAL_WORD_POSE_MODEL_SHA256,
    Settings,
    get_settings,
)
from app.models.alphabet import AlphabetAdapter
from app.models.base import AdapterRegistry
from app.models.word import WordAdapter
from app.services.rate_limits import CreationRateLimiter
from app.services.recognition import RecognitionService
from app.services.sessions import SessionRecord, SessionStore, TerminalReason
from app.utilities.errors import ApiError
from app.utilities.time import Clock
from app.ws.live import WebSocketHub
from app.ws.live import router as live_router
from Chatbot.api import create_router as create_chatbot_router

logger = logging.getLogger(__name__)


async def _load_alphabet(settings: Settings) -> AlphabetAdapter | None:
    """Load the alphabet model and hand detector in a worker thread, using bundled integrity digests
    for default asset paths.

    :param settings: Settings with the checkpoint and detector paths and optional SHA-256 digests.
    :returns: Loaded alphabet adapter or None after a logged startup failure.
    """
    checkpoint_digest = settings.alphabet_checkpoint_sha256
    if (
        checkpoint_digest is None
        and settings.alphabet_checkpoint.absolute() == LOCAL_ALPHABET_CHECKPOINT
    ):
        checkpoint_digest = LOCAL_ALPHABET_CHECKPOINT_SHA256
    hand_digest = settings.alphabet_hand_model_sha256
    if (
        hand_digest is None
        and settings.alphabet_hand_model.absolute() == LOCAL_ALPHABET_HAND_MODEL
    ):
        hand_digest = LOCAL_ALPHABET_HAND_MODEL_SHA256

    try:
        return await asyncio.to_thread(
            AlphabetAdapter.load,
            settings.alphabet_checkpoint,
            settings.alphabet_hand_model,
            checkpoint_sha256=checkpoint_digest,
            hand_model_sha256=hand_digest,
        )
    except Exception as exc:  # noqa: BLE001 - native runtime failures leave the mode unready
        logger.warning(
            "Alphabet model unavailable during startup (%s)", type(exc).__name__
        )
        return None


async def _load_word(settings: Settings) -> WordAdapter | None:
    """Load the word checkpoint and its detectors in a worker thread, applying default detector digests
    when appropriate.

    :param settings: Settings with model paths and optional SHA-256 digests.
    :returns: Loaded word adapter or None after a logged startup failure.
    """
    pose_digest = settings.word_pose_model_sha256
    if (
        pose_digest is None
        and settings.word_pose_model.absolute() == LOCAL_WORD_POSE_MODEL
    ):
        pose_digest = LOCAL_WORD_POSE_MODEL_SHA256
    hand_digest = settings.word_hand_model_sha256
    if hand_digest is None and settings.word_hand_model.absolute() == LOCAL_HAND_MODEL:
        hand_digest = LOCAL_HAND_MODEL_SHA256

    try:
        return await asyncio.to_thread(
            WordAdapter.load,
            settings.word_checkpoint,
            settings.word_pose_model,
            settings.word_hand_model,
            checkpoint_sha256=settings.word_checkpoint_sha256,
            pose_model_sha256=pose_digest,
            hand_model_sha256=hand_digest,
        )
    except FileNotFoundError:
        logger.warning(
            "Word model unavailable during startup. Check SIGNOVA_WORD_CHECKPOINT, "
            "SIGNOVA_WORD_POSE_MODEL and SIGNOVA_WORD_HAND_MODEL."
        )
    except Exception as exc:  # noqa: BLE001 - native runtime failures leave the mode unready
        logger.warning("Word model unavailable during startup (%s)", type(exc).__name__)
    return None


def create_app(
    settings: Settings | None = None,
    *,
    clock: Clock | None = None,
    load_models: bool = True,
) -> FastAPI:
    """Assemble the API, in-memory services, HTTP policy, live socket hub, and startup and shutdown
    handlers.

    :param settings: Optional settings instance. The environment is read by default.
    :param clock: Optional clock for service timing and tests.
    :param load_models: Whether the lifespan should load recognition models at startup.
    :returns: Configured FastAPI application with its own service instances.
    """
    settings = settings or get_settings()
    clock = clock or Clock()
    registry = AdapterRegistry()
    recognition = RecognitionService(clock, registry)
    live = WebSocketHub()
    creation_rate = CreationRateLimiter(clock, settings.creation_requests_per_minute)

    def terminate(record: SessionRecord, reason: TerminalReason) -> None:
        """Invalidate a session stream and send a deletion or expiry event before closing the socket.

        :param record: Session being terminated by the store.
        :param reason: Reason code identifying user deletion or the expiry condition.
        """
        if record.stream_id is not None:
            recognition.invalidate_stream(record.stream_id)
        event_type = "session.deleted" if reason == "user" else "session.expired"
        live.publish(
            record,
            event_type,
            {"reason": reason},
            discard_pending=True,
            close_code=1000,
        )

    store = SessionStore(
        clock,
        idle_timeout_seconds=settings.idle_timeout_seconds,
        absolute_timeout_seconds=settings.absolute_timeout_seconds,
        reconnect_grace_seconds=settings.reconnect_grace_seconds,
        end_review_seconds=settings.end_review_seconds,
        max_sessions=settings.max_sessions,
        on_terminate=terminate,
    )

    async def sweep() -> None:
        """Periodically expire sessions and evict stale entries from the creation rate limiter.

        :returns: None when cancelled. Runs as a background task for the application lifespan.
        """
        while True:
            await asyncio.sleep(settings.sweep_interval_seconds)
            store.sweep_expired()
            creation_rate.sweep(clock.now_monotonic())

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        """Manage model readiness and background cleanup for the application lifetime.

        :param _app: FastAPI app passed by the framework. Services come from the enclosing factory.
        :returns: Async context that yields after startup and releases sockets, sessions,
            recognition workers, and adapters on exit.
        """
        alphabet = word = cleanup = None
        try:
            if load_models:
                alphabet = await _load_alphabet(settings)
                if alphabet is not None:
                    registry.register("alphabet", alphabet)
                word = await _load_word(settings)
                if word is not None:
                    registry.register("word", word)
            cleanup = asyncio.create_task(sweep())
            yield
        finally:
            if cleanup is not None:
                cleanup.cancel()
                with suppress(asyncio.CancelledError):
                    await cleanup
            live.close_all()
            store.shutdown()
            await recognition.shutdown()
            if word is not None:
                registry.unregister("word")
                await asyncio.to_thread(word.close)
            if alphabet is not None:
                registry.unregister("alphabet")
                await asyncio.to_thread(alphabet.close)

    app = FastAPI(title=settings.app_name, lifespan=lifespan)
    app.state.settings = settings
    app.state.adapter_registry = registry
    app.state.session_store = store
    app.state.recognition_service = recognition
    app.state.live = live
    app.state.creation_rate = creation_rate
    app.add_exception_handler(ApiError, api_error_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_middleware(ApiRequestMiddleware, body_limit=settings.max_rest_body_bytes)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
        expose_headers=["X-Transcript-Revision"],
    )
    app.include_router(health_router)
    app.include_router(catalogue_router)
    app.include_router(sign_library_router)
    app.include_router(
        create_chatbot_router(
            clock,
            settings.chat_model,
            settings.chat_base_url,
            settings.chat_api_key,
        )
    )
    app.mount(
        SIGN_LIBRARY_MEDIA_PREFIX,
        StaticFiles(directory=MEDIA_DIR),
        name="sign-library-media",
    )
    app.include_router(sessions_router)
    app.include_router(transcript_router)
    app.include_router(live_router)
    return app


app = create_app()
