#!/usr/bin/env bash

set -euo pipefail

RULE_SOURCE="/srv/dev-workspace/infra/99-nankai-robot-devices.rules"
RULE_INSTALLED="/etc/udev/rules.d/99-nankai-robot-devices.rules"
CAN_LINK_SOURCE="${INFRA_DIR:-/srv/dev-workspace/infra}/10-nankai-can-arm.link"
ETH_LINK_SOURCE="${INFRA_DIR:-/srv/dev-workspace/infra}/10-nankai-robot-usb-eth.link"
NETWORK_DIR=/etc/systemd/network
RULE_MARKER="# BEGIN Nankai persistent net and camera names"

if [[ ${EUID} -ne 0 ]]; then
  echo "错误：请使用 sudo 执行此脚本。" >&2
  exit 1
fi

for command_name in udevadm ip install cp grep find readlink; do
  if ! command -v "${command_name}" >/dev/null 2>&1; then
    echo "错误：缺少命令 ${command_name}。" >&2
    exit 1
  fi
done

if [[ ! -f ${RULE_SOURCE} ]]; then
  echo "错误：找不到规则源文件 ${RULE_SOURCE}。" >&2
  exit 1
fi

find_netdev_by_usb_serial() {
  local expected_serial=$1
  local net_path properties

  for net_path in /sys/class/net/*; do
    [[ -e ${net_path} ]] || continue
    properties=$(udevadm info -q property -p "${net_path}" 2>/dev/null || true)
    if grep -Fxq "ID_SERIAL_SHORT=${expected_serial}" <<<"${properties}"; then
      basename "${net_path}"
      return 0
    fi
  done

  return 1
}

rename_down_interface() {
  local expected_serial=$1
  local target_name=$2
  local current_name state carrier

  if [[ -e /sys/class/net/${target_name} ]]; then
    echo "已存在接口 ${target_name}。"
    return 0
  fi

  if ! current_name=$(find_netdev_by_usb_serial "${expected_serial}"); then
    echo "提示：序列号 ${expected_serial} 当前未生成网络接口；持久化规则将在设备下次出现时生效。"
    return 0
  fi

  state=$(cat "/sys/class/net/${current_name}/operstate")
  if [[ ${state} != "down" ]]; then
    echo "错误：接口 ${current_name} 当前状态为 ${state}，拒绝自动重命名。" >&2
    exit 1
  fi

  carrier=$(cat "/sys/class/net/${current_name}/carrier" 2>/dev/null || echo 0)
  if [[ ${carrier} != "0" ]]; then
    echo "错误：接口 ${current_name} 当前存在链路载波，拒绝自动重命名。" >&2
    exit 1
  fi

  # operstate=down does not imply the administrative UP flag is clear. A netdev
  # must be administratively down before the kernel permits it to be renamed.
  ip link set dev "${current_name}" down
  ip link set dev "${current_name}" name "${target_name}"
  echo "已将 ${current_name} 重命名为 ${target_name}，接口仍保持 DOWN。"
}

if ! grep -Fq "${RULE_MARKER}" "${RULE_SOURCE}"; then
  backup_path="${RULE_SOURCE}.bak-$(date +%Y%m%d-%H%M%S)"
  cp -a "${RULE_SOURCE}" "${backup_path}"

  tee -a "${RULE_SOURCE}" >/dev/null <<'RULES'

# BEGIN Nankai persistent net and camera names
# Match the Piper USB-CAN adapter by its unique USB serial, not by USB position.

# Match the ASIX USB Ethernet adapter by its unique hardware serial.

# A RealSense exposes multiple V4L2 nodes. Serial + USB interface + V4L2 index
# gives each node a stable path independent of /dev/videoN enumeration order.
SUBSYSTEM=="video4linux", ATTRS{idVendor}=="8086", ATTRS{idProduct}=="0b3a", ATTRS{serial}=="261443062945", SYMLINK+="robot/cameras/d435i/if-$env{ID_USB_INTERFACE_NUM}-index-$attr{index}"
SUBSYSTEM=="video4linux", ATTRS{idVendor}=="8086", ATTRS{idProduct}=="0b5b", ATTRS{serial}=="255323074186", SYMLINK+="robot/cameras/d405/if-$env{ID_USB_INTERFACE_NUM}-index-$attr{index}"
# END Nankai persistent net and camera names
RULES

  echo "已备份原规则到 ${backup_path}。"
else
  echo "持久化规则已存在，不重复追加。"
fi

install -m 0644 "${RULE_SOURCE}" "${RULE_INSTALLED}"
install -d -m 0755 "${NETWORK_DIR}"
install -m 0644 "${CAN_LINK_SOURCE}" "${NETWORK_DIR}/10-nankai-can-arm.link"
install -m 0644 "${ETH_LINK_SOURCE}" "${NETWORK_DIR}/10-nankai-robot-usb-eth.link"
udevadm control --reload-rules
udevadm trigger --action=add --subsystem-match=video4linux
udevadm settle

rename_down_interface "002E001A5547571120343930" "can_arm"
rename_down_interface "006C1FF7BF7461" "robot_usb_eth"

echo
echo "宿主机持久化设备接口："
for device_path in \
  /dev/wheeltec_controller \
  /dev/wheeltec_lidar \
  /dev/wheeltec_mmwave_radar \
  /dev/robot/astra_s \
  /dev/robot/usb_can; do
  if [[ -e ${device_path} ]]; then
    echo "  ${device_path} -> $(readlink -f "${device_path}")"
  else
    echo "  ${device_path} -> 当前不存在"
  fi
done

find /dev/robot/cameras -maxdepth 3 -type l -printf '  %p -> %l\n' 2>/dev/null | sort || true

echo
ip -brief link show can_arm 2>/dev/null || true
ip -brief link show robot_usb_eth 2>/dev/null || true
echo "完成：脚本没有启用 CAN、设置 CAN 波特率或发送 CAN 帧。"
