# allswell

A light monitor for a Raspberry Pi or another small Linux server at home: one page with charts, and a message when something breaks and again when it recovers.

![The page when everything is in order](docs/page.png)

It watches:

- CPU, temperature, memory, disk writes, network and fan, with charts for the last hour, day, week and month;
- free space, and whether each drive is still mounted;
- systemd services you name;
- your own checks: a backup that has not run on time, a number a script writes to a file, a DNS server, a web address;
- on a Raspberry Pi, undervoltage and throttling;
- how much is written to the system disk each day, which is useful to know when that disk is an SD card.

Alerts go to Telegram, [ntfy](https://ntfy.sh) or a command of your own.

![The page when a service is down and a backup is late](docs/alert.png)

The machine and the numbers in both pictures are made up.

## Memory

On a Raspberry Pi 5 with 1 GB of RAM, allswell takes about 15 MB, and 18 MB once it holds a full month of history. It is one Python process that uses only the standard library. To spare the SD card, the history stays in memory and is saved once an hour, to a file of less than 100 KB. A power cut can cost you up to an hour of charts.

It replaced [Beszel](https://github.com/henrygd/beszel) on that Pi, where version 0.21.2 took 53 MB (36 for the hub, 17 for the agent). Beszel does much more: many machines on one page, containers, user accounts. If you need any of that, use Beszel.

## Install

You need systemd, curl and Python 3.11 or newer; Debian and Raspberry Pi OS have a new enough Python since version 12.

```bash
git clone https://github.com/ifrutella/allswell.git
cd allswell
sudo bash install.sh
```

The script prints the address of the page, `http://<address of the machine>:8090/`. It finds the disks, the network interface and the sensors by itself, so the page works without any settings.

To update, run `git pull` and `sudo bash install.sh` again. Your settings and the history stay.

I run it on a Raspberry Pi 5 with Debian 13. Installing and removing it was also tested on clean virtual machines with Debian 12, Debian 13 and Ubuntu 24.04.

## Keep it inside your network

The page has no password. Anyone who can open port 8090 sees the names of your services, disks and checks, though they can't change anything. Don't forward the port on your router. To look at the page from outside, use a VPN or a reverse proxy that asks for a login.

If the proxy runs on the same machine, let allswell listen only there. Run `sudo systemctl edit allswell`, add these lines and restart it:

```ini
[Service]
ExecStart=
ExecStart=/usr/bin/python3 -m allswell --listen 127.0.0.1:8090 --state /var/lib/allswell
```

## Settings

`/etc/allswell.conf` holds the settings. Every line is optional, and the file explains each one. For example:

```ini
[allswell]
name = attic
services = ssh nginx
mounts = / /mnt/usb

[alerts]
temp = 75

[file nightly-backup]
path = /var/lib/allswell-checks/nightly-backup
max_age = 30h

[http blog]
url = http://127.0.0.1/
host = blog.example.com
```

For the `[file …]` check above, end the backup script with `touch /var/lib/allswell-checks/nightly-backup`. When the file gets older than 30 hours, you get an alert. allswell can't see files under `/home`, `/root` or `/tmp`. If the first line of such a file is a number, the page shows it, and you can set limits for it with `min` and `max`.

Check the file and restart after a change:

```bash
sudo python3 /usr/local/lib/allswell/allswell.py --check-config && sudo systemctl restart allswell
```

## Alerts

Put the Telegram token, the ntfy address or your command into `/etc/allswell-alerts.conf`, which only root can read. Then restart allswell and send a test message:

```bash
sudo systemctl restart allswell
sudo python3 /usr/local/lib/allswell/allswell.py --test-alert
```

Short spikes don't cause alerts: temperature and memory have to stay past the limit for 5 minutes, a disk for 1 minute, and a service has to be down in two checks a minute apart. Alerts are in English or Ukrainian.

allswell can't tell you that the whole machine is down, because it runs on that machine.

## The page

The gear button switches between two styles, light and dark, and 12 languages: English, Ukrainian, Chinese, Hindi, Spanish, Arabic, French, Bengali, Portuguese, Russian, Indonesian and German. The browser remembers the choice.

The same readings are available as JSON at `/api` and `/api/history?range=24h` (or `1h`, `7d`, `30d`).

## Remove

```bash
sudo bash uninstall.sh
```

This also deletes the settings, the alert tokens and the history.

## Tests

```bash
python3 -m unittest discover -s tests
node --test tests/*.test.mjs
python3 tests/check_contrast.py
```

## Questions and bugs

This is a hobby project. Bug reports are welcome in the issues, but I can't promise a reply or a fix. Please include the output of `journalctl -u allswell -n 50` and the model of the machine.

## Licence

[MIT](LICENSE). The page includes [uPlot](https://github.com/leeoniya/uPlot) (MIT) and the fonts [Manrope](https://github.com/googlefonts/manrope) and [JetBrains Mono](https://github.com/JetBrains/JetBrainsMono) (SIL Open Font License 1.1); their licences are next to them in `static/`.
