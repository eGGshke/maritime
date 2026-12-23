"""Занятие 4. Topic и Service на отдельном сервере Sydney Regatta."""
import argparse
import math
import os
import subprocess
import time
import uuid

from gz.msgs10.boolean_pb2 import Boolean
from gz.msgs10.int32_pb2 import Int32
from gz.msgs10.pose_v_pb2 import Pose_V
from gz.msgs10.world_control_pb2 import WorldControl
from gz.msgs10.world_stats_pb2 import WorldStatistics
from queue import Empty, SimpleQueue

KEYS = "/model/wamv/keyboard"
WORLD = "/world/sydney_regatta"


def make_step_request(count: int) -> WorldControl:
    return WorldControl(
        pause=True,
        multi_step=count
    )


def forward(keys):
    """Topic. Наш WamvDrive ждёт повтор команды W каждые 50 мс."""
    try:
        for _ in range(40):
            if keys.publish(Int32(data=1)) is False:
                raise RuntimeError("Не удалось опубликовать W")
            time.sleep(0.05)
    finally:
        if keys.publish(Int32(data=0)) is False:
            raise RuntimeError("Не удалось отправить сброс тяги")


def control(node, command):
    """Service. Проверяем и результат вызова, и ответ обработчика."""
    ok, reply = node.request(WORLD + "/control", command, WorldControl, Boolean, 3000)
    if not ok:
        raise RuntimeError("Вызов /control не удался. Проверь состояние мира до повтора.")
    if not reply.data:
        raise RuntimeError("Сервер отклонил команду")
    action = f"pause={command.pause}"
    if command.multi_step:
        action += f", multi_step={command.multi_step}"
    print(f"Service  {action} → ok={ok}, data={reply.data}")


def experiment(node, step_request=None):
    stats = SimpleQueue()
    poses = SimpleQueue()

    def on_pose(msg):
        for pose in msg.pose:
            if pose.name == "wamv":
                p = pose.position
                poses.put((time.monotonic(), (p.x, p.y)))
                break

    def on_stats(msg):
        stats.put((time.monotonic(), msg))

    if node.subscribe(Pose_V, WORLD + "/dynamic_pose/info", on_pose) is False:
        raise RuntimeError("Не удалось подписаться на координаты")
    if node.subscribe(WorldStatistics, WORLD + "/stats", on_stats) is False:
        raise RuntimeError("Не удалось подписаться на статистику")
    keys = node.advertise(KEYS, Int32)
    fresh(stats, lambda s: not s.paused and s.iterations > 0, timeout=15)
    deadline = time.monotonic() + 5
    while not keys.has_connections():
        if time.monotonic() >= deadline:
            raise TimeoutError("Нет подписчика WamvDrive. Проверь build/libWamvDrive.dylib")
        time.sleep(0.05)

    start = fresh(poses)
    forward(keys)
    distance = math.dist(start, fresh(poses))
    print(f"Topic    W около 2 с, затем сброс. Смещение XY {distance:.3f} м")

    control(node, WorldControl(pause=True))
    before = fresh(stats, lambda s: s.paused)
    after = fresh(stats, lambda s: s.paused)
    show_stats(before, after)
    if after.iterations != before.iterations or after.sim_time != before.sim_time:
        raise RuntimeError("На паузе изменились счётчики")

    if step_request is not None:
        control(node, step_request)
        target = before.iterations + step_request.multi_step
        after = fresh(stats, lambda s: s.paused and s.iterations >= target)
        show_stats(before, after)
        if after.iterations - before.iterations != 125 or ns(after) - ns(before) != 500_000_000:
            raise RuntimeError("Ожидалось ровно 125 шагов и 0,500 с")

    control(node, WorldControl(pause=False))
    running = fresh(stats, lambda s: not s.paused and s.iterations > after.iterations)
    show_stats(after, running)
    if distance < 0.1:
        raise RuntimeError("Смещение меньше 10 см. Проверь команды винтам и их обороты.")


def fresh(inbox, matches=lambda msg: True, timeout=4):
    """Отбрасываем накопленные сообщения. Часы компьютера идут даже на паузе."""
    start = time.monotonic()
    deadline = start + timeout
    while time.monotonic() < deadline:
        try:
            received, msg = inbox.get(timeout=max(0, deadline - time.monotonic()))
        except Empty:
            break
        if received >= start and matches(msg):
            return msg
    raise TimeoutError("Нет ожидаемой телеметрии Gazebo")


def ns(stats):
    return stats.sim_time.sec * 1_000_000_000 + stats.sim_time.nsec


def show_stats(first, last):
    print(f"Stats    paused={last.paused}  шагов +{last.iterations - first.iterations}"
          f"  время +{(ns(last) - ns(first)) / 1e9:.3f} с")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--practice", action="store_true", help="проверить свои 125 шагов")
    args = parser.parse_args()

    step_request = make_step_request(125) if args.practice else None
    if args.practice and (
            not isinstance(step_request, WorldControl)
            or not step_request.pause or step_request.multi_step != 125
    ):
        raise ValueError("Нужен WorldControl на 125 шагов с сохранением паузы")

    if not os.environ.get("WORLD"):
        raise SystemExit("Выполни source env.sh из папки develop/maritime")

    # Отдельный раздел для сервера и клиента. Рабочий катер не получает команды.
    os.environ["GZ_PARTITION"] = "lesson4_" + uuid.uuid4().hex
    from gz.transport13 import Node

    server = subprocess.Popen([
        "gz", "sim", "-s", "-r", "-v", "1",
        "--render-engine-api-backend", "metal", os.environ["WORLD"],
    ])
    try:
        experiment(Node(), step_request)
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        raise SystemExit(130)
    except (RuntimeError, ValueError, TimeoutError) as error:
        raise SystemExit(str(error))
