# Automated Network Management System (CRUD)

Python + Netmiko + Flask + HTML/CSS/JavaScript. This application manages three Cisco devices (R1, R2, SW1) over SSH. It does not install or configure VirtualBox or EVE-NG.

## 1. Requirements
- Python 3.10+
- Existing EVE-NG lab with Cloud0 management reachability
- R1, R2, and SW1 configured for SSHv2 and local login
- Windows or Ubuntu automation host able to reach the devices

## 2. Configure inventory
Edit `devices.yaml`. Replace the sample IPs, usernames, and `CHANGE_ME` passwords with your actual lab values. Keep the file private.

## 3. Install (Windows PowerShell)
```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:APP_PASSWORD="set-a-strong-dashboard-password"
$env:FLASK_SECRET_KEY="set-a-long-random-secret"
python app.py
```
Open http://127.0.0.1:5000 and sign in using `APP_PASSWORD`.

## 4. Install (Ubuntu)
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export APP_PASSWORD='set-a-strong-dashboard-password'
export FLASK_SECRET_KEY='set-a-long-random-secret'
python app.py
```

If `APP_PASSWORD` is not set, the local development fallback is `change-me`; change it before use. The app binds to 127.0.0.1 by default. Do not expose it publicly without adding production-grade authentication, HTTPS, CSRF protection, and deployment hardening.

## 5. Features
- Dashboard and device inventory
- SSH connection test for each device
- Create: Loopback, VLAN, static route, local user
- Read: interface brief, route table, VLAN list, running config backup, version
- Update: interface description, interface IP, shutdown/no shutdown
- Delete: Loopback, VLAN, static route, local user (with browser confirmation)
- Automatic save and show-command verification after configuration changes
- SQLite activity log and timestamped running-config backups
- CLI demonstration entry point: `python main.py`

## 6. Notes
- Device inventory presence is not treated as online status. Use Test SSH to check reachability.
- IOS command support varies by platform and privilege level. Validate commands on your specific IOSv/CSR1000v/switch image.
- Some switch images do not support all router commands. Choose operations appropriate to the selected device.
- This project validates common input fields and uses allowlisted operations; it intentionally does not provide arbitrary CLI command execution.
- Before Delete operations, confirm the target and keep a backup. The app saves config after each configuration change.
- Backups are stored under `backups/<DEVICE>/`; activity records are stored in `network_automation.db`.
