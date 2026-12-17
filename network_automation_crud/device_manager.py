from config import load_devices
from connection_manager import connect_device, friendly_connection_error

def get_device_summary():
    # Inventory presence is not proof that a device is online.
    return [{
        "name": d.get("name", "Unnamed"),
        "host": d.get("host", ""),
        "device_type": d.get("device_type", ""),
        "port": d.get("port", 22),
        "status": "Not tested",
        "last_checked": None,
    } for d in load_devices()]

def test_device_connection(name):
    connection = None
    try:
        connection = connect_device(name)
        prompt = connection.find_prompt()
        return {"success": True, "message": f"SSH connected. Device prompt: {prompt}"}
    except Exception as exc:
        return {"success": False, "error": friendly_connection_error(exc)}
    finally:
        if connection:
            connection.disconnect()


# ---------------- online / offline status ----------------
import re
import socket
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime


def check_status():
    """Real reachability check: can we open a TCP connection to each device's SSH port?"""
    devices = load_devices()

    def probe(d):
        try:
            with socket.create_connection((d.get("host"), int(d.get("port", 22))), timeout=3):
                online = True
        except OSError:
            online = False
        return {"name": d.get("name"), "host": d.get("host"), "online": online,
                "last_checked": datetime.now().strftime("%H:%M:%S")}

    with ThreadPoolExecutor(max_workers=max(1, len(devices))) as pool:
        return list(pool.map(probe, devices))



# ---------------- CLI troubleshooting (read-only diagnostics) ----------------
import re

_SHOW = re.compile(r"show [A-Za-z0-9 _./:-]+")
_FILTER = re.compile(r"(include|exclude|begin|section|count) [A-Za-z0-9 _./:^$-]+")
_HOST = r"[A-Za-z0-9.:-]{1,64}"
_PING = re.compile(rf"ping {_HOST}( source [A-Za-z0-9./-]{{1,32}})?( repeat [0-9]{{1,2}})?")
_TRACE = re.compile(rf"traceroute {_HOST}")


def validate_cli(command):
    """Allow only show (with optional output filter), ping and traceroute."""
    command = (command or "").strip()
    if not command or len(command) > 120:
        return None, "Enter a command (maximum 120 characters)."
    head, *filters = [p.strip() for p in command.split("|")]
    if (_PING.fullmatch(head) or _TRACE.fullmatch(head)) and not filters:
        return command, None
    if _SHOW.fullmatch(head) and all(_FILTER.fullmatch(f) for f in filters):
        return command, None
    return None, ("Only show, ping and traceroute commands are allowed here "
                  "(show accepts one | include / exclude / begin / section filter).")


def run_cli(name, command):
    command, error = validate_cli(command)
    if error:
        return {"success": False, "error": error}
    slow = command.startswith(("ping", "traceroute"))
    connection = None
    try:
        connection = connect_device(name)
        output = connection.send_command(command, read_timeout=90 if slow else 30)
        return {"success": True, "prompt": connection.find_prompt(), "command": command, "output": output}
    except Exception as exc:
        return {"success": False, "error": friendly_connection_error(exc)}
    finally:
        if connection:
            connection.disconnect()