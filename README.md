# allswell

A light monitor for a Raspberry Pi or another small Linux server at home. It's a single page of charts, and it sends you a message when something breaks and another when it works again.

[**Try the page in your browser**](https://ifrutella.github.io/allswell/) with made-up numbers, or see it [when something is wrong](https://ifrutella.github.io/allswell/?case=alert).

![The page when everything is in order](docs/page.png)

I made it for my Raspberry Pi 5, which has 1 GB of RAM. [Beszel](https://github.com/henrygd/beszel) 0.21.2 took 53 MB there (36 for the hub, 17 for the agent), and I wanted something lighter and nicer to look at, with only the things I need. allswell replaced it. It is one Python process that uses only the standard library, and it takes about 15 MB, or 18 MB once it holds a full month of history. Beszel does much more, so if you have several machines, containers or user accounts to look after, use Beszel.

It watches:

- CPU, temperature, memory, disk writes, network and fan, with charts for the last hour, day, week and month
- free space, and whether each drive is still mounted and answers
- the systemd services you name
- anything you add yourself: a backup that should have run by now, a number a script writes to a file, a DNS server, a web address
- whether updates are waiting for a restart
- undervoltage and throttling on a Raspberry Pi
- how much is written to the system disk each day, because SD cards wear out

## Install

You need Debian 11, Raspberry Pi OS 11, Ubuntu 22.04 or anything later. Download the package and install it:

```bash
wget https://github.com/ifrutella/allswell/releases/download/v1.1.0/allswell_1.1.0_all.deb
sudo apt install ./allswell_1.1.0_all.deb
```

Then open `http://<address of the machine>:8090/`. allswell finds the disks, the network interface and the sensors by itself, so you can start without any settings.

To update, install the newer package the same way. `apt upgrade` doesn't know about it, but GitHub can mail you about new versions: Watch → Custom → Releases. `sudo apt remove allswell` leaves your settings and the history in place, and `sudo apt purge allswell` deletes them too, along with the alert tokens.

On another system with systemd, curl and Python 3.9 or newer, install it from the source:

```bash
git clone https://github.com/ifrutella/allswell.git
cd allswell
sudo bash install.sh
```

To update that one, run `git pull` and `sudo bash install.sh` again. `sudo bash uninstall.sh` deletes everything, settings and history included. If you install the package later, it replaces this installation and keeps your settings and the history.

Mine runs on Debian 13. I also tested the package and the script on clean installs of Debian 11, 12 and 13 and Ubuntu 22.04 and 24.04, all of them on ARM. I have no Intel or AMD machine, so there I could only test the temperature with made-up sensor files. If yours is missing or wrong, please open an issue.

## Keep it inside your network

The page has no password. Anyone who can open port 8090 sees the names of your services, disks and checks, though they can't change anything. Don't forward the port on your router. To look at the page from outside, use a VPN or a reverse proxy that asks for a login.

If the proxy runs on the same machine, let allswell listen only there, with a line in `/etc/allswell.conf`:

```ini
[allswell]
listen = 127.0.0.1:8090
```

The same setting changes the port: `listen = :8091`.

If you open the page by a name like `pi.example.com`, allswell refuses until you add `hosts = pi.example.com`. Without that check, a web page you visit could read your allswell through your own browser. IP addresses, names without a dot and home names like `pi.local` or `nas.lan` work without it, and so does a proxy on the same machine.

## Settings

They are in `/etc/allswell.conf`. Every line is optional, and the file explains each one. For example:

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

For the `[file …]` check above, end the backup script with `touch /var/lib/allswell-checks/nightly-backup`. When the file gets older than 30 hours, you get an alert. If the first line of such a file is a number, the page shows it, and you can set limits for it with `min` and `max`. allswell can't see files under `/home`, `/root` or `/tmp`.

Check the file and restart after a change:

```bash
sudo allswell --check-config && sudo systemctl restart allswell
```

## Alerts

![The page when a service is down and a backup is late](docs/alert.png)

Alerts go to Telegram, [ntfy](https://ntfy.sh) or a command of your own, in English or Ukrainian. Put the Telegram token, the ntfy address or your command into `/etc/allswell-alerts.conf`, which only root can read. Then restart allswell and send a test message:

```bash
sudo systemctl restart allswell
sudo allswell --test-alert
```

Short spikes don't cause alerts: temperature and memory have to stay past the limit for 5 minutes, a disk for 1 minute, and a service has to be down in two checks a minute apart. The page says at once that updates need a restart, and the message about it comes after a day.

Before you work on the machine, pause the messages:

```bash
sudo allswell --pause 2h
```

Events are still recorded meanwhile. When the pause ends, you get a message about each thing that is still broken. `sudo allswell --pause off` ends it early.

### When the whole machine is down

allswell runs on the machine it watches, so it can't tell you that the machine itself is off. Something outside has to notice. Create a check at [healthchecks.io](https://healthchecks.io) (period 5 minutes, grace time 10 minutes), or a monitor of the type Push in [Uptime Kuma](https://github.com/louislam/uptime-kuma) on another machine (heartbeat interval 600 seconds), and put its address into `/etc/allswell-alerts.conf`:

```bash
HEARTBEAT_URL="https://hc-ping.com/your-uuid-here"
```

allswell opens this address every 5 minutes. When that stops, the service sends you a message.

## Good to know

![Four of the five styles: Terminal, Display, Recorder, Black and white](docs/styles.png)

- The gear button has five styles: Terminal, Paper, Display (the digits of a meter), Recorder (graph paper) and Black and white. Each has a light and a dark mode, or follows your system. Terminal and Paper also come in four other colours.
- "Arrange blocks" in the same dialog lets you drag the charts into another order and hide the ones you don't need. If the temperature or the memory is hidden, it comes back while there is an alert about it.
- Each browser remembers its own look. To get the same one everywhere, copy the lines at the bottom of the dialog into `/etc/allswell.conf`.
- The page has 12 languages: English, Ukrainian, Chinese, Hindi, Spanish, Arabic, French, Bengali, Portuguese, Russian, Indonesian and German. It opens in the language of your browser, and you can choose another one in the same dialog.
- "Units and time format" in that dialog switches to °F, to network speed in bits, or to a 12-hour clock. Your choice applies to the page in that browser. To get °F in the alerts as well, add `temperature = F` under `[page]` in `/etc/allswell.conf`. The limits in that file stay in °C.
- To spare the SD card, the history stays in memory and is saved once an hour, to a file of less than 100 KB. A power cut can cost you up to an hour of charts.
- The same readings are available as JSON at `/api` and `/api/history?range=24h` (or `1h`, `7d`, `30d`).
- The machine and the numbers in the pictures are made up.

## Questions and bugs

This is a hobby project. Bug reports are welcome in the issues, but I can't promise a reply or a fix. Please include the output of `allswell --version` and `journalctl -u allswell -n 50`, and the model of the machine.

[CHANGELOG.md](CHANGELOG.md) lists what changed in each version. To run the tests:

```bash
python3 -m unittest discover -s tests
node --test tests/*.test.mjs
python3 tests/check_contrast.py
```

`bash deb/build.sh` makes the package (it needs `dpkg-deb`), and `bash demo/build.sh` the demo page.

## Licence

[MIT](LICENSE). The page includes [uPlot](https://github.com/leeoniya/uPlot) (MIT) and the fonts [Manrope](https://github.com/googlefonts/manrope), [JetBrains Mono](https://github.com/JetBrains/JetBrainsMono), [Literata](https://github.com/googlefonts/literata) and [Sofia Sans Condensed](https://github.com/lettersoup/Sofia-Sans) (SIL Open Font License 1.1); their licences are next to them in `static/`.
