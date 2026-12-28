"""Контракт пассивного MAVLink → Foxglove моста."""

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
WEB_HOST = "127.0.0.1"
WEB_PORT = 8767
RECEIVE_BYTES = 65535
RECEIVE_TIMEOUT_S = 0.5
SERVER_NAME = "Maritime MAVLink"
ENCODING = "json"

CLI_DESCRIPTION = "Пассивный приём MAVLink UDP и публикация в Foxglove WebSocket."
ARG_UDP_HOST = "--udp-host"
ARG_UDP_PORT = "--udp-port"
ARG_SOURCE_IP = "--source-ip"
ARG_SYSTEM_ID = "--system-id"
ARG_WEB_HOST = "--web-host"
ARG_WEB_PORT = "--web-port"
HELP_SOURCE_IP = "Принимать UDP только от указанного IPv4-адреса."
HELP_SYSTEM_ID = "Публиковать только сообщения указанной MAVLink-системы."
INVALID_PORT = "Порт должен быть в диапазоне 1–65535."
INVALID_SYSTEM_ID = "Идентификатор системы должен быть в диапазоне 1–255."
START_MESSAGE = "UDP %s:%d → Foxglove ws://%s:%d"
CHANNEL_MESSAGE = "Обнаружен топик %s"
LOG_FORMAT = "%(levelname)s: %(message)s"
MAIN_MODULE = "__main__"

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
