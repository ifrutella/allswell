# Changes

## 1.1.0

You don't need to change your settings file.

- You can choose °C or °F, network speed in bytes or bits, and a 24-hour or 12-hour clock. All three are in the settings under "Units and time format". Until you change them, the page uses °C, bytes and the 24-hour clock as before.
- Alerts can use °F too. Add `temperature = F` under `[page]` in `/etc/allswell.conf`, and keep writing the limits there in °C. Alerts always use the 24-hour clock.
- Large numbers move to a bigger unit by themselves. 17,000 kB/s is now shown as 16.6 MB/s, and 12,345 MB of free memory as 12.1 GB.
- Each chart shows its unit next to the highest number on the scale.
- On a phone, the chart of daily writes now has dates under it, and long style names fit in the settings.

## 1.0.1

This version only changes the page. The checks and the messages work as before, and you don't need to change your settings file.

- When the server is off, the page says so within 20 seconds. Before, it could go on showing "All good" for more than a minute.
- When the data is old, the dots turn grey and the charts show the time of the last reading.
- A missing or full disk now stands out like a service that is down. So does the number that caused an alert.
- Long disk names wrap instead of running into the next column.
- On a phone, "Done" in the settings is always in sight. You can also close the settings by tapping outside them.
- "Reset" in the settings is now "Default look". It keeps your language and the order of the blocks.
- The charts always cover the whole period you chose, even if allswell hasn't been running that long.
- Pointing at a chart no longer makes the page jump.
- The page opens in your browser's language. Until now, `language` in the settings file overrode it. The page now uses that line only when it doesn't have your browser's language. You can still choose another one in the settings.
- The texts about power, a lost connection and out-of-date data are clearer in all 12 languages.

## 1.0.0

The first numbered version. If you installed allswell from git, you can install the package over it. Your settings and the history stay.

New:

- a package for Debian, Raspberry Pi OS and Ubuntu
- a heartbeat: allswell opens an address every 5 minutes, so healthchecks.io or Uptime Kuma can tell you when the whole machine is down
- a pause: `sudo allswell --pause 2h` stops the messages for two hours while you work on the machine
- a note on the page when updates need a restart, and a message if you haven't restarted after a day
- settings `listen` (address and port) and `hosts` (other names the page answers to)
- an `allswell` command, and the version at the bottom of the page

Fixed:

- Services without a running process and services with an `@` in the name were shown as down.
- On newer Ubuntu, ssh was shown as down until somebody connected, because it starts at the first connection.
- A network drive that stopped answering froze allswell. Now you get an alert about the drive, and the rest keeps working.
- One check that hung stopped all the others.
- On a machine that isn't a Raspberry Pi, the temperature could come from the wrong sensor.
- A web page open in your browser could read allswell's data through DNS rebinding. The page now answers only to addresses, home network names and the names in `hosts`. If you use a reverse proxy on another machine, add its name there.
- The service now runs with fewer rights.
