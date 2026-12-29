"""Настройки запуска P008 с записью для Jetson."""

LAN_HOST_ENV = "P008_LAN_HOST"
LOG_PORT_ENV = "P008_LOG_PORT"
OBSERVER_PORT_ENV = "P008_TELEMETRY_PORT"
LOG_PORT = 15760
OBSERVER_PORT = 15761
MAX_PORT = 65535
PORT_ERROR = "Укажите три разных TCP-порта от 1 до 65535."
LOG_ADDRESS = "Журналы P008 · TCP {}:{}"
OBSERVATION = "Телеметрия P008 · ws://{}:{} (только чтение)"
PROTOCOL = "foxglove.sdk.v1"
CAPABILITIES = "capabilities"
SERVICES, PUBLISH = "services", "clientPublish"
WRITABLE = "Этот адрес предоставляет управление или публикацию. Подключитесь к порту наблюдения."
NO_RECORDING = "Журнал MCAP не активен или есть потери. См. /sim/recording/state."

ARCHIVE_DESCRIPTION = "Архив завершённого прогона P008 с проверкой MCAP и выгрузкой событий."
FOLDERS_ARG = "folders"
RUN_GLOB = "p008_manual_*"
RECORDINGS = "recordings"
MATCH_ALL = "*"
DIRECTORY = "directory"
MCAP_GLOB = "*.mcap"
ZIP_SUFFIX = ".zip"
JSONL_SUFFIX = ".jsonl"
ARCHIVE_MODE = "w"
TEXT_ENCODING = "utf-8"
LINE_END = "\n"
JSON_SEPARATORS = (",", ":")
INDENT = 2
FILE_TYPES = {".log", ".mcap", ".sdf", ".urdf", ".json", ".xacro", ".toml"}
ARCHIVE_EXISTS = "Архив уже существует: {}"
NOT_RUN = "Не найден каталог сеанса P008: {}"
ARCHIVE_MESSAGE = "Архив: {}"
INCOMPLETE_MESSAGE = "Нет полной записи MCAP. Диагностика сохранена, проверьте episodes.json."
NO_FILES = "no_mcap"
FILE_CHANGED = "Файл изменился в процессе упаковки: {}"
MAIN = "__main__"

STREAM_DESCRIPTION = "Поток журнала Foxglove в JSON Lines для Jetson."
URL_ARG = "url"
EVENT_GAP = "В сеансе {} ожидался seq={}, получен seq={}. Сверьте данные с архивом."
STREAM_FAILED = "Соединение с мостом прервано ({})"
STREAM_TIMEOUT_S = 10
RETRY_S = 2
OP = "op"
SERVER_INFO = "serverInfo"
ADVERTISE = "advertise"
CHANNELS = "channels"
CHANNEL_ID = "channelId"
ID = "id"
SUBSCRIBE = "subscribe"
SUBSCRIPTIONS = "subscriptions"
SUBSCRIPTION_ID = 1
MESSAGE_DATA = 1
MESSAGE_HEADER = "<BIQ"
BAD_SERVER = "Не получена информация о сервере Foxglove."
