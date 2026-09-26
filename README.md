---
last_reviewed_commit_title: "维护：保存开发镜像依赖更新并恢复整车设备挂载与缺项告警"
---

# Shared WheelTec robot development container

The shared host layout is `/srv/dev-workspace`:

```text
/srv/dev-workspace/
├── infra/       Dockerfile, compose.yaml, entry script
├── repos/<user>/
├── homes/<user>/
└── cache/<user>/
```

The image contains the common compiler, Python, RHash, ROS 2 Humble, Nav2, PCL,
OpenCV and debugging toolchain. Source code and Git repositories stay on the
host bind mount. The v3 image enables the RealSense ROS packages; it deliberately
does not include the full GUI/RViz desktop, the optional Cartographer/RTAB-Map
layers, PyTorch/Ultralytics, Conda, the vendor source trees or the full Autoware
dependency closure. `slam_toolbox` is present because Nav2 bringup pulls it as
a transitive dependency.

`rhash` is also installed on the host and in the image. Repository checkpoint
agents use it to compare ignored vendor source trees with tracked SHA-256
manifests; keep the host package and Dockerfile entry in sync.

`wheeltec` manages the image and container with Docker Compose. Developers use
`infra/robot-dev-enter` from the host; without an argument it enters using the
current developer account. Each developer has a separate clone under
`repos/<user>`, while all team members can read/write the shared directories.

Git identities are intentionally not baked into the image. Set each user's
name and email in their persistent home before committing. SSH keys remain on
the host and are not mounted into the shared container; push/fetch should be
performed on the host unless the team later chooses a separate credential
strategy.

The container uses the host network and IPC namespaces and exposes the NVIDIA
GPU through the NVIDIA runtime. It is not a security boundary: Docker-group
members already have root-equivalent control of the host Docker daemon.

## 2026-09-26: available-device provisioning and warning policy

`robot-dev-start up --mode robot` preserves the running image and unrelated runtime
settings, restores the USB bus and stable alias mounts, and maps available,
identity-checked serial/UVC/audio devices. Missing devices, inaccessible nodes and
SDK enumeration failures print WARNING to stderr and append to
`/srv/dev-workspace/cache/<verify-user>/device-preflight.log`; set
`ROBOT_DEVICE_WARNING_LOG` to override. TTY warnings are yellow. A successful check
means the check completed, not that every device is present or functional.

```bash
ROBOT_DEV_VERIFY_USER=zhongche ./robot-dev-start plan --mode robot
ROBOT_DEV_VERIFY_USER=zhongche ./robot-dev-start check --mode robot
ROBOT_DEV_VERIFY_USER=zhongche ./robot-dev-start up --mode robot
```

`plan` writes and validates `cache/<verify-user>/robot-dev-*.compose.json` without
recreating the container. `up` recreates the shared container using that generated
configuration; coordinate concurrent work. Never pass missing device paths to
Docker. `compose.yaml` is now a template; use the entry script. Existing `dev`
mode camera selection remains available and missing selected cameras warn/skip.
Ambiguous camera identity and invalid explicit selectors remain errors.
`robot-dev-start-robot` delegates to the same implementation. CAN status is
read-only: no automatic interface enable/bitrate change. No ROS driver starts here.

The former patrol-only profile is historical. The project patrol preflight accepts
additional robot devices and warns for missing chassis/LiDAR; it no longer strips
camera/audio mappings. The V7 image, environment, network/IPC, NVIDIA runtime and
other container settings are retained. The following sections describe the older
strict setup and its history; their requirement that all devices must be present
and their automatic CAN setup no longer apply to the current entry scripts.

## Current V7 image and checkpoint validation (2026-09-26)

The running image is `nku/robot-dev:jp6.2-humble-isaac3.2-piper-v7-visp-apt`,
ID `sha256:fb883c4295dcb7063d18e9377158b17d6f81b7372f7a4617d3405be7b740656d`.
V7 replaces the source-built `/usr/local` ViSP with
`ros-humble-visp=3.7.0-8jammy.20260605.145254` under `/opt/ros/humble`.
It retains the RealSense, Isaac ROS, Piper SDK and font dependencies. Its full
2026-09-25 toolchain build also changed other Debian packages; V7 is not just a
ViSP library overlay. RealSense package versions were unchanged from V6.

To reproduce the current Dockerfile route, build the full toolchain, with the
camera and Isaac ROS layers enabled:

```bash
docker build --network=host \
  --build-arg RUNTIME_BASE=toolchain \
  --build-arg INSTALL_REALSENSE=1 \
  --build-arg INSTALL_ISAAC_ROS=1 \
  -t nku/robot-dev:jp6.2-humble-isaac3.2-piper-v7-visp-apt .
```

Do not inherit a V5/V6 `RUNTIME_BASE` for this build: it bypasses the toolchain
stage containing the apt ViSP migration and retains the old `/usr/local` install.
This command describes the build route, not a guarantee of the same image ID:
other apt dependencies resolve against available repositories.

The 2026-09-26 device-policy update recreated the container and rebuilt the ROS
workspace; it did not rebuild the image. Robot `up`/`plan` require an existing
container to inspect and preserve its runtime settings. They retain its image,
including when `ROBOT_DEV_IMAGE` names another tag; image migration remains a
separate operation. Dev `up` still uses the Compose image selection described
below.

The verified robot configuration has four serial mappings, six D435i UVC nodes,
two speaker nodes, `/dev/bus/usb` and `/dev/robot` mounts. D405 and the allowlisted
microphone are absent, and `can_arm` is down; checks report warnings and complete.
The `cameras=both` label describes the requested discovery set, not proof that
both cameras are connected. D435i SDK enumeration succeeded. No ROS driver,
patrol or CAN transmission was started for this validation.

Validation: 35 infra unit tests passed; the application workspace bootstrap and
103-package build passed; its full test run reported 843 tests, zero errors or
failures and 66 skips. The patrol software preflight passed with the restored
mappings. These checks cover software and enumeration, not hardware motion.
Run infra's synthetic regression suite without attached hardware using:

```bash
python3 -B -m unittest -v test_robot_dev_modes.py test_robot_audio_devices.py test_robot_devices.py
```

## Historical two-mode setup (before 2026-09-26)

The following records the former strict checks. Use the current policy and image
notes above for operation; missing selected hardware now warns and is omitted.

Use `robot-dev-start` for both modes. They operate on the **same shared
`robot-dev` container**, not two parallel development environments. Coordinate
with other users before any `up`: it recreates that container. Image selection
is independent of mode; no image build or model download is needed to change mode.

```bash
cd /srv/dev-workspace/infra

# Ordinary development: no robot or camera devices are required or mapped.
ROBOT_DEV_VERIFY_USER=shifengyuan ./robot-dev-start up --mode dev

# Optional cameras: only the explicitly selected camera(s) must be connected.
ROBOT_DEV_VERIFY_USER=shifengyuan ./robot-dev-start up --mode dev --camera d435i
ROBOT_DEV_VERIFY_USER=shifengyuan ./robot-dev-start up --mode dev --camera d405
ROBOT_DEV_VERIFY_USER=shifengyuan ./robot-dev-start up --mode dev --camera both

# Full robot integration: retain all existing identity and CAN safety checks.
ROBOT_DEV_VERIFY_USER=shifengyuan ./robot-dev-start up --mode robot

# Detect the current container's mode and camera selection; does not recreate it.
ROBOT_DEV_VERIFY_USER=shifengyuan ./robot-dev-start check
# An explicit robot check refuses a dev-mode container.
ROBOT_DEV_VERIFY_USER=shifengyuan ./robot-dev-start check --mode robot

# Stop/remove the shared container without requiring connected devices.
./robot-dev-start down
```

If administrator privileges are needed, pass variables through sudo, for example
`sudo env ROBOT_DEV_VERIFY_USER=shifengyuan ./robot-dev-start up --mode dev`.

For backward compatibility, bare `up` still means **robot** mode. Bare `check`
detects the stored mode/camera labels; older unlabeled containers are treated as
robot mode. `--camera` is dev-only and accepts `none` (default), `d435i`, `d405`,
or `both`. Unknown selections, missing explicitly selected cameras and mode
mismatches fail closed; there is no automatic fallback to a weaker check.

Dev mode does not require or map the controller, LiDAR or radar character devices,
and does not require USB-CAN. Cameras are mapped only when explicitly selected.
A selected RealSense camera must match its existing
USB vendor/product/serial identity and provide six UVC nodes plus one USB device
node. Only those character-device paths are mapped, with no `/dev/bus/usb` bind
mount or wildcard USB cgroup grant. Checks verify host and container node numbers,
normal-user permissions and the selected SDK serial. Reconnects require another
explicit `up` because UVC/USB device numbers can change; adding a camera is not
automatic hot-plug support. ASTRA S remains supported by the robot profile's
libusb bus mount, not by the dev-mode RealSense selector.

Dev mode still shares host network/IPC and the GPU. It is **not a security or
physical hardware isolation boundary**: host SocketCAN interfaces remain visible,
and existing ROS/host workloads may still control hardware. No mode starts ROS
drivers, enables CAN, changes bitrate, or transmits commands. A successful dev
check is NOT full robot hardware acceptance. `scripts/dev.sh check` remains an
environment check and works with either mode; it is not an alternative to robot
preflight before hardware integration.

Configuration layout:

- `compose.common.yaml`: common image/runtime/workspace configuration.
- `compose.yaml`: strict robot device profile (the default Compose file).
- `compose.dev.yaml`: no-device dev profile; selected camera mappings are supplied
  as an in-memory JSON override by `robot_dev_modes.py`.
- `robot-dev-start-robot`: preserved original strict preflight implementation.

The default image remains `nku/robot-dev:jp6.2-humble-v3`; installing the two-mode
scripts does not select v4 or recreate a container. To use the already validated
Isaac ROS v4 image at a separately coordinated recreation:

```bash
sudo env ROBOT_DEV_VERIFY_USER=shifengyuan \
  ROBOT_DEV_IMAGE=nku/robot-dev:jp6.2-humble-isaac3.2-v4 \
  ./robot-dev-start up --mode dev
```

Set `ROBOT_DEV_IMAGE` on **every** subsequent `up` when overriding the default,
or have the administrator update the default image in `compose.common.yaml`.
Plain `check` reports the running image and does not change it. Existing source,
models and engine files stay on the shared workspace bind mount in either mode.

## Historical image build and strict robot device setup

### Approved interchangeable RealSense cameras (2026-09-06)

Both `--mode dev` and the `robot-dev-start --mode robot` wrapper select exactly
one connected allowlisted camera per requested model. Original units remain allowed:

| Model | USB / udev serial | librealsense SDK serial |
| --- | --- | --- |
| D435i original | `261443062945` | `261622072338` |
| D435i alternate | `261143060065` | `261722075334` |
| D405 original | `255323074186` | `260522274183` |
| D405 alternate | `255323072043` | `260522271306` |

If two allowed units of the same model are connected (even if one is only
partially enumerated), automatic selection fails. Set `D435I_UDEV_SERIAL` or
`D405_UDEV_SERIAL` to one approved USB serial on both `up` and `check` to select
explicitly. Unknown serials are refused, not learned automatically. An optional
`*_SDK_SERIAL` must match the selected USB-to-SDK mapping; it cannot bypass it.
The successful resolver prints both identities. Select ROS drivers by the printed
SDK serial; an old serial hardcoded in a ROS launch is not changed automatically.

Only the selected six UVC nodes and one USB node per model enter the dev container.
All four units have serial-specific `devteam:0660` permissions in the consolidated
udev rule; do not replace these with model-wide or `0777` permissions. The new
units use serial-scoped diagnostic links so simultaneous devices cannot overwrite
each other's links. Install the updated rule on the host and apply it to the
camera devices before checking normal-user access.

This is **startup-time selection, not hot swapping**. `--camera both` still
requires one D435i AND one D405. Replugging/replacing a unit requires a coordinated
`up` and another check; `check` alone never recreates the shared container.
No camera stream or robot actuator is started by selection. The full-robot
controller, LiDAR, radar and CAN checks remain in `robot-dev-start-robot` unchanged;
use the wrapper, not that internal script directly.

Pure synthetic regression tests (no Docker, camera, ROS or sudo required):

```bash
python3 -B -m unittest -v test_robot_dev_modes.py
```

### Original image build and robot-device configuration

Build the original v3 image (not required for mode selection):

```bash
cd /srv/dev-workspace/infra
docker build --network=host \
  --build-arg INSTALL_REALSENSE=1 \
  -t nku/robot-dev:jp6.2-humble-v3 .
```

Before full robot integration, install or refresh the consolidated host-device
configuration. The script is idempotent and keeps CAN interfaces down:

```bash
cd /srv/dev-workspace/infra
sudo ./configure-host-device-names.sh
```

The consolidated rule for all currently connected robot devices is
`99-nankai-robot-devices.rules`. Install it in the same directory when robot
hardware changes; it covers the WheelTec serial devices, D435i, D405, ASTRA S,
the connected USB-CAN adapter, and the ASIX USB Ethernet adapter. The separate
`99-realsense-261443062945.rules` file is retained only as historical input; the
consolidated rule is authoritative.
Systemd `.link` files own persistent names for network-class devices: `10-nankai-can-arm.link` matches the `gs_usb` adapter by `ID_SERIAL_SHORT`, and `10-nankai-robot-usb-eth.link` does the same for the ASIX adapter. The udev rules keep USB permissions and diagnostic links; they do not combine driver and USB attributes from different sysfs parents.

With all required robot devices connected, start or recreate the container
through the strict serial-aware preflight:

```bash
cd /srv/dev-workspace/infra
./robot-dev-start up --mode robot
```

In robot mode, Compose bind-mounts `/dev/bus/usb`, grants `rwm` access to USB character devices
(major number 189), and maps six D435i plus six D405 UVC nodes. The start script
identifies each camera by vendor, product, and USB/udev serial; it does not rely
on `/dev/videoN` numbering. The host also exposes diagnostic V4L2 paths under
`/dev/robot/cameras/d435i/` and `/dev/robot/cameras/d405/`, keyed by USB
interface and V4L2 index. The host udev rule assigns matching USB,
video4linux, and media nodes to the `devteam` group. ROS/librealsense reports
the original D435i as SDK serial `261622072338`; ROS launch must select RealSense devices
by SDK serial rather than by a V4L2 node number.

The same preflight resolves the manufacturer udev symlinks for the CH343 serial
devices, verifies vendor/product `1a86:55d4` and their burned-in serial numbers,
then maps them to stable semantic paths inside the container:

| Device | USB serial | Container path |
| --- | --- | --- |
| S200/C63A controller | `0002` | `/dev/wheeltec_controller` |
| M10P LiDAR | `0001` | `/dev/wheeltec_lidar` |
| MR20 radar | `0006` | `/dev/wheeltec_mmwave_radar` |

ASTRA S uses libusb and is covered by the `/dev/bus/usb` bind mount. Jetson's
native MTT CAN interface remains `can0`. The Piper/candleLight adapter is bound
by `gs_usb` and matched by USB serial `002E001A5547571120343930`; its persistent
SocketCAN name is `can_arm`. `network_mode: host` exposes both interfaces to the
container, and preflight checks them separately. Preflight never configures,
enables, or transmits on `can_arm`. Do not put dynamic `/dev/ttyCH343USB*`,
`/dev/videoN`, `can1`, or USB bus/device numbers in configuration, and do not
add `privileged: true` for device access.

The original D405 recorded in August 2026 is identified by USB/udev serial `255323074186`
and librealsense SDK serial `260522274183`; it contributes six additional UVC
nodes. The preflight resolves and maps both RealSense cameras independently by
USB/udev serial, then requires both expected SDK serials in
`rs-enumerate-devices -s`. The ASIX AX88179B adapter is matched by serial
`006C1FF7BF7461` and exposed as `robot_usb_eth`.

The out-of-tree `gs_usb.ko` is installed for the exact running kernel under
`/lib/modules/<kernel>/updates/`. Its USB modalias loads it automatically after
reboot or replug. After every JetPack/L4T kernel update, compare `uname -r` with
`modinfo -F vermagic gs_usb`; if they differ or the module is absent, install
the matching NVIDIA headers and run `sudo ./rebuild-host-gs-usb.sh`. The script
derives the upstream stable tag from `uname -r`, downloads only `gs_usb.c`,
records source/module SHA-256 values, builds against the matching headers, and
repeats the no-transmit `can_arm` state check before Piper software is used.

Hardware reset, reconnect, or another UVC device can change the video
numbers. Run the same command again; it resolves the new nodes and safely
recreates the container. Direct `docker compose up` is intentionally rejected
unless all twelve generated camera variables exist, and automatic Docker restart is
disabled so a stale mapping is never reused silently. Check without recreating:

```bash
cd /srv/dev-workspace/infra
./robot-dev-start check --mode robot
```

The robot check requires exactly six matching readable/writable UVC devices per camera,
compares them with the running container configuration, confirms
`privileged=false`, and runs `rs-enumerate-devices -s` as the normal caller.
Use `./robot-dev-start down` to remove the shared container.

References: [Docker Compose device configuration](https://docs.docker.com/reference/compose-file/services/#devices)
and the [librealsense udev setup script](https://github.com/realsenseai/librealsense/blob/master/scripts/setup_udev_rules.sh).

On this Jetson, Compose uses the explicit `nvidia` runtime rather than the
generic `gpus: all` shortcut. If NGC is reachable only through the local
proxy, temporarily configure Docker's daemon proxy and pass matching proxy
build arguments; remove that daemon override after the build if the proxy is
not intended to be permanent.

Other optional layers can be enabled at build time with `--build-arg
INSTALL_GUI=1` or `INSTALL_SLAM=1` after the base image has been validated.

## 2026-09-23: historical font dependency and minimal chassis/LiDAR profile

The commands below record the V6 maintenance procedure. They are not the current
V7 build or device provisioning procedure; use the V7 section and robot launcher
above. The minimal Compose file remains available only for an explicit decision
to switch back to the historical chassis/LiDAR-only profile.

The shared image `nku/robot-dev:jp6.2-humble-isaac3.2-piper-v6-fonts` adds
`fonts-noto` and `fonts-noto-core` for the declared bringup dependency.
The Dockerfile defaults to building the full `toolchain` stage. For this
maintenance update, reuse the validated v5 image via `RUNTIME_BASE`; verify
its resolved ID before building. This avoids unrelated toolchain package
upgrades when earlier build layers are no longer cached.

```bash
docker image inspect nku/robot-dev:jp6.2-humble-isaac3.2-piper-v5 --format '{{.Id}}'
# Expected: sha256:9786e9bbfe6e1b2984c388523b62dc545bf9b1471561b541969a7e39f0cc8a47
docker build --network=host \
  --build-arg RUNTIME_BASE=nku/robot-dev:jp6.2-humble-isaac3.2-piper-v5 \
  -t nku/robot-dev:jp6.2-humble-isaac3.2-piper-v6-fonts .
```

A clean full toolchain build instead uses the default `RUNTIME_BASE=toolchain`
with `INSTALL_REALSENSE=1` and `INSTALL_ISAAC_ROS=1`, retaining other defaults.
The package manifest in the image is refreshed after the font installation.

`compose.waypoint-patrol.yaml` records the minimal profile previously supplied
through an ephemeral Compose override. It maps only the stable chassis and
LiDAR aliases, preserves host network/IPC and NVIDIA runtime, and starts only
`sleep infinity`. It does not start a patrol, configure CAN, or map cameras.
The existing `robot-dev-start` mode parser does **not** support this profile;
use the explicit Compose file below after coordinating a shared-container restart.
Both aliases must already refer to the correct, accessible character devices.

```bash
env -u CYCLONEDDS_URI \
  ROBOT_DEV_IMAGE=nku/robot-dev:jp6.2-humble-isaac3.2-piper-v6-fonts \
  docker compose --project-name infra -f compose.waypoint-patrol.yaml config --quiet
env -u CYCLONEDDS_URI \
  ROBOT_DEV_IMAGE=nku/robot-dev:jp6.2-humble-isaac3.2-piper-v6-fonts \
  docker compose --project-name infra -f compose.waypoint-patrol.yaml up -d --force-recreate
```

No container-wide CycloneDDS NIC override is introduced in this profile.
Consumers choose their DDS settings explicitly. The 2026-09-23 update compared
device mappings, mounts, effective environment, privileges and runtime before/
after recreation; all were preserved. Existing Debian package versions were
unchanged. The repository's `dev.sh check` and full `bootstrap.sh` passed.
For rollback, use the same Compose command with the retained v5 image tag.
