"""Authenticate and serve the Signova live session protocol."""

import asyncio
import base64
import binascii
import json
import math
from dataclasses import dataclass, field
from io import BytesIO

from anyio import CancelScope
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from PIL import Image
from pydantic import ValidationError

from app.api.sessions import snapshot
from app.config import Settings
from app.schemas.events import AuthMessage, FrameMessage, PingMessage, ServerEnvelope
from app.services.recognition import (
    FrameGapError,
    InferenceTimeoutError,
    InsufficientRateError,
    OverloadedError,
    RateLimitError,
    StaleFrameError,
    StaleStreamError,
)
from app.services.sessions import (
    SessionDeleted,
    SessionExpired,
    SessionNotFound,
    SessionRecord,
)
from app.utilities.errors import build_error
from app.utilities.ids import new_uuid, validate_uuid
from app.utilities.time import utc_now

router = APIRouter()
_SESSION_GONE = (SessionDeleted, SessionExpired, SessionNotFound)
_DISCARD_REASONS = {
    FrameGapError: "gap_reset",
    InsufficientRateError: "gap_reset",
    OverloadedError: "overload",
    RateLimitError: "rate_limit",
    StaleFrameError: "stale_frame",
    StaleStreamError: "stale_stream",
}


class ProtocolError(Exception):
    def __init__(self, close_code: int, error_code: str, message: str):
        """Record a live protocol failure for an error event and socket closure.

        :param close_code: WebSocket close status.
        :param error_code: Public machine-readable error code.
        :param message: Safe client-facing error message.
        """
        self.close_code = close_code
        self.error_code = error_code
        self.message = message


def _invalid_message(message: str = "Invalid live message.") -> ProtocolError:
    """Create a protocol error for malformed or unsupported live messages.

    :param message: Optional public explanation of the validation failure.
    :returns: Validation error carrying WebSocket close code 1007.
    """
    return ProtocolError(1007, "VALIDATION_ERROR", message)


def _too_large() -> ProtocolError:
    """Create a protocol error for a message or image over its limit.

    :returns: Payload-too-large error carrying WebSocket close code 1009.
    """
    return ProtocolError(
        1009, "PAYLOAD_TOO_LARGE", "Live message or image exceeds its limit."
    )


def _policy_error(code: str, message: str) -> ProtocolError:
    """Build a policy error for rejecting a live connection or command.

    :param code: Public error code for the policy violation.
    :param message: Safe client-facing explanation.
    :returns: Protocol error carrying WebSocket close code 1008.
    """
    return ProtocolError(1008, code, message)


def _envelope(session_id: str, seq: int, event_type: str, data: dict) -> dict:
    """Validate and serialize one sequenced server event.

    :param session_id: Public ID of the recipient session.
    :param seq: Sequence number for the event.
    :param event_type: Live event type discriminator.
    :param data: Event-specific payload.
    :returns: JSON-ready protocol version 1 envelope with an event ID and UTC time.
    """
    return ServerEnvelope(
        protocol_version=1,
        type=event_type,
        event_id=new_uuid(),
        event_seq=seq,
        session_id=session_id,
        at=utc_now(),
        data=data,
    ).model_dump(mode="json")


def _error_data(
    error_code: str,
    message: str,
    *,
    retryable: bool = False,
    frame_seq: int | None = None,
) -> dict:
    """Build the payload for a WebSocket error event.

    :param error_code: Machine-readable error code.
    :param message: Safe client-facing message.
    :param retryable: Whether the client may retry.
    :param frame_seq: Optional sequence of the rejected frame.
    :returns: Serialized error envelope and its frame and command references.
    """
    return {
        **build_error(error_code, message, retryable=retryable).model_dump(),
        "related_frame_seq": frame_seq,
        "command_id": None,
    }


@dataclass(frozen=True)
class Outbound:
    event: dict | None = None
    close_code: int | None = None


@dataclass
class LiveConnection:
    queue: asyncio.Queue[Outbound]
    socket_id: str = field(default_factory=new_uuid)
    finished: asyncio.Event = field(default_factory=asyncio.Event)
    closing: bool = False
    frame_task: asyncio.Task | None = None

    def push(self, outbound: Outbound, *, discard_pending: bool = False) -> None:
        """Queue a live event or close request, replacing a saturated queue with an overload close.

        :param outbound: Event and optional close code to enqueue.
        :param discard_pending: Whether to drain pre-existing queued events first.
        """
        if self.closing:
            return
        if self.queue.full() and not discard_pending:
            outbound = Outbound(close_code=1013)
            discard_pending = True
        if discard_pending:
            while not self.queue.empty():
                self.queue.get_nowait()
        if outbound.close_code is not None:
            self.closing = True
        self.queue.put_nowait(outbound)


class WebSocketHub:
    def __init__(
        self,
        *,
        max_pending_auth: int = 20,
        max_outbound: int = 24,
        auth_timeout_seconds: float = 5.0,
        link_timeout_seconds: float = 45.0,
        write_timeout_seconds: float = 5.0,
    ):
        """Initialize the socket registry, pending authentication limit, and I/O budgets.

        :param max_pending_auth: Maximum simultaneous pending authentications.
        :param max_outbound: Maximum queued outbound messages per connection.
        :param auth_timeout_seconds: Seconds allowed for the initial authentication message.
        :param link_timeout_seconds: Seconds allowed between incoming messages.
        :param write_timeout_seconds: Seconds allowed for each outbound write or close.
        """
        self.max_pending_auth = max_pending_auth
        self.max_outbound = max_outbound
        self.auth_timeout_seconds = auth_timeout_seconds
        self.link_timeout_seconds = link_timeout_seconds
        self.write_timeout_seconds = write_timeout_seconds
        self._pending_auth = 0
        self._connections: dict[str, LiveConnection] = {}

    def enter_auth(self) -> bool:
        """Reserve one pending authentication slot if one is available.

        :returns: True if a slot was acquired, otherwise False.
        """
        if self._pending_auth >= self.max_pending_auth:
            return False
        self._pending_auth += 1
        return True

    def leave_auth(self) -> None:
        """Release a slot previously reserved for an authentication attempt."""
        self._pending_auth -= 1

    def register(self, record: SessionRecord) -> LiveConnection:
        """Register a live session connection and record its socket ownership.

        :param record: Locked session record to attach.
        :returns: Connection with an empty bounded outbound queue and its own socket ID.
        """
        connection = LiveConnection(asyncio.Queue(maxsize=self.max_outbound))
        self._connections[record.session_id] = connection
        record.socket_id = connection.socket_id
        return connection

    def remove(self, session_id: str, connection: LiveConnection) -> None:
        """Remove a socket registration only if it still points to the supplied connection.

        :param session_id: ID of the attached session.
        :param connection: Connection being detached.
        """
        if self._connections.get(session_id) is connection:
            del self._connections[session_id]

    def publish(
        self,
        record: SessionRecord,
        event_type: str,
        data: dict,
        *,
        discard_pending: bool = False,
        close_code: int | None = None,
    ) -> None:
        """Sequence and queue a session event if its live connection can receive it.

        :param record: Session record supplying the recipient and next event sequence.
        :param event_type: Live event type to validate.
        :param data: Body of the event.
        :param discard_pending: Whether queued events should be discarded first.
        :param close_code: Optional WebSocket close code to send after the event.
        """
        connection = self._connections.get(record.session_id)
        if connection is None or connection.closing:
            return
        event = _envelope(record.session_id, record.event_seq, event_type, data)
        record.event_seq += 1
        connection.push(Outbound(event, close_code), discard_pending=discard_pending)

    def close_all(self) -> None:
        """Request a service-restart closure for each registered connection and clear its queued
        events.
        """
        for connection in self._connections.values():
            connection.push(Outbound(close_code=1012), discard_pending=True)


def _unique_json_fields(fields: list[tuple[str, object]]) -> dict:
    """Build a strict JSON object while checking for duplicate field names.

    :param fields: Ordered key-value pairs produced by the JSON decoder.
    :returns: Mapping from unique field names to decoded values.
    :raises ValueError: A field name appears more than once.
    """
    values = {}
    for key, value in fields:
        if key in values:
            raise ValueError("Duplicate JSON field")
        values[key] = value
    return values


def _invalid_json_constant(value: str) -> None:
    """Reject a nonfinite numeric constant during JSON decoding.

    :param value: Special number token supplied by the decoder, such as NaN.
    :raises ValueError: Nonfinite numbers are forbidden in live JSON.
    """
    raise ValueError("Non-finite JSON number")


async def _receive_json(websocket: WebSocket, max_message_bytes: int) -> dict:
    """Read one bounded text message and parse strict protocol version 1 JSON.

    :param websocket: WebSocket to read from.
    :param max_message_bytes: Maximum UTF-8 message length in bytes.
    :returns: Decoded top-level JSON object.
    :raises WebSocketDisconnect: The client disconnected before sending the message.
    :raises ProtocolError: The payload exceeds the limit, fails validation, or uses an unsupported
        version.
    """
    message = await websocket.receive()
    if message["type"] == "websocket.disconnect":
        raise WebSocketDisconnect(message["code"])
    payload = message.get("text")
    if payload is None:
        raise _invalid_message("Live messages must contain text JSON.")
    if len(payload) > max_message_bytes:
        raise _too_large()
    try:
        if len(payload.encode("utf-8")) > max_message_bytes:
            raise _too_large()
        data = json.loads(
            payload,
            object_pairs_hook=_unique_json_fields,
            parse_constant=_invalid_json_constant,
        )
    except (ValueError, RecursionError):
        raise _invalid_message() from None
    if not isinstance(data, dict):
        raise _invalid_message()
    if type(data.get("protocol_version")) is not int or data["protocol_version"] != 1:
        raise _invalid_message("Unsupported live protocol version.")
    return data


def _parse_frame(data: dict, settings: Settings) -> FrameMessage:
    """Validate camera frame metadata and check configured limits before decoding image bytes.

    :param data: Parsed JSON payload for a frame message.
    :param settings: Settings providing dimension and JPEG size limits.
    :returns: Strict frame model with a finite timestamp and unmirrored orientation.
    :raises ProtocolError: Metadata exceeds limits or explicitly fails transport validation.
    :raises ValidationError: The payload does not satisfy the frame schema.
    """
    for field_name, limit in (
        ("width", settings.max_jpeg_width),
        ("height", settings.max_jpeg_height),
    ):
        value = data.get(field_name)
        if type(value) is int and value > limit:
            raise _too_large()
    encoded = data.get("image_b64")
    if isinstance(encoded, str) and len(encoded) > 4 * (
        (settings.max_jpeg_bytes + 2) // 3
    ):
        raise _too_large()
    if data.get("mirrored") is not False:
        raise _invalid_message("Camera frames must be unmirrored.")
    frame = FrameMessage.model_validate(data, strict=True)
    if not math.isfinite(frame.capture_ms):
        raise _invalid_message("Capture time must be finite.")
    return frame


def _load_jpeg(frame: FrameMessage, settings: Settings) -> bytes:
    """Decode and fully validate a canonical base64 JPEG against its declared dimensions.

    :param frame: Validated frame message containing the encoded image and dimensions.
    :param settings: Settings providing the maximum decoded JPEG byte count.
    :returns: Original JPEG bytes after validating the image.
    :raises ProtocolError: Base64, image format, dimensions, decoding, or size are invalid.
    """
    try:
        jpeg = base64.b64decode(frame.image_b64, validate=True)
        canonical = base64.b64encode(jpeg).decode("ascii")
    except (binascii.Error, ValueError):
        raise _invalid_message(
            "Camera frame must contain strict base64 JPEG."
        ) from None
    if len(jpeg) > settings.max_jpeg_bytes:
        raise _too_large()
    if canonical != frame.image_b64 or not jpeg.startswith(b"\xff\xd8\xff"):
        raise _invalid_message("Camera frame must contain strict base64 JPEG.")
    try:
        with Image.open(BytesIO(jpeg), formats=("JPEG",)) as image:
            if image.size != (frame.width, frame.height):
                raise _invalid_message(
                    "Camera frame dimensions do not match its metadata."
                )
            image.load()
    except Image.DecompressionBombError:
        raise _too_large() from None
    except (OSError, ValueError, SyntaxError):
        raise _invalid_message("Camera frame is not a valid JPEG.") from None
    return jpeg


async def _send(
    websocket: WebSocket, connection: LiveConnection, hub: WebSocketHub
) -> None:
    """Drain outbound live events in order and close the socket on terminal messages or write timeout.

    :param websocket: Accepted WebSocket used to send messages.
    :param connection: Connection whose queue and completion flag are used.
    :param hub: Socket hub supplying the write timeout.
    """
    try:
        while True:
            outbound = await connection.queue.get()
            if outbound.event is not None:
                await asyncio.wait_for(
                    websocket.send_json(outbound.event),
                    timeout=hub.write_timeout_seconds,
                )
            if outbound.close_code is not None:
                await _close(websocket, outbound.close_code, hub.write_timeout_seconds)
                return
    except TimeoutError:
        await _close(websocket, 1013, hub.write_timeout_seconds)
    except (RuntimeError, WebSocketDisconnect, OSError):
        pass
    finally:
        connection.finished.set()


async def _close(websocket: WebSocket, code: int, timeout: float) -> None:
    """Attempt to close the socket within the write timeout and tolerate disconnection during cleanup.

    :param websocket: WebSocket to close.
    :param code: WebSocket close status to send.
    :param timeout: Maximum seconds to wait for closure.
    """
    try:
        await asyncio.wait_for(websocket.close(code), timeout=timeout)
    except (RuntimeError, WebSocketDisconnect, OSError, TimeoutError):
        pass


async def _reject(
    websocket: WebSocket, session_id: str, error: ProtocolError, hub: WebSocketHub
) -> None:
    """Report a pre-authentication protocol error if possible and close the connection.

    :param websocket: Accepted socket whose authentication failed.
    :param session_id: Requested session ID for the error envelope.
    :param error: Failure containing the public code and closure status.
    :param hub: Hub supplying the write timeout.
    """
    try:
        await asyncio.wait_for(
            websocket.send_json(
                _envelope(
                    session_id, 0, "error", _error_data(error.error_code, error.message)
                )
            ),
            timeout=hub.write_timeout_seconds,
        )
    except (RuntimeError, WebSocketDisconnect, OSError, TimeoutError):
        pass
    await _close(websocket, error.close_code, hub.write_timeout_seconds)


async def _authenticate(
    websocket: WebSocket, session_id: str, hub: WebSocketHub, settings: Settings
) -> tuple[SessionRecord, LiveConnection]:
    """Authenticate the first live message, attach an exclusive socket, and publish the initial session
    snapshot.

    :param websocket: Accepted WebSocket tied to the application state.
    :param session_id: ID of the requested session.
    :param hub: Hub enforcing deadlines and registering the socket.
    :param settings: Settings limiting inbound messages.
    :returns: Authenticated record and its newly registered live connection.
    :raises ProtocolError: Authentication or session policy rejected the connection.
    """
    store = websocket.app.state.session_store
    try:
        data = await asyncio.wait_for(
            _receive_json(websocket, settings.max_message_bytes),
            timeout=hub.auth_timeout_seconds,
        )
    except TimeoutError:
        raise _policy_error(
            "CREDENTIAL_REQUIRED", "Live authentication timed out."
        ) from None
    if data.get("type") != "auth":
        raise _policy_error(
            "CREDENTIAL_REQUIRED", "The first live message must authenticate."
        )
    try:
        auth = AuthMessage.model_validate(data, strict=True)
    except ValidationError:
        raise _policy_error(
            "CREDENTIAL_REQUIRED", "Invalid live authentication."
        ) from None

    try:
        record = store.authenticate(session_id, auth.session_token)
        async with record.lock:
            store.check_current(record)
            if record.status == "ended":
                raise _policy_error("SESSION_ENDED", "This session has ended.")
            if record.socket_id is not None:
                raise _policy_error(
                    "SOCKET_ALREADY_CONNECTED",
                    "This session already has a live connection.",
                )
            if record.status == "disconnected":
                record.status = "paused"
                record.reconnect_deadline = None
                record.state_version += 1
            ready = snapshot(record, store)
            connection = hub.register(record)
            hub.publish(
                record,
                "session.ready",
                {"session": ready, "confirmation_policy": "manual"},
            )
    except SessionExpired:
        raise _policy_error("SESSION_EXPIRED", "This session has expired.") from None
    except SessionDeleted:
        raise _policy_error(
            "SESSION_DELETED", "This session has been deleted."
        ) from None
    except SessionNotFound:
        raise _policy_error(
            "SESSION_NOT_FOUND", "The requested session was not found."
        ) from None
    return record, connection


def _ack(
    hub: WebSocketHub,
    record: SessionRecord,
    frame: FrameMessage,
    arrival: float,
    now: float,
    discard_reason: str | None = None,
) -> None:
    """Publish a processed or discarded acknowledgment with elapsed server processing time.

    :param hub: Hub used to publish the event.
    :param record: Session record owning the stream.
    :param frame: Frame message supplying stream ID and sequence.
    :param arrival: Monotonic receive time in seconds.
    :param now: Monotonic acknowledgment time in seconds.
    :param discard_reason: Optional machine-readable reason for discarding the frame.
    """
    hub.publish(
        record,
        "frame.ack",
        {
            "stream_id": frame.stream_id,
            "frame_seq": frame.frame_seq,
            "outcome": "discarded" if discard_reason else "processed",
            "reason": discard_reason,
            "processing_ms": max(0.0, (now - arrival) * 1000),
        },
    )


def _frame_error(
    hub: WebSocketHub,
    record: SessionRecord,
    error: ProtocolError,
    frame_seq: int | None = None,
) -> None:
    """Replace pending outbound messages with a frame-related error and socket closure.

    :param hub: Hub used to queue the error event.
    :param record: Current session record.
    :param error: Protocol failure defining the public message and close code.
    :param frame_seq: Optional sequence number of the offending frame.
    """
    hub.publish(
        record,
        "error",
        _error_data(error.error_code, error.message, frame_seq=frame_seq),
        discard_pending=True,
        close_code=error.close_code,
    )


async def _process_frame(
    websocket: WebSocket, record: SessionRecord, frame: FrameMessage, arrival: float
) -> None:
    """Run admitted recognition outside the record lock and then publish the applicable acknowledgment,
    preview, or failure.

    :param websocket: WebSocket providing the application services.
    :param record: Session record that owned the admitted stream.
    :param frame: Validated frame awaiting processing.
    :param arrival: Monotonic arrival time in seconds.
    """
    store = websocket.app.state.session_store
    hub = websocket.app.state.live
    recognition = websocket.app.state.recognition_service

    def renew_idle() -> None:
        """Recheck the captured session and renew its idle deadline when recognition admits the frame."""
        store.check_current(record)
        store.touch_idle(record)

    error = None
    try:
        await recognition.process_admitted_frame(
            frame.stream_id, on_admitted=renew_idle
        )
    except _SESSION_GONE:
        return
    except Exception as exc:  # noqa: BLE001 - map native model failures to a safe close
        error = exc

    async with record.lock:
        try:
            store.check_current(record)
        except _SESSION_GONE:
            return

        now = store.clock.now_monotonic()
        if record.status != "capturing" or frame.stream_id != record.stream_id:
            _ack(hub, record, frame, arrival, now, "stale_stream")
            return

        if isinstance(error, ProtocolError):
            _frame_error(hub, record, error, frame.frame_seq)
            return
        if isinstance(error, InferenceTimeoutError):
            _ack(hub, record, frame, arrival, now, "overload")
            hub.publish(
                record,
                "error",
                _error_data(
                    "INFERENCE_TIMEOUT",
                    "Recognition timed out.",
                    retryable=True,
                    frame_seq=frame.frame_seq,
                ),
            )
        elif error is not None:
            reason = _DISCARD_REASONS.get(type(error))
            if reason is None:
                _frame_error(
                    hub,
                    record,
                    ProtocolError(1011, "INTERNAL_ERROR", "Live recognition failed."),
                    frame.frame_seq,
                )
                return
            _ack(hub, record, frame, arrival, now, reason)
            if isinstance(error, InsufficientRateError):
                hub.publish(
                    record,
                    "warning",
                    {
                        "code": "insufficient_rate",
                        "message": "Camera samples did not meet the model's required rate.",
                        "frame_seq": frame.frame_seq,
                    },
                )
        else:
            _ack(hub, record, frame, arrival, now)
        hub.publish(
            record,
            "candidate.updated",
            {"candidate": recognition.candidate_view(frame.stream_id)},
        )


def _admit_frame(
    websocket: WebSocket,
    record: SessionRecord,
    connection: LiveConnection,
    frame: FrameMessage,
    settings: Settings,
) -> None:
    """Check that capture owns the submitted stream and schedule one frame task, or report a discard.

    :param websocket: WebSocket carrying the recognition service and clock.
    :param record: Locked session record with capture state.
    :param connection: Socket connection holding the current frame task.
    :param frame: Validated incoming frame metadata.
    :param settings: Frame rate and JPEG validation settings.
    """
    hub = websocket.app.state.live
    recognition = websocket.app.state.recognition_service
    now = websocket.app.state.session_store.clock.now_monotonic()
    if record.status != "capturing":
        _ack(hub, record, frame, now, now, "paused")
        return
    if frame.stream_id != record.stream_id:
        _ack(hub, record, frame, now, now, "stale_stream")
        return
    try:
        recognition.admit_frame(
            frame.stream_id,
            frame.frame_seq,
            frame.capture_ms,
            # Validate and decode the captured frame with the captured settings only when inference
            # requests its JPEG bytes.
            lambda: _load_jpeg(frame, settings),
            max_fps=settings.max_fps,
        )
        if connection.frame_task is not None and not connection.frame_task.done():
            recognition.break_continuity(frame.stream_id)
            raise OverloadedError
    except (
        FrameGapError,
        OverloadedError,
        RateLimitError,
        StaleFrameError,
        StaleStreamError,
    ) as error:
        _ack(hub, record, frame, now, now, _DISCARD_REASONS[type(error)])
        hub.publish(record, "candidate.updated", {"candidate": None})
        return
    connection.frame_task = asyncio.create_task(
        _process_frame(websocket, record, frame, now)
    )


async def _read(
    websocket: WebSocket,
    record: SessionRecord,
    connection: LiveConnection,
    settings: Settings,
) -> None:
    """Read authenticated frames and pings until the socket closes, acknowledging pings and handling
    protocol failures.

    :param websocket: Accepted WebSocket for reading live messages.
    :param record: Authenticated session whose lock protects current state.
    :param connection: Live connection used for frame work and closure.
    :param settings: Settings used to bound incoming frames and messages.
    """
    hub = websocket.app.state.live
    store = websocket.app.state.session_store
    try:
        while not connection.closing:
            data = await asyncio.wait_for(
                _receive_json(websocket, settings.max_message_bytes),
                timeout=hub.link_timeout_seconds,
            )
            message_type = data.get("type")
            if message_type == "frame":
                frame = _parse_frame(data, settings)
            elif message_type == "ping":
                ping = PingMessage.model_validate(data, strict=True)
            else:
                raise _invalid_message(
                    "Only camera frames and pings follow live authentication."
                )

            async with record.lock:
                store.check_current(record)
                if connection.closing:
                    break
                if message_type == "frame":
                    _admit_frame(websocket, record, connection, frame, settings)
                else:
                    hub.publish(record, "pong", {"nonce": ping.nonce})
    except WebSocketDisconnect:
        return
    except TimeoutError:
        connection.push(Outbound(close_code=1013), discard_pending=True)
    except _SESSION_GONE:
        connection.push(Outbound(close_code=1000), discard_pending=True)
    except ValidationError:
        _frame_error(hub, record, _invalid_message())
    except ProtocolError as error:
        _frame_error(hub, record, error)
    except Exception:  # noqa: BLE001 - contain unexpected failures at the socket boundary
        _frame_error(
            hub, record, ProtocolError(1011, "INTERNAL_ERROR", "Live session failed.")
        )
    await connection.finished.wait()


async def _detach(
    websocket: WebSocket,
    record: SessionRecord,
    connection: LiveConnection,
    hub: WebSocketHub,
) -> None:
    """Detach the matching connection, invalidate its capture stream, and start reconnect grace for a
    current open session.

    :param websocket: WebSocket carrying store and recognition services.
    :param record: Session tied to the connection.
    :param connection: Connection being detached.
    :param hub: Hub holding the live registrations.
    """
    store = websocket.app.state.session_store
    async with record.lock:
        hub.remove(record.session_id, connection)
        if record.socket_id != connection.socket_id:
            return
        record.socket_id = None
        try:
            store.check_current(record)
        except _SESSION_GONE:
            return
        if record.status == "ended":
            return
        if record.stream_id is not None:
            websocket.app.state.recognition_service.invalidate_stream(record.stream_id)
        record.stream_id = None
        record.status = "disconnected"
        record.state_version += 1
        record.reconnect_deadline = store.clock.deadline(store.reconnect_grace_seconds)


@router.websocket("/api/v1/ws/sessions/{session_id}")
async def live_session(websocket: WebSocket, session_id: str) -> None:
    """Enforce origin and session-ID policy, authenticate, and manage the live socket read, write, and
    cleanup tasks.

    :param websocket: Incoming WebSocket request and transport.
    :param session_id: Canonical session UUID from the route.
    """
    hub = websocket.app.state.live
    settings = websocket.app.state.settings
    origins = websocket.headers.getlist("origin")
    if (
        len(origins) != 1
        or origins[0] not in settings.cors_origins
        or websocket.url.query
    ):
        await _close(websocket, 1008, hub.write_timeout_seconds)
        return
    try:
        validate_uuid(session_id)
    except ValueError:
        await _close(websocket, 1008, hub.write_timeout_seconds)
        return
    if not hub.enter_auth():
        await _close(websocket, 1013, hub.write_timeout_seconds)
        return

    try:
        await websocket.accept()
        record, connection = await _authenticate(websocket, session_id, hub, settings)
    except WebSocketDisconnect:
        return
    except ProtocolError as error:
        await _reject(websocket, session_id, error, hub)
        return
    except Exception:  # noqa: BLE001 - contain unexpected failures at the socket boundary
        await _reject(
            websocket,
            session_id,
            ProtocolError(1011, "INTERNAL_ERROR", "Live session failed."),
            hub,
        )
        return
    finally:
        hub.leave_auth()

    tasks = (
        asyncio.create_task(_send(websocket, connection, hub)),
        asyncio.create_task(_read(websocket, record, connection, settings)),
    )
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        with CancelScope(shield=True):
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            if connection.frame_task is not None:
                connection.frame_task.cancel()
                await asyncio.gather(connection.frame_task, return_exceptions=True)
            await _detach(websocket, record, connection, hub)
