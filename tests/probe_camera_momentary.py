"""Ручная проверка автоостановки ISAPI на стенде. Не запускается unittest."""

import argparse
from time import sleep

from bridge.camera.config import AuthGate, CameraConfig
from bridge.camera.isapi import CameraError, ISAPIClient


AXES = ("pan", "tilt")
PULSE_MS = 450
SPEED = 10
SPEED_RANGE = range(5, 21)
MARGIN = 100
TOLERANCE = 2
SETTLE_S = 0.6
SAMPLE_INTERVAL_S = 0.25
SAMPLES = 4


def verify(client, axis, speed, direction):
    caps = client.capabilities()
    print("ranges:", caps.ranges, "stop:", caps.stop_supported, "momentary not disabled:", caps.momentary_supported)
    if not caps.stop_supported or not caps.momentary_supported:
        return False
    print("position:", client.status().values())
    if axis is None:
        return True
    index = AXES.index(axis)
    client.stop()
    sleep(SETTLE_S)
    before = client.status()
    lower, upper = caps.ranges[index]
    if not lower + MARGIN <= before.values()[index] <= upper - MARGIN:
        print("Переместите камеру ручным управлением подальше от границы оси и остановите сервис camera.")
        return False
    speeds = [0, 0]
    speeds[index] = direction * speed
    samples = []
    try:
        client.momentary(*speeds, PULSE_MS)
        # Не отправляем stop до серии измерений: проверяется именно таймер устройства.
        sleep(SETTLE_S)
        for _ in range(SAMPLES):
            samples.append(client.status())
            print("status after pulse:", samples[-1].values())
            sleep(SAMPLE_INTERVAL_S)
    finally:
        client.stop()
    movement = samples[-1].values()[index] - before.values()[index]
    stable = all(max(sample.values()[i] for sample in samples) - min(sample.values()[i] for sample in samples)
                 <= TOLERANCE for i in range(3))
    isolated = all(abs(sample.values()[i] - before.values()[i]) <= TOLERANCE
                   for sample in samples for i in range(3) if i != index)
    passed = stable and isolated and abs(movement) > TOLERANCE
    print("delta in native units:", movement, "stable:", stable, "isolated:", isolated)
    if passed:
        print("ISAPI sign relative to status:", 1 if movement * direction > 0 else -1)
    return passed


def main():
    parser = argparse.ArgumentParser(description="Стенд: сначала остановить head_tracking и camera, обеспечить доступ к аварийной остановке.")
    parser.add_argument("--axis", choices=AXES, help="Без оси только чтение; с осью — одно короткое движение.")
    parser.add_argument("--speed", type=int, choices=SPEED_RANGE, default=SPEED)
    parser.add_argument("--direction", type=int, choices=(-1, 1), default=1)
    args = parser.parse_args()
    config = CameraConfig.from_env()
    if config is None:
        print("Проверьте локальный .env камеры.")
        return 1
    client = ISAPIClient(config, AuthGate())
    try:
        passed = verify(client, args.axis, args.speed, args.direction)
        print("PASS" if passed else "FAIL; не включайте continuous.")
        return 0 if passed else 1
    except CameraError:
        print("ISAPI не подтвердил операцию; не включайте continuous.")
        return 1
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())
