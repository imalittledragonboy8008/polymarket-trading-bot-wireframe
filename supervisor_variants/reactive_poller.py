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

from {{bot_name}}.alerts.events import EVENT
from {{bot_name}}.alerts.queue import AlertQueue
from {{bot_name}}.alerts.telegram import TelegramClient
from {{bot_name}}.config import load_config
from {{bot_name}}.health import serve_in_background
from {{bot_name}}.logging_setup import get_logger, setup_logging
from {{bot_name}}.monitor.beacon import Beacon
from {{bot_name}}.safety.killswitch import Killswitch


async def _on_start(log) -> None:
    log.info(EVENT.SUPERVISOR_STARTED)
    # Bot-specific: call venue.reconcile_positions() here.


async def _on_tick(log) -> None:
    # Bot-specific: strategy work goes here.
    log.debug("supervisor.tick")


async def _on_shutdown(log, alerts: AlertQueue) -> None:
    log.info(EVENT.SUPERVISOR_STOPPING)
    await alerts.stop()


async def _main() -> None:
    cfg = load_config()
    setup_logging()
    log = get_logger()

    beacon = Beacon()
    killswitch = Killswitch(path=cfg.safety.killswitch_path)

    health_server, _ = serve_in_background(
        beacon, port=cfg.health.port, threshold_s=cfg.health.threshold_s
    )

    telegram = TelegramClient(
        bot_token=cfg.telegram.bot_token,
        chat_id=cfg.telegram.chat_id,
        enabled=cfg.telegram.enabled,
    )
    alerts = AlertQueue(sender=telegram)
    await alerts.start()

    stop_event = asyncio.Event()

    def _handle_signal() -> None:
        stop_event.set()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, _handle_signal)

    try:
        await _on_start(log)
        while not stop_event.is_set():
            if killswitch.is_triggered():
                alerts.emit(EVENT.SAFETY_KILLSWITCH_TRIGGERED)
                break
            await _on_tick(log)
            beacon.tick()
            try:
                await asyncio.wait_for(
                    stop_event.wait(), timeout=cfg.supervisor.tick_interval_s
                )
            except asyncio.TimeoutError:
                pass
    finally:
        await _on_shutdown(log, alerts)
        health_server.shutdown()


def run_forever() -> None:
    asyncio.run(_main())
