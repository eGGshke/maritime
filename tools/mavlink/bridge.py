"""Публикация телеметрии и привязка команд к текущему соединению."""

import logging
import math
import socket
import time

from . import (
    BAD_PACKET, CHANNEL_MESSAGE, DERIVED_FIELDS, PACKET_TYPE, RECEIVE_BYTES,
    RECEIVE_TIMEOUT_S, SCHEMA_ITEMS, SCHEMA_PROPERTIES, SCHEMA_TITLE, SCHEMA_TYPE,
    SOURCE_COMPONENT, SOURCE_SYSTEM, TOPIC_PREFIX, TYPE_ARRAY, TYPE_BOOLEAN,
    TYPE_NUMBER, TYPE_OBJECT, TYPE_STRING, UNKNOWN_PREFIX, TCP_CONNECT_MESSAGE,
    TCP_CONNECTED_MESSAGE, TCP_CONNECT_ERROR, TCP_CONNECT_TIMEOUT_S,
    TCP_EOF_MESSAGE, TCP_RECEIVE_ERROR, TCP_RECONNECT_DELAY_S, TCP_RECONNECT_MESSAGE,
)

LOGGER = logging.getLogger(__name__)


def field_schema(value):
    if isinstance(value, bool):
        return {SCHEMA_TYPE: TYPE_BOOLEAN}
    if isinstance(value, str):
        return {SCHEMA_TYPE: TYPE_STRING}
    if isinstance(value, (list, tuple, bytes, bytearray)):
        return {
            SCHEMA_TYPE: TYPE_ARRAY,
            SCHEMA_ITEMS: field_schema(value[0] if value else 0),
        }
    return {SCHEMA_TYPE: TYPE_NUMBER}


def json_value(value):
    # JSON не поддерживает NaN/Inf; неизвестные поля не превращаем в нули.
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, (list, tuple, bytes, bytearray)):
        items = [json_value(item) for item in value]
        return None if any(item is None for item in items) else items
    return value


def encode_message(message):
    """Возвращает стабильную схему и JSON-данные одного MAVLink-пакета."""
    message_type = message.get_type()
    if message_type == BAD_PACKET or message_type.startswith(UNKNOWN_PREFIX):
        return None
    raw = message.to_dict()
    raw.pop(PACKET_TYPE, None)
    raw[SOURCE_SYSTEM] = message.get_srcSystem()
    raw[SOURCE_COMPONENT] = message.get_srcComponent()
    properties = {name: field_schema(value) for name, value in raw.items()}
    payload = {}
    for name, value in raw.items():
        clean = json_value(value)
        if clean is not None:
            payload[name] = clean
    for source, target, factor, unavailable in DERIVED_FIELDS.get(message_type, ()):
        properties[target] = {SCHEMA_TYPE: TYPE_NUMBER}
        value = payload.get(source)
        if value is not None and value not in unavailable:
            payload[target] = value * factor
    schema = {
        SCHEMA_TITLE: message_type,
        SCHEMA_TYPE: TYPE_OBJECT,
        SCHEMA_PROPERTIES: properties,
    }
    return TOPIC_PREFIX + message_type, schema, payload


class TelemetryPublisher:
    def __init__(self, channel_factory, system_id=None):
        self._channel_factory = channel_factory
        self._system_id = system_id
        self._channels = {}

    def publish(self, message):
        if self._system_id is not None and message.get_srcSystem() != self._system_id:
            return
        encoded = encode_message(message)
        if encoded is None:
            return
        topic, schema, payload = encoded
        if topic not in self._channels:
            self._channels[topic] = self._channel_factory(topic, schema=schema)
            LOGGER.info(CHANNEL_MESSAGE, topic)
        self._channels[topic].log(payload)


def _new_parser(parser_factory):
    parser = parser_factory()
    parser.robust_parsing = True
    return parser


def _publish_data(parser, data, publisher, servo, connection, sender=None):
    for message in parser.parse_buffer(data) or ():
        if servo is not None:
            servo.observe(message, connection, sender)
        publisher.publish(message)


def receive_udp(udp_socket, parser_factory, publisher, source_ip=None, servo=None):
    # Отдельный декодер на отправителя: данные разных UDP-потоков не смешиваются.
    parsers = {}
    udp_socket.settimeout(RECEIVE_TIMEOUT_S)
    while True:
        try:
            data, sender = udp_socket.recvfrom(RECEIVE_BYTES)
        except socket.timeout:
            continue
        if source_ip is not None and sender[0] != source_ip:
            continue
        if sender not in parsers:
            parsers[sender] = _new_parser(parser_factory)
        _publish_data(parsers[sender], data, publisher, servo, udp_socket, sender)


def _receive_tcp_stream(connection, parser, publisher, servo):
    # TCP не сохраняет границы пакетов MAVLink; декодер хранит остаток кадра.
    while True:
        try:
            data = connection.recv(RECEIVE_BYTES)
        except socket.timeout:
            continue
        except OSError as error:
            LOGGER.warning(TCP_RECEIVE_ERROR, error)
            return
        if not data:
            LOGGER.info(TCP_EOF_MESSAGE)
            return
        _publish_data(parser, data, publisher, servo, connection)


def receive_tcp(host, port, parser_factory, publisher, servo=None):
    """Подключается к роутеру и восстанавливает соединение без перезапуска Foxglove."""
    while True:
        LOGGER.info(TCP_CONNECT_MESSAGE, host, port)
        try:
            connection = socket.create_connection((host, port), timeout=TCP_CONNECT_TIMEOUT_S)
        except OSError as error:
            LOGGER.warning(TCP_CONNECT_ERROR, error)
        else:
            with connection:
                LOGGER.info(TCP_CONNECTED_MESSAGE)
                connection.settimeout(RECEIVE_TIMEOUT_S)
                # Остаток неполного кадра от старого соединения отбрасывается.
                try:
                    _receive_tcp_stream(connection, _new_parser(parser_factory), publisher, servo)
                finally:
                    if servo is not None:
                        servo.disconnect()
        LOGGER.info(TCP_RECONNECT_MESSAGE, TCP_RECONNECT_DELAY_S)
        time.sleep(TCP_RECONNECT_DELAY_S)
