"""Изолирует соединения каждого клиента и восстанавливает только подписки через новые объявления."""

import asyncio
from dataclasses import dataclass
from enum import Enum, auto
import logging
import struct
from time import monotonic

from websockets.asyncio.client import connect
from websockets.asyncio.server import serve
from websockets.exceptions import WebSocketException

from . import (
    CLOSE_TIMEOUT_S, HOST, MAX_FRAME_BYTES, OPEN_TIMEOUT_S, PROTOCOLS, QUEUE_SIZE, RECONNECT_S, SEND_TIMEOUT_S,
    SOURCE_ERROR, TICK_S, VIDEO_MAX_AGE_S,
)
from .router import Router


LOGGER = logging.getLogger(__name__)


class Kind(Enum):
    CONNECT = auto()
    FRAME = auto()
    DISCONNECT = auto()
    VIDEO = auto()


@dataclass(frozen=True)
class Event:
    kind: Kind
    source: str | None
    socket: object
    frame: bytes | str | None = None
    video_id: int | None = None
    received_at: float | None = None


class Session:
    def __init__(self, client, sources):
        self.client = client
        self.sources = sources
        self.router = Router()
        self.connections = {}
        self.events = asyncio.Queue(maxsize=QUEUE_SIZE)
        self.video = {}

    async def _read_client(self):
        try:
            async for frame in self.client:
                await self.events.put(Event(Kind.FRAME, None, self.client, frame))
        except WebSocketException:
            pass
        await self.events.put(Event(Kind.DISCONNECT, None, self.client))

    async def _read_source(self, source, url):
        while True:
            socket = None
            try:
                async with connect(url, subprotocols=PROTOCOLS, proxy=None, open_timeout=OPEN_TIMEOUT_S,
                                   close_timeout=CLOSE_TIMEOUT_S, max_size=MAX_FRAME_BYTES) as socket:
                    try:
                        await self.events.put(Event(Kind.CONNECT, source, socket))
                        async for frame in socket:
                            await self._source_event(source, socket, frame)
                    except asyncio.CancelledError:
                        # Нормальное закрытие при уходе клиента, а не WebSocket 1011.
                        return
            except (OSError, TimeoutError, WebSocketException) as error:
                LOGGER.debug(SOURCE_ERROR, source, error)
            await self.events.put(Event(Kind.DISCONNECT, source, socket))
            await asyncio.sleep(RECONNECT_S)

    async def _source_event(self, source, socket, frame):
        remote_id = self.router.camera_subscription(source, frame)
        if remote_id is None:
            await self.events.put(Event(Kind.FRAME, source, socket, frame))
            return
        key = source, socket, remote_id
        queued = key in self.video
        self.video[key] = Event(Kind.FRAME, source, socket, frame, received_at=monotonic())
        if not queued:
            await self.events.put(Event(Kind.VIDEO, source, socket, video_id=remote_id))

    async def _send_client(self, frame):
        await asyncio.wait_for(self.client.send(frame), SEND_TIMEOUT_S)

    async def _disconnect(self, source, socket, *, close=False):
        current = self.connections.get(source)
        if current is not None and current is not socket:
            return
        self.connections.pop(source, None)
        for _, frame in self.router.disconnect(source):
            await self._send_client(frame)
        if close and socket is not None:
            await socket.close()

    async def _deliver(self, actions):
        for source, frame in actions:
            if source is None:
                await self._send_client(frame)
                continue
            socket = self.connections.get(source)
            if socket is None:
                await self._disconnect(source, None)
                continue
            try:
                await asyncio.wait_for(socket.send(frame), SEND_TIMEOUT_S)
            except (OSError, TimeoutError, WebSocketException) as error:
                # Команда могла быть передана до ошибки: запрещён любой автоматический повтор.
                LOGGER.warning(SOURCE_ERROR, source, error)
                await self._disconnect(source, socket, close=True)

    async def _run(self):
        await self._deliver([self.router.server_info()])
        while True:
            try:
                event = await asyncio.wait_for(self.events.get(), TICK_S)
            except TimeoutError:
                await self._deliver(self.router.expire())
                continue
            if event.kind == Kind.VIDEO:
                event = self.video.pop((event.source, event.socket, event.video_id))
                if monotonic() - event.received_at > VIDEO_MAX_AGE_S:
                    continue
            if event.source is None:
                if event.kind == Kind.DISCONNECT:
                    return
                await self._deliver(self.router.client_frame(event.frame))
            elif event.kind == Kind.CONNECT:
                self.connections[event.source] = event.socket
            elif event.kind == Kind.DISCONNECT:
                await self._disconnect(event.source, event.socket)
            elif self.connections.get(event.source) is event.socket:
                try:
                    actions = self.router.source_frame(event.source, event.frame)
                except (ValueError, KeyError, TypeError, AttributeError, struct.error) as error:
                    LOGGER.warning(SOURCE_ERROR, event.source, error)
                    await self._disconnect(event.source, event.socket, close=True)
                else:
                    await self._deliver(actions)
            await self._deliver(self.router.expire())

    async def run(self):
        tasks = [asyncio.create_task(self._read_client())]
        tasks.extend(asyncio.create_task(self._read_source(source, url)) for source, url in self.sources.items())
        try:
            await self._run()
        except (OSError, TimeoutError, WebSocketException, ValueError, KeyError, TypeError, AttributeError, struct.error):
            # Закрытие всей сессии гарантирует, что частично обработанный клиентский кадр не оставит старые маршруты.
            pass
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await self.client.close()


async def start_server(sources, port):
    async def handle(client):
        await Session(client, sources).run()

    return await serve(handle, HOST, port, subprotocols=PROTOCOLS, max_size=MAX_FRAME_BYTES,
                       close_timeout=CLOSE_TIMEOUT_S)
