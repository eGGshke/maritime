"""Regression tests for one SDF and launcher configuration on macOS and Linux."""
import os
import subprocess
import unittest
from pathlib import Path
from xml.etree.ElementTree import parse

from tests import gazebo_command

ROOT = Path(__file__).resolve().parents[1]
SDF_DIR = ROOT / "sim"
PLUGINS = {"WavefieldControl", "Surface", "PropellerLoad", "WamvDrive", "WaveVisual"}
WAVE_MODEL = SDF_DIR / "models/coast_waves/model.sdf"
SHADER_TAGS = {"vertex": ".glsl", "fragment": ".glsl", "metal_vertex": ".metal", "metal_fragment": ".metal"}
SCRIPTS = ("env.sh", "build.command", "start.command", "gui.command", "stop.command", "install-wsl.sh")
PLATFORMS = (("Darwin", "darwin", "metal", ".dylib"), ("Linux", "linux", "opengl", ".so"))
# Override uname only inside this shell: no Gazebo, installer or processes are launched.
READ_ENV = '''
uname() { printf '%s\\n' "$TEST_PLATFORM"; }
source env.sh && printf '%s\\n' "$MARITIME_OS" "$MARITIME_RENDER_BACKEND" "$MARITIME_LIBRARY_SUFFIX" "$WORLD"
'''


class PlatformTest(unittest.TestCase):
    def read_env(self, platform, backend=None):
        env = dict(os.environ, TEST_PLATFORM=platform)
        env.pop("MARITIME_RENDER_BACKEND", None)
        if backend is not None:
            env["MARITIME_RENDER_BACKEND"] = backend
        return subprocess.run(["bash", "-c", READ_ENV], cwd=ROOT, env=env,
                              capture_output=True, text=True)

    def test_platform_defaults(self):
        for system, platform, backend, suffix in PLATFORMS:
            with self.subTest(system=system):
                result = self.read_env(system)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.splitlines(), [
                    system, backend, suffix, str(SDF_DIR / "worlds/sydney_regatta.sdf"),
                ])
                self.assertEqual(gazebo_command(platform)[-1], backend)

    def test_backend_override(self):
        self.assertEqual(self.read_env("Darwin", "opengl").returncode, 0)
        self.assertNotEqual(self.read_env("Linux", "metal").returncode, 0)
        self.assertEqual(gazebo_command("darwin", "opengl")[-1], "opengl")

    def test_shell_syntax(self):
        for name in SCRIPTS:
            with self.subTest(script=name):
                subprocess.run(["bash", "-n", ROOT / name], check=True)

    def test_custom_system_names_are_platform_independent(self):
        names = set()
        for path in SDF_DIR.rglob("*.sdf"):
            for plugin in parse(path).iter("plugin"):
                name = plugin.get("name", "")
                if name.startswith("maritime::"):
                    short = name.split("::")[-1]
                    self.assertEqual(plugin.get("filename"), short, str(path))
                    names.add(short)
        self.assertEqual(names, PLUGINS)

    def test_both_shader_pairs_exist(self):
        shader = parse(WAVE_MODEL).find(".//plugin/shader")
        for tag, suffix in SHADER_TAGS.items():
            with self.subTest(tag=tag):
                path = WAVE_MODEL.parent / shader.findtext(tag)
                self.assertEqual(path.suffix, suffix)
                self.assertTrue(path.is_file(), str(path))
