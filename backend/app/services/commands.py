# Signova scaffold — documentation placeholder; no implementation.
# Purpose: Reserve shared revision/state-version and bounded idempotency coordination.
# Owner: Ali.
# Expected inputs: Authenticated session, UUID key, canonical method/path/body and operation
#   callback intent.
# Expected outputs: Future copied cached success, authorized atomic mutation outcome or safe
#   conflict.
# Responsibilities: Under session lock check expiry/cache/fingerprint/versions/state, cache
#   successful results only, evict oldest and coordinate content-cache purge.
# Connections: All JSON mutation handlers, session/transcript/recognition services and safe
#   error utilities.
# Future implementation: Implement one command policy used by
#   capture/confirm/space/replace/clear/end.
# Rules and limitations: No failure caching, inference/socket await under lock, guessed success
#   after eviction or durable exactly-once claims.
# Expected tests or acceptance: Same key/body one success, changed request 409; parallel
#   confirms consume once; old Start cannot resume after newer Pause; Clear removes cached old
#   text.

from collections import OrderedDict
from collections.abc import Callable
from copy import deepcopy
from typing import Any


class IdempotencyConflict(Exception):
    pass


class RevisionConflict(Exception):
    pass


class StateConflict(Exception):
    pass


class CommandCache:
    def __init__(self, max_entries: int = 60):
        """Initialize a bounded insertion-ordered cache of successful session commands.

        :param max_entries: Maximum number of command results retained.
        """
        self.max_entries = max_entries
        self._entries: OrderedDict[str, tuple[str, Any]] = OrderedDict()

    def purge(self) -> None:
        """Remove all cached command fingerprints and results from the session."""
        self._entries.clear()

    def execute(
        self,
        command_id: str,
        fingerprint: str,
        operation: Callable[[], Any],
    ) -> Any:
        """Replay a matching success or run a fresh operation and evict the oldest excess entries.

        :param command_id: Unique client command ID.
        :param fingerprint: Canonical description of the command's method, path, and body.
        :param operation: Zero-argument mutation called only on a cache miss.
        :returns: Deep copy of the successful response.
        :raises IdempotencyConflict: The command ID is already associated with a different
            fingerprint.
        """
        cached = self._entries.get(command_id)
        if cached is not None:
            cached_fingerprint, result = cached
            if cached_fingerprint != fingerprint:
                raise IdempotencyConflict
            return deepcopy(result)

        result = operation()
        self._entries[command_id] = (fingerprint, deepcopy(result))
        self._entries.move_to_end(command_id)

        while len(self._entries) > self.max_entries:
            self._entries.popitem(last=False)

        return deepcopy(result)


def check_revision(record, expected_revision: int) -> None:
    """Guard a transcript mutation against concurrent changes.

    :param record: Session-like record holding the latest transcript revision.
    :param expected_revision: Transcript revision the caller expects.
    :raises RevisionConflict: The supplied revision differs from the current revision.
    """
    if record.transcript_revision != expected_revision:
        raise RevisionConflict


def check_state_version(record, expected_state_version: int) -> None:
    """Guard capture state changes against a stale client snapshot.

    :param record: Session-like record holding the current state version.
    :param expected_state_version: State version the caller expects.
    :raises StateConflict: The supplied version differs from the current state version.
    """
    if record.state_version != expected_state_version:
        raise StateConflict
