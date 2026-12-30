from dataclasses import dataclass, field
from ipaddress import IPv4Address
import os
from threading import Event
from urllib.parse import quote

from . import EMPTY, ENV_IP, ENV_PASSWORD, ENV_USER, HTTP_URL, RTSP_URL


@dataclass(frozen=True)
class CameraConfig:
    ip: str
    user: str = field(repr=False)
    password: str = field(repr=False)

    @classmethod
    def from_env(cls, env=None):
        env = os.environ if env is None else env
        ip, user, password = (env.get(key, EMPTY) for key in (ENV_IP, ENV_USER, ENV_PASSWORD))
        if not (ip and user and password):
            return None
        try:
            return cls(str(IPv4Address(ip)), user, password)
        except ValueError:
            return None

    def http_url(self, endpoint):
        return HTTP_URL.format(self.ip, endpoint)

    def rtsp_url(self):
        return RTSP_URL.format(quote(self.user, safe=EMPTY), quote(self.password, safe=EMPTY), self.ip)


class AuthGate:
    """Окончательный отказ одного протокола блокирует новые попытки обоих."""

    def __init__(self):
        self.blocked = Event()

    def deny(self):
        self.blocked.set()
