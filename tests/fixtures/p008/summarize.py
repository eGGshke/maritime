"""Сводная таблица приёмки P008 по фактическим результатам текущего запуска."""

import json
import sys
from pathlib import Path

from check_results import ERROR, FAILED, MISSING, NOT_CHECKED, OBSERVED, PASSED, STATUS

REPORTS = ("models.json", "ros.json", "simulation.json")
REPORT = "results.md"
ROWS = (
    ("Xacro", ("models", "gazebo", "urdf_on")),
    ("Руль", ("rudder",)),
    ("Плавучесть", ("buoyancy",)),
    ("PnP", ("pnp", "urdf_on", "urdf_off")),
    ("РЛС", ("radar", "urdf_on")),
    ("Среда", ("environment",)),
    ("Цель и отметка", ("target",)),
)
STEPS = {"models": "models", "pnp": "models", "urdf_on": "ros", "urdf_off": "ros", "radar": "ros", "target": "ros",
         "gazebo": "simulation", "buoyancy": "simulation", "environment": "simulation", "rudder": "rudder"}
DEPENDENCIES = {"models": ("generation", "build_ros2"), "ros": ("generation", "build_ros2"),
                "simulation": ("build_simulator", "generation", "build_ros2"), "rudder": ()}
RUDDER_OBSERVED = "−1,75; 0; +1,75 оборота, полный ход 3,5 оборота"
RUDDER_FAIL = "FAIL: test_shaft_travel_through_neutral"
TAIL_LINES = 4
HEADER = "# P008 — результаты\n\n| Проверка | Что наблюдали | Статус |\n| --- | --- | --- |"
PUBLISH_ERRORS = "Ошибки или блокеры: "


def log_tail(directory, step):
    path = directory / (step + ".log")
    return " ".join(path.read_text(errors="replace").splitlines()[-TAIL_LINES:]) if path.is_file() else MISSING


def missing(directory, name):
    step = STEPS[name]
    for candidate in (step, *DEPENDENCIES[step]):
        path = directory / (candidate + ".status")
        if path.is_file() and path.read_text().strip() != "0":
            return {STATUS: NOT_CHECKED, ERROR: candidate + ": " + log_tail(directory, candidate)}
    return {STATUS: NOT_CHECKED, ERROR: MISSING}


def read_results(directory):
    results = {}
    for filename in REPORTS:
        path = directory / filename
        if path.is_file():
            results.update(json.loads(path.read_text()))
    rudder = directory / "rudder.status"
    if rudder.is_file() and rudder.read_text().strip() == "0":
        results["rudder"] = {STATUS: PASSED, OBSERVED: RUDDER_OBSERVED}
    elif rudder.is_file() and RUDDER_FAIL in (directory / "rudder.log").read_text(errors="replace"):
        results["rudder"] = {STATUS: FAILED, ERROR: log_tail(directory, "rudder")}
    return results


def observation(name, row):
    if row[STATUS] != PASSED:
        return row.get(ERROR, MISSING)
    data = row.get(OBSERVED)
    if name in ("models", "urdf_on", "urdf_off"):
        return ", ".join(data)
    if name == "pnp":
        return "; ".join(variant + ": " + ", ".join(links) for variant, links in data.items())
    if name == "gazebo":
        return "звенья Gazebo: " + ", ".join(data)
    if name == "buoyancy":
        return (f"{data['duration_s']:.2f} с; Z={data['min_z_m']:.3f}…{data['max_z_m']:.3f} м; "
                f"крен/дифферент ≤{max(data['max_abs_roll_deg'], data['max_abs_pitch_deg']):.2f}°; "
                f"Surface: {data['surface_acks']}")
    if name == "environment":
        return "; ".join(f"{action}: " + ", ".join(f"{hull} v{ack['version']}, H={ack['height_m']:.3f} м"
                                                      for hull, ack in data[action].items()) for action in ("set", "reset"))
    if name == "target":
        return f"до удаления: {data['before']}; после: {data['after']}"
    return str(data)


def main(directory):
    results = read_results(directory)
    lines = [HEADER]
    all_passed = True
    for title, keys in ROWS:
        records = [(key, results.get(key) or missing(directory, key)) for key in keys]
        states = {row[STATUS] for _, row in records}
        status = FAILED if FAILED in states else NOT_CHECKED if NOT_CHECKED in states else PASSED
        details = "; ".join(key + ": " + observation(key, row) for key, row in records)
        details = details.replace("|", "\\|").replace("\n", " ")
        lines.append(f"| {title} | {details} | {status} |")
        all_passed &= status == PASSED
    report = "\n".join(lines) + "\n"
    (directory / REPORT).write_text(report)
    print(report)
    print(directory / REPORT)
    return all_passed


if __name__ == "__main__":
    sys.exit(0 if main(Path(sys.argv[1])) else 1)
