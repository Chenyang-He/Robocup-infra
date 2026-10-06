#!/usr/bin/env bash
# Install or remove the Piper USB-CAN udev rule.
set -euo pipefail

infra_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
action=${1:-install}
if [[ $# -gt 1 || ( ${action} != install && ${action} != remove ) ]]; then
  echo "Usage: sudo $0 install | remove" >&2
  exit 2
fi
if [[ ${EUID} -ne 0 ]]; then
  echo "Host root authentication is required. Run this script with sudo." >&2
  exit 1
fi

rule_source="${infra_dir}/99-nankai-can-arm.rules"
rule_target=/etc/udev/rules.d/99-nankai-can-arm.rules
legacy_rule=/etc/udev/rules.d/99-nankai-can-arm-autoup.rules
legacy_service=/etc/systemd/system/nankai-can-arm.service
legacy_helper=/usr/local/sbin/nankai-can-arm-up
legacy_link=/etc/systemd/network/10-nankai-can-arm.link
marker='# Piper USB-CAN: the adapter serial is the identity; do not use USB or canN order.'
legacy_rule_marker='# Nankai can_arm auto-up'
legacy_unit_marker='# Nankai can_arm auto-UP'
link_marker='# Persistent name for the Piper/candleLight USB-CAN adapter.'

for command_name in install cp grep rm systemctl udevadm; do
  if ! command -v "${command_name}" >/dev/null 2>&1; then
    echo "Missing required command: ${command_name}" >&2
    exit 1
  fi
done
if [[ ${action} == install && ! -f ${rule_source} ]]; then
  echo "Missing source rule: ${rule_source}" >&2
  exit 1
fi

check_managed_file() {
  local path=$1 expected_marker=$2
  [[ -e ${path} || -L ${path} ]] || return 0
  if [[ -L ${path} || ! -f ${path} ]] || ! grep -Fxq "${expected_marker}" "${path}"; then
    echo "Refusing to overwrite/remove unmanaged file: ${path}" >&2
    exit 1
  fi
}

check_managed_file "${rule_target}" "${marker}"
check_managed_file "${legacy_rule}" "${legacy_rule_marker}"
check_managed_file "${legacy_service}" "${legacy_unit_marker}"
check_managed_file "${legacy_helper}" "${legacy_unit_marker}"
check_managed_file "${legacy_link}" "${link_marker}"

backup_dir="/var/backups/nankai-can-arm/$(date +%Y%m%d-%H%M%S)-$$"
install -d -o root -g root -m 0700 "${backup_dir}"
for path in "${rule_target}" "${legacy_rule}" "${legacy_service}" "${legacy_helper}" "${legacy_link}"; do
  if [[ -f ${path} ]]; then
    cp -a -- "${path}" "${backup_dir}/"
  fi
done
echo "Previous managed files backed up in ${backup_dir}"

if [[ ${action} == remove ]]; then
  if systemctl cat nankai-can-arm.service >/dev/null 2>&1; then
    systemctl stop nankai-can-arm.service
  fi
  rm -f -- "${rule_target}" "${legacy_rule}" "${legacy_service}" "${legacy_helper}" "${legacy_link}"
  udevadm control --reload-rules
  systemctl daemon-reload
  echo "CAN udev configuration removed; current interface state was not changed."
  exit 0
fi

# Install the replacement trigger before retiring the old systemd indirection.
install -D -o root -g root -m 0644 "${rule_source}" "${rule_target}"
if systemctl cat nankai-can-arm.service >/dev/null 2>&1; then
  systemctl stop nankai-can-arm.service
fi
rm -f -- "${legacy_rule}" "${legacy_service}" "${legacy_helper}" "${legacy_link}"
udevadm control --reload-rules
systemctl daemon-reload
echo "Installed direct udev CAN configuration. The current interface was not changed; reconnect the adapter to apply it."
