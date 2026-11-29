"""Regression tests for device discovery and Compose configuration authority."""
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import device_warnings
import robot_devices
import robot_dev_modes as modes
import robot_audio_devices


class DeviceWarningTests(unittest.TestCase):
    def test_warning_reaches_terminal_and_persistent_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'logs' / 'devices.log'
            stderr = io.StringIO()
            with patch.dict(os.environ, {'ROBOT_DEVICE_WARNING_LOG': str(path)}), \
                    contextlib.redirect_stderr(stderr):
                device_warnings.warning('D405 missing; continuing')
            self.assertIn('WARNING D405 missing', stderr.getvalue())
            self.assertEqual(stderr.getvalue(), path.read_text())

    def test_missing_audio_does_not_abort(self):
        with patch.object(robot_audio_devices.glob, 'glob', return_value=[]):
            warn = MagicMock()
            self.assertEqual(robot_audio_devices.resolve_audio(warn=warn), {})
            self.assertEqual(warn.call_count, 2)

    def test_robot_with_no_devices_continues_discovery(self):
        with patch.object(modes, 'accessible_device', side_effect=modes.DeviceUnavailable('missing')), \
                patch.object(modes, 'resolve_devices', return_value=[]), \
                patch.object(robot_devices, 'resolve_audio', return_value={}), \
                patch.object(robot_devices, 'check_can'), \
                patch.object(robot_devices, 'warning') as warn:
            self.assertEqual(robot_devices.discover(modes), ([], []))
            self.assertEqual(warn.call_count, 6)

    def test_extra_device_mapping_is_accepted_and_missing_mapping_warns(self):
        info = {'HostConfig': {'Devices': [
            {'PathOnHost': '/dev/video0', 'PathInContainer': '/dev/video0'}]}}
        with patch.object(robot_devices, 'warning') as warn, patch.object(modes, 'run') as run:
            robot_devices.check_mappings(info, [('/dev/wheeltec_lidar', '/dev/wheeltec_lidar')],
                                         'tester', modes)
            warn.assert_called_once()
            run.assert_not_called()

    def test_camera_sdk_failure_is_warning(self):
        with patch.object(modes, 'run', side_effect=['', modes.PreflightError('SDK timeout')]), \
                patch.object(robot_devices, 'warning') as warn:
            robot_devices.check_cameras([('/dev/robot/cameras/d435i', '123')], 'tester', modes)
            warn.assert_called_once()


class ComposeConfigurationTests(unittest.TestCase):
    def test_plan_uses_compose_without_old_container_settings(self):
        info = {'Config': {'Image': 'old-image', 'Env': ['OLD=value', 'PATH=/old'],
                          'Labels': {'com.docker.compose.project': 'infra',
                                     'com.docker.compose.service': 'robot-dev'}},
                'HostConfig': {'Devices': [{'PathOnHost': '/old', 'PathInContainer': '/old'}],
                               'DeviceCgroupRules': ['old-rule']}}
        document = {'services': {'robot-dev': {
            'image': 'compose-v14', 'environment': {'CURRENT': 'value'},
            'volumes': [], 'labels': {'current': 'label'}}}}
        with tempfile.TemporaryDirectory() as tmp:
            def local_path(value):
                return Path(tmp) if value == '/srv/dev-workspace/cache' else Path(value)
            with patch.object(modes, 'inspect_container', return_value=info), \
                    patch.object(robot_devices, 'discover', return_value=([], [])), \
                    patch.object(robot_devices, 'warning'), \
                    patch.object(robot_devices, 'Path', side_effect=local_path), \
                    patch.object(modes, 'run', return_value=json.dumps(document)), \
                    contextlib.redirect_stdout(io.StringIO()):
                robot_devices.robot_mode('plan', 'tester', modes)
            rendered = json.loads(next((Path(tmp) / 'tester').glob('*.compose.json')).read_text())
        service = rendered['services']['robot-dev']
        self.assertEqual(service['image'], 'compose-v14')
        self.assertEqual(service['environment'], {'CURRENT': 'value'})
        self.assertEqual(service['labels'], {'current': 'label'})
        self.assertEqual(service['devices'], [])
        self.assertEqual(service['volumes'], [modes.camera_mount()])
        self.assertEqual(service['device_cgroup_rules'], [*modes.CAMERA_DEVICE_RULES, 'c 116:* rw'])
        self.assertIs(service['privileged'], False)

    def test_unmanaged_container_requires_manual_removal(self):
        with patch.object(modes, 'inspect_container', return_value={'Config': {'Labels': {}}}), \
                patch.object(modes, 'run') as run:
            with self.assertRaisesRegex(modes.PreflightError, 'docker rm -f robot-dev'):
                robot_devices.robot_mode('up', 'tester', modes)
            run.assert_not_called()


if __name__ == '__main__':
    unittest.main()
