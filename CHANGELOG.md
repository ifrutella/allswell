# Changes

## 1.0.0

The first numbered version. If you installed allswell from git before, you can install the package over it: your settings and the history stay.

New:

- a package for Debian, Raspberry Pi OS and Ubuntu
- a heartbeat: allswell opens an address every 5 minutes, so that healthchecks.io or Uptime Kuma can tell you when the whole machine is down
- `sudo allswell --pause 2h` stops the messages while you work on the machine
- the page says when updates need a restart, and a message follows after a day
- settings `listen` (address and port) and `hosts` (other names the page answers to)
- an `allswell` command, and the version at the bottom of the page

Fixed:

- Services without a running process and services with an `@` in the name were shown as down.
- On newer Ubuntu, ssh was shown as down until somebody connected, because it starts at the first connection.
- A network drive that stopped answering froze allswell. Now you get an alert about the drive, and everything else goes on.
- One check that hung stopped all the others.
- On a machine that isn't a Raspberry Pi the temperature could come from the wrong sensor.
- A web page open in your browser could read allswell's data through a DNS trick. The page now answers only to addresses, home network names and the names in `hosts`. If you use a reverse proxy on another machine, add its name there.
- The service runs with fewer rights.
