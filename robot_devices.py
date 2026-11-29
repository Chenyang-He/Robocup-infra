"""Provision available robot devices; missing hardware is advisory, never guessed."""
import json
import os
from pathlib import Path
import subprocess

from device_warnings import warning
from robot_audio_devices import resolve_audio

SERIAL_DEVICES = {
    '/dev/wheeltec_controller': '0002',
    '/dev/wheeltec_lidar': '0001',
    '/dev/wheeltec_mmwave_radar': '0006',
    '/dev/wheeltec_mic': '0004',
}


def discover(api):
    devices = []
    for path, serial in SERIAL_DEVICES.items():
        try:
            api.accessible_device(path)
            props = api.properties(path)
            actual = tuple(props.get(key) for key in
                           ('ID_VENDOR_ID', 'ID_MODEL_ID', 'ID_SERIAL_SHORT'))
            if actual != ('1a86', '55d4', serial):
                warning(f'{path}: identity mismatch {actual}; not mapping this device.')
                continue
            devices.append((path, path))
        except api.PreflightError as error:
            warning(str(error) + '; skipping, continuing.')
    cameras = api.resolve_devices('both')
    resolve_audio(warn=warning)
    for path in ('/dev/robot/astra_s', '/dev/robot/usb_can'):
        try:
            api.accessible_device(path)
        except api.DeviceUnavailable as error:
            warning(str(error))
    check_can()
    return devices, cameras


def check_can():
    # No automatic CAN configuration: hardware can be absent/offline during development.
    for name in ('can0', 'can_arm'):
        result = subprocess.run(['ip', '-j', '-details', 'link', 'show', 'dev', name],
                                capture_output=True, text=True, check=False)
        if result.returncode:
            warning(f'{name}: interface unavailable; continuing.')
            continue
        item = json.loads(result.stdout)[0]
        data = item.get('linkinfo', {}).get('info_data', {})
        if name == 'can_arm' and ('UP' not in item.get('flags', []) or
                data.get('bittiming', {}).get('bitrate') != 1000000 or
                data.get('state') != 'ERROR-ACTIVE'):
            warning(f'{name}: not UP/1000000/ERROR-ACTIVE; left unchanged.')


def check_mappings(info, devices, user, api):
    mapped = {(d['PathOnHost'], d['PathInContainer'])
              for d in info['HostConfig'].get('Devices') or []}
    prefix = ['docker', 'exec', '--user', user, api.CONTAINER]
    for host_path, container_path in devices:
        if (host_path, container_path) not in mapped:
            warning(f'{container_path}: missing container device mapping; continuing.')
            continue
        try:
            device = os.stat(host_path).st_rdev
            expected = f'{os.major(device):x}:{os.minor(device):x}'
            actual = api.run(prefix + ['bash', '-c',
                'test -c "$1" && test -r "$1" && test -w "$1" && stat -Lc "%t:%T" "$1"',
                'bash', container_path]).strip()
            if actual != expected:
                warning(f'{container_path}: stale device number (host={expected}, container={actual}).')
        except (OSError, api.PreflightError) as error:
            warning(f'{container_path}: device access check failed: {error}')


def check_cameras(cameras, user, api):
    prefix = ['docker', 'exec', '--user', user, api.CONTAINER]
    for directory, _ in cameras:
        api.run(prefix + ['bash', '-c', r'''
            set -e
            shopt -s nullglob
            links=("$1"/if-*-index-*)
            if (( ${#links[@]} != 6 )); then
                echo "$1: expected 6 V4L2 links, found ${#links[@]}" >&2
                exit 1
            fi
            for link in "${links[@]}"; do
                target=$(readlink -e -- "$link") || target=
                if [[ ! -L "$link" || ! "$target" =~ ^/dev/video[0-9]+$ ||
                      ! -c "$target" || ! -r "$target" || ! -w "$target" ]]; then
                    echo "$link: invalid or inaccessible V4L2 target ($target)" >&2
                    exit 1
                fi
                printf '%s -> %s\n' "$link" "$target"
            done
        ''', 'bash', directory], capture=False)
    if cameras:
        try:
            enumeration = api.run(prefix + ['bash', '-lc',
                'source /opt/ros/humble/setup.bash && timeout 20s rs-enumerate-devices -s'])
            print(enumeration, end='')
            for _, serial in cameras:
                if serial not in enumeration.split():
                    warning(f'librealsense did not enumerate SDK serial {serial}; continuing.')
        except api.PreflightError as error:
            warning(f'RealSense SDK enumeration unavailable: {error}')


def robot_mode(action, user, api):
    info = api.inspect_container()
    if action in ('up', 'plan'):
        labels = info['Config'].get('Labels') or {}
        if (labels.get('com.docker.compose.project') != api.PROJECT or
                labels.get('com.docker.compose.service') != api.CONTAINER):
            raise api.PreflightError(
                f'{api.CONTAINER} is not managed by this Compose project; '
                f'manually remove it with docker rm -f {api.CONTAINER}, then retry.')
    devices, cameras = discover(api)
    if action in ('up', 'plan'):
        document = json.loads(api.run(api.compose_args('compose.yaml') +
                             ['config', '--format', 'json']))
        service = document['services'][api.CONTAINER]
        service['devices'] = [{'source': source, 'target': target, 'permissions': 'rwm'}
                              for source, target in devices]
        service['privileged'] = False
        service['volumes'] = [v for v in service.get('volumes', [])
                              if v['target'] not in ('/dev', '/dev/bus/usb', '/dev/robot', '/dev/snd')]
        service['volumes'].append(api.camera_mount())
        service['device_cgroup_rules'] = list(dict.fromkeys([
            *service.get('device_cgroup_rules', []), *api.CAMERA_DEVICE_RULES, 'c 116:* rw']))
        config_path = (Path('/srv/dev-workspace/cache') / user /
                       f'robot-dev-{os.getuid()}-{os.getpid()}.compose.json')
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(json.dumps(document, indent=2) + '\n')
        config_path.chmod(0o600)
        command = ['docker', 'compose', '--project-name', api.PROJECT, '-f', str(config_path)]
        api.run(command + ['config', '--quiet'])
        if action == 'plan':
            print(f'Validated device plan: {config_path}; container unchanged.')
            return
        print(f'Recreating {api.CONTAINER}: image={service["image"]}, available robot devices; warnings logged.')
        api.run(command + ['up', '-d', '--force-recreate'], capture=False)
        info = api.inspect_container()
    if info.get('State', {}).get('Status') != 'running':
        raise api.PreflightError('robot-dev is not running.')
    api.validate_camera_mount(info)
    check_mappings(info, devices, user, api)
    check_cameras(cameras, user, api)
    for path in resolve_audio(warn=warning).values():
        try:
            api.run(['docker', 'exec', '--user', user, api.CONTAINER,
                     'bash', '-c', 'test -c "$1" && test -r "$1" && test -w "$1"',
                     'bash', path])
        except api.PreflightError as error:
            warning(f'{path}: container audio access check failed: {error}')
    print(f'robot-dev running: mode=robot device_policy=warn user={user} image={info["Config"]["Image"]}')
    print('Only available, identified devices were provisioned; warnings do not certify hardware readiness.')
