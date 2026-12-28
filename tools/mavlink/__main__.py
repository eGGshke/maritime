"""Отдельный процесс, не зависящий от Gazebo и управляющего bridge.py."""

import argparse
from contextlib import ExitStack
import ipaddress
import logging
import socket

from . import (
    ARG_SOURCE_IP, ARG_SYSTEM_ID, ARG_TCP_HOST, ARG_TCP_PORT, ARG_UDP_HOST,
    ARG_UDP_PORT, ARG_WEB_HOST, ARG_WEB_PORT, CLI_DESCRIPTION, ENCODING,
    HELP_SOURCE_IP, HELP_SYSTEM_ID, HELP_TCP_HOST, HELP_TCP_PORT, HELP_UDP_HOST,
    HELP_UDP_PORT, INCOMPATIBLE_TRANSPORT, INVALID_PORT, INVALID_SYSTEM_ID,
    LOG_FORMAT, MAIN_MODULE, SERVER_NAME, TCP_HOST_REQUIRED, TCP_PORT,
    TCP_START_MESSAGE, UDP_HOST, UDP_PORT, UDP_START_MESSAGE, WEB_HOST, WEB_PORT,
)
from .bridge import TelemetryPublisher, receive_tcp, receive_udp

LOGGER = logging.getLogger(__name__)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=CLI_DESCRIPTION)
    parser.add_argument(ARG_UDP_HOST, help=HELP_UDP_HOST)
    parser.add_argument(ARG_UDP_PORT, type=int, help=HELP_UDP_PORT)
    parser.add_argument(ARG_TCP_HOST, help=HELP_TCP_HOST)
    parser.add_argument(ARG_TCP_PORT, type=int, help=HELP_TCP_PORT)
    parser.add_argument(ARG_SOURCE_IP, type=ipaddress.IPv4Address, help=HELP_SOURCE_IP)
    parser.add_argument(ARG_SYSTEM_ID, type=int, help=HELP_SYSTEM_ID)
    parser.add_argument(ARG_WEB_HOST, default=WEB_HOST)
    parser.add_argument(ARG_WEB_PORT, type=int, default=WEB_PORT)
    args = parser.parse_args(argv)
    if not all(1 <= port <= 65535 for port in (args.udp_port, args.tcp_port, args.web_port) if port is not None):
        parser.error(INVALID_PORT)
    if args.tcp_host is None and args.tcp_port is not None:
        parser.error(TCP_HOST_REQUIRED)
    if args.tcp_host is not None:
        if any(value is not None for value in (args.udp_host, args.udp_port, args.source_ip)):
            parser.error(INCOMPATIBLE_TRANSPORT)
        args.tcp_port = TCP_PORT if args.tcp_port is None else args.tcp_port
    else:
        args.udp_host = UDP_HOST if args.udp_host is None else args.udp_host
        args.udp_port = UDP_PORT if args.udp_port is None else args.udp_port
    if args.system_id is not None and not 1 <= args.system_id <= 255:
        parser.error(INVALID_SYSTEM_ID)
    return args


def main():
    args = parse_args()
    import foxglove
    from pymavlink.dialects.v20 import ardupilotmega

    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)
    with ExitStack() as resources:
        udp_socket = None
        if args.tcp_host is None:
            udp_socket = resources.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
            udp_socket.bind((args.udp_host, args.udp_port))
        server = foxglove.start_server(
            name=SERVER_NAME,
            host=args.web_host,
            port=args.web_port,
            supported_encodings=[ENCODING],
        )
        resources.callback(server.stop)
        publisher = TelemetryPublisher(foxglove.Channel, args.system_id)
        def parser_factory():
            return ardupilotmega.MAVLink(None)

        try:
            if args.tcp_host is not None:
                LOGGER.info(TCP_START_MESSAGE, args.tcp_host, args.tcp_port, args.web_host, args.web_port)
                receive_tcp(args.tcp_host, args.tcp_port, parser_factory, publisher)
            else:
                LOGGER.info(UDP_START_MESSAGE, args.udp_host, args.udp_port, args.web_host, args.web_port)
                source_ip = str(args.source_ip) if args.source_ip is not None else None
                receive_udp(udp_socket, parser_factory, publisher, source_ip)
        except KeyboardInterrupt:
            pass


if __name__ == MAIN_MODULE:
    main()
