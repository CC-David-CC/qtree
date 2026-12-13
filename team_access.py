"""Enroll a single-operator fleet over already trusted administrator SSH routes."""

import argparse
import json
import os
import re
import shlex
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

BASE = Path.home() / ".config/qtree/ssh"
HOST = r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}"
SSH = [
    "ssh",
    "-T",
    "-oBatchMode=yes",
    "-oStrictHostKeyChecking=yes",
    "-oForwardAgent=no",
    "-oConnectTimeout=8",
]
TAG = "qtree-restricted-v1"


def local_name():
    """Use a verified enrollment alias only on its pinned system hostname."""
    actual = socket.gethostname()
    try:
        peers = json.loads((BASE / "peers.json").read_text())
    except FileNotFoundError:
        return actual
    if "hostname" not in peers:
        return actual
    alias = peers["host"]
    if (
        peers["hostname"] != actual
        or not re.fullmatch(HOST, alias)
        or alias not in peers["hosts"]
    ):
        raise ValueError(
            "Host identity changed. Check the enrollment from an administrator host."
        )
    return alias


def hostnames(hosts, bindings):
    expected = dict.fromkeys(hosts)
    for pair in bindings:
        alias, _, name = pair.partition("=")
        if alias not in expected or expected[alias] or not re.fullmatch(HOST, name):
            raise ValueError(
                "Supply one --hostname ALIAS=SYSTEM_NAME per enrolled alias"
            )
        expected[alias] = name
    names = {host: name or host for host, name in expected.items()}
    if len(set(names.values())) != len(hosts) or any(
        name in names and name != alias for alias, name in names.items()
    ):
        raise ValueError("System names must identify distinct enrolled hosts")
    return names


def ssh(host, command="qtree-v1"):
    peers = json.loads((BASE / "peers.json").read_text())
    if host not in peers["hosts"] or not re.fullmatch(HOST, host):
        raise ValueError("Unknown enrolled host")
    return ["ssh", "-T", "-F", str(BASE / "config"), host, command]


def admin(host, via, command, data=None):
    if host == local_name():
        cmd = ["/bin/sh", "-ec", command]
    else:
        cmd = [*SSH, host, command]
        if host in via:
            cmd = [*SSH, via[host], shlex.join(cmd)]
    result = subprocess.run(
        cmd, check=False, input=data, capture_output=True, text=True, timeout=45
    )
    if result.returncode:
        raise ValueError(
            "Trusted administrator route or installation failed on " + host
        )
    return result.stdout.strip()


def atomic(file, text, mode=0o600):
    if file.is_symlink():
        raise ValueError("Refuse symbolic links")
    with tempfile.NamedTemporaryFile(dir=file.parent, mode="w", delete=False) as f:
        f.write(text)
        os.fchmod(f.fileno(), mode)
    os.replace(f.name, file)


def install(data):
    import fcntl
    import ipaddress

    os.umask(0o077)
    BASE.mkdir(parents=True, exist_ok=True, mode=0o700)
    if BASE.resolve() != BASE or BASE.stat().st_mode & 0o077:
        raise ValueError("Unsafe directory")
    host = data["target"]
    inventory = data["inventory"]
    if inventory[host]["hostname"] != socket.gethostname():
        raise ValueError("Wrong enrollment destination")
    auth = Path.home() / ".ssh/authorized_keys"
    auth.parent.mkdir(mode=0o700, exist_ok=True)
    with (BASE / "admin.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        lines = auth.read_text().splitlines() if auth.exists() else []
        keep = [
            l
            for l in lines
            if not (
                l.endswith(" " + TAG)
                and 'restrict,from="' in l
                and '/qtree/ssh/gate.py"' in l
            )
        ]
        if data["action"] == "revoke":
            if lines != keep:
                atomic(auth, "".join(l + "\n" for l in keep))
            (BASE / "identity").unlink(missing_ok=True)
            return
        if data["action"] == "enroll" and (
            lines != keep or (BASE / "identity").exists()
        ):
            raise ValueError("Existing enrollment, use rotate")
        git = host == data["git"]
        if host not in inventory or (
            not git and not (Path.home() / ".local/bin/qtree").is_file()
        ):
            raise ValueError
        senders = {v["ip"]: k for k, v in inventory.items() if k != data["git"]}
        if len(senders) != len(inventory) - 1:
            raise ValueError
        for ip in senders:
            ipaddress.ip_address(ip)
        atomic(
            BASE / "peers.json",
            json.dumps(
                {
                    "host": host,
                    "hostname": inventory[host]["hostname"],
                    "hosts": list(inventory),
                    "senders": senders,
                    "git": git,
                    "exchange": data["git"],
                }
            ),
        )
        atomic(BASE / "gate.py", data["gate"], 0o700)
        if not git:
            atomic(BASE / "identity", data["private"])
            conf = ""
            pins = ""
            for alias, item in inventory.items():
                conf += f"Host {alias}\n  HostName {item['ip']}\n  HostKeyAlias {alias}\n  User {item['user']}\n"
                pins += f"{alias} {item['key']}\n"
            atomic(BASE / "hosts", pins)
            atomic(
                BASE / "config",
                conf
                + """Host *
  IdentityFile ~/.config/qtree/ssh/identity
  IdentitiesOnly yes
  IdentityAgent none
  GlobalKnownHostsFile /dev/null
  UserKnownHostsFile ~/.config/qtree/ssh/hosts
  StrictHostKeyChecking yes
  UpdateHostKeys no
  BatchMode yes
  PasswordAuthentication no
  ForwardAgent no
  ClearAllForwardings yes
  ConnectTimeout 8
""",
            )
        line = f'restrict,from="{",".join(senders)}",command="/usr/bin/python3 -I {BASE}/gate.py" {data["public"]} {TAG}'
        atomic(auth, "".join(l + "\n" for l in [*keep, line]))


def main():
    os.umask(0o077)
    if sys.argv[1:] == ["_install"]:
        return install(json.load(sys.stdin))
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["enroll", "rotate", "revoke", "health"])
    p.add_argument("--via", action="append", default=[], metavar="HOST=RELAY")
    p.add_argument("--git", default="box-git")
    p.add_argument(
        "--hostname",
        action="append",
        default=[],
        metavar="ALIAS=SYSTEM_NAME",
        help="Pin an SSH alias to a different, verified system hostname",
    )
    p.add_argument("clients", nargs="*")
    args = p.parse_intermixed_args()
    if args.action == "health":
        local = local_name()
        for host in json.loads((BASE / "peers.json").read_text())["hosts"]:
            if local != host:
                r = subprocess.run(
                    ssh(host, "qtree-health-v1"),
                    stdin=subprocess.DEVNULL,
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=15,
                )
                if r.returncode or r.stdout.strip() != host:
                    raise ValueError("Health check failed for " + host)
                print(host, "ok")
        return
    via = dict(x.split("=", 1) for x in args.via)
    hosts = [*args.clients, args.git]
    if (
        not args.clients
        or len(set(hosts)) != len(hosts)
        or any(not re.fullmatch(HOST, h) for h in [*hosts, *via, *via.values()])
    ):
        raise ValueError("Supply distinct, explicit host names")
    expected = hostnames(hosts, args.hostname)
    inventory = {}
    for host in hosts:
        probe = """hostname; id -un; cat /etc/ssh/ssh_host_ed25519_key.pub
if [ -n "${SSH_CONNECTION:-}" ]; then echo "$SSH_CONNECTION"|awk '{print $3}'; else hostname -I | awk '{print $1}'; fi"""
        name, user, key, ip = admin(host, via, probe).splitlines()
        import ipaddress

        if (
            name != expected[host]
            or not re.fullmatch(HOST, user)
            or not key.startswith("ssh-ed25519 ")
            or not ipaddress.ip_address(ip).is_private
        ):
            raise ValueError("Verify administrator identity for " + host)
        inventory[host] = {
            "hostname": name,
            "ip": ip,
            "user": user,
            "key": " ".join(key.split()[:2]),
        }
    cmd = "python3 -I -c " + shlex.quote(Path(__file__).read_text()) + " _install"
    with tempfile.TemporaryDirectory() as tmp:
        data = {
            "action": args.action,
            "inventory": inventory,
            "git": args.git,
            "gate": Path(__file__).with_name("team_gate.py").read_text(),
        }
        key = Path(tmp) / "key"
        if args.action != "revoke":
            subprocess.run(
                ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)],
                check=True,
            )
            data["public"] = " ".join(key.with_suffix(".pub").read_text().split()[:2])
        for host in hosts:
            packet = dict(data, target=host)
            if host != args.git and key.exists():
                packet["private"] = key.read_text()
            admin(host, via, cmd, json.dumps(packet))
            print(host, args.action, "ok")


if __name__ == "__main__":
    main()
