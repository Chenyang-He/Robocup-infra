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
host bind mount. The current image includes RealSense, Isaac ROS, MoveIt with
its RViz dependencies, and Pinocchio. It does not include the optional
Cartographer/RTAB-Map layers, PyTorch/Ultralytics, Conda, the vendor source
trees or the full Autoware dependency closure. `slam_toolbox` is present because Nav2 bringup pulls it as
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

## Desktop competition image (2026-11-28)

V15 adds the `wheeltec` desktop account (UID/GID 1000) to V14. Build it
from the infra directory with the local V14 image:

```bash
docker build --network=none --target desktop-runtime \
  -t nku/robot-dev:jp6.2-humble-isaac3.2-v15-wheeltec - < Dockerfile
```

Compose and `robot-dev-start-robot` default to V15 on this machine.
Use `./robot-dev-start-robot up` to recreate the shared container when idle,
then verify the desktop account with `docker exec --user wheeltec robot-dev id`.

## Rust toolchain image (2026-11-15)

The V14 image is `nku/robot-dev:jp6.2-humble-isaac3.2-v14-rust1.90.0`.
It adds Rust/Cargo 1.90.0 with the minimal profile to the pinned V13 nvblox
image; existing Debian and Python packages are retained. This is the shared
`robot-dev` image, not a separate SAM3 service image. Project sources, models,
`build/` and `install/` remain on the workspace bind mount.

Build this maintenance target explicitly (the historical default Dockerfile
target still builds the original toolchain/runtime path):

```bash
cd /srv/dev-workspace/infra
docker build --network=host --build-arg http_proxy --build-arg https_proxy \
  --target rust-runtime \
  -t nku/robot-dev:jp6.2-humble-isaac3.2-v14-rust1.90.0 .
```

Rust is installed under `/opt/rustup` and its command proxies under
`/opt/cargo/bin`, already on PATH. Ordinary development users can read/execute
the shared installation. Cargo registry/git caches remain under each user's
own `CARGO_HOME` (by default `$HOME/.cargo`); no external Rust cache installation
or manual environment export is required. Do not update the shared toolchain
from a development shell; build a new image for a toolchain version change.

Validation passed in a device-free temporary container as the normal `shishujun`
user: Rust/Cargo versions and login-shell PATH, a clean build of the perception
interfaces and SAM3, all eight tokenizer references, and `segment_node` library
resolution. Existing TensorRT/Pinocchio/Piper SDK/ROS imports passed. Debian
(1900 packages) and Python (96 distributions) inventories match V13 exactly;
all 48 infra unit tests passed. No live GPU inference or hardware acceptance
was performed. Evidence is retained under
`/srv/dev-workspace/cache/shishujun/robot-dev-v14-rust-validation/`.
Image ID: `sha256:ad1256dfeab55ca571d7e37accc1efea9d4f1326d123840c787cb9317dc8f717`.

Robot recreation uses the current Compose configuration and selected image.
No environment, image, runtime settings or device mappings are copied from the old container.

`robot-dev-start up --mode robot` uses the Compose default unless
`ROBOT_DEV_IMAGE` is provided. To select an image explicitly:

```bash
cd /srv/dev-workspace/infra
ROBOT_DEV_IMAGE=nku/robot-dev:jp6.2-humble-isaac3.2-v14-rust1.90.0 ./robot-dev-start-robot plan
# After coordinating interruption of shared-container workloads:
ROBOT_DEV_IMAGE=nku/robot-dev:jp6.2-humble-isaac3.2-v14-rust1.90.0 ./robot-dev-start-robot up
./robot-dev-start-robot check
```

Building/tagging the image and changing defaults do not replace the running
container. `up` immediately recreates and starts it, interrupting its processes.
`docker start robot-dev` only starts the existing container and never applies a
new image. Restart policy remains `no`; no host boot service is introduced.
For rollback, use the same `plan`/`up` commands with
`ROBOT_DEV_IMAGE=nku/robot-dev:jp6.2-humble-isaac3.2-v13-nvblox`.
Retain V13 until the new shared container has been accepted.

## Merged audio and YASMIN dependency image (2026-10-05)

The V10 YASMIN and V11 audio images are not dependency supersets of one another.
Isolated image inspection found exactly these Debian package differences:

- V10 YASMIN only: `ros-humble-example-interfaces=0.9.3-2jammy.20260907.210328`.
- V11 audio only: `alsa-utils=1.2.6-1ubuntu1`,
  `libatopology2:arm64=1.2.6.1-1ubuntu1.2`, and
  `libfftw3-single3:arm64=3.3.8-2ubuntu8`.
- All common Debian package versions, all 93 Python distributions, and the
  Servo/profile file hashes are identical. The YASMIN tag adds its ROS adapter
  dependency; it does not install the YASMIN source project itself.

The merged image is
`nku/robot-dev:jp6.2-humble-isaac3.2-piper-v12-audio-yasmin6.1.2`, ID
`sha256:99ec04d19c8428b806c630057b0890a014ea8053fba516157e70fd70694b8213`.
It extends the verified V11 audio image with the pinned example-interfaces
package. Its 1894 installed Debian packages are the exact union of the two
input inventories; no existing version changed. Python distributions and
Servo/profile hashes remain identical. Offline normal-user validation passed
Fibonacci ROS serialization/deserialization, Pinocchio/Piper SDK/python-can
imports, audio executable checks, and ROS package discovery for Servo,
FoundationPose and RealSense. `dpkg --audit` reported no problems.

```bash
docker build --network=host --target yasmin-audio-runtime \
  -t nku/robot-dev:jp6.2-humble-isaac3.2-piper-v12-audio-yasmin6.1.2 - < Dockerfile
```

Inventory comparisons, build log and verification JSON are saved under
`/srv/dev-workspace/cache/wheeltec/image-dependency-merge-20261005/`.
Building this image did not replace the running V11 container.
The next `robot-dev-start-robot up` selects this V12 image by default.

## YASMIN 6.1.2 dependency layer (2026-10-04)

YASMIN 6.1.2's ROS adapter requires `ros-humble-example-interfaces` for its
compiled interface serialization support. The shared Dockerfile's final
`runtime` apt list now declares this package. The existing `robot-dev`
container was supplemented in place with version
`0.9.3-2jammy.20260907.210328`; apt upgraded or removed no packages, and the
shared container was not restarted or recreated.

A durable image was also built and verified:

- Tag: `nku/robot-dev:jp6.2-humble-isaac3.2-piper-v10-yasmin6.1.2`.
- ID: `sha256:cf7d686b920430365e78eb29d5b207b803338d1c90f96588ae5e08dc90b57bde`.
- Base: the V10 image recorded below, ID `sha256:9ea863dc6ec1ee9d8c276484463701faac7d9c80b5f410a54dfc956f4cc37164`.
- Debian package comparison against V10: exactly one addition,
  `ros-humble-example-interfaces`; no version changes or removals.
- Offline validation: Python Fibonacci interface import and its CMake package
  configuration both present.

Rebuild this maintenance layer from the infra directory:

```bash
docker build --network=host \
  --build-arg RUNTIME_BASE=nku/robot-dev:jp6.2-humble-isaac3.2-piper-v10-pinocchio \
  --build-arg INSTALL_PIPER_MOVEIT=0 \
  --target runtime \
  -t nku/robot-dev:jp6.2-humble-isaac3.2-piper-v10-yasmin6.1.2 - < Dockerfile
```

`INSTALL_PIPER_MOVEIT=0` skips installing MoveIt again; the V10 base already
contains it. Building this tag does not select it in Compose. The current
container still references V10 and includes the in-place dependency addition;
container recreation from unmodified V10 would lose that addition. Select a
verified image containing this dependency when next coordinating a shared
container recreation, using the explicit image selection commands below. This
layer does not incorporate the separate optional audio-runtime changes.

## Historical V10 image: Pinocchio and Servo (2026-09-30)

The historical V10 image tag is `nku/robot-dev:jp6.2-humble-isaac3.2-piper-v10-pinocchio`,
ID `sha256:9ea863dc6ec1ee9d8c276484463701faac7d9c80b5f410a54dfc956f4cc37164`.
It is based on the reviewed V9 Servo image
`nku/robot-dev:jp6.2-humble-isaac3.2-piper-v9-servo-reference`, ID
`sha256:ba7d6b48e163c94b8041305defe450003f3546e7538abb96bdc3888ff8529f40`,
and adds the ROS Humble Pinocchio binary package
`4.0.0-2jammy.20260607.124225`, with Coal
`3.0.3-5jammy.20260607.120900` and Eigenpy `3.13.0-1jammy.20260607.081738`.
The V10 build installed three packages and upgraded or removed none. The package
version is labelled on the image and recorded in
`/opt/piper/install-manifest/build-options.txt` and `debian-packages.tsv`.

Build V10 from the checked V9 image:

```bash
docker build --network=host \
  --build-arg PINOCCHIO_DEB_VERSION=4.0.0-2jammy.20260607.124225 \
  --target pinocchio-runtime \
  -t nku/robot-dev:jp6.2-humble-isaac3.2-piper-v10-pinocchio - < Dockerfile
```

The Dockerfile keeps its default `runtime` build unchanged; the explicit
`pinocchio-runtime` target layers Pinocchio on V9. The V9 Servo source, patches
and checked image build helper remain in the project repository under
`src/third_party/moveit_servo_reference/image/`. ROS packages that use
Pinocchio directly must declare it in their own package metadata.

`robot-dev-start-robot` defaults to the newest **local** image matching
`nku/robot-dev:jp6.2-humble-isaac3.2-[piper-]vN[-suffix]` (the `piper-`
prefix is optional): the highest numeric
version wins; variants of that version are ordered by image creation time.
This includes `jp6.2-humble-isaac3.2-v13-nvblox`. Pull or build a new version locally
before using this entry point; it does not query remote registries.
It uses the current Compose runtime settings and refreshes available
robot devices while applying the selected image. To preview or start it:

```bash
./robot-dev-start-robot plan
./robot-dev-start-robot
# Optional explicit image override (also supported by robot-dev-start robot mode):
ROBOT_DEV_IMAGE=nku/robot-dev:jp6.2-humble-isaac3.2-piper-v11-audio ./robot-dev-start-robot
```

Robot mode requires the existing `robot-dev` to belong to Compose project
`infra`, service `robot-dev`. An unmanaged or foreign container causes an error
with instructions to remove it manually using `docker rm -f robot-dev`.
The scripts do not back up, rename or restore old containers.

`check` and `down` do not select or upgrade an image. Both dev mode and the general
`robot-dev-start` robot mode use the Compose default unless `ROBOT_DEV_IMAGE`
is explicitly set. `robot-dev-start-robot` selects the newest local matching image.

Container recreation stops existing processes. Coordinate with users first and
restart their application nodes afterward. At the 2026-09-30 V10 build, the
existing `robot-dev` container was stopped and still referenced V9; building
V10 did not change or start that container. Use `docker ps -a` and inspect
`robot-dev` to check its current state.

For an initial container with no robot-device mappings, run from the host:

```bash
./robot-dev-start up --mode dev
/srv/dev-workspace/infra/robot-dev-enter
```

`robot-dev-enter` only executes a shell in an already running container; it
does not start or recreate one. The first command creates/recreates the shared
container and must be coordinated because it replaces the same container used
by all developers. To configure robot devices, use the robot `plan` and `up`
commands below.

The entry shell keeps stdin open and allocates a TTY when run from a terminal.
Use `exit` to return to the host. To confirm that you are inside the container,
run `test -f /.dockerenv && echo "inside robot-dev"` and `pwd` (expected:
`/srv/dev-workspace/repos/<user>`). Network interfaces match the host because
the container uses host networking. To run a command without opening a shell:

```bash
./robot-dev-enter shishujun 'id; pwd'
```

## Current container modes and devices

`robot-dev-start` manages one shared `robot-dev` container. Default `up` mode is
robot; specify `--mode dev` for ordinary development without robot device
mappings. Dev cameras are opt-in with `--camera d435i`, `d405`, or `both`.
Both modes share host network/IPC and NVIDIA runtime; dev mode is not a physical
hardware isolation boundary. Neither mode starts ROS drivers or configures CAN.
Host CAN auto-UP is managed separately as described below.

Robot mode resolves available serial, camera and audio devices by their host
identity. Missing devices and SDK enumeration problems produce warnings and are
omitted where possible. `plan` writes and validates the generated configuration
without recreating the container; `up` recreates it; `check` inspects the current
container. CAN status is read-only. Use a normal account for verification:

```bash
cd /srv/dev-workspace/infra
ROBOT_DEV_VERIFY_USER="$USER" ./robot-dev-start plan --mode robot
ROBOT_DEV_VERIFY_USER="$USER" ./robot-dev-start up --mode robot
ROBOT_DEV_VERIFY_USER="$USER" ./robot-dev-start check --mode robot
```

Stable host aliases and container paths:

| Device | Stable name or path |
| --- | --- |
| S200/C63A controller (USB serial `0002`) | `/dev/wheeltec_controller` |
| M10P LiDAR (USB serial `0001`) | `/dev/wheeltec_lidar` |
| MR20 radar (USB serial `0006`) | `/dev/wheeltec_mmwave_radar` |
| Microphone control serial (USB serial `0004`) | `/dev/wheeltec_mic` |
| D435i and D405 USB identity | `/dev/robot/cameras/<model>/usb` |
| Camera UVC diagnostic nodes | `/dev/robot/cameras/<model>/if-<USB-interface>-index-<index>` |
| ASTRA S | `/dev/robot/astra_s` |
| Piper USB-CAN diagnostic node | `/dev/robot/usb_can` |
| Piper SocketCAN interface | `can_arm` |
| Speaker control and playback | `/dev/robot/audio/speaker_control`, `/dev/robot/audio/speaker_playback` |
| Microphone control and capture | `/dev/robot/audio/mic_control`, `/dev/robot/audio/mic_capture` |

The consolidated host udev file is `99-nankai-robot-devices.rules`; install or
refresh host names with `sudo ./configure-host-device-names.sh`. Robot mode and
camera-enabled dev mode bind-mount host `/dev` at `/dev`, preserve host IPC and
grant USB (major 189) and V4L2 (major 81) character device access. Dev mode with
`--camera none` keeps its existing device configuration. These rules grant
access by major number, subject to host file permissions. RealSense selection is
still by SDK serial. Robot mode additionally permits ALSA (major 116); serial
control devices keep their individual mappings. Container mode stays unprivileged.

Reconnecting a camera updates its video nodes and udev links in the existing
container. Use `robot-dev-start check` to verify the connected selected cameras'
links and permissions under the verification user. Restart the affected camera
node if its driver cannot resume publishing after reconnect. With the recursive
`/dev` bind, the container uses the host SHM and devpts submounts. Verify that
`df -h /dev/shm` matches the host and that `docker exec -it robot-dev tty`
allocates a PTY on the target Docker and NVIDIA runtime versions.

The optional `compose.waypoint-patrol.yaml` is a manual chassis/LiDAR-only
profile and is not handled by `robot-dev-start`. It starts no patrol node and
does not configure CAN; select an image explicitly and coordinate its use as a
shared-container recreation.

## Piper USB-CAN on the host

The host udev rule matches the `gs_usb` adapter by USB serial
`002E001A5547571120343930`, names its SocketCAN interface `can_arm`, and runs
`ip link` to set 1 Mbps and bring it up. No systemd service or container
privilege is involved. The rule only handles device `add`; it does not take an
already-UP interface down or reset it. Replaying the add rule against an
already-UP adapter may make `ip` report an error rather than alter the active
link.

Install or remove the host rule with:

```bash
sudo ./configure-host-can-arm.sh install
sudo ./configure-host-can-arm.sh remove
```

Installation reloads udev rules but does not replay device events or change the
current CAN interface. Reconnect the adapter during a supervised maintenance
window to apply and verify the rule. Check the interface on the host and in the
host-networked container with:

```bash
ip -details link show can_arm
docker exec robot-dev ip -details link show can_arm
```

The expected state is `UP`, bitrate `1000000`, and `ERROR-ACTIVE`. Removing the
rule also removes the previous managed service/helper and CAN `.link` file; it
does not change the current interface state. The unrelated USB Ethernet `.link`
configuration remains managed by `configure-host-device-names.sh`.

## Nvblox

See [nvblox installation and validation](nvblox.md) for the pinned ARM64
`nvblox-runtime` image target and current-container verification results.
