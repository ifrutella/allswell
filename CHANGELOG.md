# Changes

## 1.0.1

This version changes only the page. The checks, the messages and your settings file stay as they were.

- When the server is off, the page says so within 20 seconds. Before, it could go on showing "All good" for more than a minute.
- Without fresh data the page no longer looks live: the dots turn grey, and the charts show the time of the last reading.
- A missing or full disk is marked as clearly as a service that is down, and so is the number that caused an alert.
- Long disk names wrap instead of running into the next column.
- In the settings, "Done" is always in sight on a phone, and a tap outside closes them. "Default look" (it was "Reset") keeps your language and the order of the blocks.
- The charts always cover the whole period you chose, even if allswell has been running for less.
- Pointing at a chart no longer makes the page jump.
- The page opens in the language of your browser. Before, `language` in the settings file, which is for the messages, decided for the page too. You can still choose another language on the page.
- Clearer wording for the power status, a lost connection and out-of-date data, in all 12 languages.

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
