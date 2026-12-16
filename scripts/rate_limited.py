"""Run a runner script with its model requests held under one shared requests-per-minute limit (Linux).

    CLB_RPM=90 python scripts/rate_limited.py scripts/run_group_batch.py --output ... --model ...

The gateway limits one API key to 100 requests a minute. A request above that is refused, and a run that
is refused long enough is thrown away and started again, so it is cheaper to wait before sending. Every
process that shares CLB_RPM_STATE (default /dev/shm/clb-rpm) shares the limit. Nothing about the run
itself changes: the same requests are sent, only later.
"""

import fcntl
import os
import runpy
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from case_lifecycle_bench import model_agent  # noqa: E402

LIMIT = int(os.environ.get("CLB_RPM", "90"))
STATE = os.environ.get("CLB_RPM_STATE", "/dev/shm/clb-rpm")
_send = model_agent.urlopen


def _wait_for_slot():
    """Return once fewer than LIMIT requests were sent in the last 60 seconds, and count this one."""
    while True:
        with open(STATE, "a+", encoding="ascii") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            handle.seek(0)
            now = time.time()
            sent = [value for value in map(float, handle.read().split()) if now - value < 60]
            if len(sent) < LIMIT:
                sent.append(now)
                wait = 0
            else:
                wait = 60 - (now - sent[0])
            handle.seek(0)
            handle.truncate()
            handle.write("\n".join(f"{value:.3f}" for value in sent))
        if not wait:
            return
        time.sleep(wait + 0.05)


def limited_urlopen(*args, **kwargs):
    _wait_for_slot()
    return _send(*args, **kwargs)


if __name__ == "__main__":
    model_agent.urlopen = limited_urlopen
    script = sys.argv[1]
    sys.argv = sys.argv[1:]
    runpy.run_path(script, run_name="__main__")
