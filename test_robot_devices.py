"""Regression tests for incomplete hardware and preserving unrelated settings."""
import contextlib
import copy
import io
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
                patch.object(modes, 'resolve_devices', return_value=([], [])), \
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
                                         'tester', [], modes)
            warn.assert_called_once()
            run.assert_not_called()

    def test_runtime_is_preserved(self):
        info = {'Config': {'Image': 'existing-v7', 'Env': ['EXISTING=value', 'CYCLONEDDS_URI'],
                          'Cmd': ['sleep', 'infinity'], 'WorkingDir': '/srv/dev-workspace',
                          'Tty': True, 'OpenStdin': True},
                'HostConfig': {'NetworkMode': 'host', 'IpcMode': 'host', 'Runtime': 'nvidia',
                               'Privileged': False, 'SecurityOpt': ['label=disable'],
                               'CapAdd': ['SYS_PTRACE'], 'Init': True,
                               'RestartPolicy': {'Name': 'no'},
                               'LogConfig': {'Type': 'json-file', 'Config': {'max-size': '20m'}},
                               'ShmSize': 67108864},
                'Mounts': [{'Type': 'bind', 'Source': '/srv/dev-workspace',
                            'Destination': '/srv/dev-workspace', 'RW': True,
                            'Propagation': 'rprivate'}]}
        original = copy.deepcopy(info)
        service = {'image': 'old-v3', 'environment': {'CYCLONEDDS_URI': 'unwanted'}}
        robot_devices.preserve_runtime(service, info)
        self.assertEqual(info, original)
        self.assertEqual(service['image'], 'existing-v7')
        self.assertEqual(service['environment'], {'EXISTING': 'value', 'CYCLONEDDS_URI': None})
        self.assertEqual(service['security_opt'], ['label=disable'])
        self.assertEqual(service['runtime'], 'nvidia')
        self.assertEqual(service['volumes'][0]['source'], '/srv/dev-workspace')

    def test_camera_sdk_failure_is_warning(self):
        with patch.object(modes, 'run', side_effect=modes.PreflightError('SDK timeout')), \
                patch.object(robot_devices, 'warning') as warn:
            robot_devices.check_mappings({'HostConfig': {}}, [], 'tester', ['123'], modes)
            warn.assert_called_once()


if __name__ == '__main__':
    unittest.main()
