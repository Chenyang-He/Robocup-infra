#!/usr/bin/env bash

set -euo pipefail

kernel_release="$(uname -r)"
upstream_version="${kernel_release%%-*}"
upstream_tag="v${upstream_version}"
module_root="/srv/dev-workspace/cache/kernel-modules/gs_usb-${kernel_release}"
source_url="https://raw.githubusercontent.com/gregkh/linux/${upstream_tag}/drivers/net/can/usb/gs_usb.c"
build_dir="${module_root}/build"
installed_module="/lib/modules/${kernel_release}/updates/gs_usb.ko"

if [[ ${EUID} -ne 0 ]]; then
  echo "错误：请使用 sudo 执行此脚本。" >&2
  exit 1
fi

for command_name in curl make modinfo depmod modprobe sha256sum install; do
  if ! command -v "${command_name}" >/dev/null 2>&1; then
    echo "错误：缺少命令 ${command_name}。" >&2
    exit 1
  fi
done

kernel_build="$(readlink -f "/lib/modules/${kernel_release}/build")"
if [[ ! -f ${kernel_build}/Makefile || ! -f ${kernel_build}/Module.symvers ]]; then
  echo "错误：当前内核 ${kernel_release} 的匹配头文件或 Module.symvers 不完整。" >&2
  exit 2
fi

install -d -m 0755 "${build_dir}"
curl --fail --location --retry 3 --output "${build_dir}/gs_usb.c" "${source_url}"

cat >"${build_dir}/Makefile" <<'MAKEFILE'
obj-m += gs_usb.o
MAKEFILE

make -C "${kernel_build}" M="${build_dir}" clean
make -C "${kernel_build}" M="${build_dir}" modules

built_vermagic="$(modinfo -F vermagic "${build_dir}/gs_usb.ko")"
if [[ ${built_vermagic%% *} != "${kernel_release}" ]]; then
  echo "错误：模块 vermagic ${built_vermagic} 与运行内核 ${kernel_release} 不匹配。" >&2
  exit 3
fi

source_sha256="$(sha256sum "${build_dir}/gs_usb.c" | awk '{print $1}')"
module_sha256="$(sha256sum "${build_dir}/gs_usb.ko" | awk '{print $1}')"
cat >"${module_root}/SOURCE_INFO" <<INFO
kernel_release=${kernel_release}
upstream_tag=${upstream_tag}
source_url=${source_url}
source_sha256=${source_sha256}
module_sha256=${module_sha256}
INFO

install -D -m 0644 "${build_dir}/gs_usb.ko" "${installed_module}"
depmod -a "${kernel_release}"

if ! lsmod | awk '{print $1}' | grep -qx gs_usb; then
  modprobe gs_usb
else
  echo "提示：gs_usb 已加载；已更新磁盘模块，不热卸载当前设备驱动。"
fi

echo "已安装 ${installed_module}"
echo "源码：${source_url}"
echo "源码 SHA-256：${source_sha256}"
echo "模块 SHA-256：${module_sha256}"

if [[ -d /sys/class/net/can_arm ]]; then
  arm_state="$(cat /sys/class/net/can_arm/operstate)"
  if [[ ${arm_state} != "down" ]]; then
    echo "错误：can_arm 状态为 ${arm_state}；本脚本未修改该接口。" >&2
    exit 4
  fi
  echo "can_arm 已存在并保持 DOWN；未配置波特率、未启用、未发送 CAN 帧。"
else
  echo "USB-CAN 当前未连接；设备下次出现时将由 modalias 自动加载 gs_usb。"
fi
