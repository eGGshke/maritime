"""Контракт телеметрии MAVLink и опционального управления сервоприводом."""

import math

TOPIC_PREFIX = "/mavlink/"
PACKET_TYPE = "mavpackettype"
SOURCE_SYSTEM = "source_system"
SOURCE_COMPONENT = "source_component"
BAD_PACKET = "BAD_DATA"
UNKNOWN_PREFIX = "UNKNOWN_"

SCHEMA_TITLE = "title"
SCHEMA_TYPE = "type"
SCHEMA_PROPERTIES = "properties"
SCHEMA_ITEMS = "items"
TYPE_OBJECT = "object"
TYPE_NUMBER = "number"
TYPE_STRING = "string"
TYPE_BOOLEAN = "boolean"
TYPE_ARRAY = "array"

UDP_HOST = "0.0.0.0"
UDP_PORT = 14553
TCP_PORT = 5760
WEB_HOST = "127.0.0.1"
WEB_PORT = 8767
RECEIVE_BYTES = 65535
RECEIVE_TIMEOUT_S = 0.5
TCP_CONNECT_TIMEOUT_S = 5.0
TCP_RECONNECT_DELAY_S = 2.0
SERVER_NAME = "Maritime MAVLink"
ENCODING = "json"

CLI_DESCRIPTION = "Приём MAVLink по TCP или UDP и публикация в Foxglove WebSocket."
ARG_UDP_HOST = "--udp-host"
ARG_UDP_PORT = "--udp-port"
ARG_TCP_HOST = "--tcp-host"
ARG_TCP_PORT = "--tcp-port"
ARG_SOURCE_IP = "--source-ip"
ARG_SYSTEM_ID = "--system-id"
ARG_SERVO = "--servo"
ARG_SERVO_PWM_RANGE = "--servo-pwm-range"
SERVO_METAVAR = ("CHANNEL", "PWM_A", "PWM_B")
SERVO_RANGE_METAVAR = ("MIN_US", "MAX_US")
HELP_SERVO = "Разрешить кнопки A/B для одного выхода. Требуется --system-id, для UDP также --source-ip."
HELP_SERVO_PWM_RANGE = "Допустимые PWM в мкс включительно (по умолчанию 1000 2000)."
SERVO_SOURCE_ID = 250
SERVO_CHANNELS = range(1, 17)
SERVO_PWM_DEFAULT_RANGE = (1000, 2000)
SERVO_PWM_MAX_US = 65535
SERVO_TARGET_ERROR = "Укажите --system-id автопилота (1–255, кроме 250 — ID моста)."
SERVO_SOURCE_ERROR = "Для управления по UDP укажите --source-ip маршрутизатора."
SERVO_LIMIT_ERROR = "Для --servo-pwm-range требуется 0 < MIN_US < MAX_US <= 65535."
SERVO_RANGE_ERROR = "Для --servo задайте выход 1–16 и два разных PWM в диапазоне %d–%d мкс."
SERVO_START = "Управление доступно всем клиентам WebSocket: система %d, SERVO%d, A=%d мкс, B=%d мкс (пределы %d–%d мкс)"
ARG_WEB_HOST = "--web-host"
ARG_WEB_PORT = "--web-port"
HELP_SOURCE_IP = "Принимать UDP только от указанного IPv4-адреса."
HELP_UDP_HOST = "Локальный адрес для приёма UDP (по умолчанию 0.0.0.0)."
HELP_UDP_PORT = "Локальный UDP-порт (по умолчанию 14553)."
HELP_TCP_HOST = "Адрес MAVLink Router; включает исходящее TCP-подключение."
HELP_TCP_PORT = "Порт MAVLink Router (по умолчанию 5760)."
HELP_SYSTEM_ID = "Публиковать только сообщения указанной MAVLink-системы."
INVALID_PORT = "Порт должен быть в диапазоне 1–65535."
INVALID_SYSTEM_ID = "Идентификатор системы должен быть в диапазоне 1–255."
TCP_HOST_REQUIRED = "--tcp-port требует --tcp-host."
INCOMPATIBLE_TRANSPORT = "TCP и UDP выбираются отдельно; --udp-host, --udp-port и --source-ip применяются только в UDP-режиме."
UDP_START_MESSAGE = "UDP %s:%d → Foxglove ws://%s:%d"
TCP_START_MESSAGE = "TCP %s:%d → Foxglove ws://%s:%d"
TCP_CONNECT_MESSAGE = "Подключение к MAVLink Router %s:%d"
TCP_CONNECTED_MESSAGE = "TCP-соединение с MAVLink Router установлено"
TCP_CONNECT_ERROR = "Не удалось подключиться к MAVLink Router: %s"
TCP_RECEIVE_ERROR = "TCP-соединение прервано: %s"
TCP_EOF_MESSAGE = "MAVLink Router закрыл TCP-соединение"
TCP_RECONNECT_MESSAGE = "Повторное подключение через %g с"
CHANNEL_MESSAGE = "Обнаружен топик %s"
LOG_FORMAT = "%(levelname)s: %(message)s"
MAIN_MODULE = "__main__"

HEARTBEAT = "HEARTBEAT"
HEARTBEAT_MAX_AGE_S = 3.0
SERVO_SERVICE = "/mavlink/servo/control"
SERVO_RESULT_TOPIC = "/mavlink/servo/result"
SERVO_TYPE = "ServoControl"
SERVO_REQUEST = "ServoRequest"
SERVO_REPLY = "ServoReply"
POSITION = "position"
POSITIONS = ("A", "B")
RESULT = "result"
CHANNEL = "channel"
PWM_US = "pwm_us"
DISABLED = "disabled"
INVALID = "invalid"
OFFLINE = "offline"
BUSY = "busy"
SENT = "sent"
UNKNOWN = "unknown"
SEND_ERROR = "Ошибка отправки команды сервопривода: %s"
JSON_SCHEMA = "jsonschema"
SERVO_REQUEST_SCHEMA = {
    "type": "object",
    "properties": {POSITION: {"type": "string", "enum": POSITIONS}},
    "required": [POSITION],
    "additionalProperties": False,
}
SERVO_REPLY_SCHEMA = {
    "type": "object",
    "properties": {
        POSITION: {"type": "string", "enum": POSITIONS},
        RESULT: {"type": "string", "enum": [DISABLED, INVALID, OFFLINE, BUSY, SENT, UNKNOWN]},
        CHANNEL: {"type": "integer"},
        PWM_US: {"type": "integer"},
    },
    "required": [RESULT],
    "additionalProperties": False,
}

MILLI = 0.001
CENTI = 0.01
GPS_DEG = 1e-7
RAD_TO_DEG = 180 / math.pi

# Исходные поля остаются без изменений; производные удобны для графиков.
# Последний элемент каждой записи — значения, обозначающие недоступные данные.
DERIVED_FIELDS = {
    "ATTITUDE": (
        ("roll", "roll_deg", RAD_TO_DEG, ()),
        ("pitch", "pitch_deg", RAD_TO_DEG, ()),
        ("yaw", "yaw_deg", RAD_TO_DEG, ()),
    ),
    "GLOBAL_POSITION_INT": (
        ("lat", "latitude_deg", GPS_DEG, ()),
        ("lon", "longitude_deg", GPS_DEG, ()),
        ("alt", "altitude_m", MILLI, ()),
        ("relative_alt", "relative_altitude_m", MILLI, ()),
        ("vx", "north_mps", CENTI, ()),
        ("vy", "east_mps", CENTI, ()),
        ("vz", "down_mps", CENTI, ()),
        ("hdg", "heading_deg", CENTI, (65535,)),
    ),
    "GPS_RAW_INT": (
        ("lat", "latitude_deg", GPS_DEG, ()),
        ("lon", "longitude_deg", GPS_DEG, ()),
        ("alt", "altitude_m", MILLI, ()),
        ("vel", "speed_mps", CENTI, (65535,)),
        ("cog", "course_deg", CENTI, (65535,)),
        ("eph", "hdop", CENTI, (65535,)),
        ("epv", "vdop", CENTI, (65535,)),
    ),
    "POWER_STATUS": (
        ("Vcc", "vcc_v", MILLI, ()),
        ("Vservo", "vservo_v", MILLI, ()),
    ),
    "SYS_STATUS": (
        ("load", "load_pct", 0.1, ()),
        ("voltage_battery", "battery_voltage_v", MILLI, (65535,)),
        ("current_battery", "battery_current_a", CENTI, (-1,)),
        ("battery_remaining", "battery_remaining_pct", 1, (-1,)),
    ),
}
