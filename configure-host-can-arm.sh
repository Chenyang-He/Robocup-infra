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
for command_name in install cp rm systemctl udevadm; do
  if ! command -v "${command_name}" >/dev/null 2>&1; then
    echo "Missing required command: ${command_name}" >&2
    exit 1
  fi
done
if [[ ${action} == install && ! -f ${rule_source} ]]; then
  echo "Missing source rule: ${rule_source}" >&2
  exit 1
fi

paths=("${rule_target}" "${legacy_rule}" "${legacy_service}" "${legacy_helper}" "${legacy_link}")
for path in "${paths[@]}"; do
  if [[ -d ${path} && ! -L ${path} ]]; then
    echo "Refusing to replace a directory at configuration path: ${path}" >&2
    exit 1
  fi
done

backup_dir="/var/backups/nankai-can-arm/$(date +%Y%m%d-%H%M%S)-$$"
install -d -o root -g root -m 0700 "${backup_dir}"
for path in "${paths[@]}"; do
  if [[ -e ${path} || -L ${path} ]]; then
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

# Retire the old systemd indirection; the current CAN interface is left untouched.
if systemctl cat nankai-can-arm.service >/dev/null 2>&1; then
  systemctl stop nankai-can-arm.service
fi
rm -f -- "${rule_target}" "${legacy_rule}" "${legacy_service}" "${legacy_helper}" "${legacy_link}"
install -D -o root -g root -m 0644 "${rule_source}" "${rule_target}"
udevadm control --reload-rules
systemctl daemon-reload
echo "Installed direct udev CAN configuration. The current interface was not changed; reconnect the adapter to apply it."
