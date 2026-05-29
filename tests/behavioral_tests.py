"""Behavioral tests for safety primitives in a scaffolded bot.

Copied verbatim into `behavior_bot/tests/test_behavioral.py` by
tests/test_behavioral.sh. The bot name is fixed to `behavior_bot` so this
file needs no templating.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from behavior_bot.alerts.queue import AlertQueue, _MAX_ALERT_CHARS, _format, Alert
from behavior_bot.intent_log.ledger import (
    Intent,
    IntentAlreadyResolvedError,
    IntentLedger,
    IntentNotFoundError,
    Outcome,
)
from behavior_bot.safety.exposure import (
    ExposureBreachError,
    ExposureGuard,
    ExposureSnapshot,
)
from behavior_bot.safety.killswitch import Killswitch
from behavior_bot.safety.mode import (
    Mode,
    ModeTransitionError,
    can_transition,
    transition,
)


# ---------------------------------------------------------------------------
# ExposureGuard — F1 regression: cap=0 must mean "no position permitted"
# ---------------------------------------------------------------------------

def _snap(pos: float = 0.0, realised: float = 0.0, unrealised: float = 0.0) -> ExposureSnapshot:
    return ExposureSnapshot(
        current_position_abs=pos,
        realised_pnl_today=realised,
        unrealised_pnl=unrealised,
    )


class TestExposureGuard:
    def test_position_under_cap_passes(self):
        ExposureGuard(max_position=10, max_loss_per_day=50).check(_snap(pos=9))

    def test_position_at_cap_passes(self):
        # Strict > semantics: exactly at the cap is allowed.
        ExposureGuard(max_position=10, max_loss_per_day=50).check(_snap(pos=10))

    def test_position_over_cap_raises(self):
        guard = ExposureGuard(max_position=10, max_loss_per_day=50)
        with pytest.raises(ExposureBreachError) as exc:
            guard.check(_snap(pos=11))
        assert exc.value.snapshot.current_position_abs == 11
        assert "position 11" in str(exc.value)

    def test_zero_position_cap_means_no_position_allowed(self):
        # F1 REGRESSION: cap=0 previously meant "disabled". It now means
        # "no position permitted at all". Position 0 at cap 0 is OK.
        ExposureGuard(max_position=0, max_loss_per_day=999).check(_snap(pos=0))
        with pytest.raises(ExposureBreachError):
            ExposureGuard(max_position=0, max_loss_per_day=999).check(_snap(pos=0.01))

    def test_zero_loss_cap_means_no_loss_allowed(self):
        # F1 sister regression for loss cap.
        ExposureGuard(max_position=999, max_loss_per_day=0).check(
            _snap(realised=0, unrealised=0)
        )
        with pytest.raises(ExposureBreachError):
            ExposureGuard(max_position=999, max_loss_per_day=0).check(
                _snap(realised=-0.01)
            )

    def test_loss_is_net_of_realised_and_unrealised(self):
        # Documented current semantics: realised wins net against unrealised
        # losses. -100 realised + +30 unrealised = 70 loss.
        guard = ExposureGuard(max_position=999, max_loss_per_day=50)
        with pytest.raises(ExposureBreachError) as exc:
            guard.check(_snap(realised=-100, unrealised=30))
        assert "loss 70.00" in str(exc.value)

    def test_negative_cap_rejected_at_construction(self):
        with pytest.raises(ValueError):
            ExposureGuard(max_position=-1, max_loss_per_day=10)
        with pytest.raises(ValueError):
            ExposureGuard(max_position=10, max_loss_per_day=-1)


# ---------------------------------------------------------------------------
# Killswitch — F11 regression: persistent path, parent dir auto-created
# ---------------------------------------------------------------------------

class TestKillswitch:
    def test_not_triggered_on_fresh_init(self, tmp_path: Path):
        ks = Killswitch(path=str(tmp_path / "kill"))
        assert ks.is_triggered() is False

    def test_triggered_when_file_exists(self, tmp_path: Path):
        path = tmp_path / "kill"
        ks = Killswitch(path=str(path))
        path.touch()
        assert ks.is_triggered() is True

    def test_clear_removes_trigger(self, tmp_path: Path):
        path = tmp_path / "kill"
        ks = Killswitch(path=str(path))
        path.touch()
        assert ks.is_triggered() is True
        ks.clear()
        assert ks.is_triggered() is False

    def test_clear_is_idempotent_when_not_triggered(self, tmp_path: Path):
        # No file present; clear() must not raise.
        ks = Killswitch(path=str(tmp_path / "kill"))
        ks.clear()

    def test_parent_dir_auto_created(self, tmp_path: Path):
        # F11 part 2: operator must be able to `touch` the path without
        # having to mkdir first.
        nested = tmp_path / "nested" / "deeper" / "kill"
        assert nested.parent.exists() is False
        Killswitch(path=str(nested))
        assert nested.parent.exists() is True


# ---------------------------------------------------------------------------
# Mode transitions — F12 regression: idempotent self-transition allowed
# ---------------------------------------------------------------------------

class TestModeTransitions:
    def test_idempotent_self_transition_allowed(self):
        # F12 REGRESSION: transition(LIVE, LIVE) previously raised; on boot
        # the supervisor must be able to re-apply its persisted mode.
        assert can_transition(Mode.LIVE, Mode.LIVE)
        assert transition(Mode.LIVE, Mode.LIVE) is Mode.LIVE

    def test_step_up_one_level_allowed(self):
        assert transition(Mode.OBSERVE, Mode.QUOTE_ONLY) is Mode.QUOTE_ONLY
        assert transition(Mode.QUOTE_ONLY, Mode.ARMED) is Mode.ARMED
        assert transition(Mode.ARMED, Mode.LIVE) is Mode.LIVE

    def test_multi_step_up_rejected(self):
        with pytest.raises(ModeTransitionError):
            transition(Mode.OBSERVE, Mode.LIVE)
        with pytest.raises(ModeTransitionError):
            transition(Mode.OBSERVE, Mode.ARMED)
        with pytest.raises(ModeTransitionError):
            transition(Mode.QUOTE_ONLY, Mode.LIVE)

    def test_any_drop_to_observe_allowed(self):
        for src in (Mode.QUOTE_ONLY, Mode.ARMED, Mode.LIVE):
            assert transition(src, Mode.OBSERVE) is Mode.OBSERVE

    def test_step_down_to_non_observe_rejected(self):
        # LIVE→ARMED is NOT permitted: the only step-down is to OBSERVE.
        with pytest.raises(ModeTransitionError):
            transition(Mode.LIVE, Mode.ARMED)
        with pytest.raises(ModeTransitionError):
            transition(Mode.ARMED, Mode.QUOTE_ONLY)


# ---------------------------------------------------------------------------
# IntentLedger — F9, F19, F24 regressions
# ---------------------------------------------------------------------------

@pytest.fixture
def ledger(tmp_path: Path) -> IntentLedger:
    # Mimic what `python scripts/migrate.py` does: create the table.
    import sqlite3
    db = tmp_path / "intent.db"
    conn = sqlite3.connect(str(db))
    conn.executescript(
        """
        CREATE TABLE intent_log (
            idempotency_key TEXT PRIMARY KEY,
            kind            TEXT NOT NULL,
            payload_json    TEXT NOT NULL,
            outcome_json    TEXT,
            created_ts      INTEGER NOT NULL,
            resolved_ts     INTEGER
        );
        CREATE INDEX idx_intent_pending
            ON intent_log (created_ts) WHERE outcome_json IS NULL;
        """
    )
    conn.commit()
    conn.close()
    return IntentLedger(db)


class TestIntentLedger:
    def test_record_returns_true_for_new_intent(self, ledger: IntentLedger):
        # F9 REGRESSION: caller must be able to distinguish new vs existing.
        assert ledger.record(Intent("k1", "place", {"size": 1})) is True

    def test_record_returns_false_for_duplicate(self, ledger: IntentLedger):
        # F9 REGRESSION: on crash-restart, the same key must report "already
        # recorded" so the caller does NOT re-execute the venue call.
        ledger.record(Intent("k1", "place", {"size": 1}))
        assert ledger.record(Intent("k1", "place", {"size": 1})) is False

    def test_resolve_unknown_key_raises_not_found(self, ledger: IntentLedger):
        with pytest.raises(IntentNotFoundError):
            ledger.resolve("ghost", Outcome("confirmed", {}))

    def test_resolve_succeeds_then_double_resolve_raises(self, ledger: IntentLedger):
        # F19 REGRESSION: resolve() previously silently overwrote a prior
        # outcome on duplicate calls. Must now distinguish.
        ledger.record(Intent("k1", "place", {"size": 1}))
        ledger.resolve("k1", Outcome("confirmed", {"order_id": "abc"}))
        with pytest.raises(IntentAlreadyResolvedError):
            ledger.resolve("k1", Outcome("failed", {"order_id": "abc"}))

    def test_pending_returns_recorded_unresolved(self, ledger: IntentLedger):
        ledger.record(Intent("k1", "place", {"size": 1}))
        ledger.record(Intent("k2", "place", {"size": 2}))
        pending = ledger.pending()
        keys = sorted(i.idempotency_key for i in pending)
        assert keys == ["k1", "k2"]

    def test_pending_excludes_resolved(self, ledger: IntentLedger):
        ledger.record(Intent("k1", "place", {"size": 1}))
        ledger.record(Intent("k2", "place", {"size": 2}))
        ledger.resolve("k1", Outcome("confirmed", {}))
        pending = ledger.pending()
        assert [i.idempotency_key for i in pending] == ["k2"]

    def test_missing_table_raises_on_construction(self, tmp_path: Path):
        # F24 REGRESSION: ledger no longer auto-creates the schema; must
        # raise if migrations haven't run, rather than masking drift.
        empty_db = tmp_path / "empty.db"
        with pytest.raises(RuntimeError, match="run.*migrate"):
            IntentLedger(empty_db)


# ---------------------------------------------------------------------------
# AlertQueue — F6, F8 regressions: sender failures logged + not fatal;
# long payloads truncated under Telegram's 4096-char limit.
# ---------------------------------------------------------------------------

class _RecordingSender:
    """In-memory TelegramSender double."""

    def __init__(self, raise_n_times: int = 0):
        self.sent: list[str] = []
        self._raise_remaining = raise_n_times

    async def send(self, text: str) -> None:
        if self._raise_remaining > 0:
            self._raise_remaining -= 1
            raise RuntimeError("simulated telegram failure")
        self.sent.append(text)


class TestAlertQueue:
    async def test_emit_drains_to_sender(self):
        sender = _RecordingSender()
        q = AlertQueue(sender=sender)
        await q.start()
        q.emit("safety.breach", reason="cap exceeded")
        # Give the worker a chance to drain.
        await asyncio.wait_for(q._queue.join(), timeout=1.0)
        await q.stop()
        assert len(sender.sent) == 1
        assert "[safety.breach]" in sender.sent[0]
        assert "cap exceeded" in sender.sent[0]

    async def test_sender_failure_does_not_kill_worker(self):
        # F6 REGRESSION: a single failing send must not stop subsequent
        # alerts from being processed.
        sender = _RecordingSender(raise_n_times=1)
        q = AlertQueue(sender=sender)
        await q.start()
        q.emit("first")   # this one raises
        q.emit("second")  # this one must still get through
        await asyncio.wait_for(q._queue.join(), timeout=1.0)
        await q.stop()
        assert len(sender.sent) == 1
        assert "[second]" in sender.sent[0]

    async def test_long_payload_truncated(self):
        # F8 REGRESSION: payloads > 4096 chars previously crashed Telegram
        # with BadRequest, which was then swallowed. Must truncate.
        sender = _RecordingSender()
        q = AlertQueue(sender=sender)
        await q.start()
        huge = "x" * 10_000
        q.emit("trace", stack=huge)
        await asyncio.wait_for(q._queue.join(), timeout=1.0)
        await q.stop()
        assert len(sender.sent) == 1
        # 4096 is Telegram's hard cap; the constant in queue.py sits below it.
        assert len(sender.sent[0]) <= 4096
        assert sender.sent[0].endswith("... [truncated]")

    async def test_format_truncation_marker_visible(self):
        # Unit-level guard on the formatter itself.
        text = _format(Alert(event="x", payload={"data": "y" * 10_000}))
        assert len(text) <= _MAX_ALERT_CHARS
        assert text.endswith("... [truncated]")

    async def test_full_queue_drops_silently(self):
        # emit() must never raise on backpressure.
        sender = _RecordingSender()
        q = AlertQueue(sender=sender, maxsize=2)
        # Don't start the worker; queue fills immediately.
        q.emit("a")
        q.emit("b")
        q.emit("c")  # over the cap — must not raise
        q.emit("d")  # also drops

    async def test_stop_without_start_is_a_noop(self):
        # Defensive: callers might construct + stop without ever starting.
        q = AlertQueue(sender=_RecordingSender())
        await q.stop()
