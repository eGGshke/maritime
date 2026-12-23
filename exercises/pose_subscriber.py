"""Печать координат WAM-V раз в секунду симуляции."""
import signal

from gz.transport13 import Node
from gz.msgs10.pose_v_pb2 import Pose_V

TOPIC = "/world/sydney_regatta/dynamic_pose/info"
NS_PER_SECOND = 1_000_000_000


class PosePrinter:
    def __init__(self):
        self.last_ns = None

    def on_pose(self, msg: Pose_V):
        stamp = msg.header.stamp
        now_ns = stamp.sec * NS_PER_SECOND + stamp.nsec

        # После сброса времени сразу покажем первую позу нового запуска.
        if self.last_ns is not None and 0 <= now_ns - self.last_ns < NS_PER_SECOND:
            return

        for pose in msg.pose:
            if pose.name == "wamv":
                p = pose.position
                print(
                    f"[{now_ns / NS_PER_SECOND:.3f} с] {pose.name} | "
                    f"X: {p.x:.3f} | Y: {p.y:.3f} | Z: {p.z:.3f} м",
                    flush=True,
                )
                self.last_ns = now_ns
                return


def main():
    node = Node()
    printer = PosePrinter()
    if node.subscribe(Pose_V, TOPIC, printer.on_pose) is False:
        raise SystemExit(f"Не удалось подписаться на {TOPIC}")

    try:
        while True:
            signal.pause()
    except KeyboardInterrupt:
        pass
    finally:
        node.unsubscribe(TOPIC)


if __name__ == "__main__":
    main()
