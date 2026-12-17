from pathlib import Path
import yaml

BASE_DIR = Path(__file__).resolve().parent
INVENTORY_FILE = BASE_DIR / "devices.yaml"

def load_devices():
    if not INVENTORY_FILE.exists():
        return []
    with INVENTORY_FILE.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    devices = data.get("devices", [])
    if not isinstance(devices, list):
        raise ValueError("devices.yaml must contain a 'devices' list.")
    return devices

def get_device(name):
    for device in load_devices():
        if device.get("name") == name:
            return device
    raise ValueError(f"Unknown device: {name}")
