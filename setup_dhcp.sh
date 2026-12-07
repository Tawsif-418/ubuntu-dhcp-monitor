#!/usr/bin/env bash
set -euo pipefail

# 1. Install DHCP server (dnsmasq), Python Flask, and network utilities
sudo apt-get update -y
sudo apt-get install -y dnsmasq python3-flask isc-dhcp-client iproute2

# 2. Align server timezone with local timezone
sudo timedatectl set-timezone Asia/Dhaka

# 3. Configure Linux bridge (br-dhcp) on internal adapter enp0s8
if ! ip link show br-dhcp >/dev/null 2>&1; then
    sudo ip link add name br-dhcp type bridge
fi
sudo ip addr flush dev enp0s8
sudo ip link set enp0s8 master br-dhcp
sudo ip link set enp0s8 up
sudo ip addr replace 192.168.50.1/24 dev br-dhcp
sudo ip link set br-dhcp up

# 4. Write authoritative dnsmasq DHCP configuration
sudo tee /etc/dnsmasq.conf > /dev/null <<'CONF'
interface=br-dhcp
bind-interfaces
port=0
dhcp-range=192.168.50.100,192.168.50.150,255.255.255.0,1h
dhcp-option=3,192.168.50.1
dhcp-option=6,8.8.8.8
dhcp-authoritative
log-dhcp
log-facility=/var/log/dnsmasq.log
CONF

# 5. Grant dashboard user read access to dnsmasq DORA logs
sudo usermod -aG adm "$USER"
sudo touch /var/log/dnsmasq.log
sudo chmod 644 /var/log/dnsmasq.log

sudo mkdir -p /etc/systemd/system/dnsmasq.service.d
sudo tee /etc/systemd/system/dnsmasq.service.d/log-perms.conf > /dev/null <<'DROPIN'
[Service]
ExecStartPost=/bin/chmod 644 /var/log/dnsmasq.log
DROPIN

# 6. Allow passwordless network commands for one-click virtual veth clients
sudo tee /etc/sudoers.d/dhcp-monitor > /dev/null <<SUDO
$USER ALL=(root) NOPASSWD: /usr/sbin/ip, /usr/sbin/dhclient, /usr/bin/pkill
SUDO
sudo chmod 440 /etc/sudoers.d/dhcp-monitor

# 7. Register and start the Flask real-time DORA monitor as a systemd service
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
sudo tee /etc/systemd/system/dhcp-monitor.service > /dev/null <<UNIT
[Unit]
Description=Ubuntu DHCP & DORA Real-Time Web Monitor
After=network.target dnsmasq.service

[Service]
User=$USER
WorkingDirectory=$APP_DIR
ExecStart=/usr/bin/python3 $APP_DIR/app.py
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
UNIT

sudo systemctl daemon-reload
sudo systemctl enable --now dnsmasq dhcp-monitor
sudo systemctl restart dnsmasq dhcp-monitor

echo "DHCP Server and Real-Time Monitor are active on http://192.168.50.1:5000"
