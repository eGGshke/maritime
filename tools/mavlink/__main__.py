"""Отдельный процесс, не зависящий от Gazebo и управляющего bridge.py."""

import argparse
import ipaddress
import logging
import socket

from . import (
    ARG_SOURCE_IP, ARG_SYSTEM_ID, ARG_UDP_HOST, ARG_UDP_PORT, ARG_WEB_HOST,
    ARG_WEB_PORT, CLI_DESCRIPTION, ENCODING, HELP_SOURCE_IP, HELP_SYSTEM_ID,
    INVALID_PORT, INVALID_SYSTEM_ID, LOG_FORMAT, MAIN_MODULE, SERVER_NAME,
    START_MESSAGE, UDP_HOST, UDP_PORT, WEB_HOST, WEB_PORT,
)
from .bridge import TelemetryPublisher, receive_udp

LOGGER = logging.getLogger(__name__)


def main():
    parser = argparse.ArgumentParser(description=CLI_DESCRIPTION)
    parser.add_argument(ARG_UDP_HOST, default=UDP_HOST)
    parser.add_argument(ARG_UDP_PORT, type=int, default=UDP_PORT)
    parser.add_argument(ARG_SOURCE_IP, type=ipaddress.IPv4Address, help=HELP_SOURCE_IP)
    parser.add_argument(ARG_SYSTEM_ID, type=int, help=HELP_SYSTEM_ID)
    parser.add_argument(ARG_WEB_HOST, default=WEB_HOST)
    parser.add_argument(ARG_WEB_PORT, type=int, default=WEB_PORT)
    args = parser.parse_args()
    if not all(1 <= port <= 65535 for port in (args.udp_port, args.web_port)):
        parser.error(INVALID_PORT)
    if args.system_id is not None and not 1 <= args.system_id <= 255:
        parser.error(INVALID_SYSTEM_ID)

    import foxglove
    from pymavlink.dialects.v20 import ardupilotmega

    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp_socket:
        udp_socket.bind((args.udp_host, args.udp_port))
        server = foxglove.start_server(
            name=SERVER_NAME,
            host=args.web_host,
            port=args.web_port,
            supported_encodings=[ENCODING],
        )
        publisher = TelemetryPublisher(foxglove.Channel, args.system_id)
        LOGGER.info(START_MESSAGE, args.udp_host, args.udp_port, args.web_host, args.web_port)
        try:
            receive_udp(
                udp_socket, lambda: ardupilotmega.MAVLink(None), publisher,
                str(args.source_ip) if args.source_ip is not None else None,
            )
        except KeyboardInterrupt:
            pass
        finally:
            server.stop()


if __name__ == MAIN_MODULE:
    main()
