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
    cameras, sdk_serials = api.resolve_devices('both')
    # USB is provided by the bus mount; UVC character devices still need devices:.
    devices.extend((path, path) for path in cameras if path.startswith('/dev/video'))
    resolve_audio(warn=warning)
    for path in ('/dev/robot/astra_s', '/dev/robot/usb_can'):
        try:
            api.accessible_device(path)
        except api.DeviceUnavailable as error:
            warning(str(error))
    check_can()
    return devices, sdk_serials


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


def check_mappings(info, devices, user, sdk_serials, api):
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
    if sdk_serials:
        try:
            enumeration = api.run(prefix + ['bash', '-lc',
                'source /opt/ros/humble/setup.bash && timeout 20s rs-enumerate-devices -s'])
            print(enumeration, end='')
            for serial in sdk_serials:
                if serial not in enumeration.split():
                    warning(f'librealsense did not enumerate SDK serial {serial}; continuing.')
        except api.PreflightError as error:
            warning(f'RealSense SDK enumeration unavailable: {error}')


def preserve_runtime(service, info):
    """Retain the running image and unrelated runtime settings when changing devices."""
    config, host = info['Config'], info['HostConfig']
    service['image'] = config['Image']
    service['environment'] = {value.partition('=')[0]: value.partition('=')[2] if '=' in value else None
                              for value in config.get('Env') or []}
    service['command'] = config.get('Cmd')
    if config.get('Entrypoint'):
        service['entrypoint'] = config['Entrypoint']
    service['working_dir'] = config.get('WorkingDir') or '/srv/dev-workspace'
    service['user'] = config.get('User') or ''
    for target, source in [('network_mode', 'NetworkMode'), ('ipc', 'IpcMode'),
                           ('runtime', 'Runtime'), ('privileged', 'Privileged'),
                           ('security_opt', 'SecurityOpt'), ('cap_add', 'CapAdd'),
                           ('cap_drop', 'CapDrop'), ('init', 'Init')]:
        if host.get(source) is not None:
            service[target] = host[source]
    service['stdin_open'] = config.get('OpenStdin', False)
    service['tty'] = config.get('Tty', False)
    restart = host.get('RestartPolicy') or {}
    service['restart'] = restart.get('Name') or 'no'
    if service['restart'] == 'on-failure' and restart.get('MaximumRetryCount'):
        service['restart'] += ':' + str(restart['MaximumRetryCount'])
    service['logging'] = {'driver': host['LogConfig']['Type'],
                          'options': host['LogConfig'].get('Config') or {}}
    volumes = []
    for mount in info.get('Mounts', []):
        if mount['Type'] != 'bind':
            raise ValueError('Non-bind mounts require explicit preservation before recreation.')
        volumes.append({'type': 'bind', 'source': mount['Source'],
                        'target': mount['Destination'], 'read_only': not mount['RW'],
                        'bind': {'propagation': mount.get('Propagation') or 'rprivate'}})
    service['volumes'] = volumes
    # Preserve resource settings that may have been supplied outside Compose.
    for target, source in [('shm_size', 'ShmSize'), ('mem_limit', 'Memory'),
                           ('memswap_limit', 'MemorySwap'), ('cpu_shares', 'CpuShares'),
                           ('cpuset', 'CpusetCpus'), ('pids_limit', 'PidsLimit')]:
        if host.get(source):
            service[target] = host[source]
    if host.get('Sysctls'):
        service['sysctls'] = host['Sysctls']
    if host.get('Ulimits'):
        service['ulimits'] = {v['Name']: {'soft': v['Soft'], 'hard': v['Hard']}
                             for v in host['Ulimits']}


def robot_mode(action, user, api):
    info = api.inspect_container()
    if info['HostConfig'].get('Privileged'):
        raise api.PreflightError('Expected privileged=false.')
    devices, sdk_serials = discover(api)
    if action in ('up', 'plan'):
        image = os.environ.get('ROBOT_DEV_IMAGE') or info['Config']['Image']
        environment = dict(os.environ, ROBOT_DEV_IMAGE=image)
        document = json.loads(api.run(api.compose_args('compose.yaml') +
                             ['config', '--format', 'json'], env=environment))
        service = document['services'][api.CONTAINER]
        preserve_runtime(service, info)
        service['image'] = image
        service['labels'] = {key: value for key, value in
                            (info['Config'].get('Labels') or {}).items()
                            if not key.startswith('com.docker.compose.')}
        service['labels'].update({api.MODE_LABEL: 'robot', api.CAMERA_LABEL: 'both',
                                 'org.nankai.robot-dev.profile': 'robot',
                                 'org.nankai.robot-dev.device-policy': 'warn'})
        # Keep existing unrelated device mappings when still valid.
        targets = {target for _, target in devices}
        for item in info['HostConfig'].get('Devices') or []:
            source, target = item['PathOnHost'], item['PathInContainer']
            if (target in targets or target in SERIAL_DEVICES or target.startswith('/dev/video')
                    or target.startswith('/dev/snd/')):
                continue
            if Path(source).is_char_device():
                devices.append((source, target))
            else:
                warning(f'Previously mapped device {source} is absent; omitting from new container.')
        service['devices'] = [{'source': source, 'target': target, 'permissions': 'rwm'}
                              for source, target in devices]
        for path, readonly in [('/dev/bus/usb', False), ('/dev/robot', True),
                               ('/dev/snd', False)]:
            if Path(path).is_dir():
                service['volumes'] = [v for v in service['volumes'] if v['target'] != path]
                service['volumes'].append({'type': 'bind', 'source': path,
                                           'target': path, 'read_only': readonly})
            else:
                warning(f'Missing host directory {path}; omitting mount.')
        service['device_cgroup_rules'] = list(dict.fromkeys(
            (info['HostConfig'].get('DeviceCgroupRules') or []) + ['c 189:* rmw', 'c 116:* rw']))
        config_path = (Path('/srv/dev-workspace/cache') / user /
                       f'robot-dev-{os.getuid()}-{os.getpid()}.compose.json')
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(json.dumps(document, indent=2) + '\n')
        config_path.chmod(0o600)
        command = ['docker', 'compose', '--project-name', api.PROJECT, '-f', str(config_path)]
        for name, value in service['environment'].items():
            if value is None:
                environment.pop(name, None)
        api.run(command + ['config', '--quiet'], env=environment)
        if action == 'plan':
            print(f'Validated device plan: {config_path}; container unchanged.')
            return
        print(f'Recreating {api.CONTAINER}: image={service["image"]}, available robot devices; warnings logged.')
        api.run(command + ['up', '-d', '--force-recreate'], capture=False, env=environment)
        info = api.inspect_container()
    if info.get('State', {}).get('Status') != 'running':
        raise api.PreflightError('robot-dev is not running.')
    mounts = {item['Destination'] for item in info.get('Mounts', [])}
    for path in ('/dev/bus/usb', '/dev/robot', '/dev/snd'):
        if path not in mounts:
            warning(f'Container is missing {path} mount; continuing.')
    check_mappings(info, devices, user, sdk_serials, api)
    for path in resolve_audio(warn=warning).values():
        try:
            api.run(['docker', 'exec', '--user', user, api.CONTAINER,
                     'bash', '-c', 'test -c "$1" && test -r "$1" && test -w "$1"',
                     'bash', path])
        except api.PreflightError as error:
            warning(f'{path}: container audio access check failed: {error}')
    print(f'robot-dev running: mode=robot device_policy=warn user={user} image={info["Config"]["Image"]}')
    print('Only available, identified devices were provisioned; warnings do not certify hardware readiness.')
