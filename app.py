import datetime
import subprocess
from flask import Flask, jsonify, render_template

app = Flask(__name__)
LEASE_FILE = "/var/lib/misc/dnsmasq.leases"
LOG_FILE = "/var/log/dnsmasq.log"

def get_service_status():
    res = subprocess.run(["systemctl", "is-active", "dnsmasq"], capture_output=True, text=True)
    return res.stdout.strip() == "active"

def parse_leases():
    leases = []
    try:
        with open(LEASE_FILE, "r") as f:
            for line in f:
                parts = line.strip().split()
                if len(parts) >= 4:
                    exp_ts = int(parts[0])
                    expires = "Infinite" if exp_ts == 0 else datetime.datetime.fromtimestamp(exp_ts).strftime("%Y-%m-%d %H:%M:%S")
                    leases.append({
                        "expires": expires,
                        "mac": parts[1],
                        "ip": parts[2],
                        "hostname": parts[3] if parts[3] != "*" else "unknown",
                        "client_id": parts[4] if len(parts) > 4 else "-"
                    })
    except FileNotFoundError:
        pass
    return leases

def parse_dora_logs(limit=25):
    events = []
    try:
        with open(LOG_FILE, "r") as f:
            for line in f.readlines()[-200:]:
                if any(tag in line for tag in ("DHCPDISCOVER", "DHCPOFFER", "DHCPREQUEST", "DHCPACK", "DHCPNAK", "DHCPRELEASE")):
                    events.append(line.strip())
    except FileNotFoundError:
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

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
