"""Сопоставление пробных звеньев, фиксированных сочленений и координат SDF/URDF."""

import sys
from pathlib import Path
from xml.etree.ElementTree import parse

from check_results import capture, successful, write_results

BASE = "base_link"
MODEL = "wamv"
SDF = "model.sdf"
URDF = "robot.urdf"
ROOT_MODEL = "model"
ROBOT = "robot"
LINK, JOINT, POSE, ORIGIN = "link", "joint", "pose", "origin"
NAME, TYPE, FIXED = "name", "type", "fixed"
PARENT, CHILD = "parent", "child"
RELATIVE_TO, XYZ, RPY = "relative_to", "xyz", "rpy"
MERGE, URI, TRUE = "merge", "uri", "true"
MODEL_URI = "model://wam-v"
INCLUDE = "include"
PNP = "pnp_link"
VARIANTS = ("pnp_true", "pnp_false")
EXPECTED = {"rudder_shaft_link": (-2.0, 0.0, 0.3, 0.0, 0.0, 0.0),
            "radar_link": (0.8, 0.0, 1.5, 0.0, 0.0, 0.0),
            PNP: (0.0, 0.5, 1.4, 0.0, 0.0, 0.0)}
JOINT_SUFFIX = "_joint"
MODELS_CHECK, PNP_CHECK = "models", "pnp"
REPORT = "models.json"
BAD_MODEL = "Неверное имя модели или отсутствует штатное включение WAM-V"
BAD_LINKS = "Неверный набор пробных звеньев"
BAD_JOINT = "Неверное фиксированное сочленение"
BAD_POSE = "Несовпадение координат креплений"


def expected_mounts(variant):
    return {name: pose for name, pose in EXPECTED.items() if variant == VARIANTS[0] or name != PNP}


def check_variant(directory, variant):
    expected = expected_mounts(variant)
    sdf = parse(directory / variant / SDF).getroot().find(ROOT_MODEL)
    urdf = parse(directory / variant / URDF).getroot()
    assert sdf is not None and sdf.get(NAME) == MODEL and urdf.tag == ROBOT and urdf.get(NAME) == MODEL, BAD_MODEL
    includes = sdf.findall(INCLUDE)
    assert len(includes) == 1 and includes[0].get(MERGE) == TRUE and includes[0].findtext(URI) == MODEL_URI, BAD_MODEL
    sdf_links = {link.get(NAME): link for link in sdf.findall(LINK)}
    urdf_links = {link.get(NAME): link for link in urdf.findall(LINK)}
    assert set(sdf_links) == set(expected) and set(urdf_links) == {BASE, *expected}, BAD_LINKS
    sdf_joints = {joint.get(NAME): joint for joint in sdf.findall(JOINT)}
    urdf_joints = {joint.get(NAME): joint for joint in urdf.findall(JOINT)}
    expected_joints = {name + JOINT_SUFFIX for name in expected}
    assert set(sdf_joints) == set(urdf_joints) == expected_joints, BAD_JOINT
    for name, coordinates in expected.items():
        sj, uj = sdf_joints[name + JOINT_SUFFIX], urdf_joints[name + JOINT_SUFFIX]
        assert sj.get(TYPE) == uj.get(TYPE) == FIXED, (BAD_JOINT, name)
        assert sj.findtext(PARENT) == uj.find(PARENT).get(LINK) == BASE, (BAD_JOINT, name)
        assert sj.findtext(CHILD) == uj.find(CHILD).get(LINK) == name, (BAD_JOINT, name)
        sp, up = sdf_links[name].find(POSE), uj.find(ORIGIN)
        assert sp.get(RELATIVE_TO) == BASE, (BAD_POSE, name)
        actual_sdf = tuple(map(float, sp.text.split()))
        actual_urdf = tuple(map(float, up.get(XYZ).split() + up.get(RPY).split()))
        assert actual_sdf == actual_urdf == coordinates, (BAD_POSE, name, actual_sdf, actual_urdf)
    return expected


def main(directory):
    results = {}
    capture(results, MODELS_CHECK, lambda: check_variant(directory, VARIANTS[0]))
    capture(results, PNP_CHECK, lambda: {variant: check_variant(directory, variant) for variant in VARIANTS})
    write_results(directory / REPORT, results)
    return successful(results)


if __name__ == "__main__":
    sys.exit(0 if main(Path(sys.argv[1])) else 1)
