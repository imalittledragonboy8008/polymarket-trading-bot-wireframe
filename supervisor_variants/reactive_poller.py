"""Reactive-poller supervisor for {{bot_name}}.

Loop shape:
    on_start()             — reconcile positions with venue
    while not killswitch:
        on_tick()          — strategy work
        beacon.tick()      — liveness signal for the health endpoint
        check killswitch
        sleep(tick_interval)
    on_shutdown()          — drain in-flight intents, persist, exit

Right for: copytrader, simple arb, resolution sniper.
Not right for: market-making (use two_sided_quoter), low-latency news
trading (use event_driven).
"""

from __future__ import annotations

import asyncio
import signal
import sys

from {{bot_name}}.alerts.events import EVENT
from {{bot_name}}.alerts.queue import AlertQueue
from {{bot_name}}.alerts.telegram import TelegramClient
from {{bot_name}}.config import load_config
from {{bot_name}}.health import serve_in_background
from {{bot_name}}.logging_setup import get_logger, setup_logging
from {{bot_name}}.monitor.beacon import Beacon
from {{bot_name}}.safety.killswitch import Killswitch

# Max consecutive _on_tick failures before we break the supervisor loop and
# let systemd (or the user) restart us with a fresh process.
MAX_CONSECUTIVE_TICK_FAILURES = 5
# Cap on the per-error backoff sleep.
MAX_TICK_BACKOFF_S = 60.0


async def _on_start(log) -> None:
    log.info(EVENT.SUPERVISOR_STARTED)
    # Bot-specific: call venue.reconcile_positions() here.


async def _on_tick(log) -> None:
    # Bot-specific: strategy work goes here.
    log.debug("supervisor.tick")


async def _on_shutdown(log, alerts: AlertQueue) -> None:
    log.info(EVENT.SUPERVISOR_STOPPING)
    # Give the alert queue a bounded time to drain in-flight messages —
    # we never want shutdown to hang on a wedged Telegram HTTP call.
    try:
        await asyncio.wait_for(alerts.stop(), timeout=10.0)
    except asyncio.TimeoutError:
        log.warning("supervisor.alerts_stop_timeout")


async def _main() -> None:
    # Configure logging FIRST so bootstrap failures below produce structured
    # output rather than a bare stderr traceback.
    setup_logging()
    log = get_logger()

    try:
        cfg = load_config()
        beacon = Beacon()
        killswitch = Killswitch(path=cfg.safety.killswitch_path)

        health_server, _ = serve_in_background(
            beacon,
            port=cfg.health.port,
            threshold_s=cfg.health.threshold_s,
            host=cfg.health.host,
        )

        telegram = TelegramClient(
            bot_token=cfg.telegram.bot_token,
            chat_id=cfg.telegram.chat_id,
            enabled=cfg.telegram.enabled,
        )
        alerts = AlertQueue(sender=telegram)
        await alerts.start()
    except Exception:
        log.exception("supervisor.bootstrap.failed")
        raise

    stop_event = asyncio.Event()

    def _handle_signal() -> None:
        stop_event.set()

    # asyncio.add_signal_handler is Unix-only — on Windows it raises
    # NotImplementedError. There we fall back to KeyboardInterrupt for SIGINT
    # and accept that SIGTERM-equivalent isn't wired up.
    if sys.platform != "win32":
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, _handle_signal)

    consecutive_tick_failures = 0
    try:
        await _on_start(log)
        while not stop_event.is_set():
            if killswitch.is_triggered():
                alerts.emit(EVENT.SAFETY_KILLSWITCH_TRIGGERED)
                # Give the alert worker a beat to actually send the killswitch
                # alert before _on_shutdown drains. TODO: once AlertQueue grows
                # a flush(timeout) API, swap this sleep for an awaited flush.
                await asyncio.sleep(1.0)
                break
            try:
                await _on_tick(log)
                consecutive_tick_failures = 0
            except Exception as exc:
                consecutive_tick_failures += 1
                log.exception("supervisor.tick.error")
                # EVENT.SUPERVISOR_TICK_ERROR may not exist yet (Group A);
                # fall back to a string literal if the constant is missing.
                event = getattr(EVENT, "SUPERVISOR_TICK_ERROR", "supervisor.tick.error")
                try:
                    alerts.emit(event, error=str(exc))
                except Exception:
                    log.exception("supervisor.tick.error_emit_failed")
                if consecutive_tick_failures >= MAX_CONSECUTIVE_TICK_FAILURES:
                    log.error(
                        "supervisor.tick.giving_up",
                        extra={"failures": consecutive_tick_failures},
                    )
                    break
                # Exponential backoff capped at MAX_TICK_BACKOFF_S.
                backoff = min(2 ** consecutive_tick_failures, MAX_TICK_BACKOFF_S)
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=backoff)
                except asyncio.TimeoutError:
                    pass
                continue
            beacon.tick()
            try:
                await asyncio.wait_for(
                    stop_event.wait(), timeout=cfg.supervisor.tick_interval_s
                )
            except asyncio.TimeoutError:
                pass
    finally:
        await _on_shutdown(log, alerts)
        # HTTPServer.shutdown blocks until serve_forever returns, which can
        # hang if a request is mid-flight. Bound it, then unconditionally
        # close the socket so the port is freed for a restart.
        try:
            await asyncio.wait_for(
                asyncio.to_thread(health_server.shutdown), timeout=5.0
            )
        except (asyncio.TimeoutError, Exception):
            log.warning("supervisor.health_shutdown_timeout")
        finally:
            try:
                health_server.server_close()
            except Exception:
                pass


def run_forever() -> None:
    asyncio.run(_main())
