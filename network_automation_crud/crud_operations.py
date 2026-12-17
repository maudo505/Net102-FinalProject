"""
crud_operations.py - all Create, Read, Update and Delete logic for the network devices.

How one request flows (see execute_crud at the bottom):
    1. build_commands()   checks every input and builds the Cisco commands.
    2. connect_device()   opens the SSH session (connection_manager.py).
    3. precheck()         looks at the live device first (already exists? does not exist? unsafe?).
    4. send_config()      sends the configuration (Netmiko send_config_set).
    5. save_running_config()  runs 'write memory' so the change survives a reload.
    6. a show command is run afterwards to prove the result to the user.
Read operations only run a show command (Netmiko send_command) and never change the device.
"""

import ipaddress
import re
from pathlib import Path
from datetime import datetime
from netmiko.exceptions import NetmikoAuthenticationException, NetmikoTimeoutException
from connection_manager import connect_device, friendly_connection_error
from config import BASE_DIR

# ---------------------------------------------------------------
# 1. Input validation: every value from the web form is checked here
# ---------------------------------------------------------------

# Names (users, VLANs): letters, numbers, dot, underscore, hyphen; 1 to 32 characters.
SAFE_NAME = re.compile(r"^[A-Za-z0-9_.-]{1,32}$")
# Shape of an IPv4 address (each part is range-checked in valid_ipv4).
IPV4 = re.compile(r"^(?:\d{1,3}\.){3}\d{1,3}$")

def required(data, key):
    """Return a non-empty text value from the form, or raise a clear error."""
    value = str(data.get(key, "")).strip()
    if not value:
        raise ValueError(f"{key} is required.")
    return value

def valid_name(value, label):
    """Allow only safe characters so nothing unexpected is sent to the device."""
    if not SAFE_NAME.fullmatch(value):
        raise ValueError(f"Invalid {label}. Use letters, numbers, dot, underscore, or hyphen.")
    return value

def valid_ipv4(value, label):
    """Check that the value looks like an IPv4 address with every part from 0 to 255."""
    if not IPV4.fullmatch(value) or any(int(part) > 255 for part in value.split(".")):
        raise ValueError(f"{label} must be a valid IPv4 address.")
    return value

def valid_vlan(value):
    """VLAN IDs must be whole numbers from 1 to 4094."""
    try:
        n = int(value)
    except ValueError:
        raise ValueError("VLAN ID must be a whole number between 1 and 4094.")
    if not 1 <= n <= 4094:
        raise ValueError("VLAN ID must be between 1 and 4094.")
    return n

# Interface names such as Ethernet1/0, FastEthernet0/0 or Loopback10.
IFACE = re.compile(r"^[A-Za-z][A-Za-z-]*\d+(/\d+)*(\.\d+)?$")

def valid_interface(value):
    """Accept only normal interface names (letters, numbers and slashes)."""
    # Real interface names contain '/', e.g. Ethernet1/0 or FastEthernet0/0.
    if not IFACE.fullmatch(value):
        raise ValueError("Invalid interface name (example: Ethernet1/0).")
    return value

def ranged(data, key, label, low, high):
    """Read a whole number from the form and make sure it is between low and high."""
    try:
        n = int(required(data, key))
    except ValueError:
        raise ValueError(f"{label} must be a whole number between {low} and {high}.")
    if not low <= n <= high:
        raise ValueError(f"{label} must be between {low} and {high}.")
    return n

def _ones_then_zeros(number):
    """True for 32-bit values like 11111111.11111111.11111111.00000000 (ones first, then zeros)."""
    inverse = number ^ 0xFFFFFFFF
    return inverse & (inverse + 1) == 0

def valid_mask(value):
    """A real subnet mask such as 255.255.255.0."""
    valid_ipv4(value, "Subnet mask")
    if not _ones_then_zeros(int(ipaddress.IPv4Address(value))):
        raise ValueError(f"{value} is not a valid subnet mask (example: 255.255.255.0).")
    return value

def valid_wildcard(value):
    """A wildcard mask is the inverse of a subnet mask, such as 0.0.0.255."""
    valid_ipv4(value, "Wildcard mask")
    if not _ones_then_zeros(int(ipaddress.IPv4Address(value)) ^ 0xFFFFFFFF):
        raise ValueError(f"{value} is not a valid wildcard mask (example: 0.0.0.255).")
    return value

def valid_host_ip(ip, mask):
    """The address must be usable on an interface: not network, broadcast, multicast or loopback range."""
    iface = ipaddress.ip_interface(f"{ip}/{mask}")
    if iface.network.prefixlen == 0 or iface.ip.is_unspecified:
        raise ValueError("0.0.0.0 or a /0 mask cannot be assigned to an interface.")
    if iface.ip.is_multicast or iface.ip.is_loopback or iface.ip.is_reserved:
        raise ValueError(f"{ip} is a multicast, loopback or reserved address and cannot be used here.")
    if iface.network.prefixlen < 31 and iface.ip == iface.network.network_address:
        raise ValueError(f"{ip} is the network address of {iface.network}; choose a host address.")
    if iface.network.prefixlen < 31 and iface.ip == iface.network.broadcast_address:
        raise ValueError(f"{ip} is the broadcast address of {iface.network}; choose a host address.")
    return ip

def valid_router_id(value):
    """An OSPF router-ID is written like an IPv4 address, but 0.0.0.0 is not allowed."""
    valid_ipv4(value, "Router-ID")
    if value in ("0.0.0.0", "255.255.255.255"):
        raise ValueError("Router-ID cannot be 0.0.0.0 or 255.255.255.255.")
    return value

def ospf_network_cmds(data):
    """Return (process id, 'network wildcard area n') for OSPF create and delete."""
    pid = ranged(data, "process_id", "OSPF process ID", 1, 65535)
    network = valid_ipv4(required(data, "network"), "Network")
    wildcard = valid_wildcard(required(data, "wildcard"))
    area = ranged(data, "area", "OSPF area", 0, 4294967295)
    return pid, f"{network} {wildcard} area {area}"

# Show command used to prove an OSPF change.
OSPF_VERIFY = "show running-config | section router ospf"

# ---------------------------------------------------------------
# 2. Command builders: turn form values into Cisco commands
# ---------------------------------------------------------------

def build_commands(operation, data):
    """Return the commands for one request: 'config' (to send), 'verify' (show command) or 'read_command'."""
    resource = required(data, "resource")
    # READ: map the chosen resource to a show command. Nothing is changed on the device.
    if operation == "read":
        commands = {
            "interfaces": "show ip interface brief",
            "routes": "show ip route",
            "vlans": "show vlan brief",
            "running-config": "show running-config",
            "version": "show version",
            "users": "show running-config | include ^username",
        }
        if resource not in commands:
            raise ValueError("Unsupported Read resource.")
        return {"read_command": commands[resource], "verify": None, "config": None}

    # CREATE: commands that add something new.
    if operation == "create":
        # New Loopback interface with an IP address.
        if resource == "loopback":
            number = ranged(data, "number", "Loopback number", 0, 2147483647)
            ip = valid_ipv4(required(data, "ip"), "IP address")
            mask = valid_mask(required(data, "mask"))
            valid_host_ip(ip, mask)
            return {"config": [f"interface Loopback{number}", f"ip address {ip} {mask}", "no shutdown"], "verify": "show ip interface brief"}
        # New VLAN (switches only).
        if resource == "vlan":
            vlan = valid_vlan(required(data, "vlan_id"))
            name = valid_name(required(data, "vlan_name"), "VLAN name")
            return {"config": [f"vlan {vlan}", f"name {name}"], "verify": "show vlan brief"}
        # Static route (kept in the code, but not offered in the web forms).
        if resource == "static-route":
            network = valid_ipv4(required(data, "network"), "Network")
            mask = valid_mask(required(data, "mask"))
            next_hop = valid_ipv4(required(data, "next_hop"), "Next hop")
            return {"config": [f"ip route {network} {mask} {next_hop}"], "verify": "show ip route"}
        # New local administrator account (privilege 15).
        if resource == "local-user":
            username = valid_name(required(data, "username"), "username")
            password = required(data, "user_password")
            if len(password) < 8 or any(c in password for c in "\r\n "):
                raise ValueError("User password must be at least 8 characters, on one line, with no spaces.")
            return {"config": [f"username {username} privilege 15 secret {password}"], "verify": "show running-config | include ^username"}
        # New OSPF network statement.
        if resource == "ospf":
            pid, statement = ospf_network_cmds(data)
            return {"config": [f"router ospf {pid}", f"network {statement}"], "verify": OSPF_VERIFY}
        raise ValueError("Unsupported Create resource.")

    # UPDATE: commands that change something that already exists.
    if operation == "update":
        # Change an interface description.
        if resource == "interface-description":
            interface = valid_interface(required(data, "interface"))
            description = required(data, "description")
            if any(c in description for c in "\r\n") or len(description) > 200:
                raise ValueError("Description must be one line of at most 200 characters.")
            return {"config": [f"interface {interface}", f"description {description}"], "verify": f"show interfaces {interface} description"}
        # Change an interface IP address and subnet mask.
        if resource == "interface-ip":
            interface = valid_interface(required(data, "interface"))
            ip = valid_ipv4(required(data, "ip"), "IP address")
            mask = valid_mask(required(data, "mask"))
            valid_host_ip(ip, mask)
            return {"config": [f"interface {interface}", f"ip address {ip} {mask}"], "verify": f"show ip interface {interface}"}
        # Shut down or bring up an interface.
        if resource == "interface-state":
            interface = valid_interface(required(data, "interface"))
            state = required(data, "state")
            if state not in {"shutdown", "no shutdown"}: raise ValueError("Invalid interface state.")
            return {"config": [f"interface {interface}", state], "verify": "show ip interface brief"}
        # Change the OSPF router-ID.
        if resource == "ospf-router-id":
            pid = ranged(data, "process_id", "OSPF process ID", 1, 65535)
            router_id = valid_router_id(required(data, "router_id"))
            return {"config": [f"router ospf {pid}", f"router-id {router_id}"], "verify": OSPF_VERIFY}
        # Change the OSPF cost of an interface.
        if resource == "ospf-cost":
            interface = valid_interface(required(data, "interface"))
            cost = ranged(data, "cost", "OSPF cost", 1, 65535)
            return {"config": [f"interface {interface}", f"ip ospf cost {cost}"], "verify": f"show running-config interface {interface}"}
        # Set a new password for an existing local user.
        if resource == "local-user-password":
            username = valid_name(required(data, "username"), "username")
            password = valid_password(required(data, "user_password"))
            return {"config": [f"username {username} privilege 15 secret {password}"], "verify": f"show running-config | include ^username {username} "}
        # Save only: copy the running configuration to the startup configuration.
        if resource == "save-config":
            return {"config": [], "verify": "show startup-config | include ^hostname"}
        raise ValueError("Unsupported Update resource.")

    # DELETE: commands that remove something (the web page asks for confirmation first).
    if operation == "delete":
        # Remove a Loopback interface.
        if resource == "loopback":
            number = ranged(data, "number", "Loopback number", 0, 2147483647)
            return {"config": [f"no interface Loopback{number}"], "verify": "show ip interface brief"}
        # Remove a VLAN (default VLANs are protected).
        if resource == "vlan":
            vlan = valid_vlan(required(data, "vlan_id"))
            if vlan in {1, 1002, 1003, 1004, 1005}:
                raise ValueError("Refusing to delete a default/reserved VLAN.")
            return {"config": [f"no vlan {vlan}"], "verify": "show vlan brief"}
        # Remove a static route (not offered in the web forms).
        if resource == "static-route":
            network = valid_ipv4(required(data, "network"), "Network")
            mask = valid_mask(required(data, "mask"))
            next_hop = valid_ipv4(required(data, "next_hop"), "Next hop")
            return {"config": [f"no ip route {network} {mask} {next_hop}"], "verify": "show ip route"}
        # Remove a local user (the admin account is protected).
        if resource == "local-user":
            username = valid_name(required(data, "username"), "username")
            if username in {"admin", "administrator"}:
                raise ValueError("Refusing to remove a protected administrator account.")
            return {"config": [f"no username {username}"], "verify": "show running-config | include ^username"}
        # Remove an OSPF network statement.
        if resource == "ospf":
            pid, statement = ospf_network_cmds(data)
            return {"config": [f"router ospf {pid}", f"no network {statement}"], "verify": OSPF_VERIFY}
        raise ValueError("Unsupported Delete resource.")
    raise ValueError("Unsupported operation.")

# ---------------------------------------------------------------
# 3. Messages: password check, hiding secrets, device error text
# ---------------------------------------------------------------

def valid_password(password):
    """A user password needs at least 8 characters, on one line, with no spaces."""
    if len(password) < 8 or any(ch in password for ch in "\r\n "):
        raise ValueError("User password must be at least 8 characters, on one line, with no spaces.")
    return password


def mask_secrets(text):
    """Never show passwords or password hashes in the page or in the activity log."""
    return re.sub(r"((?:secret|password)(?: \d)?) \S+", r"\1 ********", text)


class OperationError(Exception):
    """A mistake the tool can explain: wrong device, already exists, does not exist, unsafe change."""


def device_errors(output):
    """IOS starts a rejected command's message with '% ' (for example '% 192.168.56.0 overlaps with Ethernet1/0')."""
    return [line.strip() for line in output.splitlines() if line.strip().startswith("% ")]


# Plain-English advice shown after a device error: (text to look for, advice).
HINTS = (
    ("overlaps", "The address is in the same subnet as another interface (for example the management interface). "
                 "Use a different network, such as 10.10.10.1 with mask 255.255.255.255."),
    ("Invalid input", "The device does not accept this command or value. Check the name or number, and that the "
                      "feature exists on the selected device (for example VLANs exist only on switches)."),
    ("Incomplete command", "A required value is missing from the command."),
    ("Ambiguous command", "The command or name is too short; type it in full."),
    ("Bad mask", "The subnet mask does not fit this address."),
    ("not a valid host address", "The address cannot be used as a host address on this subnet."),
)


def rejection_message(errors, output):
    """Build the message shown when the device rejects a configuration command."""
    message = "The device rejected the configuration, so it was NOT saved:\n" + "\n".join(errors)
    hints = [text for key, text in HINTS if any(key in e for e in errors)]
    if hints:
        message += "\n\nHint: " + " ".join(hints)
    return message + "\n\n--- DEVICE OUTPUT ---\n" + output


# ---------------------------------------------------------------
# 4. Checks against the live device (done before anything is changed)
# ---------------------------------------------------------------

def _usernames(text):
    """Names from 'username <name> ...' lines, compared exactly in Python (no device-side filter)."""
    return {p[1] for p in (line.split() for line in text.splitlines()) if len(p) > 1 and p[0] == "username"}


def _vlan_ids(text):
    """VLAN IDs from the first column of 'show vlan brief' (continuation lines start with a space)."""
    return {line.split()[0] for line in text.splitlines() if line[:1].isdigit()}


def _lines(text):
    """Return the lines of a device answer without leading or trailing spaces."""
    return [line.strip() for line in text.splitlines()]


def precheck(connection, operation, data):
    """Look at the device first, so common mistakes get a clear message instead of a silent change."""
    resource = data.get("resource")
    # show(): run a read-only command with a long timeout (a 7200 router can be slow).
    show = lambda command: connection.send_command(command, read_timeout=60)
    # rejected(): True when the device answered with a '% ...' error.
    rejected = lambda out: bool(device_errors(out))


    # Loopback: create fails if it exists; delete fails if it does not exist.
    if resource == "loopback" and operation in ("create", "delete"):
        n = int(data["number"])
        exists = not rejected(show(f"show running-config interface Loopback{n}"))
        if operation == "create" and exists:
            raise OperationError(f"Loopback{n} already exists. Use Update to change it, or Delete it first.")
        if operation == "delete" and not exists:
            raise OperationError(f"Loopback{n} does not exist, so there is nothing to delete.")

    # VLAN: the device must support VLANs; create fails if it exists, delete fails if it does not.
    elif resource == "vlan":
        vlan = int(data["vlan_id"])
        out = show("show vlan brief")
        if rejected(out):
            raise OperationError("This device does not support VLANs. VLANs are configured on switches, so choose a switch.")
        ids = _vlan_ids(out)
        exists = str(vlan) in ids
        if operation == "create" and exists:
            raise OperationError(f"VLAN {vlan} already exists.")
        if operation == "delete" and not exists:
            raise OperationError(f"VLAN {vlan} does not exist. VLANs on this device: {', '.join(sorted(ids, key=int)) or 'none'}.")

    # Local user: create fails if it exists; delete fails if missing or if it is the login account.
    elif resource == "local-user":
        name = data["username"].strip()
        existing = _usernames(show("show running-config | include ^username"))
        exists = name in existing
        if operation == "create" and exists:
            raise OperationError(f"User '{name}' already exists.")
        if operation == "delete":
            if name == getattr(connection, "username", None):
                raise OperationError(f"'{name}' is the account this tool uses to log in, so it cannot be removed here.")
            if not exists:
                raise OperationError(f"User '{name}' does not exist on this device (names are case-sensitive). "
                                     f"Users found: {', '.join(sorted(existing)) or 'none'}.")

    # Password change: the user must exist, and the login account is protected.
    elif resource == "local-user-password":
        name = data["username"].strip()
        if name == getattr(connection, "username", None):
            raise OperationError(f"'{name}' is the account this tool uses to log in. Changing its password would lock the tool out; "
                                 "change it on the device and in devices.yaml together instead.")
        existing = _usernames(show("show running-config | include ^username"))
        if name not in existing:
            raise OperationError(f"User '{name}' does not exist (names are case-sensitive). "
                                 f"Users found: {', '.join(sorted(existing)) or 'none'}.")

    # Interface changes: the interface must exist, and the management interface is protected.
    elif resource in ("interface-description", "interface-ip", "interface-state", "ospf-cost"):
        iface = data["interface"].strip()
        config = show(f"show running-config interface {iface}")
        if rejected(config):
            raise OperationError(f"Interface {iface} does not exist on this device. Check the name with Read, Interface status.")
        risky = resource == "interface-ip" or (resource == "interface-state" and data.get("state") == "shutdown")
        host = getattr(connection, "host", "")
        if risky and host and f"ip address {host} " in config:
            raise OperationError(f"{iface} carries the management address {host}. Changing it would disconnect this tool, so the change was blocked.")

    # OSPF: the process must exist; network statements are checked for duplicates or absence.
    elif resource in ("ospf-router-id", "ospf"):
        pid = int(data["process_id"])
        out = show(f"show running-config | section router ospf {pid}")
        if f"router ospf {pid}" not in _lines(out):
            if resource == "ospf-router-id" or operation == "delete":
                raise OperationError(f"OSPF process {pid} is not configured on this device.")
        elif resource == "ospf":
            _, statement = ospf_network_cmds(data)
            has = f"network {statement}" in _lines(out)
            if operation == "create" and has:
                raise OperationError("This OSPF network statement already exists.")
            if operation == "delete" and not has:
                raise OperationError("This OSPF network statement does not exist, so there is nothing to delete.")


# ---------------------------------------------------------------
# 5. Sending and saving configuration
# ---------------------------------------------------------------

def send_config(connection, commands, destructive=False):
    """Send configuration commands.
    Delete actions skip Netmiko's echo check (which can wait forever on unusual IOS output) and answer an
    IOS '[confirm]' question, because the user has already confirmed the deletion in the dashboard."""
    if not destructive:
        return connection.send_config_set(commands, read_timeout=60)
    output = connection.send_config_set(commands, exit_config_mode=False, cmd_verify=False, read_timeout=60)
    if "[confirm]" in output:
        output += connection.send_command_timing("y", read_timeout=30)
    return output + connection.exit_config_mode()


def save_running_config(connection):
    """write memory with a long timeout, and make sure the device really confirmed it."""
    output = connection.send_command("write memory", read_timeout=120)
    if "[OK]" not in output:
        raise OperationError("The device did not confirm that the configuration was saved.\n" + output)
    return output


def failure_message(stage, exc):
    """Readable message for a connection failure; says which step stopped and whether the change may have been applied."""
    message = friendly_connection_error(exc)
    if stage in ("sending the configuration", "saving the configuration", "verifying the change"):
        return (f"The device stopped answering while {stage}, so the result is uncertain:\n{message}\n\n"
                "The change may already be applied. Check it with Read. If it is applied but not saved, "
                "use Update, Save configuration (or run 'write memory' on the device).")
    return message + f"\n(This happened while {stage}.)"


# ---------------------------------------------------------------
# 6. Main entry point used by the web page (app.py)
# ---------------------------------------------------------------

def execute_crud(operation, device, data):
    """Run one Create, Read, Update or Delete request and return {'success': ..., 'output' or 'error': ...}."""
    if operation not in {"create", "read", "update", "delete"}:
        return {"success": False, "error": "Unsupported operation."}
    if not str(device or "").strip():
        return {"success": False, "error": "Choose a target device."}
    # Step 1: check every input. Nothing is sent to the device if this fails.
    try:
        commands = build_commands(operation, data)   # every input is checked before the device is touched
    except (ValueError, KeyError, TypeError) as exc:
        return {"success": False, "error": f"Invalid input: {exc}"}


    # 'stage' remembers the current step, so a timeout can say where it stopped.
    connection = None
    stage = "connecting to the device"
    try:
        # Step 2: open the SSH session.
        connection = connect_device(device)
        # READ: run the show command and return the output (running-config is also saved as a backup file).
        if operation == "read":
            output = connection.send_command(commands["read_command"], read_timeout=60)
            errors = device_errors(output)
            if data.get("resource") == "users":
                output = mask_secrets(output)
            if errors:
                return {"success": False, "error": "The device rejected this read command. It may not support it "
                        "(for example the VLAN database exists only on switches).\n" + "\n".join(errors)}
            if data.get("resource") == "running-config":
                backup_dir = BASE_DIR / "backups" / device
                backup_dir.mkdir(parents=True, exist_ok=True)
                stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                path = backup_dir / f"{device}_{stamp}.txt"
                path.write_text(output, encoding="utf-8")
                return {"success": True, "output": output, "backup": str(path.relative_to(BASE_DIR)).replace("\\", "/")}
            return {"success": True, "output": output}

        # Save-only action: copy running-config to startup-config.
        if data.get("resource") == "save-config":
            stage = "saving the configuration"
            save_output = save_running_config(connection)
            return {"success": True, "output": "The running configuration was copied to the startup configuration.",
                    "save_output": save_output, "verification": connection.send_command(commands["verify"], read_timeout=60)}

        # Step 3: look at the device first (already exists? does not exist? unsafe change?).
        stage = "checking the device"
        precheck(connection, operation, data)
        stage = "sending the configuration"
        is_loopback = operation == "create" and data.get("resource") == "loopback"
        # Step 4: send the configuration to the device.
        output = send_config(connection, commands["config"], destructive=(operation == "delete"))
        hide = str(data.get("resource", "")).startswith("local-user")
        if hide:
            output = mask_secrets(output)
        errors = device_errors(output)
        if errors:   # Netmiko does not raise on CLI errors, so check the device output ourselves
            message = rejection_message(errors, output)
            if is_loopback:   # precheck proved it did not exist, so remove the half-created interface
                connection.send_config_set([f"no interface Loopback{int(data['number'])}"], read_timeout=60)
                message += "\n\nThe incomplete Loopback interface created by this attempt was removed."
            return {"success": False, "error": message}
        # Step 5: save with 'write memory' so the change survives a reload.
        stage = "saving the configuration"
        save_output = save_running_config(connection)
        stage = "verifying the change"
        # Step 6: run a show command so the user can see the result.
        verification = connection.send_command(commands["verify"], read_timeout=60)
        if hide:
            verification = mask_secrets(verification)
        if is_loopback and data["ip"].strip() not in verification:
            return {"success": False, "error": f"The device did not apply {data['ip']} to Loopback{int(data['number'])}.\n\n" + verification}
        return {"success": True, "output": output, "save_output": save_output, "verification": verification}
    # A mistake the tool can explain (already exists, does not exist, unsafe change, ...).
    except OperationError as exc:
        return {"success": False, "error": str(exc)}
    except NetmikoAuthenticationException as exc:   # wrong username or password in devices.yaml
        return {"success": False, "error": failure_message(stage, exc)}
    except NetmikoTimeoutException as exc:          # device unreachable, SSH not enabled, or too slow
        return {"success": False, "error": failure_message(stage, exc)}
    # Any other failure (SSH negotiation, network error, unexpected output): turn it into a readable message.
    except Exception as exc:
        return {"success": False, "error": failure_message(stage, exc)}
    finally:
        if connection:
            connection.disconnect()