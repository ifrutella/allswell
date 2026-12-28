#!/bin/bash
# Install allswell, a light monitor with a page on port 8090, or update it. Safe to re-run.
# On Debian, Ubuntu and Raspberry Pi OS the .deb of the releases does the same; use one of the two.
#
#   sudo bash install.sh
#
# Settings: /etc/allswell.conf; where the alerts go: /etc/allswell-alerts.conf. Both stay as they are on an update.
# Remove everything again: sudo bash uninstall.sh
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Run with sudo: sudo bash $0"; exit 1; }
HERE="$(cd "$(dirname "$0")" && pwd)"
LIB=/usr/local/lib/allswell

[ -d /run/systemd/system ] || { echo "allswell needs systemd"; exit 1; }
if [ "$(dpkg-query -W -f '${db:Status-Status}' allswell 2> /dev/null)" = installed ]; then
    echo "allswell is installed as a package here: update it with a newer .deb, or remove it first: sudo apt purge allswell"; exit 1
fi
command -v curl > /dev/null || { echo "allswell needs curl: sudo apt install curl"; exit 1; }
python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2> /dev/null || { echo "allswell needs Python 3.9 or newer"; exit 1; }

echo "== settings"      # a mistake ends the script here, with the old allswell still running
[ -e /etc/allswell.conf ] || install -m 644 "$HERE/allswell.conf.example" /etc/allswell.conf
python3 "$HERE/allswell" --check-config
# Unless a drop-in of the unit takes the channels from another file
if [ ! -e /etc/allswell-alerts.conf ] && ! grep -qs '^LoadCredential=alerts:' /etc/systemd/system/allswell.service.d/*.conf; then
    install -m 600 "$HERE/allswell-alerts.conf.example" /etc/allswell-alerts.conf
fi

echo "== allswell to $LIB"
rm -rf $LIB
install -d -m 755 $LIB/static /var/lib/allswell-checks
# As a module with its bytecode beside it: compiling at every start would leave 3.6 MB more in memory
install -m 755 "$HERE/allswell" $LIB/allswell.py
python3 -m compileall -q $LIB/allswell.py
install -m 644 "$HERE"/static/* $LIB/static/
install -m 644 "$HERE/allswell.service" /etc/systemd/system/allswell.service
install -d -m 755 /usr/local/bin
ln -sf $LIB/allswell.py /usr/local/bin/allswell

echo "== allswell started"
systemctl daemon-reload
systemctl enable allswell
systemctl reset-failed allswell 2> /dev/null || true    # so re-runs don't count towards its start limit
start=@$(date +%s)
systemctl restart allswell
says() { journalctl -u allswell -o cat --no-pager --since "$start"; }
api={}
for _ in $(seq 25); do       # the first readings come within 10 s, results of the checks 10 s later
    sleep 2
    # Where it listens: a setting, or a drop-in of the unit
    page=$(says | sed -n 's/^allswell started: listening on \([^ ,]*\),.*/\1/p' | tail -1)
    if [ -z "$page" ]; then
        if says | grep -E '^(port [0-9]+ is|cannot listen)' | tail -1 | grep .; then break; fi
        continue
    fi
    if [ "${page#:}" != "$page" ]; then page=127.0.0.1$page; fi
    api=$(curl -fsS "http://$page/api" 2> /dev/null) || api={}
    if grep -q '"disks"' <<< "$api" && ! grep -q '"ok":null' <<< "$api"; then break; fi
done
python3 -c 'import json, sys
a = json.load(sys.stdin)
if "disks" not in a:
    sys.exit("no readings from allswell, see: journalctl -u allswell")
print("version:", a["version"])
print("disks:", ", ".join(d["mount"] + (" MISSING" if d.get("missing") else "") for d in a["disks"]))
print("network:", a["interface"] or "no default route")
services = a["services"]
if a["has"]["services"]:
    print("services:", ", ".join(f"{n} {s}" for n, s in services.items()) or "CANNOT BE READ")
for c in a["checks"]:
    print("check:", c["kind"], c["name"], {True: "ok", False: "FAILS", None: "no result yet"}[c["ok"]])' <<< "$api"
says | grep -E '^(alerts go to|no channel|heartbeat: every)' || true
[ ! -e /etc/allswell-alerts.conf ] || echo "settings: /etc/allswell.conf, alerts: /etc/allswell-alerts.conf; after a change: sudo systemctl restart allswell"
if [ "${page#127.0.0.1:}" != "$page" ] && ! says | grep -q 'listening on 127'; then page=$(hostname -I | cut -d' ' -f1):${page##*:}; fi
echo "page: http://$page/ (no password: for the home network only)"
echo "allswell: $(systemctl is-active allswell)"
echo DONE
