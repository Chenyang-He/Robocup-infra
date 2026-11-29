"""Image selection regression tests; no Docker or hardware access."""
import json
import os
import unittest
from unittest.mock import patch

import robot_dev_images as images


class ImageSelectionTests(unittest.TestCase):
    def select(self, tags, created):
        rows = '\n'.join(json.dumps({'Repository': images.REPOSITORY, 'Tag': tag})
                         for tag in tags)
        def run(command):
            if command[2] == 'ls':
                return rows
            return json.dumps([{'Created': created[tag.split(':', 1)[1]]}
                               for tag in command[3:]])
        with patch.object(images.modes, 'run', side_effect=run):
            return images.latest_local_image()

    def test_numeric_version_wins_over_recent_older_build(self):
        base = 'jp6.2-humble-isaac3.2-piper-'
        selected = self.select([base + 'v9-new', base + 'v11-audio', base + 'v10'], {
            base + 'v9-new': '2026-10-05T00:00:00Z',
            base + 'v11-audio': '2026-10-02T00:00:00Z',
            base + 'v10': '2026-10-03T00:00:00Z'})
        self.assertEqual(selected, images.REPOSITORY + ':' + base + 'v11-audio')

    def test_same_version_uses_creation_time_with_timezone(self):
        base = 'jp6.2-humble-isaac3.2-piper-v11-'
        selected = self.select([base + 'audio', base + 'next'], {
            base + 'audio': '2026-10-02T17:11:45.938992579+08:00',
            base + 'next': '2026-10-02T10:00:00Z'})
        self.assertTrue(selected.endswith('-next'))

    def test_v13_without_piper_prefix_wins_over_newer_v12(self):
        tags = ['jp6.2-humble-isaac3.2-piper-v12-audio',
                'jp6.2-humble-isaac3.2-v13-nvblox']
        selected = self.select(tags, {tags[0]: '2026-11-09T00:00:00Z',
                                      tags[1]: '2026-11-07T00:00:00Z'})
        self.assertEqual(selected, images.REPOSITORY + ':' + tags[1])

    def test_unrelated_tags_are_rejected(self):
        with self.assertRaisesRegex(images.modes.PreflightError, 'No local'):
            self.select(['latest', '<none>', 'jp6.2-humble-v99',
                         'jp6.2-humble-isaac3.2-v99bad',
                         'jp6.2-humble-isaac3.2-v13-nvblox-backup:invalid',
                         'jp6.2-humble-isaac3.2-piper-v99bad'], {})

    def test_explicit_override_skips_discovery(self):
        with patch.dict(os.environ, {'ROBOT_DEV_IMAGE': 'example:pinned'}), \
                patch.object(images.sys, 'argv', ['entry', 'up', '--mode', 'robot']), \
                patch.object(images, 'latest_local_image') as select, \
                patch.object(images.modes, 'main') as main:
            images.main()
            select.assert_not_called()
            main.assert_called_once_with(['up', '--mode', 'robot'])

    def test_check_and_down_do_not_select_images(self):
        for action in ('check', 'down'):
            with self.subTest(action=action), \
                    patch.object(images.sys, 'argv', ['entry', action, '--mode', 'robot']), \
                    patch.object(images, 'latest_local_image') as select, \
                    patch.object(images.modes, 'main'):
                images.main()
                select.assert_not_called()


if __name__ == '__main__':
    unittest.main()
