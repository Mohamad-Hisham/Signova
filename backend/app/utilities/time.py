# Owner: Ali.

import time
from collections.abc import Callable
from datetime import UTC, datetime


def utc_now() -> datetime:
    """Read the current wall-clock time in UTC.

    :returns: Timezone-aware datetime with zero UTC offset.
    """
    return datetime.now(UTC)


def utc_iso_now() -> str:
    """Format the current UTC wall-clock time for API responses.

    :returns: ISO 8601 timestamp ending in Z.
    """
    return utc_now().isoformat().replace("+00:00", "Z")


class Clock:
    def __init__(self, monotonic: Callable[[], float] = time.monotonic):
        """Wrap a monotonic time source for deadline calculations.

        :param monotonic: Zero-argument callable producing time in seconds, normally time.monotonic.
        """
        self._monotonic = monotonic

    def now_monotonic(self) -> float:
        """Read the configured monotonic time source.

        :returns: Monotonic timestamp in seconds.
        """
        return self._monotonic()

    def deadline(self, seconds: float) -> float:
        """Compute a future monotonic deadline.

        :param seconds: Time offset in seconds from the current reading.
        :returns: Absolute timestamp on this clock's monotonic scale.
        """
        return self.now_monotonic() + seconds

    def expired(self, deadline: float) -> bool:
        """Check whether a monotonic deadline has been reached.

        :param deadline: Deadline on this clock's monotonic scale.
        :returns: True when the clock is at or past the deadline.
        """
        return self.now_monotonic() >= deadline
