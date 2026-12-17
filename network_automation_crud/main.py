"""
main.py - interactive command-line menu for the network automation project.

It reads the device list from devices.yaml, lets you pick one or more devices, and runs
Create, Read, Update or Delete on all selected devices at the same time (one SSH session each).
All input checks, device checks, saving and verification are done by crud_operations.py,
so the CLI and the web dashboard behave the same way.

Run:  python main.py
"""
import getpass
from concurrent.futures import ThreadPoolExecutor

from config import load_devices
from crud_operations import execute_crud
from device_manager import test_device_connection

# Questions asked for each resource: (key sent to crud_operations, prompt shown on screen).
FIELDS = {
    "loopback": [("number", "Loopback number"), ("ip", "IPv4 address"), ("mask", "Subnet mask")],
    "vlan": [("vlan_id", "VLAN ID"), ("vlan_name", "VLAN name")],
    "local-user": [("username", "Username"), ("user_password", "Password (min 8 characters)")],
    "ospf": [("process_id", "OSPF process ID"), ("network", "Network address"),
             ("wildcard", "Wildcard mask (e.g. 0.0.0.255)"), ("area", "Area (e.g. 0)")],
    "ospf-router-id": [("process_id", "OSPF process ID"), ("router_id", "New router-ID (IPv4 format)")],
    "ospf-cost": [("interface", "Interface (e.g. Ethernet1/0)"), ("cost", "OSPF cost (1-65535)")],
    "local-user-password": [("username", "Existing username"), ("user_password", "New password (min 8 characters)")],
    "interface-description": [("interface", "Interface (e.g. Ethernet1/0)"), ("description", "Description")],
    "interface-ip": [("interface", "Interface"), ("ip", "IPv4 address"), ("mask", "Subnet mask")],
    "interface-state": [("interface", "Interface"), ("state", "State: shutdown or no shutdown")],
}
# Delete only needs to know which item to remove.
DELETE_FIELDS = {"loopback": FIELDS["loopback"][:1], "vlan": FIELDS["vlan"][:1],
                 "local-user": FIELDS["local-user"][:1], "ospf": FIELDS["ospf"]}

# The menu for each operation: (resource name used by crud_operations, text shown).
MENU = {
    "create": [("loopback", "Loopback interface"), ("vlan", "VLAN"), ("local-user", "Local admin user"),
               ("ospf", "OSPF network statement")],
    "read": [("interfaces", "Interface status"), ("routes", "Routing table"), ("vlans", "VLAN database"),
             ("running-config", "Running configuration + timestamped backup"), ("version", "Software version"),
             ("users", "Local users")],
    "update": [("interface-description", "Interface description"), ("interface-ip", "Interface IP address and mask"),
               ("interface-state", "Interface state (shutdown / no shutdown)"), ("ospf-router-id", "OSPF router-ID"),
               ("ospf-cost", "OSPF interface cost"), ("local-user-password", "Local user password"),
               ("save-config", "Save configuration (write memory)")],
    "delete": [("loopback", "Loopback interface"), ("vlan", "VLAN"), ("local-user", "Local user"),
               ("ospf", "OSPF network statement")],
}


def choose_devices(devices):
    """Show the inventory and let the user pick devices by number (or 'all')."""
    print("\nDevices (from devices.yaml):")
    for number, device in enumerate(devices, 1):
        print(f"  {number}. {device['name']:<5} {device['host']}")
    answer = input("Select devices, for example 1,2 or all [all]: ").strip().lower()
    if answer in ("", "all"):
        return devices
    try:
        picked = [devices[int(part) - 1] for part in answer.split(",")]
    except (ValueError, IndexError):
        print("Invalid selection, using all devices.")
        return devices
    return picked


def ask_fields(specs):
    """Ask for each value; passwords are typed without being shown."""
    data = {}
    for key, prompt in specs:
        ask = getpass.getpass if "password" in key else input
        data[key] = ask(f"  {prompt}: ").strip()
    return data


def show_result(name, result):
    """Print one device's result in the same layout as the web page."""
    print(f"\n{'=' * 60}\n[{'OK' if result['success'] else 'FAIL'}] {name}\n{'-' * 60}")
    if not result["success"]:
        print(result["error"])
        return
    print(result.get("output", ""))
    if result.get("save_output"):
        print("\n--- SAVE CONFIGURATION ---\n" + result["save_output"])
    if result.get("verification"):
        print("\n--- VERIFICATION ---\n" + result["verification"])
    if result.get("backup"):
        print("\nBackup saved: " + result["backup"])


def run_operation(operation, devices):
    """Ask what to do, then run it on every selected device at the same time."""
    print(f"\n=== {operation.upper()} ===")
    for number, (_, text) in enumerate(MENU[operation], 1):
        print(f"  {number}. {text}")
    print("  0. Back")
    choice = input("Choice: ").strip()
    if not choice.isdigit() or not 1 <= int(choice) <= len(MENU[operation]):
        return
    resource = MENU[operation][int(choice) - 1][0]
    specs = DELETE_FIELDS.get(resource, []) if operation == "delete" else FIELDS.get(resource, [])
    data = {"resource": resource, **ask_fields(specs)}

    if operation == "delete":   # safe delete: always ask for confirmation
        names = ", ".join(device["name"] for device in devices)
        if input(f"CONFIRM: delete this {resource} on {names}? Type yes to continue: ").strip().lower() != "yes":
            print("Cancelled.")
            return

    print("\nRunning...")
    with ThreadPoolExecutor(max_workers=len(devices)) as pool:   # one SSH session per device, in parallel
        results = list(pool.map(lambda device: execute_crud(operation, device["name"], data), devices))
    for device, result in zip(devices, results):
        show_result(device["name"], result)


def test_ssh(devices):
    """Check the SSH login on every selected device."""
    for device in devices:
        result = test_device_connection(device["name"])
        print(f"{device['name']}: {result.get('message') or result.get('error')}")


def main():
    devices = load_devices()
    if not devices:
        print("No devices found. Check devices.yaml.")
        return
    selected = choose_devices(devices)
    while True:
        print("\n===== NETWORK AUTOMATION (CRUD) =====")
        print("  1. Create   2. Read   3. Update   4. Delete")
        print("  5. Test SSH 6. Change devices     0. Exit")
        choice = input("Choice: ").strip()
        if choice == "0":
            print("Bye.")
            return
        if choice in ("1", "2", "3", "4"):
            run_operation(["create", "read", "update", "delete"][int(choice) - 1], selected)
        elif choice == "5":
            test_ssh(selected)
        elif choice == "6":
            selected = choose_devices(devices)
        else:
            print("Invalid choice.")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nStopped.")