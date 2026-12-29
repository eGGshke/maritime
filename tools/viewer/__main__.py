import argparse

from tools.viewer import NO_OPEN_ARGUMENT, PORT_ARGUMENT
from tools.viewer.launch import show_connection


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(PORT_ARGUMENT, type=int)
    parser.add_argument(NO_OPEN_ARGUMENT, action="store_true")
    args = parser.parse_args()
    show_connection(args.port, auto_open=not args.no_open)


if __name__ == "__main__":
    main()
