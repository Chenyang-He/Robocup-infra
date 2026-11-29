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

from device_warnings import warning

INFRA = Path(__file__).resolve().parent
CONTAINER = "robot-dev"
PROJECT = "infra"
MODE_LABEL = "org.nankai.robot-dev.mode"
CAMERA_LABEL = "org.nankai.robot-dev.cameras"
CAMERA_DEVICE_RULES = ("c 189:* rmw", "c 81:* rmw")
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


class DeviceUnavailable(PreflightError):
    """An absent/inaccessible device may be omitted without stopping startup."""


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
        "up defaults to robot (available devices, warnings for missing hardware). check detects the stored "
        "container mode/cameras; unlabeled old containers are treated as robot. "
        "Both modes replace the SAME shared container: coordinate with users first."))
    value.add_argument("action", choices=("up", "check", "down", "plan"), nargs="?", default="up")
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
        warning("Unknown/incomplete mode labels; treating existing container as robot.")
        return "robot", "both"
    if mode == "robot" and camera != "both":
        warning("Robot mode does not declare both RealSense cameras.")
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
        raise DeviceUnavailable(f"Device is missing or not a readable/writable character device: {path}")


def resolve_camera(name):
    product, identities = camera_spec(name)
    found = {serial: [] for serial in identities}
    observed = set()
    for path in glob.glob("/dev/bus/usb/[0-9][0-9][0-9]/[0-9][0-9][0-9]"):
        try:
            value = properties(path)
        except PreflightError as error:
            warning(f'Device query unavailable for {path}: {error}; skipping.')
            continue
        if (value.get("ID_VENDOR_ID"), value.get("ID_MODEL_ID")) != ("8086", product):
            continue
        serial = value.get("ID_SERIAL_SHORT", "<missing>")
        observed.add(serial)
        if serial in found:
            found[serial].append(path)
    # Even a partially enumerated second allowed device is ambiguous. Do not
    # silently fall back from a broken camera to another physical camera.
    present = [serial for serial, nodes in found.items() if nodes]
    if not present:
        raise DeviceUnavailable(f"Required camera {name}: no selected allowlisted camera is connected; "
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
    usb = found[serial]
    if len(usb) != 1:
        raise DeviceUnavailable(f"Required camera {name} (USB serial {serial}): expected 1 USB "
                                f"node, found {len(usb)}.")
    accessible_device(usb[0])
    links = Path("/dev/robot/cameras") / name
    if serial != next(iter(CAMERA_IDENTITIES[name][1])):
        links /= serial
    print(f"Resolved {name} USB serial={serial} SDK serial={sdk_serial}: {usb[0]}", flush=True)
    return str(links), sdk_serial


def resolve_devices(camera):
    selected = ("d435i", "d405") if camera == "both" else (() if camera == "none" else (camera,))
    cameras = []
    for name in selected:
        try:
            cameras.append(resolve_camera(name))
        except DeviceUnavailable as error:
            warning(str(error) + "; skipping this camera, continuing.")
    return cameras


def camera_mount():
    return {"type": "bind", "source": "/dev", "target": "/dev"}


def dev_overlay(camera):
    service = {"labels": {MODE_LABEL: "dev", CAMERA_LABEL: camera}}
    if camera != "none":
        service.update(privileged=False, volumes=[camera_mount()],
                       device_cgroup_rules=list(CAMERA_DEVICE_RULES))
    return json.dumps({"services": {CONTAINER: service}})


def compose_args(file_name):
    return ["docker", "compose", "--project-name", PROJECT, "-f", str(INFRA / file_name)]


def validate_dev_container(info, camera):
    if info.get("State", {}).get("Status") != "running":
        raise PreflightError("robot-dev is not running.")
    if stored_selection(info) != ("dev", camera):
        raise PreflightError("Running mode/camera selection differs; recreate explicitly.")
    host = info["HostConfig"]
    if host.get("Privileged") is not False:
        raise PreflightError("robot-dev must remain privileged=false.")
    if (host.get("NetworkMode"), host.get("IpcMode"), host.get("Runtime")) != ("host", "host", "nvidia"):
        raise PreflightError("Expected host network/IPC and NVIDIA runtime.")
    mounts = info.get("Mounts", [])
    if camera == "none":
        if host.get("DeviceCgroupRules") or host.get("Devices") or any(
                item["Destination"] == "/dev" or item["Destination"].startswith("/dev/")
                for item in mounts):
            raise PreflightError("Dev mode with cameras=none must not grant device passthrough.")
    else:
        validate_camera_mount(info)
    if not any(item.get("Type") == "bind" and item.get("RW") is True
               and item.get("Source") == "/srv/dev-workspace"
               and item.get("Destination") == "/srv/dev-workspace" for item in mounts):
        raise PreflightError("Shared workspace bind mount is missing or read-only.")


def validate_camera_mount(info):
    host = info["HostConfig"]
    if host.get("Privileged") is not False or host.get("IpcMode") != "host":
        raise PreflightError("Expected privileged=false and host IPC.")
    if not set(CAMERA_DEVICE_RULES).issubset(host.get("DeviceCgroupRules") or []) or not any(
            item["Type"] == "bind" and item["Source"] == item["Destination"] == "/dev"
            for item in info.get("Mounts", [])):
        raise PreflightError("Dynamic camera passthrough is missing. Recreate robot-dev explicitly.")


def check_dev(camera, cameras, user):
    info = inspect_container()
    validate_dev_container(info, camera)
    prefix = ["docker", "exec", "--user", user, CONTAINER]
    run(prefix + ["bash", "-lc", "set -e; source /opt/ros/humble/setup.bash; "
                  "test \"$ROS_DISTRO\" = humble; test \"$(uname -m)\" = aarch64; "
                  "printf 'arch=%s ros=%s\\n' \"$(uname -m)\" \"$ROS_DISTRO\""], capture=False)
    from robot_devices import check_cameras
    check_cameras(cameras, user, sys.modules[__name__])
    print(f"robot-dev running: mode=dev cameras={camera} user={user} image={info['Config']['Image']}")
    print("Missing-device warnings do not certify hardware readiness.")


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
        from robot_devices import robot_mode
        robot_mode(args.action, verify_user(), sys.modules[__name__])
        return
    if args.action == "plan":
        raise PreflightError("plan currently supports --mode robot only.")
    camera = args.camera or actual_camera or "none"
    if actual_camera and camera != actual_camera:
        raise PreflightError("Requested camera selection differs from running container; recreate explicitly.")
    user = verify_user()
    cameras = resolve_devices(camera)
    if args.action == "up":
        overlay = dev_overlay(camera)
        command = compose_args("compose.dev.yaml") + ["-f", "-"]
        run(command + ["config", "--quiet"], input_text=overlay)
        print(f"Recreating shared robot-dev: mode=dev cameras={camera}. "
              "No robot device acceptance is performed.", flush=True)
        run(command + ["up", "-d", "--force-recreate"], input_text=overlay, capture=False)
    check_dev(camera, cameras, user)


if __name__ == "__main__":
    try:
        main()
    except (PreflightError, OSError, ValueError, KeyError) as error:
        print(f"robot-dev-start: {error}", file=sys.stderr)
        sys.exit(1)
