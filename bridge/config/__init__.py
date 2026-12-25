from pathlib import Path

from bridge.environment import CURRENT, LIGHT, WAVES, WIND

ENVIRONMENT_CONFIG_PATH = Path(__file__).with_name("environment.toml")
READ_BINARY_MODE = "rb"

MAX_MPS_KEY = "max_mps"

MIN_HEIGHT_KEY = "min_height_m"
MAX_HEIGHT_KEY = "max_height_m"
MIN_PERIOD_KEY = "min_period_s"
MAX_PERIOD_KEY = "max_period_s"

MIN_DIFFUSE_KEY = "min_diffuse_scale"
MAX_DIFFUSE_KEY = "max_diffuse_scale"

DIFFUSE_SCALE_MIN = 0.0
DIFFUSE_SCALE_MAX = 1.0

ENVIRONMENT_CONFIG_FIELDS = {
    WIND: {MAX_MPS_KEY},
    CURRENT: {MAX_MPS_KEY},
    WAVES: {MIN_HEIGHT_KEY, MAX_HEIGHT_KEY, MIN_PERIOD_KEY, MAX_PERIOD_KEY},
    LIGHT: {MIN_DIFFUSE_KEY, MAX_DIFFUSE_KEY},
}

WORLD_ENV = "WORLD"
WORLD_CONFIG_PATH = Path(__file__).resolve().parents[2] / "sim/worlds/sydney_regatta.sdf"

WIND_VECTOR_PATH = "world/wind/linear_velocity"
WIND_BASELINE_ERROR = "Invalid wind baseline in world configuration"

WAMV_MODEL_PATH = Path(__file__).resolve().parents[2] / "sim/models/wam-v/model.sdf"
CURRENT_VECTOR_PATH = "model/plugin[@name='gz::sim::systems::Hydrodynamics']/default_current"

CONFIG_SECTIONS_ERROR = "Invalid environment configuration sections"
CONFIG_FIELDS_ERROR = "Invalid configuration fields: {}"
CONFIG_VALUE_ERROR = "Invalid configuration value: {}"
CONFIG_RANGE_ERROR = "Invalid configuration range: {}"
CURRENT_BASELINE_ERROR = "Invalid current baseline in model configuration"
