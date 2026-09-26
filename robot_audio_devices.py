"""Resolve the two audio cards by USB identity, never by ALSA card order."""
import glob
import os
import re
import subprocess
from pathlib import Path

from device_warnings import warning


def resolve_audio(warn=None):
    identities = {
        "SPEAKER": ("0d8c", "0012", None, "p", "PLAYBACK"),
        "MIC": ("2207", "0001", "bc00144082118722410", "c", "CAPTURE"),
    }
    cards = []
    for control in glob.glob("/dev/snd/controlC*"):
        output = subprocess.check_output(
            ["udevadm", "info", "--query=property", f"--name={control}"], text=True)
        props = dict(line.split("=", 1) for line in output.splitlines() if "=" in line)
        cards.append((control, props))
    result = {}
    for role, (vendor, product, serial, direction, stream) in identities.items():
        matches = [path for path, props in cards
                   if props.get("ID_VENDOR_ID") == vendor
                   and props.get("ID_MODEL_ID") == product
                   and (serial is None or props.get("ID_SERIAL_SHORT") == serial)]
        try:
            if len(matches) != 1:
                raise RuntimeError(f"{role}: expected one matching USB audio card, found {len(matches)}")
            control = matches[0]
            card = re.fullmatch(r"/dev/snd/controlC(\d+)", control).group(1)
            selected = {f"{role}_CONTROL": control,
                        f"{role}_{stream}": f"/dev/snd/pcmC{card}D0{direction}"}
            for key, path in selected.items():
                alias = Path("/dev/robot/audio") / key.lower()
                if not alias.is_symlink() or str(alias.resolve()) != path:
                    raise RuntimeError(f"Missing/stale stable audio alias: {alias}; install and apply udev rules")
                if not Path(path).is_char_device() or not os.access(path, os.R_OK | os.W_OK):
                    raise RuntimeError(f"Audio device not readable/writable: {path}")
            result.update(selected)
        except (OSError, RuntimeError) as error:
            if warn is None:
                raise
            warn(str(error) + "; skipping this audio card, continuing.")
    return result


if __name__ == "__main__":
    try:
        for key, path in resolve_audio(warn=warning).items():
            print(f"{key}={path}")
    except (OSError, RuntimeError) as error:
        raise SystemExit(str(error))
