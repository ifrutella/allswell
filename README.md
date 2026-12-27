# allswell

A light monitor for a Raspberry Pi or another small Linux server at home. It's a single page of charts, and it sends you a message when something breaks and another when it works again.

![The page when everything is in order](docs/page.png)

I made it for my Raspberry Pi 5, which has 1 GB of RAM. [Beszel](https://github.com/henrygd/beszel) 0.21.2 took 53 MB there (36 for the hub, 17 for the agent), and I wanted something lighter and nicer to look at, with only the things I need. allswell replaced it. It is one Python process that uses only the standard library, and it takes about 15 MB, or 18 MB once it holds a full month of history. Beszel does much more, so if you have several machines, containers or user accounts to look after, use Beszel.

It watches:

- CPU, temperature, memory, disk writes, network and fan, with charts for the last hour, day, week and month
- free space, and whether each drive is still mounted
- the systemd services you name
- anything you add yourself: a backup that should have run by now, a number a script writes to a file, a DNS server, a web address
- undervoltage and throttling on a Raspberry Pi
- how much is written to the system disk each day, because SD cards wear out

## Install

You need systemd, curl and Python 3.9 or newer. Debian 11, Raspberry Pi OS 11, Ubuntu 22.04 and anything later have that.

```bash
git clone https://github.com/ifrutella/allswell.git
cd allswell
sudo bash install.sh
```

The script prints the address of the page, `http://<address of the machine>:8090/`. It finds the disks, the network interface and the sensors by itself, so you can start without any settings.

To update, run `git pull` and `sudo bash install.sh` again. Your settings and the history stay. `sudo bash uninstall.sh` removes everything, including the settings, the alert tokens and the history.

Mine runs on Debian 13. I also tested installing and removing it on clean installs of Debian 11, 12 and 13 and Ubuntu 22.04 and 24.04.

## Keep it inside your network

The page has no password. Anyone who can open port 8090 sees the names of your services, disks and checks, though they can't change anything. Don't forward the port on your router. To look at the page from outside, use a VPN or a reverse proxy that asks for a login.

If the proxy runs on the same machine, let allswell listen only there. Run `sudo systemctl edit allswell`, add these lines and restart it:

```ini
[Service]
ExecStart=
ExecStart=/usr/bin/python3 -m allswell --listen 127.0.0.1:8090 --state /var/lib/allswell
```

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
sudo python3 /usr/local/lib/allswell/allswell.py --check-config && sudo systemctl restart allswell
```

## Alerts

![The page when a service is down and a backup is late](docs/alert.png)

Alerts go to Telegram, [ntfy](https://ntfy.sh) or a command of your own, in English or Ukrainian. Put the Telegram token, the ntfy address or your command into `/etc/allswell-alerts.conf`, which only root can read. Then restart allswell and send a test message:

```bash
sudo systemctl restart allswell
sudo python3 /usr/local/lib/allswell/allswell.py --test-alert
```

Short spikes don't cause alerts: temperature and memory have to stay past the limit for 5 minutes, a disk for 1 minute, and a service has to be down in two checks a minute apart.

allswell can't tell you that the whole machine is down, because it runs on that machine.

## Good to know

- To spare the SD card, the history stays in memory and is saved once an hour, to a file of less than 100 KB. A power cut can cost you up to an hour of charts.
- The gear button has five styles: Terminal, Paper, Display (the digits of a meter), Recorder (graph paper) and Black and white. Each has a light and a dark mode, or follows your system. Terminal and Paper also come in four other colours.
- "Arrange blocks" in the same dialog lets you drag the charts into another order and hide the ones you don't need. If the temperature or the memory is hidden, it comes back while there is an alert about it.
- Each browser remembers its own look. To get the same one everywhere, copy the lines at the bottom of the dialog into `/etc/allswell.conf`.
- The page has 12 languages: English, Ukrainian, Chinese, Hindi, Spanish, Arabic, French, Bengali, Portuguese, Russian, Indonesian and German.
- The same readings are available as JSON at `/api` and `/api/history?range=24h` (or `1h`, `7d`, `30d`).
- The machine and the numbers in the pictures are made up.

## Questions and bugs

This is a hobby project. Bug reports are welcome in the issues, but I can't promise a reply or a fix. Please include the output of `journalctl -u allswell -n 50` and the model of the machine.

To run the tests:

```bash
python3 -m unittest discover -s tests
node --test tests/*.test.mjs
python3 tests/check_contrast.py
```

## Licence

[MIT](LICENSE). The page includes [uPlot](https://github.com/leeoniya/uPlot) (MIT) and the fonts [Manrope](https://github.com/googlefonts/manrope), [JetBrains Mono](https://github.com/JetBrains/JetBrainsMono), [Literata](https://github.com/googlefonts/literata) and [Sofia Sans Condensed](https://github.com/lettersoup/Sofia-Sans) (SIL Open Font License 1.1); their licences are next to them in `static/`.
