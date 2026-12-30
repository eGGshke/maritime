"""Переназначает идентификаторы, не декодируя исходные JSON/CDR-сообщения."""

from dataclasses import dataclass
from itertools import count
import json
from time import monotonic

from . import (
    ADVERTISE, ADVERTISE_SERVICES, ALLOWED_SERVICES, CALL_ID, CALL_TIMEOUT_S, CAMERA_IMAGE_TOPIC, CAPABILITIES, CHANNEL_ID,
    CHANNEL_IDS, CHANNELS, DUPLICATE_CALL, DUPLICATE_SUBSCRIPTION, ENCODINGS, ERROR_LEVEL,
    ID, INVALID_ENCODING, INVALID_FRAME, LEVEL, MAVLINK, MAVLINK_PREFIX, MAX_PENDING, MESSAGE, MESSAGE_DATA,
    MESSAGE_HEADER, NAME, OP, REMOVE_STATUS, RESPONSE_TIMEOUT, SERIAL_START, SERVER_INFO, SERVER_NAME,
    SERVICE_FAILURE, SERVICE_HEADER, SERVICE_ID, SERVICE_IDS, SERVICE_REMOVED,
    SERVICE_REQUEST, SERVICE_RESPONSE, SERVICES, SOURCE_LOST, SOURCE_OFFLINE, SOURCE_STATUS, STATUS,
    STATUS_IDS, SUBSCRIBE, SUBSCRIPTION_IDS, SUBSCRIPTIONS, SUPPORTED_ENCODINGS, TOO_MANY_CALLS, TOPIC,
    UINT32_MAX, UNADVERTISE, UNADVERTISE_SERVICES, UNKNOWN_CHANNEL, UNKNOWN_SERVICE, UNSUBSCRIBE,
    UNSUPPORTED_OPERATION, UPSTREAM_STATUS, WARNING_LEVEL,
)


@dataclass(frozen=True)
class Route:
    source: str
    remote_id: int
    name: str


@dataclass(frozen=True)
class Subscription:
    source: str
    remote_id: int
    channel_id: int
    client_id: int


@dataclass(frozen=True)
class Call:
    source: str
    remote_service: int
    service_id: int
    client_id: int
    encoding: bytes
    deadline: float


def command(operation, **fields):
    return json.dumps({OP: operation, **fields})


def client(operation, **fields):
    return None, command(operation, **fields)


def valid_id(value):
    return type(value) is int and 0 <= value <= UINT32_MAX


def parse_event(frame):
    event = json.loads(frame)
    if not isinstance(event, dict):
        raise ValueError(INVALID_FRAME)
    return event


class Router:
    """Один набор маршрутов на клиент; ID не переиспользуются при reconnect."""

    def __init__(self):
        self.serial = count(SERIAL_START)
        self.channels = {}
        self.services = {}
        self.subscriptions = {}
        self.remote_subscriptions = {}
        self.calls = {}
        self.ready = set()
        self.service_sources = set()
        self.source_encodings = {}
        self.offline = set()
        self.statuses = {source: set() for source in ALLOWED_SERVICES}

    def server_info(self):
        return client(SERVER_INFO, **{NAME: SERVER_NAME, CAPABILITIES: [SERVICES], SUPPORTED_ENCODINGS: ENCODINGS})

    def _status(self, message):
        return client(STATUS, **{LEVEL: ERROR_LEVEL, MESSAGE: message})

    def _failure(self, service_id, call_id, message):
        return client(SERVICE_FAILURE, **{SERVICE_ID: service_id, CALL_ID: call_id, MESSAGE: message})

    def _forget_subscription(self, subscription):
        self.subscriptions.pop(subscription.client_id, None)
        self.remote_subscriptions.pop(subscription.remote_id, None)

    def _remove_routes(self, source, remote_ids, services, reason=SERVICE_REMOVED):
        routes = self.services if services else self.channels
        removed = [local for local, route in routes.items() if route.source == source and route.remote_id in remote_ids]
        if not removed:
            return []
        for local in removed:
            del routes[local]
        actions = []
        if services:
            for call_id, call in list(self.calls.items()):
                if call.service_id in removed:
                    del self.calls[call_id]
                    actions.append(self._failure(call.service_id, call.client_id, reason))
            actions.append(client(UNADVERTISE_SERVICES, **{SERVICE_IDS: removed}))
        else:
            for subscription in list(self.subscriptions.values()):
                if subscription.channel_id in removed:
                    self._forget_subscription(subscription)
            actions.append(client(UNADVERTISE, **{CHANNEL_IDS: removed}))
        return actions

    def disconnect(self, source):
        self.ready.discard(source)
        self.service_sources.discard(source)
        self.source_encodings.pop(source, None)
        actions = self._remove_routes(source, [route.remote_id for route in self.channels.values()], False)
        actions += self._remove_routes(source, [route.remote_id for route in self.services.values()], True, SOURCE_LOST.format(source))
        # Удаляем статус старого соединения, но показываем состояние недоступности источника.
        if self.statuses[source]:
            actions.append(client(REMOVE_STATUS, **{STATUS_IDS: list(self.statuses[source])}))
            self.statuses[source].clear()
        if source not in self.offline:
            self.offline.add(source)
            actions.append(client(STATUS, **{ID: SOURCE_STATUS.format(source), LEVEL: WARNING_LEVEL,
                                              MESSAGE: SOURCE_OFFLINE.format(source)}))
        return actions

    def _advertise(self, source, event, services):
        routes = self.services if services else self.channels
        key = SERVICES if services else CHANNELS
        name_key = NAME if services else TOPIC
        announcements = []
        actions = []
        if services and source not in self.service_sources:
            return actions
        ids = [item[ID] for item in event[key]]
        if not all(valid_id(value) for value in ids) or len(set(ids)) != len(ids):
            raise ValueError(INVALID_FRAME)
        for item in event[key]:
            remote_id = item[ID]
            name = item[name_key]
            if not valid_id(remote_id) or not isinstance(name, str):
                raise ValueError(INVALID_FRAME)
            existing = next(((local, route) for local, route in routes.items()
                             if route.source == source and route.remote_id == remote_id), None)
            if existing is not None:
                if existing[1].name == name:
                    continue
                actions += self._remove_routes(source, [remote_id], services)
            if services:
                allowed = name in ALLOWED_SERVICES[source]
            else:
                # /mavlink/* принадлежит только прямому мосту; ROS 2 сохраняет остальные топики.
                allowed = name.startswith(MAVLINK_PREFIX) == (source == MAVLINK)
            if not allowed or any(route.name == name for route in routes.values()):
                continue
            local_id = next(self.serial)
            routes[local_id] = Route(source, remote_id, name)
            announcements.append({**item, ID: local_id})
        if announcements:
            actions.append(client(ADVERTISE_SERVICES if services else ADVERTISE, **{key: announcements}))
        return actions

    def _source_binary(self, source, frame):
        if len(frame) >= MESSAGE_HEADER.size and frame[0] == MESSAGE_DATA:
            _, remote_id, timestamp = MESSAGE_HEADER.unpack_from(frame)
            subscription = self.remote_subscriptions.get(remote_id)
            if subscription is not None and subscription.source == source:
                return [(None, MESSAGE_HEADER.pack(MESSAGE_DATA, subscription.client_id, timestamp) + frame[MESSAGE_HEADER.size:])]
        elif len(frame) >= SERVICE_HEADER.size and frame[0] == SERVICE_RESPONSE:
            _, remote_service, call_id, length = SERVICE_HEADER.unpack_from(frame)
            call = self.calls.get(call_id)
            if call is not None and call.source == source and call.remote_service == remote_service:
                offset = SERVICE_HEADER.size + length
                if offset > len(frame) or frame[SERVICE_HEADER.size:offset] != call.encoding:
                    return []
                del self.calls[call_id]
                header = SERVICE_HEADER.pack(SERVICE_RESPONSE, call.service_id, call.client_id, length)
                return [(None, header + frame[SERVICE_HEADER.size:])]
        return []

    def camera_subscription(self, source, frame):
        if not isinstance(frame, bytes) or len(frame) < MESSAGE_HEADER.size or frame[0] != MESSAGE_DATA:
            return None
        _, remote_id, _ = MESSAGE_HEADER.unpack_from(frame)
        subscription = self.remote_subscriptions.get(remote_id)
        if subscription is None or subscription.source != source:
            return None
        route = self.channels.get(subscription.channel_id)
        return remote_id if route is not None and route.name == CAMERA_IMAGE_TOPIC else None

    def source_frame(self, source, frame):
        if isinstance(frame, bytes):
            return self._source_binary(source, frame)
        event = parse_event(frame)
        operation = event[OP]
        if operation == SERVER_INFO:
            self.ready.add(source)
            if SERVICES in event.get(CAPABILITIES, []):
                self.service_sources.add(source)
                self.source_encodings[source] = {value.encode() for value in event.get(SUPPORTED_ENCODINGS, []) if value in ENCODINGS}
            else:
                self.service_sources.discard(source)
                self.source_encodings.pop(source, None)
            if source in self.offline:
                self.offline.remove(source)
                return [client(REMOVE_STATUS, **{STATUS_IDS: [SOURCE_STATUS.format(source)]})]
            return []
        if source not in self.ready:
            return []
        if operation in (ADVERTISE, ADVERTISE_SERVICES):
            return self._advertise(source, event, operation == ADVERTISE_SERVICES)
        if operation in (UNADVERTISE, UNADVERTISE_SERVICES):
            services = operation == UNADVERTISE_SERVICES
            return self._remove_routes(source, event[SERVICE_IDS if services else CHANNEL_IDS], services)
        if operation == SERVICE_FAILURE:
            remote_call = event[CALL_ID]
            call = self.calls.get(remote_call)
            if call is not None and call.source == source and call.remote_service == event[SERVICE_ID]:
                del self.calls[remote_call]
                return [self._failure(call.service_id, call.client_id, event[MESSAGE])]
        if operation == STATUS:
            event = dict(event)
            if ID in event:
                event[ID] = UPSTREAM_STATUS.format(source, event[ID])
                self.statuses[source].add(event[ID])
            return [(None, json.dumps(event))]
        if operation == REMOVE_STATUS:
            ids = [UPSTREAM_STATUS.format(source, identifier) for identifier in event[STATUS_IDS]]
            self.statuses[source].difference_update(ids)
            return [client(REMOVE_STATUS, **{STATUS_IDS: ids})]
        return []

    def _subscribe(self, event):
        actions = []
        for item in event[SUBSCRIPTIONS]:
            client_id, channel_id = item[ID], item[CHANNEL_ID]
            if not valid_id(client_id) or not valid_id(channel_id):
                raise ValueError(INVALID_FRAME)
            route = self.channels.get(channel_id)
            if route is None:
                actions.append(self._status(UNKNOWN_CHANNEL))
                continue
            if client_id in self.subscriptions or any(sub.channel_id == channel_id for sub in self.subscriptions.values()):
                actions.append(self._status(DUPLICATE_SUBSCRIPTION))
                continue
            remote_id = next(self.serial)
            subscription = Subscription(route.source, remote_id, channel_id, client_id)
            self.subscriptions[client_id] = subscription
            self.remote_subscriptions[remote_id] = subscription
            actions.append((route.source, command(SUBSCRIBE, **{SUBSCRIPTIONS: [{ID: remote_id, CHANNEL_ID: route.remote_id}]})))
        return actions

    def _unsubscribe(self, event):
        actions = []
        for client_id in event[SUBSCRIPTION_IDS]:
            subscription = self.subscriptions.get(client_id)
            if subscription is not None:
                self._forget_subscription(subscription)
                actions.append((subscription.source, command(UNSUBSCRIBE, **{SUBSCRIPTION_IDS: [subscription.remote_id]})))
        return actions

    def _call(self, frame):
        if len(frame) < SERVICE_HEADER.size or frame[0] != SERVICE_REQUEST:
            return [self._status(UNSUPPORTED_OPERATION)]
        _, service_id, client_id, length = SERVICE_HEADER.unpack_from(frame)
        offset = SERVICE_HEADER.size + length
        encoding = frame[SERVICE_HEADER.size:offset]
        if any(call.client_id == client_id for call in self.calls.values()):
            return [self._status(DUPLICATE_CALL)]
        route = self.services.get(service_id)
        if route is None or route.source not in self.service_sources:
            return [self._failure(service_id, client_id, UNKNOWN_SERVICE)]
        if offset > len(frame) or encoding not in self.source_encodings.get(route.source, ()):
            return [self._failure(service_id, client_id, INVALID_ENCODING)]
        if len(self.calls) >= MAX_PENDING:
            return [self._failure(service_id, client_id, TOO_MANY_CALLS)]
        remote_id = next(self.serial)
        self.calls[remote_id] = Call(route.source, route.remote_id, service_id, client_id, encoding, monotonic() + CALL_TIMEOUT_S)
        header = SERVICE_HEADER.pack(SERVICE_REQUEST, route.remote_id, remote_id, length)
        return [(route.source, header + frame[SERVICE_HEADER.size:])]

    def client_frame(self, frame):
        if isinstance(frame, bytes):
            return self._call(frame)
        event = parse_event(frame)
        operation = event[OP]
        if operation == SUBSCRIBE:
            return self._subscribe(event)
        if operation == UNSUBSCRIBE:
            return self._unsubscribe(event)
        return [self._status(UNSUPPORTED_OPERATION)]

    def expire(self):
        now = monotonic()
        actions = []
        for remote_id, call in list(self.calls.items()):
            if call.deadline <= now:
                del self.calls[remote_id]
                actions.append(self._failure(call.service_id, call.client_id, RESPONSE_TIMEOUT))
        return actions
