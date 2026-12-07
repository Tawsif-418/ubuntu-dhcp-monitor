# Ubuntu Server DHCP & Real-Time DORA Monitor

Automated DHCP infrastructure lab built on Ubuntu Server using `dnsmasq`, Netplan, VirtualBox internal networking (`DHCP_LAB`), and a Python Flask real-time monitoring dashboard.

## Architecture
- **DHCP Server (`dhcp-server`)**: Ubuntu Server with dual NICs (`enp0s3` NAT for management/SSH, `enp0s8` static `192.168.50.1/24` on isolated `DHCP_LAB` network).
- **DHCP Service (`dnsmasq`)**: Authoritative DHCPv4 server (`192.168.50.100–192.168.50.150`, 1-hour lease, gateway `192.168.50.1`, DNS `8.8.8.8`, `port=0` to coexist with `systemd-resolved`).
- **Web Dashboard (`app.py`)**: Flask REST API (`/api/status`) polling `/var/lib/misc/dnsmasq.leases` and `/var/log/dnsmasq.log` every 3 seconds as a `systemd` service (`dhcp-monitor.service`).

## Quick Start
```bash
sudo apt update && sudo apt install -y dnsmasq python3-flask
sudo cp config/dnsmasq.conf.example /etc/dnsmasq.conf
sudo systemctl restart dnsmasq
python3 app.py

