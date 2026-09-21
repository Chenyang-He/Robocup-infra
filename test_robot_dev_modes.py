"""Synthetic startup selector tests: no camera, Docker or robot operations."""
import contextlib
import io
import json
import os
import unittest
from unittest.mock import patch

import robot_dev_modes as modes


class CameraSelectionTests(unittest.TestCase):
    def setUp(self):
        self.nodes = {}
        self.output = io.StringIO()
        self.enterContext(contextlib.redirect_stdout(self.output))
        self.enterContext(patch.dict(os.environ, {"USER": "tester"}, clear=True))
        self.enterContext(patch.object(modes, "properties", side_effect=self.nodes.__getitem__))
        self.enterContext(patch.object(modes.glob, "glob", side_effect=self.glob))
        self.access = self.enterContext(patch.object(modes, "accessible_device"))

    def enterContext(self, manager):
        # Ubuntu 22.04 Python 3.10 does not yet provide TestCase.enterContext.
        value = manager.__enter__()
        self.addCleanup(manager.__exit__, None, None, None)
        return value

    def glob(self, pattern):
        prefix = "/dev/video" if pattern.startswith("/dev/video") else "/dev/bus/usb/"
        return [node for node in reversed(self.nodes) if node.startswith(prefix)]

    def add_camera(self, name, serial, *, count=6, usb_count=1, offset=0,
                   vendor="8086", product=None):
        props = {"ID_VENDOR_ID": vendor,
                 "ID_MODEL_ID": product or modes.CAMERA_IDENTITIES[name][0],
                 "ID_SERIAL_SHORT": serial}
        video = [f"/dev/video{offset + i}" for i in range(count)]
        usb = [f"/dev/bus/usb/002/{offset + i + 1:03}" for i in range(usb_count)]
        for node in video + usb:
            self.nodes[node] = dict(props)
        return video + usb

    def test_each_approved_camera_alone(self):
        for name, (_, identities) in modes.CAMERA_IDENTITIES.items():
            for serial, sdk in identities.items():
                with self.subTest(name=name, serial=serial):
                    self.nodes.clear()
                    expected = self.add_camera(name, serial, offset=8)
                    paths, actual_sdk = modes.resolve_camera(name)
                    self.assertEqual(paths, expected)
                    self.assertEqual(actual_sdk, sdk)

    def test_all_old_new_pair_combinations(self):
        for d435 in modes.CAMERA_IDENTITIES["d435i"][1]:
            for d405 in modes.CAMERA_IDENTITIES["d405"][1]:
                with self.subTest(d435=d435, d405=d405):
                    self.nodes.clear()
                    expected = self.add_camera("d435i", d435)
                    expected += self.add_camera("d405", d405, offset=6)
                    paths, sdk = modes.resolve_devices("both")
                    self.assertEqual(paths, expected)
                    self.assertEqual(sdk, [modes.CAMERA_IDENTITIES["d435i"][1][d435],
                                           modes.CAMERA_IDENTITIES["d405"][1][d405]])

    def test_ambiguous_same_model_refused_for_both_models(self):
        for name, (_, identities) in modes.CAMERA_IDENTITIES.items():
            with self.subTest(name=name):
                self.nodes.clear()
                for index, serial in enumerate(identities):
                    self.add_camera(name, serial, offset=index * 6)
                with self.assertRaisesRegex(modes.PreflightError, "Multiple allowlisted"):
                    modes.resolve_camera(name)

    def test_explicit_selector_resolves_ambiguity(self):
        for name, (_, identities) in modes.CAMERA_IDENTITIES.items():
            with self.subTest(name=name):
                self.nodes.clear()
                choices = list(identities)
                self.add_camera(name, choices[0])
                expected = self.add_camera(name, choices[1], offset=6)
                with patch.dict(os.environ, {f"{name.upper()}_UDEV_SERIAL": choices[1]}):
                    self.assertEqual(modes.resolve_camera(name), (expected, identities[choices[1]]))

    def test_partial_second_camera_does_not_trigger_fallback(self):
        self.add_camera("d435i", "261443062945")
        self.add_camera("d435i", "261143060065", count=1, usb_count=0, offset=6)
        with self.assertRaisesRegex(modes.PreflightError, "Multiple allowlisted"):
            modes.resolve_camera("d435i")

    def test_pinned_absent_camera_does_not_fall_back(self):
        self.add_camera("d405", "255323072043")
        os.environ["D405_UDEV_SERIAL"] = "255323074186"
        with self.assertRaisesRegex(modes.PreflightError, "no selected allowlisted"):
            modes.resolve_camera("d405")

    def test_missing_requested_camera(self):
        with self.assertRaisesRegex(modes.PreflightError, "observed: none"):
            modes.resolve_camera("d435i")

    def test_both_still_requires_both_models(self):
        self.add_camera("d405", "255323072043")
        with self.assertRaisesRegex(modes.PreflightError, "Required camera d435i"):
            modes.resolve_devices("both")

    def test_unknown_serial_refused(self):
        self.add_camera("d435i", "999999999999")
        with self.assertRaisesRegex(modes.PreflightError, "observed: 999999999999"):
            modes.resolve_camera("d435i")

    def test_unknown_camera_alongside_allowed_is_not_mapped(self):
        expected = self.add_camera("d435i", "261143060065")
        self.add_camera("d435i", "999999999999", offset=6)
        self.assertEqual(modes.resolve_camera("d435i")[0], expected)

    def test_wrong_vendor_or_product_not_selected(self):
        for change in ({"vendor": "0000"}, {"product": "0b5b"}):
            with self.subTest(change=change):
                self.nodes.clear()
                self.add_camera("d435i", "261143060065", **change)
                with self.assertRaises(modes.PreflightError):
                    modes.resolve_camera("d435i")

    def test_unknown_or_empty_explicit_selector_refused(self):
        for serial in ("", "999999999999", "261443062945,261143060065"):
            with self.subTest(serial=serial):
                os.environ["D435I_UDEV_SERIAL"] = serial
                with self.assertRaisesRegex(modes.PreflightError, "not allowlisted"):
                    modes.resolve_camera("d435i")

    def test_stale_sdk_override_refused(self):
        self.add_camera("d435i", "261143060065")
        os.environ["D435I_SDK_SERIAL"] = "261622072338"
        with self.assertRaisesRegex(modes.PreflightError, "requires SDK serial 261722075334"):
            modes.resolve_camera("d435i")

    def test_matching_sdk_override_accepted(self):
        self.add_camera("d435i", "261143060065")
        os.environ["D435I_SDK_SERIAL"] = "261722075334"
        self.assertEqual(modes.resolve_camera("d435i")[1], "261722075334")

    def test_partial_or_duplicate_nodes_refused(self):
        for count, usb_count in ((0, 1), (5, 1), (7, 1), (6, 0), (6, 2)):
            with self.subTest(count=count, usb_count=usb_count):
                self.nodes.clear()
                self.add_camera("d435i", "261143060065", count=count, usb_count=usb_count)
                with self.assertRaisesRegex(modes.PreflightError, "expected 6 UVC and 1 USB"):
                    modes.resolve_camera("d435i")

    def test_permissions_checked_on_every_selected_node(self):
        expected = self.add_camera("d435i", "261143060065")
        modes.resolve_camera("d435i")
        self.assertEqual([call.args[0] for call in self.access.call_args_list], expected)

    def test_permission_failure_not_swallowed(self):
        self.add_camera("d435i", "261143060065")
        self.access.side_effect = modes.PreflightError("readable/writable")
        with self.assertRaisesRegex(modes.PreflightError, "readable/writable"):
            modes.resolve_camera("d435i")

    def test_none_never_probes_devices(self):
        with patch.object(modes, "resolve_camera", side_effect=AssertionError("unexpected probe")):
            self.assertEqual(modes.resolve_devices("none"), ([], []))

    def test_robot_wrapper_passes_exact_selected_identities(self):
        self.add_camera("d435i", "261143060065")
        self.add_camera("d405", "255323074186", offset=6)
        with patch.object(modes, "run") as run:
            modes.main(["up", "--mode", "robot"])
            args = run.call_args.args[0]
            env = run.call_args.kwargs["env"]
            self.assertEqual(args[0], "bash")
            self.assertTrue(args[1].endswith("robot-dev-start-robot"))
            self.assertEqual(args[2], "up")
            self.assertEqual(env["D435I_UDEV_SERIAL"], "261143060065")
            self.assertEqual(env["D435I_SDK_SERIAL"], "261722075334")
            self.assertEqual(env["D405_UDEV_SERIAL"], "255323074186")
            self.assertEqual(env["D405_SDK_SERIAL"], "260522274183")

    def test_dev_up_maps_selected_nodes_only(self):
        expected = self.add_camera("d435i", "261143060065")
        with patch.object(modes, "run") as run, patch.object(modes, "check_dev") as check:
            modes.main(["up", "--mode", "dev", "--camera", "d435i"])
            self.assertEqual(run.call_count, 2)
            overlay = json.loads(run.call_args.kwargs["input_text"])
            service = overlay["services"]["robot-dev"]
            self.assertEqual(service["devices"], [f"{path}:{path}:rwm" for path in expected])
            self.assertNotIn("volumes", service)
            self.assertNotIn("privileged", service)
            check.assert_called_once_with("d435i", expected, ["261722075334"], "tester")

    def test_missing_or_ambiguous_camera_never_recreates(self):
        for connected in (False, True):
            with self.subTest(connected=connected):
                if connected:
                    self.add_camera("d435i", "261443062945")
                    self.add_camera("d435i", "261143060065", offset=6)
                with patch.object(modes, "run") as run:
                    with self.assertRaises(modes.PreflightError):
                        modes.main(["up", "--mode", "dev", "--camera", "d435i"])
                    run.assert_not_called()

    def test_check_selection_mismatch_never_probes_or_recreates(self):
        info = {"Config": {"Labels": {modes.MODE_LABEL: "dev", modes.CAMERA_LABEL: "none"}}}
        with patch.object(modes, "inspect_container", return_value=info), \
                patch.object(modes, "resolve_devices") as resolve, patch.object(modes, "run") as run:
            with self.assertRaisesRegex(modes.PreflightError, "selection differs"):
                modes.main(["check", "--mode", "dev", "--camera", "both"])
            resolve.assert_not_called()
            run.assert_not_called()

    def test_down_does_not_require_devices(self):
        with patch.object(modes, "run") as run, patch.object(modes, "resolve_devices") as resolve:
            modes.main(["down"])
            resolve.assert_not_called()
            self.assertEqual(run.call_args.args[0][-1], "down")

    def test_unknown_model_refused(self):
        with self.assertRaisesRegex(modes.PreflightError, "Unknown camera model"):
            modes.camera_spec("d415")


if __name__ == "__main__":
    unittest.main()
