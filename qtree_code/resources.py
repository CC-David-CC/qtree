"""Fixed Linux telemetry. Does not read files in user projects."""

import json
import os
import shutil
from pathlib import Path


def usage():
    data = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        k, value, *_ = line.split()
        if k in ("MemTotal:", "MemAvailable:"):
            data[k[:-1]] = int(value) * 1024
    disks = []
    seen = set()
    for folder in [
        str(Path.home()),
        "/",
        *[
            l.split()[1]
            for l in Path("/proc/mounts").read_text().splitlines()
            if l.startswith("/dev/")
            and l.split()[1].startswith(("/mnt/", "/data", "/srv/", "/var/lib/"))
        ],
    ]:
        try:
            device = os.stat(folder).st_dev
            if device in seen:
                continue
            size = shutil.disk_usage(folder)
            disks.append(
                dict(
                    mount="Home" if folder == str(Path.home()) else folder,
                    free=size.free,
                    total=size.total,
                )
            )
            seen.add(device)
        except OSError:
            continue
    return dict(total=data["MemTotal"], free=data["MemAvailable"], disks=disks[:12])


if __name__ == "__main__":
    print(json.dumps(usage()))
