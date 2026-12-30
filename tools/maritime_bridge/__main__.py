"""Запускает локальный WebSocket-мост."""

import argparse
import asyncio
import logging

from . import (
    ARG_MAVLINK_URL, ARG_PORT, ARG_ROS2_URL, CLI_DESCRIPTION, HOST, INVALID_PORT, LOG_FORMAT, MAIN_MODULE,
    MAVLINK, MAVLINK_URL, PORT, ROS2, ROS2_URL, START_MESSAGE,
)
from .server import start_server


async def run(args):
    server = await start_server({ROS2: args.ros2_url, MAVLINK: args.mavlink_url}, args.port)
    logging.info(START_MESSAGE, HOST, args.port)
    async with server:
        await server.serve_forever()


def main():
    parser = argparse.ArgumentParser(description=CLI_DESCRIPTION)
    parser.add_argument(ARG_PORT, type=int, default=PORT)
    parser.add_argument(ARG_ROS2_URL, default=ROS2_URL)
    parser.add_argument(ARG_MAVLINK_URL, default=MAVLINK_URL)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error(INVALID_PORT)
    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)
    try:
        asyncio.run(run(args))
    except KeyboardInterrupt:
        pass


if __name__ == MAIN_MODULE:
    main()
