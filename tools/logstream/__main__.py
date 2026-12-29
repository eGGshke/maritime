"""Запуск TCP-журнала как отдельного процесса стенда."""

import argparse
import logging

from . import (
    ARG_DIRECTORY, ARG_HOST, ARG_PORT, CLI_DESCRIPTION, DIRECTORY_DEFAULT, HOST_DEFAULT,
    INVALID_PORT, LOG_FORMAT, MAIN_MODULE, PORT_DEFAULT, START_MESSAGE,
)
from .server import LogServer


def main():
    parser = argparse.ArgumentParser(description=CLI_DESCRIPTION)
    parser.add_argument(ARG_HOST, default=HOST_DEFAULT)
    parser.add_argument(ARG_PORT, type=int, default=PORT_DEFAULT)
    parser.add_argument(ARG_DIRECTORY, default=DIRECTORY_DEFAULT)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error(INVALID_PORT)

    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)
    with LogServer((args.host, args.port), args.directory) as server:
        logging.info(START_MESSAGE, args.host, args.port)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == MAIN_MODULE:
    main()
