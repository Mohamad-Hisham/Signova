"""Track stability and deliberate release for manual recognition."""

from enum import Enum

from app.models.base import Prediction
from app.utilities.time import Clock


class WordGateState(str, Enum):
    WAIT_RELEASE = "WAIT_RELEASE"
    IDLE = "IDLE"
    TRACKING = "TRACKING"
    ELIGIBLE = "ELIGIBLE"
    LOCKED = "LOCKED"


class WordGate:
    def __init__(
        self,
        clock: Clock,
        *,
        entry_score: float = 0.85,
        exit_score: float = 0.65,
        stability_seconds: float = 0.300,
        neutral_dwell_seconds: float = 0.300,
        minimum_observations: int = 3,
        candidate_freshness_seconds: float = 2.0,
        manual_mode: bool = True,
        continuous_alphabet: bool = False,
    ):
        """Initialize the state machine for candidate stability and release.

        :param clock: Monotonic clock for timing observations.
        :param entry_score: Score required to start tracking.
        :param exit_score: Minimum score to retain eligibility.
        :param stability_seconds: Seconds a label must remain stable.
        :param neutral_dwell_seconds: Seconds of neutral evidence required before release.
        :param minimum_observations: Number of observations required for eligibility.
        :param candidate_freshness_seconds: Seconds an eligible prediction remains fresh.
        :param manual_mode: Whether tracking can start immediately without first observing release.
        :param continuous_alphabet: Whether to suppress only the confirmed letter until hand
            release.
        """
        self.clock = clock
        self.entry_score = entry_score
        self.exit_score = exit_score
        self.stability_seconds = stability_seconds
        self.neutral_dwell_seconds = neutral_dwell_seconds
        self.minimum_observations = minimum_observations
        self.candidate_freshness_seconds = candidate_freshness_seconds
        self.manual_mode = manual_mode
        self.continuous_alphabet = continuous_alphabet
        self.reset()

    def reset(self, *, manual: bool | None = None) -> None:
        """Clear tracked labels, candidates, and release timing and return the gate to its initial
        state.

        :param manual: Optional replacement for the current manual-mode setting.
        """
        if manual is not None:
            self.manual_mode = manual
        self.state = (
            WordGateState.IDLE if self.manual_mode else WordGateState.WAIT_RELEASE
        )
        self.active_label: str | None = None
        self.confirmed_letter: str | None = None
        self.observation_count = 0
        self.tracking_start = 0.0
        self.release_start: float | None = None
        self.candidate: Prediction | None = None
        self.candidate_deadline = 0.0

    def break_continuity(self) -> None:
        """Drop in-progress evidence and restore idle tracking unless release is still required."""
        self.active_label = None
        self.observation_count = 0
        self.tracking_start = 0.0
        self.release_start = None
        self.candidate = None
        self.candidate_deadline = 0.0
        if not self.locked:
            self.state = WordGateState.IDLE

    @property
    def locked(self) -> bool:
        """Check whether the gate currently requires deliberate release.

        :returns: True when locked or waiting for release.
        """
        return self.state in (WordGateState.LOCKED, WordGateState.WAIT_RELEASE)

    def blocks_label(self, label_id: str | None) -> bool:
        """Check whether a label is suppressed by the gate or by an already confirmed letter.

        :param label_id: Label ID of the incoming evidence, or None.
        :returns: True if the gate prevents this label from being tracked.
        """
        return self.locked or (
            self.confirmed_letter is not None and self.confirmed_letter == label_id
        )

    def update(self, prediction: Prediction | None) -> Prediction | None:
        """Update stability and release state from one observation, clearing stale or interrupted
        evidence.

        :param prediction: Optional classified observation, including neutral and unusable evidence.
        :returns: Latest eligible prediction, or None while tracking, releasing, or rejecting
            evidence.
        """
        now = self.clock.now_monotonic()
        if self.candidate is not None and now >= self.candidate_deadline:
            self.break_continuity()

        if prediction is not None and (
            prediction.neutral
            or (
                self.continuous_alphabet
                and not prediction.usable
                and prediction.reason == "no_hand"
            )
        ):
            release_start = self.release_start
            self.break_continuity()
            if self.locked or self.confirmed_letter is not None:
                self.release_start = now if release_start is None else release_start
                if now - self.release_start + 1e-9 >= self.neutral_dwell_seconds:
                    self.release_start = None
                    self.confirmed_letter = None
                    self.state = WordGateState.IDLE
            return None

        self.release_start = None
        if (
            prediction is None
            or not prediction.usable
            or prediction.label_id is None
            or self.blocks_label(prediction.label_id)
        ):
            self.break_continuity()
            return None

        same_label = prediction.label_id == self.active_label
        if not same_label:
            self.break_continuity()
        threshold = (
            self.exit_score
            if self.state == WordGateState.ELIGIBLE
            else self.entry_score
        )
        if prediction.score < threshold:
            self.break_continuity()
            return None

        if not same_label:
            self.active_label = prediction.label_id
            self.state = WordGateState.TRACKING
            self.tracking_start = now
        self.observation_count += 1
        if (
            self.observation_count >= self.minimum_observations
            and now - self.tracking_start + 1e-9 >= self.stability_seconds
        ):
            self.state = WordGateState.ELIGIBLE
            self.candidate = prediction
            self.candidate_deadline = now + self.candidate_freshness_seconds
        return self.candidate

    def eligible_candidate(self) -> Prediction | None:
        """Return current eligible evidence and drop it once its freshness interval expires.

        :returns: Fresh prediction, or None when there is no confirmable candidate.
        """
        if self.candidate is not None and self.clock.expired(self.candidate_deadline):
            self.break_continuity()
        return self.candidate

    def lock_segment(self) -> None:
        """Consume the current track and require release. In continuous alphabet mode suppress just the
        confirmed label.
        """
        if self.continuous_alphabet:
            self.confirmed_letter = self.active_label
        self.break_continuity()
        if not self.continuous_alphabet:
            self.state = WordGateState.LOCKED

    def confirm_once(self) -> Prediction | None:
        """Read and consume the current eligible prediction once.

        :returns: Prediction eligible at the time of confirmation, or None if absent or expired.
        """
        candidate = self.eligible_candidate()
        if candidate is not None:
            self.lock_segment()
        return candidate
