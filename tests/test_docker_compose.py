"""Проверки эффективной конфигурации Compose без запуска контейнеров."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from xml.etree import ElementTree


ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = ROOT / ".env.example"
COMPOSE_FILE = ROOT / "compose.yaml"
WSLG_FILE = ROOT / "compose.wslg.yaml"
SOFTWARE_RENDERING = "MARITIME_SOFTWARE_RENDERING"
LIBGL_SOFTWARE = "LIBGL_ALWAYS_SOFTWARE"
GALLIUM_DRIVER = "GALLIUM_DRIVER"
WSL_GPU = "/dev/dxg"
WSL_ROOT = "/usr/lib/wsl"
WSL_LIB = "/usr/lib/wsl/lib"
WSL_RENDERERS = (({}, "0", "d3d12"), ({SOFTWARE_RENDERING: "0"}, "0", "d3d12"),
                 ({SOFTWARE_RENDERING: "1"}, "1", "llvmpipe"))
DOCKER = "docker"
SIMULATOR = "simulator"
ROS2 = "ros2"
MAVLINK = "mavlink"
COMBINED = "combined"
MARITIME_BRIDGE = "maritime_bridge"
CAMERA = "camera"
HEAD_TRACKING = "head_tracking"
CAMERA_ENV = {"CAM_IP": "192.0.2.64", "CAM_USER": "fixture", "CAM_PASSWORD": "fixture-password"}
MOTION_DEFAULTS = {
    "CAM_PTZ_MANUAL_PAN_STEP_DEG": "5", "CAM_PTZ_MANUAL_TILT_STEP_DEG": "5", "CAM_PTZ_MANUAL_ZOOM_STEP": "0.2",
    "CAM_PTZ_TRACK_PAN_STEP_DEG": "10", "CAM_PTZ_TRACK_TILT_STEP_DEG": "10",
    "CAM_PTZ_IDLE_POLL_S": "0.5", "CAM_PTZ_MANUAL_CONFIRM_POLL_S": "0.25", "CAM_PTZ_TRACK_CONFIRM_POLL_S": "0.1",
    "CAM_PTZ_CONFIRM_TIMEOUT_S": "4", "CAM_PTZ_CONFIRM_SAMPLES": "2",
}
MOTION_OVERRIDES = dict(zip(MOTION_DEFAULTS, ("4", "3", "0.4", "12", "8", "0.8", "0.2", "0.08", "3", "3")))
SMOOTHING_OVERRIDES = {"HEAD_TRACKING_MIN_DELTA_DEG": "0.5", "HEAD_TRACKING_DEAD_ZONE_BLEND_DEG": "3",
                       "HEAD_TRACKING_SMOOTHING_S": "0.15", "HEAD_TRACKING_PITCH_AXIS": "roll",
                       "HEAD_TRACKING_PITCH_DEAD_ZONE_DEG": "0.5", "HEAD_TRACKING_STATE_INTERVAL_S": "0.08",
                       "HEAD_TRACKING_AUTO_RECONNECT": "0", "HEAD_TRACKING_RECONNECT_INTERVAL_S": "0.9"}
VELOCITY_OVERRIDES = {"CAM_PTZ_MODE": "continuous", "CAM_PTZ_MOMENTARY_VERIFIED": "1",
                      "CAM_PTZ_PAN_MAX_SPEED": "40", "CAM_PTZ_TILT_MAX_SPEED": "30", "CAM_PTZ_MIN_SPEED": "6",
                      "CAM_PTZ_ACCELERATION": "120", "CAM_PTZ_DECELERATION": "180", "CAM_PTZ_POSITION_KP": "5",
                      "CAM_PTZ_CONTROL_HZ": "4", "CAM_PTZ_PULSE_MS": "480", "CAM_PTZ_POSITION_TOLERANCE_DEG": "0.4",
                      "CAM_PTZ_PAN_DIRECTION": "-1", "CAM_PTZ_TILT_DIRECTION": "-1",
                      "CAM_PTZ_REVERSAL_SETTLE_S": "0.2", "CAM_PTZ_REVERSAL_TIMEOUT_S": "1.5",
                      "CAM_PTZ_DIRECTION_GRACE_S": "0.3", "CAM_PTZ_DIRECTION_TOLERANCE_DEG": "3",
                      "CAM_PTZ_BRAKE_ZONE_DEG": "4", "CAM_PTZ_RECONNECT_INTERVAL_S": "0.8",
                      "CAM_PTZ_HTTP_CONNECT_TIMEOUT_S": "0.6", "CAM_PTZ_HTTP_READ_TIMEOUT_S": "0.8"}
SERVICES = "services"
ENVIRONMENT = "environment"
COMMAND = "command"
NETWORK = "network_mode"
HOST_NETWORK = "host"
LOOPBACK = "127.0.0.1"
SERVICE_FILTER = "service_whitelist:=[^/mavros/cmd/command$,^/mavros/cmd/arming$,^/maritime/actuators/control$,^/bekt/camera/control$]"
CAPABILITIES = "capabilities:=[services,connectionGraph]"
READ_ONLY_CAPABILITIES = "capabilities:=[connectionGraph]"
DDS_URI = "CYCLONEDDS_URI"
DDS_INTERFACE_TYPE = "ROS_DDS_INTERFACE_TYPE"
DDS_INTERFACE = "ROS_DDS_INTERFACE"
DDS_INTERFACE_PATH = "Domain/General/Interfaces/NetworkInterface"
DDS_INTERFACE_CASES = (
    ({}, {"address": "192.168.1.30"}),
    ({DDS_INTERFACE_TYPE: "", DDS_INTERFACE: ""}, {"address": "192.168.1.30"}),
    ({DDS_INTERFACE_TYPE: "address", DDS_INTERFACE: "192.0.2.30"}, {"address": "192.0.2.30"}),
    ({DDS_INTERFACE_TYPE: "name", DDS_INTERFACE: "eth1"}, {"name": "eth1"}),
    ({DDS_INTERFACE_TYPE: "autodetermine", DDS_INTERFACE: "true"}, {"autodetermine": "true"}),
)
SKIP = "Docker Compose v2 не установлен"
CONFIG_TIMEOUT_S = 20
ENTRYPOINT = ROOT / "docker" / "mavlink-entrypoint.sh"
PYTHON_STUB = "#!/bin/bash\nprintf '%s\\n' \"$@\"\n"
TCP_ARGS = ["-u", "-m", "tools.mavlink", "--web-host", LOOPBACK, "--web-port", "8767",
            "--tcp-host", "192.168.1.10", "--tcp-port", "5760", "--servo-pwm-range", "1000", "2000"]
UDP_SERVO_SETTINGS = {"MAVLINK_TRANSPORT": "udp", "MAVLINK_SOURCE_IP": "192.0.2.10", "MAVLINK_SYSTEM_ID": "42",
                      "MAVLINK_SERVO_ENABLE": "1", "MAVLINK_SERVO_CHANNEL": "9", "MAVLINK_PWM_A": "500",
                      "MAVLINK_PWM_B": "2500", "MAVLINK_PWM_MIN": "500", "MAVLINK_PWM_MAX": "2500"}
UDP_ARGS = ["-u", "-m", "tools.mavlink", "--web-host", LOOPBACK, "--web-port", "8767", "--udp-host", "0.0.0.0",
            "--udp-port", "14553", "--source-ip", "192.0.2.10", "--system-id", "42", "--servo-pwm-range", "500", "2500",
            "--servo", "9", "500", "2500"]
MISSING_SERVO_SETTINGS = {"MAVLINK_SERVO_ENABLE": "1", "MAVLINK_SYSTEM_ID": "42"}
OVERRIDE_ARGS = ["--udp-port", "14554"]


class DockerComposeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.docker = shutil.which(DOCKER)
        if cls.docker is None:
            raise unittest.SkipTest(SKIP)
        result = subprocess.run([cls.docker, "compose", "version"], capture_output=True, timeout=CONFIG_TIMEOUT_S)
        if result.returncode:
            raise unittest.SkipTest(SKIP)

    def config(self, *, wslg=False, overrides=None, profile=MAVLINK):
        env = os.environ.copy()
        # Не используем реальные IP, порты и настройки локального оператора в тестах.
        names = {line.partition("=")[0] for line in ENV_FILE.read_text().splitlines() if "=" in line and not line.startswith("#")}
        for name in names | {"COMPOSE_FILE", "COMPOSE_PROFILES", "COMPOSE_ENV_FILES", SOFTWARE_RENDERING}:
            env.pop(name, None)
        env.update(overrides or {})
        args = [self.docker, "compose", "--env-file", str(ENV_FILE), "-f", str(COMPOSE_FILE), "--profile", profile]
        if wslg:
            args.extend(("-f", str(WSLG_FILE)))
        args.extend(("config", "--format", "json"))
        result = subprocess.run(args, cwd=ROOT, env=env, capture_output=True, text=True, timeout=CONFIG_TIMEOUT_S)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_services_are_isolated_and_use_host_network(self):
        services = self.config()[SERVICES]
        self.assertEqual(set(services), {SIMULATOR, ROS2, MAVLINK})
        for name, service in services.items():
            self.assertEqual(service[NETWORK], HOST_NETWORK)
            self.assertEqual(service["build"]["target"], name)
            self.assertNotIn("ports", service)
        self.assertCountEqual(services[MAVLINK]["profiles"], [MAVLINK, COMBINED])
        self.assertEqual(services[MAVLINK][ENVIRONMENT]["MAVLINK_SERVO_ENABLE"], "0")
        self.assertEqual(services[MAVLINK][ENVIRONMENT]["MAVLINK_PWM_MIN"], "1000")
        self.assertEqual(services[MAVLINK][ENVIRONMENT]["MAVLINK_PWM_MAX"], "2000")
        self.assertEqual(services[SIMULATOR][ENVIRONMENT]["WAMV_PORT"], "8766")
        self.assertEqual(services[SIMULATOR][ENVIRONMENT][LIBGL_SOFTWARE], "1")
        self.assertNotIn(GALLIUM_DRIVER, services[SIMULATOR][ENVIRONMENT])
        self.assertNotIn("devices", services[SIMULATOR])
        self.assertEqual(services[ROS2][ENVIRONMENT]["RMW_IMPLEMENTATION"], "rmw_cyclonedds_cpp")
        self.assertEqual(services[ROS2][ENVIRONMENT]["ROS_STATIC_PEERS"], "192.168.1.10")
        self.assertEqual(services[ROS2][ENVIRONMENT]["ROS_ACTUATOR_ENABLE"], "0")
        self.assertEqual(services[ROS2][ENVIRONMENT]["ROS_RUDDER_CHANNEL"], "1")
        self.assertEqual(services[ROS2][ENVIRONMENT]["ROS_SERVO_CHANNEL"], "9")
        for target in ("RUDDER", "SERVO"):
            self.assertEqual([services[ROS2][ENVIRONMENT][f"ROS_{target}_PWM_{direction}"]
                              for direction in ("LEFT", "CENTER", "RIGHT")], ["500", "1500", "2500"])
        command = [arg.replace("$$", "$") for arg in services[ROS2][COMMAND]]
        self.assertIn(f"address:={LOOPBACK}", command)
        self.assertIn(SERVICE_FILTER, command)
        self.assertIn(CAPABILITIES, command)

    def test_combined_profile_preserves_upstreams_and_ports(self):
        overrides = {"MARITIME_BRIDGE_PORT": "18008", "ROS_FOXGLOVE_PORT": "18005", "MAVLINK_WEB_PORT": "18007"}
        services = self.config(profile=COMBINED, overrides=overrides)[SERVICES]
        bridge = services[MARITIME_BRIDGE]
        self.assertEqual(bridge[NETWORK], HOST_NETWORK)
        self.assertEqual(bridge["build"]["target"], MARITIME_BRIDGE)
        self.assertEqual(set(bridge["depends_on"]), {ROS2, MAVLINK, CAMERA})
        self.assertEqual(bridge[COMMAND], ["--port", "18008", "--ros2-url", "ws://127.0.0.1:18005",
                                           "--mavlink-url", "ws://127.0.0.1:18007"])

    def test_camera_credentials_are_isolated_and_dds_matches_ros2(self):
        services = self.config(profile=COMBINED, overrides=CAMERA_ENV)[SERVICES]
        camera = services[CAMERA]
        self.assertEqual(camera[NETWORK], HOST_NETWORK)
        self.assertEqual(camera["build"]["target"], CAMERA)
        self.assertNotIn("ports", camera)
        self.assertEqual({key: camera[ENVIRONMENT][key] for key in CAMERA_ENV}, CAMERA_ENV)
        self.assertEqual(camera[ENVIRONMENT][DDS_URI], services[ROS2][ENVIRONMENT][DDS_URI])
        for name, service in services.items():
            if name != CAMERA:
                self.assertFalse(set(CAMERA_ENV) & set(service.get(ENVIRONMENT, {})))
        disabled = self.config(profile=COMBINED)[SERVICES][CAMERA][ENVIRONMENT]
        self.assertTrue(all(not disabled[key] for key in CAMERA_ENV))

    def test_head_tracking_is_optional_and_has_no_camera_credentials(self):
        self.assertNotIn(HEAD_TRACKING, self.config(profile=COMBINED)[SERVICES])
        settings = {**CAMERA_ENV, "HEAD_TRACKING_PORT": "14242", "HEAD_TRACKING_SOURCE_IP": "192.0.2.30"}
        services = self.config(profile=HEAD_TRACKING, overrides=settings)[SERVICES]
        tracking = services[HEAD_TRACKING]
        self.assertEqual(tracking[NETWORK], HOST_NETWORK)
        self.assertEqual(tracking["build"]["target"], HEAD_TRACKING)
        self.assertEqual(set(tracking["depends_on"]), {CAMERA})
        self.assertFalse(set(CAMERA_ENV) & set(tracking[ENVIRONMENT]))
        self.assertEqual(tracking[ENVIRONMENT]["HEAD_TRACKING_PORT"], "14242")
        self.assertEqual(tracking[ENVIRONMENT]["HEAD_TRACKING_SOURCE_IP"], "192.0.2.30")
        self.assertEqual(tracking[ENVIRONMENT]["HEAD_TRACKING_MAX_HZ"], "10")
        self.assertEqual(tracking[ENVIRONMENT]["HEAD_TRACKING_TIMEOUT_MS"], "500")
        self.assertEqual(tracking[ENVIRONMENT]["HEAD_TRACKING_AUTO_RECONNECT"], "1")
        self.assertEqual(tracking["volumes"], services[CAMERA]["volumes"])

    def test_motion_and_smoothing_settings_are_forwarded_to_correct_service(self):
        services = self.config(profile=HEAD_TRACKING)[SERVICES]
        self.assertEqual({key: services[CAMERA][ENVIRONMENT][key] for key in MOTION_DEFAULTS}, MOTION_DEFAULTS)
        tracking = services[HEAD_TRACKING][ENVIRONMENT]
        self.assertEqual(tracking["HEAD_TRACKING_MIN_DELTA_DEG"], "0.2")
        self.assertEqual(tracking["HEAD_TRACKING_DEAD_ZONE_BLEND_DEG"], "2")
        self.assertEqual(tracking["HEAD_TRACKING_PITCH_AXIS"], "pitch")
        self.assertEqual(services[CAMERA][ENVIRONMENT]["CAM_PTZ_MODE"], "absolute")
        self.assertEqual(services[CAMERA][ENVIRONMENT]["CAM_PTZ_MOMENTARY_VERIFIED"], "0")
        camera_settings = {**MOTION_OVERRIDES, **VELOCITY_OVERRIDES}
        services = self.config(profile=HEAD_TRACKING, overrides={**camera_settings, **SMOOTHING_OVERRIDES})[SERVICES]
        for name, settings in ((CAMERA, camera_settings), (HEAD_TRACKING, SMOOTHING_OVERRIDES)):
            self.assertEqual({key: services[name][ENVIRONMENT][key] for key in settings}, settings)
            for other, service in services.items():
                if other != name:
                    self.assertFalse(set(settings) & set(service.get(ENVIRONMENT, {})))

    def test_ros2_network_settings_and_read_only_capability_are_configurable(self):
        overrides = {"ROS_DOMAIN_ID": "7", "ROS_STATIC_PEERS": "192.0.2.10;192.0.2.20", "ROS_FOXGLOVE_PORT": "18000",
                     "ROS_FOXGLOVE_CAPABILITIES": "[connectionGraph]"}
        service = self.config(overrides=overrides)[SERVICES][ROS2]
        self.assertEqual(service[ENVIRONMENT]["ROS_DOMAIN_ID"], "7")
        self.assertEqual(service[ENVIRONMENT]["ROS_STATIC_PEERS"], overrides["ROS_STATIC_PEERS"])
        self.assertIn("port:=18000", service[COMMAND])
        self.assertIn(READ_ONLY_CAPABILITIES, service[COMMAND])

    def test_dds_interface_is_configurable_and_inherited_only_by_ros2(self):
        for overrides, expected in DDS_INTERFACE_CASES:
            with self.subTest(overrides=overrides):
                services = self.config(wslg=True, overrides=overrides)[SERVICES]
                config = ElementTree.fromstring(services[ROS2][ENVIRONMENT][DDS_URI])
                self.assertEqual(config.tag, "CycloneDDS")
                interfaces = config.findall(DDS_INTERFACE_PATH)
                self.assertEqual(len(interfaces), 1)
                self.assertEqual(interfaces[0].attrib, expected)
                for name in (SIMULATOR, MAVLINK):
                    self.assertNotIn(DDS_URI, services[name][ENVIRONMENT])

    def test_wslg_override_preserves_simulator_volume_and_switches_command(self):
        service = self.config(wslg=True)[SERVICES][SIMULATOR]
        self.assertEqual(service[COMMAND], ["./start.command"])
        targets = {volume["target"]: volume for volume in service["volumes"]}
        self.assertIn("/opt/maritime/run", targets)
        self.assertIn("/tmp/.X11-unix", targets)
        self.assertEqual(targets[WSL_ROOT]["source"], WSL_ROOT)
        self.assertTrue(targets[WSL_ROOT]["read_only"])
        self.assertNotIn(WSL_LIB, targets)
        self.assertEqual(service[ENVIRONMENT]["LD_LIBRARY_PATH"], WSL_LIB)
        self.assertTrue(any(device["source"] == device["target"] == WSL_GPU for device in service["devices"]))
        self.assertEqual(service[ENVIRONMENT]["QT_QPA_PLATFORM"], "xcb")

    def test_wslg_selects_matching_mesa_driver_only_for_simulator(self):
        for overrides, software, driver in WSL_RENDERERS:
            with self.subTest(overrides=overrides):
                services = self.config(wslg=True, overrides=overrides)[SERVICES]
                env = services[SIMULATOR][ENVIRONMENT]
                self.assertEqual(env[LIBGL_SOFTWARE], software)
                self.assertEqual(env[GALLIUM_DRIVER], driver)
                for name in (ROS2, MAVLINK):
                    self.assertNotIn(GALLIUM_DRIVER, services[name][ENVIRONMENT])


class MavlinkEntrypointTest(unittest.TestCase):
    def run_entrypoint(self, settings=None, args=()):
        # Подменяем только исполнитель: команда и окружение проверяются без доступа к автопилоту.
        with tempfile.TemporaryDirectory(dir=ROOT / "tests") as directory:
            root = Path(directory)
            entrypoint = root / "docker" / ENTRYPOINT.name
            entrypoint.parent.mkdir()
            shutil.copyfile(ENTRYPOINT, entrypoint)
            python = root / ".venv" / "bin" / "python"
            python.parent.mkdir(parents=True)
            python.write_text(PYTHON_STUB)
            python.chmod(0o700)
            env = {key: value for key, value in os.environ.items() if not key.startswith("MAVLINK_")}
            env.update(settings or {})
            return subprocess.run(["bash", str(entrypoint), *args], env=env, capture_output=True, text=True,
                                  timeout=CONFIG_TIMEOUT_S)

    def test_default_is_passive_tcp(self):
        result = self.run_entrypoint()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), TCP_ARGS)

    def test_configured_udp_servo_and_pwm_range_are_forwarded(self):
        result = self.run_entrypoint(UDP_SERVO_SETTINGS)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), UDP_ARGS)

    def test_missing_servo_settings_fail_before_start(self):
        result = self.run_entrypoint(MISSING_SERVO_SETTINGS)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")

    def test_explicit_arguments_override_environment(self):
        result = self.run_entrypoint(UDP_SERVO_SETTINGS, OVERRIDE_ARGS)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), ["-u", "-m", "tools.mavlink", *OVERRIDE_ARGS])
