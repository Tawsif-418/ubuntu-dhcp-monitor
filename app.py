import datetime
import json
import os
import random
import re
import subprocess
from flask import Flask, jsonify, render_template, request

app = Flask(__name__)
LEASE_FILE = "/var/lib/misc/dnsmasq.leases"
LOG_FILE = "/var/log/dnsmasq.log"
VCLIENT_META = "/tmp/vclients.json"

def load_vclient_meta():
    try:
        with open(VCLIENT_META, "r") as f:
            return json.load(f)
    except Exception:
        return {}

def save_vclient_meta(data):
    with open(VCLIENT_META, "w") as f:
        json.dump(data, f)

def get_service_status():
    res = subprocess.run(["systemctl", "is-active", "dnsmasq"], capture_output=True, text=True)
    return res.stdout.strip() == "active"

def get_virtual_interfaces():
    res = subprocess.run(["ip", "-o", "link", "show"], capture_output=True, text=True)
    vifs = {}
    for line in res.stdout.splitlines():
        m = re.search(r"\d+:\s+(vclient-[a-zA-Z0-9_-]+)[@:].*link/ether\s+([0-9a-f:]{17})", line)
        if m:
            vifs[m.group(2).lower()] = m.group(1)
    return vifs

def parse_leases():
    leases = []
    vifs = get_virtual_interfaces()
    meta = load_vclient_meta()
    try:
        with open(LEASE_FILE, "r") as f:
            for line in f:
                parts = line.strip().split()
                if len(parts) >= 4:
                    exp_ts = int(parts[0])
                    mac = parts[1].lower()
                    info = meta.get(mac, {})
                    # Backward compatibility if older string format was saved
                    if isinstance(info, str):
                        info = {"hostname": info, "iface": ""}
                    iface = vifs.get(mac) or info.get("iface", "")
                    # Skip orphaned virtual leases whose veth interface was already removed
                    if mac.startswith("02:00:50:") and mac not in vifs:
                        continue
                    expires = "Infinite" if exp_ts == 0 else datetime.datetime.fromtimestamp(exp_ts).strftime("%Y-%m-%d %H:%M:%S")
                    raw_host = parts[3]
                    hostname = raw_host if raw_host != "*" else info.get("hostname", "unknown")
                    leases.append({
                        "expires": expires,
                        "expires_ts": exp_ts,
                        "mac": mac,
                        "ip": parts[2],
                        "hostname": hostname,
                        "client_id": parts[4] if len(parts) > 4 else "-",
                        "virtual_iface": iface
                    })
    except FileNotFoundError:
        pass
    return leases

def parse_dora_logs(limit=30):
    events = []
    try:
        with open(LOG_FILE, "r") as f:
            for line in f.readlines()[-250:]:
                if any(tag in line for tag in ("DHCPDISCOVER", "DHCPOFFER", "DHCPREQUEST", "DHCPACK", "DHCPNAK", "DHCPRELEASE")):
                    events.append(line.strip())
    except (FileNotFoundError, PermissionError):
        pass
    return events[-limit:][::-1]

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/api/status")
def api_status():
    leases = parse_leases()
    return jsonify({
        "service_active": get_service_status(),
        "subnet": "192.168.50.0/24",
        "pool": "192.168.50.100 - 192.168.50.150",
        "pool_total": 51,
        "active_count": len(leases),
        "leases": leases,
        "dora_logs": parse_dora_logs()
    })

@app.route("/api/clients/add", methods=["POST"])
def add_client():
    data = request.get_json(silent=True) or {}
    raw_name = data.get("hostname", "").strip()
    safe_name = re.sub(r"[^a-zA-Z0-9-]", "", raw_name) or f"dhcp-client-{random.randint(3, 99)}"
    suffix = f"{random.randint(100, 999)}"
    iface = f"vclient-{suffix}"
    peer = f"vpeer-{suffix}"
    mac = "02:00:50:{:02x}:{:02x}:{:02x}".format(
        random.randint(0, 255), random.randint(0, 255), random.randint(0, 255)
    )
    pid_file = f"/run/dhclient-{iface}.pid"
    lease_file = f"/var/lib/dhcp/dhclient-{iface}.leases"
    conf_file = f"/tmp/dhclient-{iface}.conf"

    try:
        with open(conf_file, "w") as cf:
            cf.write(f'option rfc3442-classless-static-routes code 121 = array of unsigned integer 8;\nsend host-name "{safe_name}";\nrequest subnet-mask, broadcast-address, time-offset, routers, domain-name, domain-name-servers, host-name;\n')

        subprocess.run(["sudo", "/usr/sbin/ip", "link", "add", iface, "type", "veth", "peer", "name", peer], check=True, capture_output=True, text=True)
        subprocess.run(["sudo", "/usr/sbin/ip", "link", "set", peer, "master", "br-dhcp"], check=True, capture_output=True, text=True)
        subprocess.run(["sudo", "/usr/sbin/ip", "link", "set", peer, "up"], check=True, capture_output=True, text=True)
        subprocess.run(["sudo", "/usr/sbin/ip", "link", "set", "dev", iface, "address", mac], check=True, capture_output=True, text=True)
        subprocess.run(["sudo", "/usr/sbin/ip", "link", "set", "dev", iface, "up"], check=True, capture_output=True, text=True)

        res = subprocess.run(
            ["sudo", "/usr/sbin/dhclient", "-1", "-v", "-cf", conf_file, "-pf", pid_file, "-lf", lease_file, iface],
            capture_output=True, text=True, timeout=12
        )
        if res.returncode != 0:
            subprocess.run(["sudo", "/usr/sbin/ip", "link", "delete", iface], capture_output=True)
            return jsonify({"ok": False, "error": res.stderr.strip() or "DHCP negotiation timed out"}), 500

        meta = load_vclient_meta()
        meta[mac.lower()] = {"hostname": safe_name, "iface": iface}
        save_vclient_meta(meta)
        return jsonify({"ok": True, "hostname": safe_name, "iface": iface, "mac": mac})
    except subprocess.CalledProcessError as e:
        subprocess.run(["sudo", "/usr/sbin/ip", "link", "delete", iface], capture_output=True)
        return jsonify({"ok": False, "error": e.stderr.strip() or str(e)}), 500
    except Exception as e:
        subprocess.run(["sudo", "/usr/sbin/ip", "link", "delete", iface], capture_output=True)
        return jsonify({"ok": False, "error": str(e)}), 500

@app.route("/api/clients/remove", methods=["POST"])
def remove_client():
    data = request.get_json(silent=True) or {}
    iface = data.get("iface", "").strip()
    if not re.match(r"^vclient-[a-zA-Z0-9_-]+$", iface):
        return jsonify({"ok": False, "error": "Invalid virtual interface"}), 400
    pid_file = f"/run/dhclient-{iface}.pid"
    conf_file = f"/tmp/dhclient-{iface}.conf"
    subprocess.run(["sudo", "/usr/sbin/dhclient", "-r", "-pf", pid_file, iface], capture_output=True)
    subprocess.run(["sudo", "/usr/bin/pkill", "-f", f"dhclient-{iface}"], capture_output=True)
    subprocess.run(["sudo", "/usr/sbin/ip", "link", "delete", iface], capture_output=True)
    if os.path.exists(conf_file):
        os.remove(conf_file)
    return jsonify({"ok": True})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
