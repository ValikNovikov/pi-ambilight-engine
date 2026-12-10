import ast
import sys
import unittest
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ambilight-dashboard"))

import ambilight_settings as settings

TREE = ast.parse(
    (ROOT / "tv-yeelight-sync.py").read_text()
)


class ColorCalibrationTests(unittest.TestCase):

    def test_optional_defaults(self):
        self.assertFalse(
            settings.DEFAULTS["CAMERA_COLOR_CALIBRATION"]
        )
        self.assertFalse(
            settings.DEFAULTS["YEELIGHT_BLUE_PROTECTION"]
        )

    def test_legacy_settings_migration(self):
        old = settings.DEFAULTS.copy()
        old.pop("CAMERA_COLOR_CALIBRATION")
        old.pop("YEELIGHT_BLUE_PROTECTION")

        old["CROP_X"] = 35
        old["video.ema"] = 0.4

        migrated = settings.migrate_color_settings(old)
        settings.validate(migrated)

        self.assertEqual(migrated["CROP_X"], 35)
        self.assertEqual(migrated["video.ema"], 0.4)
        self.assertFalse(migrated["CAMERA_COLOR_CALIBRATION"])
        self.assertFalse(migrated["YEELIGHT_BLUE_PROTECTION"])

    def test_new_profiles(self):
        expected = {
            "video.ema": 0.25,
            "video.fast_alpha": 0.45,
            "video.scene_alpha": 0.55,
            "video.transition_ms": 220,
            "video.scene_transition_ms": 150,
            "game.ema": 0.98,
            "game.fast_alpha": 1.0,
            "game.scene_alpha": 1.0
        }

        for key, value in expected.items():
            self.assertEqual(settings.DEFAULTS[key], value)

    def test_camera_lut(self):
        nodes = []

        for node in TREE.body:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        if (
                            target.id.startswith("_CALIBRATION_")
                            or target.id == "CAMERA_COLOR_LUT"
                        ):
                            nodes.append(node)
                            break

        scope = {"np": np}

        exec(
            compile(
                ast.Module(body=nodes, type_ignores=[]),
                "<calibration>",
                "exec"
            ),
            scope
        )

        lut = scope["CAMERA_COLOR_LUT"]

        self.assertEqual(lut.shape, (256, 1, 3))
        self.assertEqual(lut.dtype, np.uint8)

        self.assertTrue(
            np.all(np.diff(lut.astype(int), axis=0) >= 0)
        )

        frame = np.array([[[45, 1, 18]]], dtype=np.uint8)
        corrected = cv2.LUT(frame, lut)

        self.assertEqual(int(corrected[0, 0, 2]), 0)
        self.assertGreater(int(corrected[0, 0, 0]), 45)

    def test_blue_protection(self):
        functions = [
            node for node in ast.walk(TREE)
            if isinstance(node, ast.FunctionDef)
            and node.name == "set_color"
        ]

        self.assertEqual(len(functions), 1)

        scope = {
            "YEELIGHT_BLUE_PROTECTION": True,
            "COLOR_TRANSITION_MS": 30
        }

        exec(
            compile(
                ast.Module(body=functions, type_ignores=[]),
                "<output>",
                "exec"
            ),
            scope
        )

        class Dummy:
            def _send_music_command(self, method, params):
                return params[0]

        def color(rgb):
            value = scope["set_color"](Dummy(), rgb)
            return (
                (value >> 16) & 255,
                (value >> 8) & 255,
                value & 255
            )

        self.assertEqual(color((7, 74, 120)), (0, 0, 120))
        self.assertEqual(color((0, 128, 255)), (0, 0, 255))

        for rgb in [
            (255, 0, 0),
            (0, 255, 0),
            (0, 255, 255),
            (0, 0, 255),
            (128, 0, 255),
            (255, 0, 255),
            (255, 255, 255),
            (128, 128, 128)
        ]:
            self.assertEqual(color(rgb), rgb)

        scope["YEELIGHT_BLUE_PROTECTION"] = False

        self.assertEqual(
            color((7, 74, 120)), (7, 74, 120)
        )


if __name__ == "__main__":
    unittest.main()
