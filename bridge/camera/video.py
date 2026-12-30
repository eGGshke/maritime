from dataclasses import dataclass
from io import BytesIO
import logging
from threading import Condition, Event, Thread
from time import monotonic, time_ns

from . import (
    AUTH_ERROR_MARKERS, AUTH_ERROR_NAMES, AV_LIBAV_LEVEL, AV_LOG_QUIET, FRAME_MAX_AGE_S, HEIGHT, IO_TIMEOUT_S, JPEG_CODEC,
    JPEG_QUALITY, JOIN_TIMEOUT_S, LOG_VIDEO_OFFLINE, RECONNECT_S, RGB_FORMAT, RTSP_OPTIONS, WIDTH,
)


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Frame:
    data: object
    stamp_ns: int
    received_at: float


class Latest:
    """Один элемент вместо очереди; потребитель никогда не догоняет историю кадров."""

    def __init__(self):
        self.condition = Condition()
        self.frame = None

    def put(self, frame):
        with self.condition:
            self.frame = frame
            self.condition.notify()

    def take(self, timeout=0):
        with self.condition:
            if self.frame is None and timeout:
                self.condition.wait(timeout)
            result, self.frame = self.frame, None
            return result if result is not None and monotonic() - result.received_at <= FRAME_MAX_AGE_S else None

    def clear(self):
        with self.condition:
            self.frame = None
            self.condition.notify_all()


def encode_jpeg(frame):
    with BytesIO() as output:
        frame.reformat(width=WIDTH, height=HEIGHT, format=RGB_FORMAT).to_image().save(output, format=JPEG_CODEC,
                                                                                     quality=JPEG_QUALITY)
        return output.getvalue()


def authorization_failure(error):
    # Проверяем тип и код в памяти; текст исключения может содержать URL с паролем.
    return type(error).__name__ in AUTH_ERROR_NAMES or any(marker in str(error).lower() for marker in AUTH_ERROR_MARKERS)


class VideoSource:
    def __init__(self, config, gate):
        self.config, self.gate = config, gate
        self.enabled, self.closed = Event(), Event()
        self.raw, self.jpeg = Latest(), Latest()
        self.reader = Thread(target=self._read, daemon=True)
        self.encoder = Thread(target=self._encode, daemon=True)

    def start(self):
        self.reader.start()
        self.encoder.start()

    def enable(self, enabled):
        if enabled:
            self.enabled.set()
        else:
            self.enabled.clear()
            self.raw.clear()
            self.jpeg.clear()

    def _running(self):
        return self.enabled.is_set() and not self.closed.is_set() and not self.gate.blocked.is_set()

    def _read(self):
        import av
        av.logging.set_level(AV_LOG_QUIET)
        set_libav_level = getattr(av.logging, AV_LIBAV_LEVEL, None)
        if set_libav_level is not None:
            set_libav_level(AV_LOG_QUIET)
        while not self.closed.is_set():
            if not self._running():
                self.closed.wait(RECONNECT_S)
                continue
            try:
                with av.open(self.config.rtsp_url(), options=RTSP_OPTIONS, timeout=IO_TIMEOUT_S) as stream:
                    for frame in stream.decode(video=0):
                        if not self._running():
                            break
                        self.raw.put(Frame(frame, time_ns(), monotonic()))
            except Exception as error:
                if authorization_failure(error):
                    self.gate.deny()
                elif self._running():
                    logger.warning(LOG_VIDEO_OFFLINE)
            finally:
                self.raw.clear()
                self.jpeg.clear()
            self.closed.wait(RECONNECT_S)

    def _encode(self):
        while not self.closed.is_set():
            raw = self.raw.take(RECONNECT_S)
            if raw is None or not self._running():
                continue
            try:
                data = encode_jpeg(raw.data)
                if self._running() and monotonic() - raw.received_at <= FRAME_MAX_AGE_S:
                    self.jpeg.put(Frame(data, raw.stamp_ns, raw.received_at))
            except Exception:
                logger.warning(LOG_VIDEO_OFFLINE)

    def take(self):
        return self.jpeg.take() if self._running() else None

    def close(self):
        self.closed.set()
        self.enable(False)
        self.reader.join(JOIN_TIMEOUT_S)
        self.encoder.join(JOIN_TIMEOUT_S)
