"""One LISTEN connection per server process, fanning messages out to open streams.

Every API instance runs this, so a message posted through instance A reaches a
member connected to instance B (what Cloud Run does with several instances).
"""

import asyncio
import json
import logging
from collections import defaultdict

import psycopg

from app.chat import events
from app.persistence.checkpoint import _conninfo

log = logging.getLogger(__name__)

QUEUE_SIZE = 200


class Subscriber:
    def __init__(self, user_id: str):
        self.user_id = user_id
        self.queue: asyncio.Queue = asyncio.Queue(QUEUE_SIZE)
        self.overflowed = False


class Broker:
    def __init__(self):
        self._subs: dict[str, set[Subscriber]] = defaultdict(set)
        self._task: asyncio.Task | None = None

    def subscribe(self, user_id: str) -> Subscriber:
        sub = Subscriber(user_id)
        self._subs[user_id].add(sub)
        return sub

    def unsubscribe(self, sub: Subscriber) -> None:
        self._subs[sub.user_id].discard(sub)
        if not self._subs[sub.user_id]:
            del self._subs[sub.user_id]

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None

    async def _run(self) -> None:
        delay = 1
        while True:
            try:
                async with await psycopg.AsyncConnection.connect(_conninfo(None), autocommit=True) as conn:
                    await conn.execute(f"LISTEN {events.CHANNEL}")
                    delay = 1
                    async for note in conn.notifies():
                        await self._dispatch(note.payload)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("LISTEN connection lost; reconnecting in %ss", delay)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 30)   # clients that reconnect replay with Last-Event-ID

    async def _dispatch(self, payload: str) -> None:
        try:
            message_id = int(json.loads(payload)["m"])
            loaded = await asyncio.to_thread(events.load_event, message_id)
        except Exception:
            log.exception("bad conversation_events notification: %r", payload)
            return
        if loaded is None:
            return
        people, message = loaded
        for user_id in people & self._subs.keys():
            for sub in list(self._subs[user_id]):
                try:
                    sub.queue.put_nowait(message)
                except asyncio.QueueFull:
                    sub.overflowed = True   # too slow: the stream closes and the client replays


broker = Broker()
