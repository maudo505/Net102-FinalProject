import importlib

import paramiko
from netmiko import ConnectHandler
from netmiko.exceptions import NetmikoTimeoutException, NetmikoAuthenticationException
from config import get_device


def enable_legacy_kex():
    """Old Cisco IOS only offers legacy SSH key exchange; re-enable what this Paramiko supports."""
    t = paramiko.Transport
    for module, cls in (("kex_group14", "KexGroup14"),
                        ("kex_gex", "KexGex"),
                        ("kex_group1", "KexGroup1")):
        try:
            k = getattr(importlib.import_module(f"paramiko.{module}"), cls)
        except (ImportError, AttributeError):
            continue
        t._kex_info.setdefault(k.name, k)
        if k.name not in t._preferred_kex:
            t._preferred_kex = tuple(t._preferred_kex) + (k.name,)


enable_legacy_kex()


def connect_device(name):
    device = get_device(name)
    required = ("device_type", "host", "username", "password")
    missing = [key for key in required if not device.get(key)]
    if missing:
        raise ValueError(f"{name}: missing inventory fields: {', '.join(missing)}")
    params = {key: device[key] for key in required}
    params.update({
        "port": int(device.get("port", 22)),
        "timeout": int(device.get("timeout", 15)),
        "auth_timeout": int(device.get("auth_timeout", 15)),
        "banner_timeout": int(device.get("banner_timeout", 15)),
        "fast_cli": False,
    })
    return ConnectHandler(**params)


def friendly_connection_error(exc):
    """Turn any connection or device failure into a message the user can act on."""
    text = str(exc)
    lowered = text.lower()
    kind = type(exc).__name__
    if isinstance(exc, NetmikoAuthenticationException) or "authentication" in lowered:
        return "SSH authentication failed. Check the username and password in devices.yaml, and that the device has that user."
    if "kex" in lowered or "incompatible ssh peer" in lowered or "no matching" in lowered:
        return ("SSH negotiation failed: the device only offers old SSH algorithms. "
                'Run: pip install "paramiko>=3.4,<4" and restart the app.')
    if isinstance(exc, NetmikoTimeoutException) or kind == "ReadTimeout" or "timed out" in lowered or "pattern not detected" in lowered:
        return ("The device did not answer in time. Check that it is powered on and reachable, that the management IP is "
                "correct, that SSH is enabled, and that the command is not too slow.")
    if "refused" in lowered:
        return "The device refused the SSH connection. Check that SSH is enabled (crypto key, ip ssh version 2, transport input ssh)."
    if isinstance(exc, (ConnectionError, OSError)) or "unreachable" in lowered:
        return "The device cannot be reached over the network. Check the management IP and the VirtualBox / Cloud0 connection."
    if isinstance(exc, ValueError):
        return text
    return f"Unexpected error ({kind}): {text}"