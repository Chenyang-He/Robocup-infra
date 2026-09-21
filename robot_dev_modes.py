#!/usr/bin/env python3
"""Shared robot-dev mode selection; never configures or transmits on CAN."""
import argparse
import glob
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

INFRA = Path(__file__).resolve().parent
CONTAINER = "robot-dev"
PROJECT = "infra"
MODE_LABEL = "org.nankai.robot-dev.mode"
CAMERA_LABEL = "org.nankai.robot-dev.cameras"
CAMERAS = ("none", "d435i", "d405", "both")
# USB/udev identity -> librealsense identity. Never select by /dev/videoN order.
CAMERA_IDENTITIES = {
    "d435i": ("0b3a", {"261443062945": "261622072338",
                        "261143060065": "261722075334"}),
    "d405": ("0b5b", {"255323074186": "260522274183",
                       "255323072043": "260522271306"}),
}


class PreflightError(RuntimeError):
    pass


def run(args, *, input_text=None, capture=True, env=None):
    result = subprocess.run(args, input=input_text, text=True,
                            stdout=subprocess.PIPE if capture else None,
                            stderr=subprocess.PIPE if capture else None, env=env)
    if result.returncode:
        raise PreflightError(
            f"Command failed (exit {result.returncode}): {args[0]}\n"
            f"{result.stdout or ''}{result.stderr or ''}")
    return result.stdout or ""


def parser():
    value = argparse.ArgumentParser(description=__doc__, epilog=(
        "up defaults to robot (legacy strict checks). check detects the stored "
        "container mode/cameras; unlabeled old containers are treated as robot. "
        "Both modes replace the SAME shared container: coordinate with users first."))
    value.add_argument("action", choices=("up", "check", "down"), nargs="?", default="up")
    value.add_argument("--mode", choices=("dev", "robot"))
    value.add_argument("--camera", choices=CAMERAS,
                       help="dev only; up defaults to none, check uses container label")
    return value


def verify_user():
    user = (os.environ.get("ROBOT_DEV_VERIFY_USER") or os.environ.get("SUDO_USER")
            or os.environ.get("USER", ""))
    if user == "root" or not re.fullmatch(r"[a-z_][a-z0-9_-]*", user):
        raise PreflightError("Set ROBOT_DEV_VERIFY_USER to a normal robot-dev account.")
    return user


def inspect_container():
    data = json.loads(run(["docker", "inspect", CONTAINER]))
    if len(data) != 1:
        raise PreflightError("Expected exactly one robot-dev container.")
    return data[0]


def stored_selection(info):
    labels = info.get("Config", {}).get("Labels") or {}
    # Existing v3 containers have neither of these labels and remain strict.
    mode = labels.get(MODE_LABEL, "robot")
    camera = labels.get(CAMERA_LABEL, "both" if mode == "robot" else "")
    if mode not in ("robot", "dev") or camera not in CAMERAS:
        raise PreflightError("Unknown/incomplete mode labels; recreate through robot-dev-start.")
    if mode == "robot" and camera != "both":
        raise PreflightError("Robot mode must retain both RealSense cameras.")
    return mode, camera


def camera_spec(name):
    if name not in CAMERA_IDENTITIES:
        raise PreflightError(f"Unknown camera model: {name}")
    product, identities = CAMERA_IDENTITIES[name]
    selected = os.environ.get(f"{name.upper()}_UDEV_SERIAL")
    if selected is not None:
        if selected not in identities:
            raise PreflightError(f"{name}: USB serial {selected!r} is not allowlisted; "
                                 f"allowed: {', '.join(identities)}")
        identities = {selected: identities[selected]}
    return product, identities


def properties(path):
    output = run(["udevadm", "info", "--query=property", f"--name={path}"])
    return dict(line.split("=", 1) for line in output.splitlines() if "=" in line)


def accessible_device(path):
    try:
        valid = stat.S_ISCHR(os.stat(path).st_mode)
    except OSError:
        valid = False
    if not valid or not os.access(path, os.R_OK | os.W_OK):
        raise PreflightError(f"Device is missing or not a readable/writable character device: {path}")


def resolve_camera(name):
    product, identities = camera_spec(name)
    found = {serial: {"video": [], "usb": []} for serial in identities}
    observed = set()
    for kind, pattern in (
        ("video", "/dev/video[0-9]*"),
        ("usb", "/dev/bus/usb/[0-9][0-9][0-9]/[0-9][0-9][0-9]"),
    ):
        for path in glob.glob(pattern):
            value = properties(path)
            if (value.get("ID_VENDOR_ID"), value.get("ID_MODEL_ID")) != ("8086", product):
                continue
            serial = value.get("ID_SERIAL_SHORT", "<missing>")
            observed.add(serial)
            if serial in found:
                found[serial][kind].append(path)
    # Even a partially enumerated second allowed device is ambiguous. Do not
    # silently fall back from a broken camera to another physical camera.
    present = [serial for serial, nodes in found.items() if nodes["video"] or nodes["usb"]]
    if not present:
        raise PreflightError(f"Required camera {name}: no selected allowlisted camera is connected; "
                             f"allowed: {', '.join(identities)}; "
                             f"observed: {', '.join(sorted(observed)) or 'none'}")
    if len(present) != 1:
        raise PreflightError(f"Multiple allowlisted {name} cameras are connected: "
                             f"{', '.join(present)}; explicitly set {name.upper()}_UDEV_SERIAL.")
    serial = present[0]
    sdk_serial = identities[serial]
    expected_sdk = os.environ.get(f"{name.upper()}_SDK_SERIAL")
    if expected_sdk is not None and expected_sdk != sdk_serial:
        raise PreflightError(f"{name}: USB serial {serial} requires SDK serial {sdk_serial}, "
                             f"not {expected_sdk!r}; update or unset {name.upper()}_SDK_SERIAL.")
    video, usb = found[serial]["video"], found[serial]["usb"]
    video.sort(key=lambda path: int(Path(path).name[5:]))
    if len(video) != 6 or len(usb) != 1:
        raise PreflightError(f"Required camera {name} (USB serial {serial}): expected 6 UVC "
                             f"and 1 USB nodes, found {len(video)} and {len(usb)}. "
                             "Connect the selected camera or explicitly choose --camera none.")
    paths = video + usb
    for path in paths:
        accessible_device(path)
    print(f"Resolved {name} USB serial={serial} SDK serial={sdk_serial}: {' '.join(paths)}", flush=True)
    return paths, sdk_serial


def robot_camera_environment():
    """Pass exact selected identities to the unchanged full-robot safety checks."""
    environment = dict(os.environ, COMPOSE_PROJECT_NAME=PROJECT)
    for name in ("d435i", "d405"):
        _, sdk_serial = resolve_camera(name)
        identities = CAMERA_IDENTITIES[name][1]
        serial = next(usb for usb, sdk in identities.items() if sdk == sdk_serial)
        environment[f"{name.upper()}_UDEV_SERIAL"] = serial
        environment[f"{name.upper()}_SDK_SERIAL"] = sdk_serial
    return environment


def resolve_devices(camera):
    selected = ("d435i", "d405") if camera == "both" else (() if camera == "none" else (camera,))
    paths, sdk_serials = [], []
    for name in selected:
        found, sdk_serial = resolve_camera(name)
        paths.extend(found)
        sdk_serials.append(sdk_serial)
    if len(paths) != len(set(paths)):
        raise PreflightError("Selected cameras resolved to overlapping device paths.")
    return paths, sdk_serials


def dev_overlay(camera, devices):
    return json.dumps({"services": {CONTAINER: {
        "labels": {MODE_LABEL: "dev", CAMERA_LABEL: camera},
        "devices": [f"{path}:{path}:rwm" for path in devices],
    }}})


def compose_args(file_name):
    return ["docker", "compose", "--project-name", PROJECT, "-f", str(INFRA / file_name)]


def validate_dev_container(info, camera, devices):
    if info.get("State", {}).get("Status") != "running":
        raise PreflightError("robot-dev is not running.")
    if stored_selection(info) != ("dev", camera):
        raise PreflightError("Running mode/camera selection differs; recreate explicitly.")
    host = info["HostConfig"]
    if host.get("Privileged") is not False:
        raise PreflightError("robot-dev must remain privileged=false.")
    if (host.get("NetworkMode"), host.get("IpcMode"), host.get("Runtime")) != ("host", "host", "nvidia"):
        raise PreflightError("Expected host network/IPC and NVIDIA runtime.")
    mapped = [(item["PathOnHost"], item["PathInContainer"], item["CgroupPermissions"])
              for item in host.get("Devices") or []]
    if sorted(mapped) != sorted((path, path, "rwm") for path in devices):
        raise PreflightError("Camera device mappings are stale or include unselected devices; recreate.")
    if host.get("DeviceCgroupRules"):
        raise PreflightError("Dev mode must not grant broad device cgroup rules.")
    mounts = info.get("Mounts", [])
    if any(item["Destination"] == "/dev" or item["Destination"].startswith("/dev/") for item in mounts):
        raise PreflightError("Dev mode must not bind-mount /dev or the entire USB bus.")
    if not any(item.get("Type") == "bind" and item.get("RW") is True
               and item.get("Source") == "/srv/dev-workspace"
               and item.get("Destination") == "/srv/dev-workspace" for item in mounts):
        raise PreflightError("Shared workspace bind mount is missing or read-only.")


def check_dev(camera, devices, sdk_serials, user):
    info = inspect_container()
    validate_dev_container(info, camera, devices)
    prefix = ["docker", "exec", "--user", user, CONTAINER]
    run(prefix + ["bash", "-lc", "set -e; source /opt/ros/humble/setup.bash; "
                  "test \"$ROS_DISTRO\" = humble; test \"$(uname -m)\" = aarch64; "
                  "printf 'arch=%s ros=%s\\n' \"$(uname -m)\" \"$ROS_DISTRO\""], capture=False)
    if devices:
        expected = []
        for path in devices:
            device = os.stat(path).st_rdev
            expected.append(f"{path} {os.major(device):x}:{os.minor(device):x}")
        actual = run(prefix + ["bash", "-c",
            'set -e; for path do test -c "$path"; test -r "$path"; test -w "$path"; '
            'stat -c "%n %t:%T" "$path"; done', "bash", *devices])
        if sorted(actual.splitlines()) != sorted(expected):
            raise PreflightError("Camera device numbers changed; recreate after reconnecting.")
        enumeration = run(prefix + ["bash", "-lc",
            "source /opt/ros/humble/setup.bash && rs-enumerate-devices -s"])
        print(enumeration, end="")
        for serial in sdk_serials:
            if serial not in enumeration.split():
                raise PreflightError(f"librealsense did not enumerate selected SDK serial {serial}.")
    print(f"robot-dev ready: mode=dev cameras={camera} user={user} image={info['Config']['Image']}")
    print("Development check only; NOT full robot hardware acceptance. Host network/IPC remain shared.")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv == ["help"]:
        argv = ["--help"]
    args = parser().parse_args(argv)
    if args.action == "down":
        if args.camera is not None:
            raise PreflightError("--camera is not applicable to down.")
        run(compose_args("compose.common.yaml") + ["down"], capture=False)
        return
    info = inspect_container() if args.action == "check" else None
    actual_mode, actual_camera = stored_selection(info) if info else (None, None)
    mode = args.mode or actual_mode or "robot"
    if actual_mode and mode != actual_mode:
        raise PreflightError(f"Requested {mode} check, but container mode is {actual_mode}; not equivalent.")
    if mode == "robot":
        if args.camera is not None:
            raise PreflightError("--camera is dev-only; robot mode requires both cameras and all robot devices.")
        environment = robot_camera_environment()
        run(["bash", str(INFRA / "robot-dev-start-robot"), args.action],
            capture=False, env=environment)
        return
    camera = args.camera or actual_camera or "none"
    if actual_camera and camera != actual_camera:
        raise PreflightError("Requested camera selection differs from running container; recreate explicitly.")
    user = verify_user()
    devices, sdk_serials = resolve_devices(camera)
    if args.action == "up":
        overlay = dev_overlay(camera, devices)
        command = compose_args("compose.dev.yaml") + ["-f", "-"]
        run(command + ["config", "--quiet"], input_text=overlay)
        print(f"Recreating shared robot-dev: mode=dev cameras={camera}. "
              "No robot device acceptance is performed.", flush=True)
        run(command + ["up", "-d", "--force-recreate"], input_text=overlay, capture=False)
    check_dev(camera, devices, sdk_serials, user)


if __name__ == "__main__":
    try:
        main()
    except (PreflightError, OSError, ValueError, KeyError) as error:
        print(f"robot-dev-start: {error}", file=sys.stderr)
        sys.exit(1)
