#!/usr/bin/env bash
# ==============================================================================
# Script Name : setup_dhcp.sh
# Description : Automates Ubuntu Server static IP (Netplan), dnsmasq DHCPv4
#               server setup, and the Flask DORA monitoring systemd service.
# Author      : Tawsif
# ==============================================================================

set -euo pipefail

INTERFACE="enp0s8"
SERVER_IP="192.168.50.1/24"
DHCP_RANGE="192.168.50.100,192.168.50.150,255.255.255.0,1h"
GATEWAY="192.168.50.1"
DNS_SERVER="8.8.8.8"
APP_DIR="/home/adminn/ubuntu-dhcp-monitor"

echo "[1/5] Installing dnsmasq and Python Flask..."
sudo apt-get update -y
sudo apt-get install -y dnsmasq python3-flask

echo "[2/5] Configuring static IP ($SERVER_IP) on $INTERFACE via Netplan..."
sudo netplan set "ethernets.${INTERFACE}.dhcp4=false"
sudo netplan set "ethernets.${INTERFACE}.addresses=[${SERVER_IP}]"
sudo netplan apply

echo "[3/5] Writing /etc/dnsmasq.conf..."
sudo cp -n /etc/dnsmasq.conf /etc/dnsmasq.conf.bak
sudo tee /etc/dnsmasq.conf > /dev/null <<CONF
interface=${INTERFACE}
bind-interfaces
port=0
dhcp-range=${DHCP_RANGE}
dhcp-option=3,${GATEWAY}
dhcp-option=6,${DNS_SERVER}
dhcp-authoritative
log-dhcp
log-facility=/var/log/dnsmasq.log
CONF

echo "[4/5] Starting and enabling dnsmasq service..."
sudo touch /var/log/dnsmasq.log
sudo usermod -aG adm adminn && sudo chmod 644 /var/log/dnsmasq.log
sudo systemctl enable --now dnsmasq
sudo systemctl restart dnsmasq

echo "[5/5] Registering and starting dhcp-monitor Flask service..."
sudo tee /etc/systemd/system/dhcp-monitor.service > /dev/null <<SERVICE
[Unit]
Description=Ubuntu DHCP & DORA Real-Time Web Monitor
After=network.target dnsmasq.service

[Service]
User=adminn
WorkingDirectory=${APP_DIR}
ExecStart=/usr/bin/python3 ${APP_DIR}/app.py
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
SERVICE

sudo systemctl daemon-reload
sudo systemctl enable --now dhcp-monitor

echo "=== Setup Complete ==="
systemctl is-active dnsmasq dhcp-monitor
ip -br addr show "${INTERFACE}"
