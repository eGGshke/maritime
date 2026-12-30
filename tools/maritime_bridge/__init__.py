"""Константы объединённого WebSocket-моста Maritime."""

import struct

HOST = "127.0.0.1"
PORT = 8768
ROS2 = "ros2"
MAVLINK = "mavlink"
SERVER_NAME = "Maritime · MAVLink / ROS 2"
ROS2_URL = "ws://127.0.0.1:8765"
MAVLINK_URL = "ws://127.0.0.1:8767"
ARG_PORT = "--port"
ARG_ROS2_URL = "--ros2-url"
ARG_MAVLINK_URL = "--mavlink-url"
CLI_DESCRIPTION = "Maritime: MAVLink and ROS 2 WebSocket multiplexer"
MAIN_MODULE = "__main__"
INVALID_PORT = "Port must be between 1 and 65535"
LOG_FORMAT = "%(levelname)s: %(message)s"
START_MESSAGE = "Maritime bridge on %s:%s"
SOURCE_ERROR = "%s: %s"

PROTOCOLS = ("foxglove.sdk.v1", "foxglove.websocket.v1")
ENCODINGS = ("json", "cdr")
MAVLINK_PREFIX = "/mavlink/"
CAMERA_IMAGE_TOPIC = "/bekt/camera/image_raw/compressed"
CAMERA_CONTROL_SERVICE = "/bekt/camera/control"
ALLOWED_SERVICES = {
    ROS2: frozenset(("/mavros/cmd/command", "/mavros/cmd/arming", "/maritime/actuators/control", CAMERA_CONTROL_SERVICE)),
    MAVLINK: frozenset(("/mavlink/servo/control",)),
}

OP = "op"
ID = "id"
NAME = "name"
TOPIC = "topic"
CAPABILITIES = "capabilities"
SUPPORTED_ENCODINGS = "supportedEncodings"
CHANNELS = "channels"
SERVICES = "services"
CHANNEL_ID = "channelId"
SERVICE_ID = "serviceId"
CALL_ID = "callId"
CHANNEL_IDS = "channelIds"
SERVICE_IDS = "serviceIds"
SUBSCRIPTIONS = "subscriptions"
SUBSCRIPTION_IDS = "subscriptionIds"
MESSAGE = "message"
LEVEL = "level"
STATUS_IDS = "statusIds"
SERVER_INFO = "serverInfo"
ADVERTISE = "advertise"
UNADVERTISE = "unadvertise"
ADVERTISE_SERVICES = "advertiseServices"
UNADVERTISE_SERVICES = "unadvertiseServices"
SUBSCRIBE = "subscribe"
UNSUBSCRIBE = "unsubscribe"
SERVICE_FAILURE = "serviceCallFailure"
STATUS = "status"
REMOVE_STATUS = "removeStatus"

MESSAGE_DATA = 1
SERVICE_REQUEST = 2
SERVICE_RESPONSE = 3
MESSAGE_HEADER = struct.Struct("<BIQ")
SERVICE_HEADER = struct.Struct("<BIII")
UINT32_MAX = (1 << 32) - 1
SERIAL_START = 1
MAX_PENDING = 64
CALL_TIMEOUT_S = 60
TICK_S = 1
RECONNECT_S = 1
OPEN_TIMEOUT_S = 3
CLOSE_TIMEOUT_S = 1
SEND_TIMEOUT_S = 5
MAX_FRAME_BYTES = 32 * 1024 * 1024
QUEUE_SIZE = 64
VIDEO_MAX_AGE_S = 1.0

WARNING_LEVEL = 1
ERROR_LEVEL = 2
SOURCE_STATUS = "maritime/source/{}"
UPSTREAM_STATUS = "maritime/{}/{}"
SOURCE_OFFLINE = "{}: источник недоступен"
SOURCE_LOST = "{}: связь потеряна, результат команды неизвестен; автоматического повтора нет"
SERVICE_REMOVED = "Сервис исчез; результат команды неизвестен"
UNKNOWN_SERVICE = "Сервис недоступен"
UNKNOWN_CHANNEL = "Канал недоступен"
DUPLICATE_SUBSCRIPTION = "ID подписки уже используется"
DUPLICATE_CALL = "ID запроса уже используется; повтор не отправлен"
TOO_MANY_CALLS = "Слишком много незавершённых запросов"
INVALID_FRAME = "Некорректный кадр WebSocket"
INVALID_ENCODING = "Неподдерживаемая кодировка запроса"
UNSUPPORTED_OPERATION = "Операция не поддерживается объединённым мостом"
RESPONSE_TIMEOUT = "Ответ не получен; результат команды неизвестен"
