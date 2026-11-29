#!/usr/bin/env python3
"""Select the newest local robot image before starting the shared container."""
import json
import os
import re
import sys
from datetime import datetime

import robot_dev_modes as modes

REPOSITORY = 'nku/robot-dev'
TAG = re.compile(r'jp6\.2-humble-isaac3\.2-(?:piper-)?v([0-9]+)(?:-[A-Za-z0-9_.-]+)?')


def creation_key(value):
    # Python 3.10 cannot parse Docker's nine-digit fractional seconds.
    fraction = re.search(r'\.(\d+)', value)
    seconds = re.sub(r'\.\d+', '', value).replace('Z', '+00:00')
    return (datetime.fromisoformat(seconds),
            (fraction[1] if fraction else '').ljust(9, '0'))


def latest_local_image():
    output = modes.run(['docker', 'image', 'ls', REPOSITORY,
                        '--format', '{{json .}}'])
    candidates = {}
    for line in output.splitlines():
        row = json.loads(line)
        match = TAG.fullmatch(row['Tag'])
        if row['Repository'] == REPOSITORY and match:
            candidates[f"{REPOSITORY}:{row['Tag']}"] = int(match[1])
    if not candidates:
        raise modes.PreflightError(
            'No local jp6.2-humble-isaac3.2-[piper-]vN image found; '
            'pull the desired image first or set ROBOT_DEV_IMAGE.')
    version = max(candidates.values())
    tags = sorted(tag for tag, number in candidates.items() if number == version)
    images = json.loads(modes.run(['docker', 'image', 'inspect', *tags]))
    # Docker inspect returns images in the requested order. Creation timestamps
    # use RFC3339; parse them to compare offsets and fractional seconds correctly.
    return max(zip(tags, images), key=lambda item: (
        creation_key(item[1]['Created']), item[0]))[0]


def main():
    argv = sys.argv[1:]
    if argv == ['help', '--mode', 'robot']:
        argv = ['--help']
    args = modes.parser().parse_args(argv)
    if args.action in ('up', 'plan'):
        image = os.environ.get('ROBOT_DEV_IMAGE') or latest_local_image()
        os.environ['ROBOT_DEV_IMAGE'] = image
        print(f'Selected robot-dev image: {image}', flush=True)
    modes.main(argv)


if __name__ == '__main__':
    try:
        main()
    except (modes.PreflightError, OSError, ValueError, KeyError) as error:
        print(f'robot-dev-start-robot: {error}', file=sys.stderr)
        sys.exit(1)
