#!/bin/bash
# Remove allswell with its settings, the tokens of its alerts, its history and /var/lib/allswell-checks.
#
#   sudo bash uninstall.sh
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Run with sudo: sudo bash $0"; exit 1; }
if [ "$(dpkg-query -W -f '${db:Status-Status}' allswell 2> /dev/null)" = installed ]; then
    echo "allswell is installed as a package here: sudo apt purge allswell"; exit 1
fi
systemctl disable --now allswell 2> /dev/null || true
rm -rf /etc/systemd/system/allswell.service /etc/systemd/system/allswell.service.d /usr/local/lib/allswell /usr/local/bin/allswell \
    /etc/allswell.conf /etc/allswell-alerts.conf /var/lib/allswell /var/lib/private/allswell /var/lib/allswell-checks
systemctl daemon-reload
systemctl reset-failed allswell 2> /dev/null || true
echo "allswell is removed. DONE"
