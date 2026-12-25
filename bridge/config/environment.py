import math
import tomllib
from dataclasses import dataclass, fields
from pathlib import Path
from xml.etree.ElementTree import parse


from bridge.environment import (
    CURRENT, LIGHT, WAVES, WIND, EAST_FIELD, NORTH_FIELD, WIND_VERTICAL_MPS, CURRENT_VERTICAL_MPS)

from bridge.config import (
    CONFIG_FIELDS_ERROR, CONFIG_RANGE_ERROR, CONFIG_SECTIONS_ERROR,
    CONFIG_VALUE_ERROR, DIFFUSE_SCALE_MAX, DIFFUSE_SCALE_MIN,
    ENVIRONMENT_CONFIG_FIELDS, ENVIRONMENT_CONFIG_PATH,
    MAX_DIFFUSE_KEY, MAX_HEIGHT_KEY, MAX_MPS_KEY, MAX_PERIOD_KEY,
    MIN_DIFFUSE_KEY, MIN_HEIGHT_KEY, MIN_PERIOD_KEY, READ_BINARY_MODE,
    WIND_VECTOR_PATH, WIND_BASELINE_ERROR, WORLD_CONFIG_PATH,
    WAMV_MODEL_PATH, CURRENT_VECTOR_PATH, CURRENT_BASELINE_ERROR,
)


@dataclass(frozen=True, slots=True)
class EnvironmentLimits:
    wind_max_mps: float
    current_max_mps: float
    height_min_m: float
    height_max_m: float
    period_min_s: float
    period_max_s: float
    diffuse_min: float
    diffuse_max: float

    def __post_init__(self):
        for field in fields(self):
            value = getattr(self, field.name)

            if not finite_number(value):
                raise ValueError(CONFIG_VALUE_ERROR.format(field.name))

        if self.wind_max_mps < 0:
            raise ValueError(CONFIG_RANGE_ERROR.format(WIND))

        if self.current_max_mps < 0:
            raise ValueError(CONFIG_RANGE_ERROR.format(CURRENT))

        if not 0 <= self.height_min_m <= self.height_max_m:
            raise ValueError(CONFIG_RANGE_ERROR.format(WAVES))

        if not 0 < self.period_min_s <= self.period_max_s:
            raise ValueError(CONFIG_RANGE_ERROR.format(WAVES))

        if not DIFFUSE_SCALE_MIN <= self.diffuse_min <= self.diffuse_max <= DIFFUSE_SCALE_MAX:
            raise ValueError(CONFIG_RANGE_ERROR.format(LIGHT))

def finite_number(value):
    if type(value) not in (int, float):
        return False

    try:
        return math.isfinite(value)
    except OverflowError:
        return False

def load_environment_limits(path=ENVIRONMENT_CONFIG_PATH):
    with Path(path).open(READ_BINARY_MODE) as stream:
        config = tomllib.load(stream)

    if config.keys() != ENVIRONMENT_CONFIG_FIELDS.keys():
        raise ValueError(CONFIG_SECTIONS_ERROR)

    for section, expected_fields in ENVIRONMENT_CONFIG_FIELDS.items():
        values = config[section]

        if not isinstance(values, dict) or values.keys() != expected_fields:
            raise ValueError(CONFIG_FIELDS_ERROR.format(section))

    return EnvironmentLimits(
        wind_max_mps=config[WIND][MAX_MPS_KEY],
        current_max_mps=config[CURRENT][MAX_MPS_KEY],
        height_min_m=config[WAVES][MIN_HEIGHT_KEY],
        height_max_m=config[WAVES][MAX_HEIGHT_KEY],
        period_min_s=config[WAVES][MIN_PERIOD_KEY],
        period_max_s=config[WAVES][MAX_PERIOD_KEY],
        diffuse_min=config[LIGHT][MIN_DIFFUSE_KEY],
        diffuse_max=config[LIGHT][MAX_DIFFUSE_KEY],
    )

def _load_vector_baseline(path, vector_path, vertical_mps, error):
    raw = parse(path).findtext(vector_path)

    if not raw:
        raise ValueError(error)

    try:
        east, north, vertical = map(float, raw.split())
    except ValueError as exc:
        raise ValueError(error) from exc

    if not all(finite_number(value) for value in (east, north, vertical)):
        raise ValueError(error)

    if vertical != vertical_mps:
        raise ValueError(error)

    return {
        EAST_FIELD: east,
        NORTH_FIELD: north,
    }


def load_wind_baseline(path=WORLD_CONFIG_PATH):
    return _load_vector_baseline(path, WIND_VECTOR_PATH, WIND_VERTICAL_MPS, WIND_BASELINE_ERROR)


def load_current_baseline(path=WAMV_MODEL_PATH):
    return _load_vector_baseline(path, CURRENT_VECTOR_PATH, CURRENT_VERTICAL_MPS, CURRENT_BASELINE_ERROR)
