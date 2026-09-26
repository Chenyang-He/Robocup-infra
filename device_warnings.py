"""Device availability warnings: stderr and a persistent per-user log."""
from datetime import datetime, timezone
import os
from pathlib import Path
import sys


def warning(message):
    user = os.environ.get('ROBOT_DEV_VERIFY_USER') or os.environ.get('USER', 'unknown')
    path = Path(os.environ.get('ROBOT_DEVICE_WARNING_LOG',
                f'/srv/dev-workspace/cache/{user}/device-preflight.log'))
    line = f'{datetime.now(timezone.utc).isoformat()} WARNING {message}'
    color = '\033[33m' if sys.stderr.isatty() else ''
    reset = '\033[0m' if color else ''
    print(f'{color}{line}{reset}', file=sys.stderr, flush=True)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('a', encoding='utf-8') as stream:
            stream.write(line + '\n')
    except OSError as error:
        print(f'WARNING cannot write device warning log {path}: {error}', file=sys.stderr)
