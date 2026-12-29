"""Формирует адрес источника и открывает выбранный клиент только на macOS."""

import os
import subprocess
import sys
from urllib.parse import urlencode

from tools.viewer import (
    CLIENT_ENV, CLIENTS, CONNECTION, DARWIN, DATA_SOURCE, DATA_SOURCE_KEY, DATA_URL_KEY, DEFAULT_WEB_PORT,
    DESKTOP_HINT, DESKTOP_URL, FOXGLOVE, INVALID_CLIENT, LAYOUT_HINT, LICHTBLICK, LOOPBACK, NONE, OPEN_COMMAND,
    OPEN_ERROR, WEB, WEB_HINT, WEB_HOST_ENV, WEB_PORT_ENV, WEB_URL, WILDCARD, WS_URL,
)


def show_connection(port, *, auto_open=True):
    client = os.environ.get(CLIENT_ENV) or FOXGLOVE
    if client not in CLIENTS:
        raise ValueError(INVALID_CLIENT.format(client))
    source = WS_URL.format(LOOPBACK, port)
    print(CONNECTION.format(source), flush=True)
    if client == NONE:
        return

    # Адрес относится к браузеру оператора, а не к сети веб-контейнера.
    query = urlencode({DATA_SOURCE_KEY: DATA_SOURCE, DATA_URL_KEY: source})
    if client == WEB:
        host = os.environ.get(WEB_HOST_ENV) or LOOPBACK
        host = LOOPBACK if host == WILDCARD else host
        web_port = os.environ.get(WEB_PORT_ENV) or DEFAULT_WEB_PORT
        url = WEB_URL.format(host, web_port, query)
        print(WEB_HINT.format(url), LAYOUT_HINT.format(LICHTBLICK), flush=True)
    else:
        url = DESKTOP_URL.format(client, query)
        print(DESKTOP_HINT.format(client.capitalize(), url), LAYOUT_HINT.format(client), flush=True)
    if auto_open and sys.platform == DARWIN:
        try:
            if subprocess.run((OPEN_COMMAND, url), check=False).returncode:
                print(OPEN_ERROR, flush=True)
        except OSError:
            print(OPEN_ERROR, flush=True)
