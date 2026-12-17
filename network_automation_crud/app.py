import os
from functools import wraps
from flask import Flask, render_template, request, jsonify, redirect, url_for, session, flash, send_from_directory, abort
from config import load_devices, BASE_DIR
from device_manager import test_device_connection, get_device_summary, check_status, run_cli
from crud_operations import execute_crud
from storage import init_db, add_log, get_logs, get_stats, list_backups

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "change-this-local-development-secret")
APP_PASSWORD = os.environ.get("APP_PASSWORD", "change-me")
init_db()

def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("authenticated"):
            if request.path.startswith("/api/"):
                return jsonify({"success": False, "error": "Authentication required"}), 401
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        if request.form.get("password") == APP_PASSWORD:
            session["authenticated"] = True
            return redirect(url_for("dashboard"))
        flash("Incorrect password.", "error")
    return render_template("login.html")

@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.get("/")
@login_required
def dashboard():
    return render_template("dashboard.html", stats=get_stats(), devices=get_device_summary())

@app.get("/devices")
@login_required
def devices_page():
    return render_template("devices.html", devices=get_device_summary())

@app.get("/crud/<operation>")
@login_required
def crud_page(operation):
    if operation not in {"create", "read", "update", "delete"}:
        abort(404)
    return render_template(operation + ".html", devices=get_device_summary())

@app.get("/topology")
@login_required
def topology():
    return render_template("topology.html", devices=get_device_summary())

@app.get("/logs")
@login_required
def logs_page():
    return render_template("logs.html", logs=get_logs())

@app.get("/backups")
@login_required
def backups_page():
    return render_template("backups.html", backups=list_backups())

@app.get("/api/devices")
@login_required
def api_devices():
    return jsonify({"devices": get_device_summary()})

@app.post("/api/devices/test-connection")
@login_required
def api_test_connection():
    data = request.get_json(silent=True) or {}
    name = data.get("device")
    try:
        result = test_device_connection(name)
        add_log("CONNECT", name, "Test SSH connection", result["success"], result.get("message", ""))
        return jsonify(result), (200 if result["success"] else 502)
    except Exception as exc:
        add_log("CONNECT", name or "unknown", "Test SSH connection", False, str(exc))
        return jsonify({"success": False, "error": str(exc)}), 400

@app.post("/api/crud/<operation>")
@login_required
def api_crud(operation):
    if operation not in {"create", "read", "update", "delete"}:
        return jsonify({"success": False, "error": "Unsupported operation"}), 404
    data = request.get_json(silent=True) or {}
    device = data.get("device", "")
    if not device:
        return jsonify({"success": False, "error": "Choose a target device."}), 400
    try:
        result = execute_crud(operation, device, data)
        add_log(operation.upper(), device, data.get("resource", ""), result["success"], result.get("output") or result.get("error", ""))
        return jsonify(result), (200 if result["success"] else 400)
    except Exception as exc:
        add_log(operation.upper(), device, data.get("resource", ""), False, str(exc))
        return jsonify({"success": False, "error": f"Unexpected server error: {exc}"}), 500

@app.get("/api/dashboard")
@login_required
def api_dashboard():
    return jsonify({"stats": get_stats(), "devices": get_device_summary()})

@app.get("/api/logs")
@login_required
def api_logs():
    return jsonify({"logs": get_logs()})

@app.get("/api/backups")
@login_required
def api_backups():
    return jsonify({"backups": list_backups()})

@app.get("/backups/download/<path:filename>")
@login_required
def download_backup(filename):
    return send_from_directory(BASE_DIR / "backups", filename, as_attachment=True)

@app.get("/api/devices/status")
@login_required
def api_device_status():
    return jsonify({"devices": check_status()})

@app.get("/cli")
@login_required
def cli_page():
    return render_template("cli.html", devices=get_device_summary())

@app.post("/api/cli")
@login_required
def api_cli():
    data = request.get_json(silent=True) or {}
    device, command = str(data.get("device", "")), str(data.get("command", ""))
    result = run_cli(device, command)
    add_log("cli", device, command[:120], result["success"], "" if result["success"] else result["error"])
    return jsonify(result), (200 if result["success"] else 400)


def port_in_use(host, port):
    """True if something is already listening on host:port (e.g. an old copy of this app)."""
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex((host, port)) == 0


if __name__ == "__main__":
    import sys
    HOST, PORT = "127.0.0.1", 5000   # local-only by default
    # Windows lets two servers share a port, so an old copy could keep answering.
    if port_in_use(HOST, PORT):
        sys.exit(f"Port {PORT} is already in use: an old copy of the app is still running. "
                 f"Stop it first (see README), then start again.")
    try:
        app.run(host=HOST, port=PORT, debug=False, threaded=True)
    except KeyboardInterrupt:
        print("\nCtrl+C received: shutting down Network Automation Console...")
    finally:
        print("Server stopped.")