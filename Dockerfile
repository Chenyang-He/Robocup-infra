ARG BASE_IMAGE=nvcr.io/nvidia/l4t-jetpack:r36.4.0@sha256:34ccf0f3b63c6da9eee45f2e79de9bf7fdf3beda9abfd72bbf285ae9d40bb673
# Default: rebuild the full toolchain. Maintenance can use an explicitly
# selected, previously validated image reference for the runtime dependency layer.
# Record and verify its resolved image ID before switching the shared container.
ARG RUNTIME_BASE=toolchain
ARG SERVO_RUNTIME_BASE=runtime
ARG PINOCCHIO_RUNTIME_BASE=nku/robot-dev:jp6.2-humble-isaac3.2-piper-v9-servo-reference@sha256:ba7d6b48e163c94b8041305defe450003f3546e7538abb96bdc3888ff8529f40
ARG PINOCCHIO_DEB_VERSION=4.0.0-2jammy.20260607.124225
ARG AUDIO_RUNTIME_BASE=nku/robot-dev:jp6.2-humble-isaac3.2-piper-v10-pinocchio
ARG YASMIN_AUDIO_RUNTIME_BASE=nku/robot-dev:jp6.2-humble-isaac3.2-piper-v11-audio
ARG NVBLOX_RUNTIME_BASE=nku/robot-dev:jp6.2-humble-isaac3.2-piper-v12-audio-yasmin6.1.2-servo-no-feedback-age@sha256:ecd5dbf22815ac46857fccb4ba9b11ad5aec9f27d8394667bd3dfd5eacd2e169
ARG RUST_RUNTIME_BASE=nku/robot-dev:jp6.2-humble-isaac3.2-v13-nvblox@sha256:58aa17a1daee1d4246a3017f42ba12e895fd162acd1eb686d9d12d8e56a33284
FROM ${BASE_IMAGE} AS toolchain

ARG DEBIAN_FRONTEND=noninteractive
ARG TZ=Asia/Shanghai
ARG ROS_DISTRO=humble
ARG INSTALL_GUI=0
ARG INSTALL_SLAM=0
ARG INSTALL_REALSENSE=0
ARG TEAM_GROUP=devteam
ARG TEAM_GID=1003
ARG TEAM_USERS="wheeltec:1000:1000 zhongche:1001:1004 wangpinbo:1002:1005 limingcheng:1003:1006 wanghaoyu:1004:1007 hechenyang:1005:1008 chenjiacheng:1006:1009 wangshaobo:1007:1010 shifengyuan:1008:1011 shishujun:1009:1012 meiyiwei:1010:1013"

ENV TZ=${TZ} \
    LANG=en_US.UTF-8 \
    LC_ALL=en_US.UTF-8 \
    ROS_DISTRO=${ROS_DISTRO} \
    NVIDIA_VISIBLE_DEVICES=all \
    NVIDIA_DRIVER_CAPABILITIES=all \
    PATH=/usr/local/cuda/bin:${PATH} \
    SHELL=/bin/bash

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      ca-certificates curl gnupg lsb-release locales tzdata \
      build-essential gcc g++ make cmake ninja-build ccache pkg-config \
      git git-lfs openssh-client rsync less vim tmux rhash \
      gdb strace lsof iproute2 iputils-ping usbutils \
      python3 python3-dev python3-pip python3-venv python3-setuptools python3-argcomplete \
 && locale-gen en_US.UTF-8 zh_CN.UTF-8 \
 && ln -snf /usr/share/zoneinfo/${TZ} /etc/localtime \
 && dpkg-reconfigure -f noninteractive tzdata \
 && rm -rf /var/lib/apt/lists/*

RUN curl -fsSL https://mirrors.ustc.edu.cn/rosdistro/ros.key \
      -o /usr/share/keyrings/ros-archive-keyring.gpg \
 && echo "deb [arch=arm64 signed-by=/usr/share/keyrings/ros-archive-keyring.gpg] http://mirrors.ustc.edu.cn/ros2/ubuntu jammy main" \
      > /etc/apt/sources.list.d/ros2.list \
 && apt-get update \
 && apt-get install -y --no-install-recommends \
      python3-colcon-common-extensions python3-rosdep python3-vcstool \
      ros-${ROS_DISTRO}-ros-base \
      ros-${ROS_DISTRO}-rmw-fastrtps-cpp \
      ros-${ROS_DISTRO}-rmw-cyclonedds-cpp \
 && rm -rf /var/lib/apt/lists/*

RUN rosdep init 2>/dev/null || test -f /etc/ros/rosdep/sources.list.d/20-default.list

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      libeigen3-dev libboost-all-dev libasio-dev \
      libpcl-dev libopencv-dev libopenni2-dev \
      libyaml-cpp-dev libtinyxml2-dev \
      libgstreamer1.0-dev libgstreamer-plugins-base1.0-dev \
      can-utils \
      ros-${ROS_DISTRO}-navigation2 \
      ros-${ROS_DISTRO}-nav2-bringup \
      ros-${ROS_DISTRO}-cv-bridge \
      ros-${ROS_DISTRO}-vision-msgs \
      ros-${ROS_DISTRO}-image-transport \
      ros-${ROS_DISTRO}-image-transport-plugins \
      ros-${ROS_DISTRO}-pcl-conversions \
      ros-${ROS_DISTRO}-pcl-ros \
      ros-${ROS_DISTRO}-robot-localization \
      ros-${ROS_DISTRO}-robot-state-publisher \
      ros-${ROS_DISTRO}-joint-state-publisher \
      ros-${ROS_DISTRO}-xacro \
      ros-${ROS_DISTRO}-tf2-tools \
 && if [ "${INSTALL_GUI}" = 1 ]; then apt-get install -y --no-install-recommends ros-${ROS_DISTRO}-desktop; fi \
 && if [ "${INSTALL_SLAM}" = 1 ]; then apt-get install -y --no-install-recommends ros-${ROS_DISTRO}-cartographer-ros ros-${ROS_DISTRO}-rtabmap-ros ros-${ROS_DISTRO}-slam-toolbox; fi \
 && if [ "${INSTALL_REALSENSE}" = 1 ]; then apt-get install -y --no-install-recommends ros-${ROS_DISTRO}-realsense2-camera ros-${ROS_DISTRO}-realsense2-camera-msgs; fi \
 && rm -rf /var/lib/apt/lists/*

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      ffmpeg \
      alsa-utils \
      pulseaudio-utils \
      libpcap0.8-dev \
      libuvc-dev \
      v4l-utils \
      ros-${ROS_DISTRO}-async-web-server-cpp \
      ros-${ROS_DISTRO}-camera-info-manager \
      ros-${ROS_DISTRO}-image-geometry \
      ros-${ROS_DISTRO}-image-publisher \
      ros-${ROS_DISTRO}-joy \
      ros-${ROS_DISTRO}-radar-msgs \
      ros-${ROS_DISTRO}-test-msgs \
      ros-${ROS_DISTRO}-tf-transformations \
      ros-${ROS_DISTRO}-turtlesim \
 && rm -rf /var/lib/apt/lists/*

RUN set -eux; \
    test -z "$(getent group ${TEAM_GROUP} || true)"; \
    test -z "$(getent group ${TEAM_GID} || true)"; \
    groupadd --gid "${TEAM_GID}" "${TEAM_GROUP}"; \
    for spec in ${TEAM_USERS}; do \
      username="${spec%%:*}"; rest="${spec#*:}"; uid="${rest%%:*}"; gid="${rest##*:}"; \
      test -z "$(getent passwd ${uid} || true)"; test -z "$(getent group ${gid} || true)"; \
      groupadd --gid "${gid}" "${username}"; \
      useradd --no-log-init --uid "${uid}" --gid "${gid}" --groups "${TEAM_GROUP},video,render,dialout" --home-dir "/srv/dev-workspace/homes/${username}" --create-home --shell /bin/bash "${username}"; \
    done

RUN git config --system user.useConfigOnly true \
 && printf '%s\n' \
      'source /opt/ros/${ROS_DISTRO}/setup.bash' \
      'export RMW_IMPLEMENTATION=${RMW_IMPLEMENTATION:-rmw_fastrtps_cpp}' \
      'export XDG_CACHE_HOME=${XDG_CACHE_HOME:-/srv/dev-workspace/cache/${USER}}' \
      'export PIP_CACHE_DIR=${PIP_CACHE_DIR:-/srv/dev-workspace/cache/${USER}/pip}' \
      'export CCACHE_DIR=${CCACHE_DIR:-/srv/dev-workspace/cache/${USER}/ccache}' \
      'umask 0002' \
      'if [ -n "${USER:-}" ]; then export TMPDIR=/tmp/${USER}; mkdir -p "${TMPDIR}"; fi' \
      > /etc/profile.d/robot-dev.sh \
 && printf '%s\n' '[ -r /etc/profile.d/robot-dev.sh ] && source /etc/profile.d/robot-dev.sh' >> /etc/bash.bashrc \
 && mkdir -p /srv/dev-workspace/repos /srv/dev-workspace/homes /srv/dev-workspace/cache \
 && chown root:${TEAM_GID} /srv/dev-workspace \
 && chmod 2770 /srv/dev-workspace

WORKDIR /srv/dev-workspace
CMD ["sleep", "infinity"]

ARG INSTALL_ISAAC_ROS=0
ARG ISAAC_ROS_RELEASE=3.2
ARG FOUNDATIONPOSE_DEB_VERSION=3.2.14-0jammy
ARG DEPTH_IMAGE_PROC_DEB_VERSION=3.2.5-0jammy

RUN set -eux; \
    if [ "${INSTALL_ISAAC_ROS}" = "1" ]; then \
      test "${ISAAC_ROS_RELEASE}" = "3.2"; \
      test "$(dpkg --print-architecture)" = "arm64"; \
      mkdir -p /opt/nvidia/isaac-install; \
      dpkg-query -W > /opt/nvidia/isaac-install/packages-before.tsv; \
      curl -fsSL --retry 3 \
        https://isaac.download.nvidia.com/isaac-ros/repos.key \
        -o /tmp/isaac-ros.key; \
      gpg --batch --yes --dearmor \
        -o /usr/share/keyrings/nvidia-isaac-ros.gpg \
        /tmp/isaac-ros.key; \
      printf '%s\n' \
        'deb [arch=arm64 signed-by=/usr/share/keyrings/nvidia-isaac-ros.gpg] https://isaac.download.nvidia.com/isaac-ros/release-3 jammy release-3.0' \
        > /etc/apt/sources.list.d/nvidia-isaac-ros.list; \
      printf '%s\n' \
        'Package: libnvinfer* libnvonnxparsers* tensorrt* python3-libnvinfer*' \
        'Pin: version 10.3.*' \
        'Pin-Priority: 1000' \
        > /etc/apt/preferences.d/isaac-tensorrt; \
      apt-get update; \
      apt-get install -y --no-install-recommends --no-remove \
        curl jq wget \
        ros-humble-rclcpp-components \
        ros-humble-vision-msgs \
        "ros-humble-isaac-ros-foundationpose=${FOUNDATIONPOSE_DEB_VERSION}" \
        "ros-humble-gxf-isaac-foundationpose=${FOUNDATIONPOSE_DEB_VERSION}" \
        "ros-humble-isaac-ros-depth-image-proc=${DEPTH_IMAGE_PROC_DEB_VERSION}"; \
      curl -fL --retry 3 \
        https://github.com/CVCUDA/CV-CUDA/releases/download/v0.5.0-beta/nvcv-lib-0.5.0_beta_DP-cuda12-aarch64-linux.deb \
        -o /tmp/isaac-nvcv-lib.deb; \
      apt-get install -y --no-remove /tmp/isaac-nvcv-lib.deb; \
      ldconfig; \
      dpkg-query -W > /opt/nvidia/isaac-install/packages-after.tsv; \
      rm -f /tmp/isaac-ros.key /tmp/isaac-nvcv-lib.deb; \
      rm -rf /var/lib/apt/lists/*; \
    fi

# The 3.2.14 tracking component omits this installed GXF library from its RUNPATH.
RUN set -eux; \
    if [ "${INSTALL_ISAAC_ROS}" = "1" ]; then \
      test -f /opt/ros/humble/share/gxf_isaac_message_compositor/gxf/lib/libgxf_isaac_message_compositor.so; \
      printf '%s\n' /opt/ros/humble/share/gxf_isaac_message_compositor/gxf/lib \
        > /etc/ld.so.conf.d/isaac-message-compositor.conf; \
      ldconfig; \
    fi


# PiperX + ViSP 开发依赖
ARG PYAGXARM_COMMIT=a13cd89fe17347dcced1f8c1d26ab2ed0c8a0d1b
ARG VISP_DEB_VERSION=3.7.0-8jammy.20260605.145254

# 1. 系统和 ROS 依赖
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends \
      python3-numpy \
      python3-scipy \
      python3-wheel \
      ethtool \
      libjpeg-dev \
      libpng-dev \
      libtiff-dev \
      libxml2-dev \
      libusb-1.0-0-dev \
      libv4l-dev \
      zlib1g-dev \
      ros-${ROS_DISTRO}-ros2-control \
      ros-${ROS_DISTRO}-ros2-controllers \
      ros-${ROS_DISTRO}-controller-manager \
      ros-${ROS_DISTRO}-control-msgs \
      ros-${ROS_DISTRO}-trajectory-msgs \
      ros-${ROS_DISTRO}-topic-tools \
      ros-${ROS_DISTRO}-rosidl-default-generators \
      ros-${ROS_DISTRO}-rosidl-default-runtime; \
    rm -rf /var/lib/apt/lists/*

# 2. PiperX Python SDK
# 使用系统 Python，保证 ROS Python 节点能够直接导入。
# NumPy/SciPy 由 apt 提供，不通过 pip 升级。
RUN set -eux; \
    mkdir -p /opt/piper/sources; \
    git clone https://github.com/agilexrobotics/pyAgxArm.git \
      /opt/piper/sources/pyAgxArm; \
    git -C /opt/piper/sources/pyAgxArm checkout --detach \
      "${PYAGXARM_COMMIT}"; \
    test "$(git -C /opt/piper/sources/pyAgxArm rev-parse HEAD)" \
      = "${PYAGXARM_COMMIT}"; \
    python3 -m pip install --no-cache-dir \
      "python-can==4.3.1" \
      "typing-extensions==4.12.2"; \
    python3 -m pip install --no-cache-dir --no-deps \
      /opt/piper/sources/pyAgxArm; \
    python3 -c \
      'import pyAgxArm, can; from importlib.metadata import version; print("pyAgxArm:", version("pyAgxArm")); print("python-can:", version("python-can"))'

# 3. ViSP C++ 开发库：与 Humble rosdep 的 visp 键使用同一个 apt 包。
# 必须从 toolchain 完整构建，不能继承含 /usr/local ViSP 的旧 runtime 镜像。
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends \
      "ros-${ROS_DISTRO}-visp=${VISP_DEB_VERSION}"; \
    test "$(dpkg-query -W -f='${Version}' "ros-${ROS_DISTRO}-visp")" \
      = "${VISP_DEB_VERSION}"; \
    test ! -e /usr/local/lib/cmake/visp/VISPConfig.cmake; \
    test ! -d /usr/local/include/visp3; \
    ldconfig; \
    rm -rf /var/lib/apt/lists/*

# 4. 保存镜像实际安装版本，便于后续复核
RUN set -eux; \
    mkdir -p /opt/piper/install-manifest; \
    dpkg-query -W > /opt/piper/install-manifest/debian-packages.tsv; \
    python3 -m pip freeze \
      > /opt/piper/install-manifest/python-packages.txt; \
    printf 'pyAgxArm=%s\n' \
      "${PYAGXARM_COMMIT}" \
      > /opt/piper/install-manifest/source-commits.txt

# Install shared workspace dependencies in the final stage so they are applied
# both to a full toolchain build and to maintenance based on a validated image.
FROM ${RUNTIME_BASE} AS runtime
ARG ROS_DISTRO=humble
ARG INSTALL_PIPER_MOVEIT=1
LABEL org.nankai.robot-dev.moveit="${INSTALL_PIPER_MOVEIT}"
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends --no-remove \
      fonts-noto python3-can ros-${ROS_DISTRO}-example-interfaces; \
    if [ "${INSTALL_PIPER_MOVEIT}" = "1" ]; then \
      apt-get install -y --no-install-recommends --no-remove \
        ros-${ROS_DISTRO}-moveit \
        ros-${ROS_DISTRO}-moveit-msgs \
        ros-${ROS_DISTRO}-moveit-servo \
        ros-${ROS_DISTRO}-joint-state-publisher-gui; \
    elif [ "${INSTALL_PIPER_MOVEIT}" != "0" ]; then \
      echo "INSTALL_PIPER_MOVEIT must be 0 or 1" >&2; exit 2; \
    fi; \
    mkdir -p /opt/piper/install-manifest; \
    dpkg-query -W > /opt/piper/install-manifest/debian-packages.tsv; \
    python3 -m pip freeze > /opt/piper/install-manifest/python-packages.txt; \
    printf 'INSTALL_PIPER_MOVEIT=%s\n' "${INSTALL_PIPER_MOVEIT}" \
      > /opt/piper/install-manifest/build-options.txt; \
    rm -rf /var/lib/apt/lists/*

# Optional, reproducible Servo image. The project build_image.py supplies only
# pinned source/patch inputs and selects the reviewed V8 base. No apt mutation.
FROM ${SERVO_RUNTIME_BASE} AS servo-reference-build
COPY servo-reference/ /opt/servo-input/
RUN cd /opt/servo-input && sha256sum -c build-inputs.sha256 && bash image/build.sh
RUN python3 -c 'import json, pathlib, tarfile; root=pathlib.Path("/opt/servo-input"); m=json.loads((root/"image/manifest.json").read_text()); t=tarfile.open(root/"upstream.tar.gz"); pathlib.Path("/opt/nankai/moveit_servo/provenance/LICENSE.moveit2.txt").write_bytes(t.extractfile("moveit2-"+m["upstream_commit"]+"/LICENSE.txt").read())'

FROM ${SERVO_RUNTIME_BASE} AS servo-reference
COPY --from=servo-reference-build /opt/nankai/moveit_servo /opt/nankai/moveit_servo
COPY servo-reference/image/servo-env.bash /etc/profile.d/zz-nankai-servo.sh
# robot-dev-enter uses a login shell; interactive non-login shells use bashrc.
RUN chmod -R a+rX /opt/nankai/moveit_servo && \
    chmod 644 /etc/profile.d/zz-nankai-servo.sh && \
    printf '\n%s\n' '[ -r /etc/profile.d/zz-nankai-servo.sh ] && . /etc/profile.d/zz-nankai-servo.sh' >> /etc/bash.bashrc
LABEL org.nankai.robot-dev.servo="nankai-servo-reference-20260929-v1"

# Optional Pinocchio image based on the reviewed V9 Servo image. Install the
# ROS binary package without upgrading or removing the validated base packages.
FROM ${PINOCCHIO_RUNTIME_BASE} AS pinocchio-runtime
ARG ROS_DISTRO=humble
ARG PINOCCHIO_DEB_VERSION=4.0.0-2jammy.20260607.124225
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends --no-upgrade --no-remove \
      ros-${ROS_DISTRO}-pinocchio=${PINOCCHIO_DEB_VERSION}; \
    mkdir -p /opt/piper/install-manifest; \
    dpkg-query -W > /opt/piper/install-manifest/debian-packages.tsv; \
    printf 'PINOCCHIO_DEB_VERSION=%s\n' "${PINOCCHIO_DEB_VERSION}" \
      >> /opt/piper/install-manifest/build-options.txt; \
    rm -rf /var/lib/apt/lists/*
LABEL org.nankai.robot-dev.pinocchio="${PINOCCHIO_DEB_VERSION}"

# Optional audio dependency layer on a verified existing development image.
# Build and validate this target before coordinating shared-container migration.
FROM ${AUDIO_RUNTIME_BASE} AS audio-runtime
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends --no-upgrade --no-remove alsa-utils; \
    mkdir -p /opt/nankai/audio/install-manifest; \
    dpkg-query -W > /opt/nankai/audio/install-manifest/debian-packages.tsv; \
    command -v arecord; \
    command -v aplay; \
    rm -rf /var/lib/apt/lists/*
LABEL org.nankai.robot-dev.audio="alsa-utils"

# Merge the verified V11 audio dependency layer with the YASMIN 6.1.2
# ROS adapter dependency. Existing packages must not be upgraded or removed.
FROM ${YASMIN_AUDIO_RUNTIME_BASE} AS yasmin-audio-runtime
ARG EXAMPLE_INTERFACES_DEB_VERSION=0.9.3-2jammy.20260907.210328
RUN set -eux; \
    mkdir -p /opt/nankai/yasmin-audio/install-manifest; \
    dpkg-query -W > /opt/nankai/yasmin-audio/install-manifest/packages-before.tsv; \
    apt-get update; \
    apt-get install -y --no-install-recommends --no-upgrade --no-remove \
      "ros-humble-example-interfaces=${EXAMPLE_INTERFACES_DEB_VERSION}"; \
    test "$(dpkg-query -W -f='${Version}' ros-humble-example-interfaces)" \
      = "${EXAMPLE_INTERFACES_DEB_VERSION}"; \
    dpkg-query -W > /opt/nankai/yasmin-audio/install-manifest/packages-after.tsv; \
    cp /opt/nankai/yasmin-audio/install-manifest/packages-after.tsv \
      /opt/piper/install-manifest/debian-packages.tsv; \
    python3 -m pip freeze > /opt/piper/install-manifest/python-packages.txt; \
    printf 'EXAMPLE_INTERFACES_DEB_VERSION=%s\n' "${EXAMPLE_INTERFACES_DEB_VERSION}" \
      >> /opt/piper/install-manifest/build-options.txt; \
    command -v arecord; command -v aplay; \
    test -f /opt/ros/humble/share/example_interfaces/cmake/example_interfacesConfig.cmake; \
    rm -rf /var/lib/apt/lists/*
LABEL org.nankai.robot-dev.yasmin-dependencies="6.1.2"

# Nvblox core, ROS node, Nav2 and RViz plugins on the verified V12 image.
# Select --target nvblox-runtime; the full example/model stack is not required.
FROM ${NVBLOX_RUNTIME_BASE} AS nvblox-runtime
ARG NVBLOX_DEB_VERSION=3.2.5-0jammy
RUN set -eux; \
    mkdir -p /opt/nankai/nvblox/install-manifest; \
    dpkg-query -W > /opt/nankai/nvblox/install-manifest/packages-before.tsv; \
    apt-get update; \
    apt-get install -y --no-install-recommends --no-upgrade --no-remove \
      "ros-humble-nvblox-msgs=${NVBLOX_DEB_VERSION}" \
      "ros-humble-nvblox-nav2=${NVBLOX_DEB_VERSION}" \
      "ros-humble-nvblox-ros=${NVBLOX_DEB_VERSION}" \
      "ros-humble-nvblox-ros-common=${NVBLOX_DEB_VERSION}" \
      "ros-humble-nvblox-ros-python-utils=${NVBLOX_DEB_VERSION}" \
      "ros-humble-nvblox-rviz-plugin=${NVBLOX_DEB_VERSION}"; \
    dpkg-query -W > /opt/nankai/nvblox/install-manifest/packages-after.tsv; \
    rm -rf /var/lib/apt/lists/*
LABEL org.nankai.robot-dev.nvblox="${NVBLOX_DEB_VERSION}"

# Rust required by SAM3 tokenizers; retain the complete validated V13 environment.
# Toolchains are shared read-only; Cargo downloads use each developer's CARGO_HOME.
FROM ${RUST_RUNTIME_BASE} AS rust-runtime
USER root
ENV RUSTUP_HOME=/opt/rustup
RUN curl --proto '=https' --tlsv1.2 -fsSL https://sh.rustup.rs -o /tmp/rustup-init.sh \
 && CARGO_HOME=/opt/cargo sh /tmp/rustup-init.sh -y --no-modify-path --profile minimal --default-toolchain 1.90.0 \
 && chmod -R a+rX /opt/rustup /opt/cargo \
 && rm /tmp/rustup-init.sh
ENV PATH=/opt/cargo/bin:${PATH}
LABEL org.nankai.robot-dev.rust="1.90.0"

# The deployed V14 already contains the robot stack and the other team users.
FROM nku/robot-dev:jp6.2-humble-isaac3.2-v14-rust1.90.0 AS desktop-runtime
RUN groupadd --gid 1000 wheeltec \
 && useradd --no-log-init --uid 1000 --gid 1000 --groups devteam,video,render,dialout \
      --home-dir /srv/dev-workspace/homes/wheeltec --create-home --shell /bin/bash wheeltec

# Preserve the existing empty-context/default build; select --target
# servo-reference explicitly through the project's checked build helper.
FROM runtime AS default-runtime
