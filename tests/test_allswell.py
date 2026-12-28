"""Tests of allswell. Fixtures were captured on a Pi 5 on 2026-12-21 (files named .1 and .2 are two
snapshots 10 s apart), those of machines/ on the machines they are named after. Run: python3 -m unittest discover -s tests"""
import gzip
import importlib.util
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import types
import unittest
import urllib.parse
from unittest import mock
from importlib.machinery import SourceFileLoader

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True
_loader = SourceFileLoader("allswell", os.path.join(HERE, "..", "allswell"))
pm = importlib.util.module_from_spec(importlib.util.spec_from_loader("allswell", _loader))
_loader.exec_module(pm)
FULL = os.path.join(HERE, "fixtures", "full.conf")
CONF = pm.load_config(FULL)
NET = "/sys/class/net/eth0/statistics/"


def fixture(name):
    with open(os.path.join(HERE, "fixtures", name)) as f:
        return f.read()


def snapshot(n):
    return pm.counters(fixture(f"stat.{n}"), fixture(f"diskstats.{n}"),
                       fixture(f"rx_bytes.{n}"), fixture(f"tx_bytes.{n}"), CONF)


class Parsers(unittest.TestCase):
    def test_cpu_times(self):
        self.assertEqual(pm.cpu_times(fixture("stat.1")), (6028, 1937919))

    def test_rates_between_snapshots(self):
        r = pm.rates(snapshot(1), snapshot(2), 10.0)
        self.assertAlmostEqual(r["cpu"], 100 * 5 / 3999)
        self.assertEqual(r["sd_bytes"], (303577 - 300697) * 512)
        self.assertEqual(r["usb_bytes"], 0)
        self.assertAlmostEqual(r["rx"], (8602723 - 8575071) / 10 / 1024)
        self.assertAlmostEqual(r["tx"], (14767249 - 14747329) / 10 / 1024)

    def test_counter_going_back_gives_none(self):
        r = pm.rates(snapshot(2), snapshot(1), 10.0)
        self.assertIsNone(r["sd"])
        self.assertIsNone(r["rx"])

    def test_meminfo(self):
        m = pm.meminfo(fixture("meminfo"))
        self.assertEqual(m["MemTotal"], 1014272)
        self.assertEqual(m["MemAvailable"], 668592)
        self.assertEqual(m["SwapTotal"] - m["SwapFree"], 0)

    def test_sectors_written(self):
        self.assertEqual(pm.sectors_written(fixture("diskstats.1"), "mmcblk0"), 300697)
        self.assertEqual(pm.sectors_written(fixture("diskstats.1"), "sda"), 72)
        self.assertIsNone(pm.sectors_written(fixture("diskstats.1"), "nvme0n1"))

    def test_sensors(self):
        self.assertEqual(pm.reading(fixture("temp"), 1000), 53.45)
        self.assertEqual(pm.reading(fixture("fan1_input")), 3691)
        self.assertEqual(pm.reading(fixture("pwm1")), 85)

    def test_throttled(self):
        self.assertEqual(pm.throttled(fixture("get_throttled")), 0)

    def test_throttled_without_a_reading(self):
        self.assertIsNone(pm.throttled(None))
        self.assertIsNone(pm.throttled("VCHI initialization failed\n"))


class Tree:
    """A temporary folder that stands for / with the files of systemd and the kernel that allswell reads.
    Laid out as measured in clean VMs with systemd 247 to 255 (2026-12-27)."""
    SLICE, UNITS, ETC = "/sys/fs/cgroup/system.slice", "/run/systemd/units", "/etc/systemd/system"

    def __init__(self, test):
        self.root = tempfile.mkdtemp()
        test.addCleanup(shutil.rmtree, self.root)
        for d in (self.SLICE, self.UNITS, self.ETC):
            os.makedirs(self.root + d)

    def write(self, path, text):
        os.makedirs(os.path.dirname(self.root + path), exist_ok=True)
        with open(self.root + path, "w") as f:
            f.write(text)

    def link(self, path, target):
        os.makedirs(os.path.dirname(self.root + path), exist_ok=True)
        if os.path.islink(self.root + path):
            os.unlink(self.root + path)
        os.symlink(target, self.root + path)

    def service(self, name, run=None, processes=None, slice=""):
        """run: the id of its present run, None: not active; processes: does it have any, None: no cgroup"""
        link, group = f"{self.root}{self.UNITS}/invocation:{name}.service", f"{self.SLICE}{slice}/{name}.service"
        if run:
            self.link(link[len(self.root):], run)
        elif os.path.islink(link):
            os.unlink(link)
        if processes is None:
            shutil.rmtree(self.root + group, ignore_errors=True)
        else:
            self.write(group + "/cgroup.events", fixture("cgroup.events." + ("populated" if processes else "empty")))


class ServicesTest(unittest.TestCase):
    def setUp(self):
        self.t = Tree(self)

    def states(self, *names):
        return pm.Services(names, self.t.root).states()

    def test_running_and_stopped(self):
        self.t.service("nginx", "a1", True)
        self.t.service("unbound", None, False)
        self.assertEqual(self.states("nginx", "unbound", "cloudflared"),
                         {"nginx": "active", "unbound": "inactive", "cloudflared": "inactive"})

    def test_no_reading(self):
        shutil.rmtree(self.t.root + Tree.SLICE)
        self.assertEqual(self.states("nginx"), {})

    def test_without_a_process(self):
        """ufw, nfs-server: a oneshot with RemainAfterExit is active and has no cgroup."""
        self.t.service("ufw", "a1")
        self.assertEqual(self.states("ufw"), {"ufw": "active"})

    def test_instance_in_its_own_slice(self):
        self.t.service("wg-quick@wg0", None, True, slice="/system-wg\\x2dquick.slice")
        self.t.service("getty@tty1", None, True, slice="/system-getty.slice")
        self.assertEqual(self.states("wg-quick@wg0", "getty@tty1", "getty@tty2"),
                         {"wg-quick@wg0": "active", "getty@tty1": "active", "getty@tty2": "inactive"})

    def test_alias(self):
        """sshd on Debian, mysql with MariaDB: another name of a unit is a link to its file."""
        self.t.write("/usr/lib/systemd/system/ssh.service", "")
        self.t.link("/etc/systemd/system/sshd.service", self.t.root + "/usr/lib/systemd/system/ssh.service")
        self.t.link("/etc/systemd/system/gone.service", "/dev/null")
        self.t.write("/opt/shop/prod.service", "")                       # systemctl link: keeps its own name
        self.t.link("/etc/systemd/system/shop.service", self.t.root + "/opt/shop/prod.service")
        self.t.service("ssh", "a1", True)
        self.t.service("shop", "a2", True)
        self.assertEqual(self.states("sshd", "gone", "shop"), {"sshd": "active", "gone": "inactive", "shop": "active"})

    def test_waiting_for_its_socket(self):
        """ssh on Ubuntu since 22.10: the first connection starts the service."""
        os.makedirs(self.t.root + Tree.SLICE + "/ssh.socket")
        self.assertEqual(self.states("ssh"), {"ssh": "active"})
        # docker has a socket too, but is to be started by itself: then a listening socket excuses nothing
        os.makedirs(self.t.root + Tree.SLICE + "/docker.socket")
        self.t.link("/etc/systemd/system/multi-user.target.wants/docker.service", "/lib/systemd/system/docker.service")
        self.assertEqual(self.states("docker"), {"docker": "inactive"})

    def watch(self, *runs):
        """The state at each check, with these ids of the run (None: found between two runs)."""
        s, seen = pm.Services(["x"], self.t.root), []
        for run in runs:
            self.t.service("x", run, True if run else None)
            seen.append(s.states()["x"])
        return seen

    def test_a_restart_is_no_trouble_a_loop_is(self):
        up, down, loop = "active", "inactive", "restarting"
        self.assertEqual(self.watch("a", "a", "b", "b"), [up] * 4)
        self.assertEqual(self.watch("a", None, "b", "b"), [up, down, up, up])                 # one bad check: no alert
        self.assertEqual(self.watch("a", "b", "c", "d", "e", "e"), [up, up, up, loop, loop, up])
        self.assertEqual(self.watch("a", None, "b", None, "c"), [up, down, up, down, loop])


class Sensor(unittest.TestCase):
    """The names are from the kernel's documents (hwmon/coretemp, hwmon/k10temp, x86_pkg_temp_thermal.c); only cpu-thermal was seen."""

    def found(self, zones=(), chips=()):
        t = Tree(self)
        for i, (kind, value) in enumerate(zones):
            t.write(f"/sys/class/thermal/thermal_zone{i}/type", kind + "\n")
            t.write(f"/sys/class/thermal/thermal_zone{i}/temp", value)
        for i, (name, files) in enumerate(chips):
            t.write(f"/sys/class/hwmon/hwmon{i}/name", name + "\n")
            for f in files:
                t.write(f"/sys/class/hwmon/hwmon{i}/{f}", "50000\n")
        return pm.cpu_sensor(t.root)[len(t.root):]

    def test_which_sensor_is_the_processors(self):
        zone, chip = "/sys/class/thermal/thermal_zone{}/temp".format, "/sys/class/hwmon/hwmon{}/{}".format
        board = ("acpitz", "27800\n")
        nvme = ("nvme", ["temp1_input"])
        self.assertEqual(self.found([("cpu-thermal", "53450\n")], [("cpu_thermal", ["temp1_input"])]), zone(0))         # Pi 5
        self.assertEqual(self.found([board, ("pch_skylake", "40000\n"), ("x86_pkg_temp", "61000\n")]), zone(2))
        self.assertEqual(self.found([board], [nvme, ("coretemp", ["temp3_input", "temp2_input", "temp2_max"])]), chip(1, "temp2_input"))
        for name in ("k10temp", "zenpower"):
            self.assertEqual(self.found([board], [nvme, (name, ["temp2_input", "temp1_input"])]), chip(1, "temp1_input"))
        self.assertEqual(self.found([("soc-thermal", "40000\n")], [nvme]), zone(0))
        self.assertEqual(self.found(), zone(0))


def rec(cpu, temp):
    return {"cpu": cpu, "load": 0.1, "temp": temp, "fan": 3500, "mem": 300, "avail": 690,
            "swap": 0, "sd": 4.0, "usb": None, "rx": 1.5, "tx": 2.5}


class HistoryTest(unittest.TestCase):
    T0 = 1766300400             # a multiple of 600

    def filled(self, minutes):
        h = pm.History()
        for i in range(minutes * 6):
            spike = i % 6 == 5
            h.add(self.T0 + 10 * i, rec(90.0 if spike else 1.0, 70.0 if spike else 50.0))
        return h

    def test_minute_average_and_maximum(self):
        h = self.filled(21)
        m = h.tiers[1].since(0)
        self.assertEqual(len(m["t"]), 20)                     # the 21st minute is still open
        self.assertEqual(m["t"][:2], [self.T0, self.T0 + 60])
        self.assertAlmostEqual(m["cpu"][0], (5 * 1.0 + 90.0) / 6, places=1)
        self.assertEqual(m["cpu_max"][0], 90.0)
        self.assertEqual(m["temp_max"][0], 70.0)
        self.assertIsNone(m["usb"][0])

    def test_ten_minute_tier(self):
        # the second ten minutes close when the minute point of minute 20 arrives,
        # which itself closes with the first sample of minute 21
        self.assertEqual(len(self.filled(21).tiers[2].t), 1)
        ten = self.filled(22).tiers[2].since(0)
        self.assertEqual(ten["t"], [self.T0, self.T0 + 600])
        self.assertEqual(ten["cpu_max"], [90.0, 90.0])

    def test_since_filters_by_time(self):
        raw = self.filled(10).tiers[0].since(self.T0 + 300)
        self.assertEqual(raw["t"][0], self.T0 + 300)
        self.assertEqual(len(raw["t"]), 30)

    def test_raw_tier_is_trimmed(self):
        tier = self.filled(80).tiers[0]
        self.assertLessEqual(len(tier.t), tier.cap + 60)
        self.assertEqual(len(tier.t), len(tier.cols["cpu"]))

    def test_days(self):
        h = pm.History()
        h.add_bytes(self.T0, 1000, None)
        h.add_bytes(self.T0 + 10, 500, 20)
        h.add_bytes(self.T0 + 86400, 7, 0)
        self.assertEqual([d[1:] for d in h.days], [[1500, 20], [7, 0]])


class SaveLoad(unittest.TestCase):
    def test_round_trip(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        a = pm.Monitor(d, True, CONF)
        a.history = HistoryTest().filled(25)
        a.history.add_bytes(HistoryTest.T0, 4096, 0)
        a.alerts.add("temp", "", 80.0, 1000)
        a.save()
        b = pm.Monitor(d, True, CONF)
        b.load()
        for i in range(3):
            self.assertEqual(a.history.tiers[i].since(0), b.history.tiers[i].since(0))
        self.assertEqual(json.loads(json.dumps(a.history.pending)), b.history.pending)
        self.assertEqual(a.history.days, b.history.days)
        self.assertEqual(b.alerts.active("temp", "")["value"], 80.0)
        # the aggregation goes on from the restored pending minute
        b.history.add(HistoryTest.T0 + 25 * 60, rec(1.0, 50.0))
        self.assertEqual(b.history.tiers[1].t[-1], HistoryTest.T0 + 24 * 60)

    def test_broken_file_starts_empty(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        with gzip.open(os.path.join(d, "history.json.gz"), "wt") as f:
            f.write('{"v": 1, "tiers": [{"t": [1]}]}')
        m = pm.Monitor(d, True, CONF)
        m.load()
        self.assertEqual(len(m.history.tiers[0].t), 0)


class AlertsTest(unittest.TestCase):
    def test_fires_once_and_clears_once(self):
        """The event lasts from the first bad check of a row to the first good one."""
        sent, now = [], [0]
        with mock.patch.object(pm.time, "time", lambda: now[0]):
            a = pm.Alerts(sent.append, CONF)
            for bad in [True, True, False, True, True, True, True, None, True, False, False, True,
                        False, False, False, False]:
                a.check("service", "x", bad, 3)
                now[0] += 60
        self.assertEqual(sent, ["Pi: служба x не працює", "Pi: служба x знову працює, не працювала 9 хв"])
        self.assertEqual(a.events, [{"kind": "service", "name": "x", "start": 180, "end": 720, "value": None}])

    def test_need_one(self):
        sent = []
        a = pm.Alerts(sent.append, CONF)
        for bad in [False, True, True, False, False]:
            a.check("service", "x", bad, 1)
        self.assertEqual(len(sent), 2)

    def test_monitor_messages(self):
        """Every condition of the monitor fires once and clears once, in Ukrainian."""
        m = pm.Monitor(tempfile.gettempdir(), True, CONF)
        sent = []
        m.alerts.send = sent.append
        hot, cool = rec(1.0, 80.0), rec(1.0, 50.0)
        full = [{"mount": "/", "pct": 95.0}, {"mount": "/mnt/usb", "missing": True}]
        ok = [{"mount": "/", "pct": 20.0}, {"mount": "/mnt/usb", "pct": 10.0}]
        for _ in range(pm.TEMP_FOR // pm.STEP + 2):
            m.check_alerts({**hot, "avail": 50}, full)
        for _ in range(pm.TEMP_FOR // pm.STEP + 2):
            m.check_alerts(cool, ok)
        self.assertEqual(sent, [
            "Pi: диск / заповнений на 95 % (поріг 90 %)",
            "Pi: диск /mnt/usb не підключено або не читається",
            "Pi: температура процесора 80 °C, не нижче 75 °C уже 5 хв",
            "Pi: мало пам’яті, доступно 50 МБ (поріг 100 МБ) уже 5 хв",
            "Pi: на диску / знову є місце, заповнений на 20 %, бракувало 1 хв",
            "Pi: диск /mnt/usb знову доступний, не було 1 хв",
            "Pi: температура процесора знову нормальна, 50 °C, перегрів тривав 1 хв",
            "Pi: пам’яті знову досить, доступно 690 МБ, бракувало 1 хв"])

    def test_status_messages(self):
        m = pm.Monitor(tempfile.gettempdir(), True, CONF)
        sent = []
        m.alerts.send = sent.append
        outputs = []
        pm_run = pm.run
        pm.run = lambda argv: outputs.pop(0)
        self.addCleanup(setattr, pm, "run", pm_run)
        t = Tree(self)
        for s in CONF.services:
            t.service(s, "a1", True)
        m.services = pm.Services(CONF.services, t.root)
        for run, thr in [(None, "throttled=0x50005\n"), (None, "throttled=0x50000\n"),
                         *[("a2", fixture("get_throttled"))] * 3]:
            t.service("pihole-FTL", run, bool(run))
            outputs.append(thr)
            m.check_status()
        self.assertEqual(sent, [
            "Pi: низька напруга живлення, процесор пригальмовано (get_throttled=0x50005)",
            "Pi: служба pihole-FTL не працює",
            "Pi: живлення і частота процесора знову в нормі, обмеження тривало 1 хв",
            "Pi: служба pihole-FTL знову працює, не працювала 1 хв"])

    def test_a_service_that_fails_at_once_again_and_again(self):
        """Now and then a check meets it alive for a moment: no message that it runs again."""
        m, t, sent = pm.Monitor(tempfile.gettempdir(), True, CONF), Tree(self), []
        m.alerts.send, m.services = sent.append, pm.Services(["x"], t.root)
        with mock.patch.object(pm, "run", lambda argv: None):
            for run in (None, "a", None, None, "b", None, "c", "d", None, "e", None, None):
                t.service("x", run, True if run else None)
                m.check_status()
            self.assertEqual(sent, ["Pi: служба x не працює"])
            for run in ("f", "f", "f"):
                t.service("x", run, True)
                m.check_status()
        self.assertEqual([len(sent), sent[-1][:29]], [2, "Pi: служба x знову працює, не"])

    def test_short_power_dip(self):
        """A bit that came and went between two checks: one message per boot, also across a restart."""
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        sent, boot = [], ["one\n"]

        def monitor():
            m = pm.Monitor(d, True, CONF)
            m.load()
            m.alerts.send = sent.append
            return m

        def check(m, out):
            with mock.patch.object(pm, "run", lambda argv: out):
                m.check_status()

        with mock.patch.object(pm, "read", lambda path: boot[0] if path.endswith("boot_id") else "100.0 100" if path == "/proc/uptime" else None), \
                mock.patch.object(pm.Services, "states", lambda s: {}):
            m = monitor()
            for out in ("throttled=0x0\n", "throttled=0x10000\n", "throttled=0x10000\n"):
                check(m, out)
            dip = "Pi: між перевірками короткочасно було: низька напруга живлення (get_throttled=0x10000)"
            self.assertEqual(sent, [dip])
            m.save()
            check(monitor(), "throttled=0x10000\n")
            self.assertEqual(sent, [dip])
            boot[0] = "two\n"                                    # the same bit after a new boot
            check(monitor(), "throttled=0x10000\n")
            self.assertEqual(sent, [dip, dip])


class Faults(unittest.TestCase):
    """One dead sensor leaves the others watched; dead sampling is reported itself."""

    def setUp(self):
        self.files = {"/proc/stat": fixture("stat.1"), "/proc/diskstats": fixture("diskstats.1"),
                      NET + "rx_bytes": fixture("rx_bytes.1"), NET + "tx_bytes": fixture("tx_bytes.1"),
                      "/proc/meminfo": fixture("meminfo"), "/proc/loadavg": "0.1 0.1 0.1 1/100 1",
                      "/proc/uptime": "1000.5 1000", "/cpu/temp": "90000\n",
                      "/fan/fan1_input": fixture("fan1_input"), "/fan/pwm1": fixture("pwm1")}
        self.dead = set()
        stat = os.statvfs("/")

        def statvfs(path):
            if path in self.dead:
                raise OSError(5, "Input/output error", path)
            return stat

        for target, name, new in [(pm, "read", lambda p: self.files.get(p)), (pm.os, "statvfs", statvfs),
                                  (pm.os.path, "ismount", lambda p: True), (pm, "log", lambda m: None),
                                  (pm, "run", lambda argv: "throttled=0x0\n"), (pm, "FAN_HWMON", "/none"),
                                  (pm, "cpu_sensor", lambda: "/cpu/temp"), (pm.Drive, "state", lambda d: pm.disk(d.mount)),
                                  (pm.Services, "states", lambda s: {n: "active" for n in CONF.services})]:
            patch = mock.patch.object(target, name, new)
            patch.start()
            self.addCleanup(patch.stop)
        self.sent = []
        self.m = pm.Monitor(tempfile.gettempdir(), True, CONF)
        self.m.fan, self.m.alerts.send = "/fan", self.sent.append

    def ticks(self, n):
        for _ in range(n):
            self.m.tick()

    def test_dead_stick_and_fan_do_not_hide_the_heat(self):
        self.dead.add("/mnt/usb")
        del self.files["/fan/pwm1"], self.files["/fan/fan1_input"]
        self.ticks(pm.TEMP_FOR // pm.STEP)
        self.assertIn("Pi: диск /mnt/usb не підключено або не читається", self.sent)
        self.assertIn("Pi: температура процесора 90 °C, не нижче 75 °C уже 5 хв", self.sent)
        self.assertLess(self.m.api()["age"], 5)
        self.assertIsNone(self.m.api()["pwm"])

    def test_dead_sampling_is_reported(self):
        self.ticks(1)
        self.files["/cpu/temp"] = "50000\n"
        meminfo = self.files.pop("/proc/meminfo")
        self.ticks(pm.SAMPLE_FOR // pm.STEP - 1)
        self.assertEqual(self.sent, [])
        self.ticks(1)
        self.assertEqual(self.sent, ["Pi: allswell уже 5 хв не може зняти показники, подробиці в journalctl -u allswell"])
        self.files["/proc/meminfo"] = meminfo
        self.ticks(pm.SAMPLE_FOR // pm.STEP)
        self.assertEqual(self.sent[1:], ["Pi: allswell знову знімає показники, перерва 1 хв"])

    def test_network_that_comes_late_and_changes(self):
        self.m.conf = types.SimpleNamespace(**{**vars(CONF), "interface": None})
        self.m.interface = None
        self.files["/sys/class/net/wlan0/statistics/rx_bytes"] = "999999999"
        self.files["/sys/class/net/wlan0/statistics/tx_bytes"] = "999999999"
        routes, seen = fixture("machines/pi5/route"), []
        for route in ("", routes, routes, re.sub("^eth0.*\n", "", routes, flags=re.M), "", ""):
            self.files["/proc/net/route"] = route
            self.ticks(1)
            a = self.m.api()
            seen.append((a["interface"], a["point"]["rx"]))
        self.assertEqual(seen, [(None, None), ("eth0", None), ("eth0", 0.0), ("wlan0", None), ("wlan0", 0.0), ("wlan0", 0.0)])

    def test_what_the_page_leaves_out(self):
        self.ticks(1)
        self.assertEqual({k: v for k, v in self.m.api()["has"].items() if k != "power"},
                         {"temp": True, "fan": False, "services": True})
        self.files["/cpu/temp"] = None                       # a sensor that dies later stays on the page
        self.ticks(1)
        self.assertTrue(self.m.api()["has"]["temp"])

    def test_age_of_the_last_sample(self):
        self.ticks(1)
        now = pm.time.monotonic()
        with mock.patch.object(pm.time, "monotonic", lambda: now + 7200):
            self.assertAlmostEqual(self.m.api()["age"], 7200, delta=2)

    def test_watchdog_ping_on_every_tick(self):
        path = os.path.join(tempfile.mkdtemp(dir="/tmp"), "s")
        self.addCleanup(shutil.rmtree, os.path.dirname(path))
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.bind(path)
            s.settimeout(2)
            with mock.patch.dict(os.environ, {"NOTIFY_SOCKET": path}):
                self.ticks(1)
            self.assertEqual(s.recv(64), b"WATCHDOG=1")


class DeadDrive(unittest.TestCase):
    """statvfs() on a network drive that stops answering, or on a dying stick, may never return."""

    def setUp(self):
        self.answers, self.now = threading.Event(), 0
        self.answers.set()
        real, clock = pm.disk, pm.time.monotonic

        def disk(mount):
            if mount == "/mnt/nas":
                self.answers.wait(10)
            return {**real("/"), "mount": mount}

        for target, name, new in ((pm, "disk", disk), (pm, "STEP", 0.01), (pm.time, "monotonic", lambda: clock() + self.now)):
            patch = mock.patch.object(target, name, new)
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(self.answers.set)

    def drive(self, mount):
        d = pm.Drive(mount)
        threading.Thread(target=d.run, daemon=True).start()
        return d

    def until(self, said):
        for _ in range(200):
            if said():
                return True
            pm.time.sleep(0.01)
        return False

    def test_a_drive_that_stops_answering_is_missing_and_comes_back(self):
        nas, root = self.drive("/mnt/nas"), self.drive("/")
        self.assertTrue(self.until(lambda: nas.state() and root.state()))
        self.answers.clear()
        pm.time.sleep(0.1)
        self.now = pm.DISK_LATE - 5
        self.assertIn("pct", nas.state())                         # a slow answer is no alarm yet
        self.now = pm.DISK_LATE + 5
        self.assertEqual(nas.state(), {"mount": "/mnt/nas", "missing": True})
        self.assertTrue(self.until(lambda: "pct" in root.state()))
        self.answers.set()
        self.assertTrue(self.until(lambda: "pct" in nas.state()))

    def test_before_the_first_answer(self):
        self.answers.clear()
        nas = self.drive("/mnt/nas")
        self.assertIsNone(nas.state())
        self.now = pm.DISK_LATE + 5
        self.assertTrue(nas.state()["missing"])


class Settings(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), "allswell.conf")
        self.addCleanup(shutil.rmtree, os.path.dirname(self.path))
        with open(FULL, encoding="utf-8") as f:
            self.good = f.read()

    def load(self, text):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(text)
        return pm.load_config(self.path)

    def test_a_full_file(self):
        c = self.load(self.good)
        self.assertEqual((c.name, c.language, c.page_language), ("Pi", "uk", "uk"))
        self.assertEqual(c.services[0], "pihole-FTL")
        self.assertEqual((c.mounts, c.interface, c.disk, c.usb), (["/", "/mnt/usb"], "eth0", "mmcblk0", "sda"))
        self.assertEqual(c.limits, {"temp": 75, "ram": 100, "disk": 90})
        self.assertEqual([(k["kind"], k["name"]) for k in c.checks], [
            ("file", "backup"), ("file", "card-image"), ("file", "unattended-upgrades"), ("dns", "Pi-hole"), ("dns", "Unbound"),
            ("http", "example.org"), ("http", "example.net")])
        self.assertEqual((c.checks[0]["max_age"], c.checks[1]["max_age"]), (30 * 3600, 8 * 86400))
        self.assertEqual(c.checks[4]["server"], ("127.0.0.1", 5335))

    def test_own_value_with_a_percent_sign_and_a_comment(self):
        c = self.load(self.good + "\n[file boiler]\npath = /var/lib/allswell-checks/boiler\nmax_age = 90m  # cron\n"
                                  "min = -5.5\nmax = 60\nunit = %\n").checks[-1]
        self.assertEqual((c["max_age"], c["min"], c["max"], c["unit"]), (5400, -5.5, 60, "%"))

    def test_mistakes_give_one_line_that_names_the_place(self):
        for old, new, said in [
                ("temp = 75", "temp = hot", "[alerts] temp = hot: must be a number from 1 to 120"),
                ("temp = 75", "temp = nan", "[alerts] temp = nan: must be a number"),
                ("disk = 90", "disk =", "[alerts] disk = : has no value"),
                ("max_age = 72h", "maxage = 72h", "[file unattended-upgrades] maxage: no such setting"),
                ("max_age = 72h", "max_age = 3 weeks", "must be a time such as"),
                ("max_age = 72h", "", "[file unattended-upgrades]: max_age is missing"),
                ("max_age = 72h", "max_age = 72h\nmin = 5\nmax = 1", "min is above max"),
                ("/var/lib/apt/periodic", "/home/pi", "cannot see files under /home"),
                ("/var/lib/apt/periodic", "/var/../tmp", "cannot see files under /tmp"),
                ("127.0.0.1:5335", "unbound", "must be an IP address"),
                ("127.0.0.1:5335", "127.0.0.1:99999", "must be an IP address"),
                ("url = http://127.0.0.1:8082/", "url = 127.0.0.1:8082", "must be an address that starts with http"),
                ("[allswell]", "[pi]", "[pi]: no such section"),
                ("[http example.net]", "[http]", "[http]: no such section"),
                ("[http example.net]", "[http example.org]", "already exists"),
                ("[http example.net]", "[http  example.org]", "two sections"),
                ("mounts = / /mnt/usb", "mounts = / /home/pi/usb", "cannot see files under /home"),
                ("language = uk", "language = de", "must be en or uk"),
                ("[alerts]", "[page]\nstyle = pink\n[alerts]", "[page] style = pink: must be term, paper, display, recorder or mono"),
                ("[alerts]", "[page]\nblocks = cpu ram\n[alerts]", "[page] blocks = cpu ram: must be cpu, temp, "),
                ("[alerts]", "[page]\ntemperature = K\n[alerts]", "[page] temperature = K: must be C or F"),
                ("[alerts]", "[page]\nclock = 12h\n[alerts]", "[page] clock = 12h: must be 24 or 12"),
                ("name = Pi", "name = <b>", "one line without"),
                ("name = Pi", "listen = 8090", "[allswell] listen = 8090: must be a port such as :8090, or an address and a port"),
                ("name = Pi", "listen = 127.0.0.1:80900", "must be a port such as"),
                ("name = Pi", "listen = localhost:8090", "must be a port such as"),
                ("name = Pi", "hosts = http://pi.example.com", "must be one host name"),
                ("ram = 100", "ram", "parsing errors")]:
            with self.subTest(new=new), self.assertRaises(pm.ConfigError) as e:
                self.assertIn(old, self.good)
                self.load(self.good.replace(old, new))
            self.assertIn(said, str(e.exception))
            self.assertNotIn("\n", str(e.exception))

    def test_nothing_set_and_half_a_file(self):
        with self.assertRaisesRegex(pm.ConfigError, "No such file"):
            pm.load_config(self.path + ".none")
        for c in (pm.load_config(None), self.load(""), self.load("[allswell]\n[alerts]\n")):
            self.assertEqual((c.name, c.language, c.page_language, c.services, c.mounts, c.checks),
                             (None, "en", "", [], None, []))
            self.assertEqual(c.limits, {"temp": 80, "ram": 100, "disk": 90})
            self.assertEqual(c.page, dict.fromkeys(("style", "mode", "colour", "blocks", "temperature", "network", "clock"), ""))
        c = self.load("[allswell]\ninterface = wlan0\n[alerts]\ndisk = 95\n")
        self.assertEqual((c.interface, c.disk, c.limits), ("wlan0", None, {"temp": 80, "ram": 100, "disk": 95}))

    def test_units(self):
        c = self.load("[page]\ntemperature = F\nnetwork = bits\nclock = 12\n")
        self.assertEqual([c.page[k] for k in ("temperature", "network", "clock")], ["f", "bits", "12"])
        self.assertEqual([self.load(f"[page]\ntemperature = {t}\n").page["temperature"] for t in "Ccf"], ["c", "c", "f"])

    def test_the_examples(self):
        """As shipped they set nothing; with every "#" before a setting removed they are valid too."""
        with open(os.path.join(HERE, "..", "allswell.conf.example"), encoding="utf-8") as f:
            text = f.read()
        self.assertEqual(vars(self.load(text)), vars(pm.load_config(None)))
        c = self.load(re.sub(r"^#(?=\S)", "", text, flags=re.M))
        self.assertEqual((c.name, c.services, len(c.checks)), ("attic", ["ssh", "nginx"], 4))
        example = os.path.join(HERE, "..", "allswell-alerts.conf.example")
        with mock.patch.object(pm, "log"):
            self.assertEqual(pm.Channels(example, False, CONF).set, {})
            with open(example) as f, open(self.path, "w") as g:
                g.write(re.sub(r"^#(?=\S)", "", f.read(), flags=re.M))
            self.assertEqual([name for name, _, _ in pm.Channels(self.path, False, CONF).jobs("")],
                             ["telegram", "ntfy", "command"])
            self.assertIn("HEARTBEAT_URL", pm.Channels(self.path, False, CONF).set)

    def test_where_it_listens(self):
        self.assertEqual((pm.load_config(None).listen, pm.load_config(None).hosts), (":8090", []))
        for text in (":8090", "127.0.0.1:9000", "[::1]:9000"):
            self.assertEqual(self.load(f"[allswell]\nlisten = {text}\nhosts = Pi.example.com nas.example.org\n").listen, text)
        self.assertEqual(pm.load_config(self.path).hosts, ["pi.example.com", "nas.example.org"])

    def start(self, *args):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        return subprocess.run([sys.executable, os.path.join(HERE, "..", "allswell"), "--config", self.path, "--state", d,
                               "--dry-run-alerts", *args], capture_output=True, text=True, timeout=10)

    def test_a_port_that_is_taken(self):
        """The program ends with one plain line; the command line wins over the file."""
        with socket.create_server(("127.0.0.1", 0)) as s:
            port = s.getsockname()[1]
            self.load(f"[allswell]\nlisten = 127.0.0.1:{port}\n")
            for args in ((), ("--listen", f"127.0.0.1:{port}")):
                p = self.start(*args)
                self.assertEqual(p.returncode, 1)
                self.assertRegex(p.stderr.splitlines()[-1], f"^port {port} is taken by another program.*/etc/allswell.conf: listen = ")
                self.assertNotIn("Traceback", p.stderr)

    @unittest.skipIf(sys.platform == "darwin" or not hasattr(os, "geteuid") or os.geteuid() == 0, "needs a port it may not open")
    def test_a_port_that_is_not_allowed(self):
        self.load("[allswell]\nlisten = 127.0.0.1:81\n")
        self.assertRegex(self.start().stderr.splitlines()[-1], "^port 81 .*below 1024")

    def test_version(self):
        p = subprocess.run([sys.executable, os.path.join(HERE, "..", "allswell"), "--version"], capture_output=True, text=True)
        self.assertEqual((p.returncode, p.stdout), (0, f"allswell {pm.VERSION}\n"))
        self.assertRegex(pm.VERSION, r"^\d+\.\d+\.\d+$")
        for name, text in (("README.md", f"/v{pm.VERSION}/allswell_{pm.VERSION}_all.deb"), ("CHANGELOG.md", f"\n## {pm.VERSION}\n")):
            with open(os.path.join(HERE, "..", name), encoding="utf-8") as f:
                self.assertIn(text, f.read(), name)

    def test_check_config_option(self):
        """What install.sh relies on: exit code 1 and one line for a mistake, 0 without."""
        script = os.path.join(HERE, "..", "allswell")
        for text, code in ((self.good, 0), (self.good.replace("temp = 75", "temp = x"), 1)):
            with open(self.path, "w", encoding="utf-8") as f:
                f.write(text)
            p = subprocess.run([sys.executable, script, "--check-config", "--config", self.path],
                               capture_output=True, text=True)
            self.assertEqual((p.returncode, len((p.stdout + p.stderr).splitlines())), (code, 1))


def dns_server(test, answer):
    """A DNS server on 127.0.0.1 that sends answer(query) back once (None: says nothing)."""
    srv = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    srv.bind(("127.0.0.1", 0))
    test.addCleanup(srv.close)

    def serve():
        query, peer = srv.recvfrom(512)
        if answer(query):
            srv.sendto(answer(query), peer)

    threading.Thread(target=serve, daemon=True).start()
    return {"kind": "dns", "name": "t", "server": srv.getsockname(), "ask": "example.com"}


def dns_reply(name):
    """A reply captured on the Pi from Unbound, with the id of the query in front."""
    with open(os.path.join(HERE, "fixtures", name), "rb") as f:
        body = f.read()[2:]
    return lambda query: query[:2] + body


class ChecksTest(unittest.TestCase):
    def file(self, text, old=0, **limits):
        path = os.path.join(tempfile.mkdtemp(), "f")
        self.addCleanup(shutil.rmtree, os.path.dirname(path))
        with open(path, "w") as f:
            f.write(text)
        os.utime(path, (pm.time.time() - old,) * 2)
        return pm.check_file({"path": path, "max_age": 3600, **limits})

    def test_file(self):
        self.assertEqual(self.file(""), (True, None))
        self.assertEqual(self.file("21.5\nsecond line"), (True, 21.5))
        self.assertEqual(self.file("21", min=5, max=60), (True, 21))
        self.assertEqual(self.file("61", min=5, max=60), (False, 61))
        self.assertEqual(self.file("4", min=5), (False, 4))
        self.assertEqual(self.file("nan"), (True, None))                    # not JSON, so not a number
        self.assertEqual(self.file("sensor error", max=60), (False, "sensor error"))
        self.assertEqual(self.file("21", old=7200), (False, {"age": 7200}))

    def test_file_that_cannot_be_read(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        os.mkfifo(d + "/pipe")
        for path in (d + "/none", d, d + "/pipe"):
            self.assertEqual(pm.check_file({"path": path, "max_age": 3600}), (False, None))

    def test_dns(self):
        self.assertEqual(pm.check_dns(dns_server(self, dns_reply("dns.example.com"))), (True, None))
        self.assertEqual(pm.check_dns(dns_server(self, dns_reply("dns.nxdomain"))), (False, "NXDOMAIN"))
        self.assertEqual(pm.check_dns(dns_server(self, dns_reply("dns.nodata"))), (False, "NODATA"))
        servfail = lambda q: q[:2] + b"\x81\x82" + q[4:]
        self.assertEqual(pm.check_dns(dns_server(self, servfail)), (False, "SERVFAIL"))

    def test_dns_silent_garbled_and_closed(self):
        self.assertEqual(pm.check_dns(dns_server(self, lambda q: None), wait=0.2), (False, None))
        self.assertEqual(pm.check_dns(dns_server(self, lambda q: q[:2] + b"\x81\x80\0\1\0\1")), (False, None))
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        self.assertEqual(pm.check_dns({"server": ("127.0.0.1", port), "ask": "example.com"}, wait=0.5), (False, None))

    @unittest.skipUnless(shutil.which("curl"), "needs curl")
    def test_http(self):
        srv = socket.create_server(("127.0.0.1", 0))
        got = []

        def serve(*statuses):
            for status in statuses:
                conn, _ = srv.accept()
                got.append(conn.recv(4096).decode())
                conn.sendall(f"HTTP/1.1 {status} X\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".encode())
                conn.close()

        threading.Thread(target=serve, args=(200, 301, 502), daemon=True).start()
        c = {"url": f"http://127.0.0.1:{srv.getsockname()[1]}/", "host": "example.org"}
        self.assertEqual([pm.check_http(c) for _ in range(3)], [(True, 200), (True, 301), (False, 502)])
        self.assertIn("\r\nHost: example.org\r\n", got[0])
        srv.close()
        self.assertEqual(pm.check_http(c), (False, None))


class CheckRhythm(unittest.TestCase):
    """collect_checks() with a clock of its own and the thread's work done in place."""

    def setUp(self):
        conf = types.SimpleNamespace(**{**vars(CONF), "checks": [
            {"kind": "dns", "name": "Unbound", "server": ("127.0.0.1", 5335), "ask": "example.com"},
            {"kind": "file", "name": "backup", "path": "/x", "max_age": 30 * 3600}]})
        self.now, self.ran, self.sent = 1000.0, [], []
        self.answers = {"dns": (True, None), "file": (True, None)}
        for name, new in (("monotonic", lambda: self.now), ("time", lambda: 1.8e9 + self.now)):
            patch = mock.patch.object(pm.time, name, new)
            patch.start()
            self.addCleanup(patch.stop)
        self.m = pm.Monitor(tempfile.gettempdir(), True, conf)
        self.m.alerts.send = self.sent.append

    def go(self, seconds):
        for _ in range(seconds // 10):
            self.m.collect_checks()
            while not self.m.todo.empty():
                c = self.m.todo.get()
                self.ran.append((c["kind"], round(self.now - 1000)))
                self.m.done.put((c, self.answers[c["kind"]]))
            self.now += 10

    def runs(self, kind):
        return [t for k, t in self.ran if k == kind]

    def test_five_minutes_then_every_minute(self):
        self.go(700)
        self.assertEqual(self.runs("dns"), [0, 310, 620])
        self.answers["dns"] = (False, "SERVFAIL")
        self.go(500)
        self.assertEqual(self.runs("dns")[3:], [930, 1000, 1070, 1140])
        self.assertEqual(self.sent, ["Pi: DNS Unbound відповідає помилкою SERVFAIL"])
        self.answers["dns"] = (True, None)
        self.go(800)
        self.assertEqual(self.runs("dns")[7:], [1210, 1280, 1590, 1900])
        # from the first failure (940) to the first good answer (1220)
        self.assertEqual(self.sent[1:], ["Pi: DNS Unbound знову працює, не працював 5 хв"])

    def test_one_failure_is_not_an_alert(self):
        self.answers["dns"] = (False, None)
        self.go(20)
        self.answers["dns"] = (True, None)
        self.go(600)
        self.assertEqual((self.sent, self.m.alerts.events), ([], []))

    def test_late_stamp_alerts_at_once(self):
        self.answers["file"] = (False, {"age": 31 * 3600})
        self.go(20)
        self.assertEqual(self.sent, ["Pi: backup не оновлювався 1 д 7 год, межа 1 д 6 год"])
        self.answers["file"] = (True, None)
        self.go(100)
        self.assertEqual(self.sent[1:], ["Pi: backup: знову все гаразд, збій тривав 1 хв"])

    def test_a_check_still_waiting_is_not_started_again(self):
        for _ in range(100):
            self.m.collect_checks()
            self.now += 10
        self.assertEqual(self.m.todo.qsize(), 2)
        self.assertEqual([c["ok"] for c in self.m.api()["checks"]] if self.m.last else [None, None], [None, None])

    def test_a_check_that_hangs_fails_and_the_others_go_on(self):
        """A file on a drive that does not answer: open() may never return."""
        hang, ran = threading.Event(), []

        def file(c):
            hang.wait(10)
            return True, None

        def dns(c):
            ran.append(self.now)
            return True, None

        def go(until, seconds=600):
            for _ in range(seconds // 10):
                self.m.collect_checks()
                for _ in range(20):                        # let the threads work
                    pm.time.sleep(0.001)
                if until():
                    return True
                self.now += 10

        self.addCleanup(hang.set)
        self.m.checks.reverse()                            # the file comes first
        with mock.patch.dict(pm.CHECKS, {"file": file, "dns": dns}):
            self.m.start_checks()
            self.assertTrue(go(lambda: self.sent))
            self.assertEqual(self.sent, ["Pi: backup: файлу /x немає або він не читається"])
            self.assertLess(self.now, 1000 + pm.CHECK_LATE + 40)
            self.assertTrue(go(lambda: len(ran) > 2, 1200))
            threads = threading.active_count()
            go(lambda: False)
            self.assertEqual(threading.active_count(), threads)        # one thread is lost, not one a minute
            hang.set()
            self.assertTrue(go(lambda: len(self.sent) > 1))
        self.assertRegex(self.sent[1], "^Pi: backup: знову все гаразд")
        self.assertEqual(len(self.sent), 2)

    def test_a_bug_in_a_check_is_a_failure_and_the_thread_goes_on(self):
        def broken(c):
            raise KeyError("x")
        with mock.patch.dict(pm.CHECKS, {"dns": broken, "file": lambda c: (True, 7)}), mock.patch.object(pm, "log"):
            self.m.start_checks()
            self.m.collect_checks()
            results = [self.m.done.get(timeout=5)[1] for _ in range(2)]
        self.assertEqual(results, [(False, None), (True, 7)])


class Events(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d)
        self.boot = "one\n"
        files = {"/proc/uptime": "100.0 100"}
        patch = mock.patch.object(pm, "read", lambda p: self.boot if p.endswith("boot_id") else files.get(p))
        patch.start()
        self.addCleanup(patch.stop)

    def monitor(self, conf=None):
        m = pm.Monitor(self.d, True, conf or CONF)
        m.load()
        m.alerts.send = lambda text: None
        return m

    def test_saved_and_loaded(self):
        a = self.monitor()
        a.alerts.check("service", "nginx", True, 1)
        a.alerts.check("disk", "/", True, 1, 95.0)
        a.alerts.check("disk", "/", False, 1, 20.0)
        a.save()
        self.assertFalse(a.alerts.changed)
        b = self.monitor()
        self.assertEqual(a.alerts.events, b.alerts.events)
        self.assertEqual([(e["kind"], e["name"], e["value"], e["end"] is None) for e in b.alerts.events],
                         [("service", "nginx", None, True), ("disk", "/", 95.0, False)])

    def test_tick_saves_a_new_event_at_once(self):
        m = self.monitor()
        with mock.patch.object(m, "sample", lambda: None), mock.patch.object(m, "check_status", lambda: None), \
                mock.patch.object(pm, "log"):
            m.tick()
            self.assertFalse(os.path.exists(m.path))
            m.alerts.check("service", "nginx", True, 1)
            m.tick()
        self.assertTrue(os.path.exists(m.path))

    def test_state_file_of_the_version_before(self):
        """As a4a3dd8 wrote it: alerts is {key: text}, there are no events."""
        a = self.monitor()
        a.history = HistoryTest().filled(25)
        a.save()
        with gzip.open(a.path, "rt") as f:
            data = json.load(f)
        del data["events"]
        data["alerts"] = {"service nginx": "Pi: служба nginx не працює", "temp": "Pi: гаряче", "mount /mnt/gone": "x"}
        with gzip.open(a.path, "wt") as f:
            json.dump(data, f)
        b = self.monitor()
        self.assertEqual(b.history.tiers[1].since(0), a.history.tiers[1].since(0))
        self.assertTrue(b.alerts.active("service", "nginx"))
        self.assertTrue(b.alerts.active("temp", ""))
        self.assertIsNone(b.alerts.active("mount", "/mnt/gone"))            # no longer in the settings

    def test_reboot_is_an_event_a_restart_is_not(self):
        self.monitor().save()
        self.assertEqual(self.monitor().alerts.events, [])
        self.boot = "two\n"
        e, = self.monitor().alerts.events
        self.assertEqual((e["kind"], e["end"]), ("reboot", e["start"]))
        self.assertAlmostEqual(e["start"], pm.time.time() - 100, delta=2)

    def test_clock_set_after_a_power_cut(self):
        """The boot clock is 204 s behind until the network time comes (measured 2026-12-22)."""
        self.monitor().save()
        self.boot = "two\n"
        m, real = self.monitor(), pm.time.time
        m.alerts.check("service", "nginx", True, 1)
        reboot, nginx = (e["start"] for e in m.alerts.events)
        with mock.patch.object(pm.time, "time", lambda: real() + 204), mock.patch.object(m, "sample"), \
                mock.patch.object(m, "check_status"), mock.patch.object(m, "last_at", float("inf")):
            m.check_status.__name__ = m.sample.__name__ = "x"
            m.tick()
            m.tick()
        self.assertEqual([e["start"] for e in m.alerts.events], [reboot + 204, nginx + 204])

    def test_the_log_keeps_200_and_never_drops_an_active_one(self):
        a = self.monitor().alerts
        a.check("service", "nginx", True, 1)
        for i in range(300):
            a.add("dip", "", 1, i, i)
        self.assertEqual(len(a.events), 200)
        self.assertTrue(a.active("service", "nginx"))

    def test_api_puts_active_first_then_the_newest(self):
        m = self.monitor()
        m.last = {"t": 1}
        for name, start, end in (("old", 10, 20), ("active", 5, None), ("new", 30, 40)):
            m.alerts.add("service", name, None, start, end)
        self.assertEqual([e["name"] for e in m.api()["events"]], ["active", "new", "old"])

    def test_span(self):
        units = pm.TEXTS["uk"]["units"]
        self.assertEqual([pm.span(s, units) for s in (5, 720, 3600, 7500, 8 * 86400, 90000, 273600)],
                         ["1 хв", "12 хв", "1 год", "2 год 5 хв", "8 д", "1 д 1 год", "3 д 4 год"])

    def test_words_of_a_value_out_of_bounds(self):
        conf = types.SimpleNamespace(name="Pi", language="uk", limits={}, page={"temperature": ""},
                                     checks=[{"kind": "file", "name": "boiler", "path": "/v/b", "max_age": 60, "min": 5, "max": 60, "unit": "°C"}])
        self.assertEqual([pm.message(conf, "file", "boiler", v) for v in (61.5, 4, "err", None)],
                         ["Pi: boiler: 61.5 °C, вище 60", "Pi: boiler: 4 °C, нижче 5", "Pi: boiler: замість числа «err»",
                          "Pi: boiler: файлу /v/b немає або він не читається"])


class Pause(unittest.TestCase):
    """allswell --pause 2h: events go to the log only, and at the end comes what the owner does not know yet."""

    def setUp(self):
        self.d, self.now, self.sent = tempfile.mkdtemp(), 1.8e9, []
        self.addCleanup(shutil.rmtree, self.d)
        for target, name, new in ((pm, "PAUSE", self.d + "/checks/.pause"), (pm.time, "time", lambda: self.now), (pm, "log", lambda m: None)):
            patch = mock.patch.object(target, name, new)
            patch.start()
            self.addCleanup(patch.stop)
        self.m = self.monitor()

    def monitor(self):
        m = pm.Monitor(self.d, True, CONF)
        m.load()
        m.channels.deliver = self.sent.append
        return m

    def pause(self, text):
        with mock.patch("builtins.print") as out:
            pm.pause(text)
        return out.call_args[0][0]

    def service(self, name, bad):
        self.m.alerts.check("service", name, bad, 1)

    def test_silence_then_what_still_holds(self):
        self.service("nginx", True)
        self.service("ssh", True)
        self.assertEqual(len(self.sent), 2)
        self.assertIn("paused until", self.pause("2h"))
        self.assertEqual(os.stat(pm.PAUSE).st_mode & 0o777, 0o644)
        self.m.check_pause()
        self.assertEqual(self.m.until, self.now + 7200)
        self.now += 600
        self.m.alerts.streak["service", "php8.4-fpm"] = [1, 1.8e9 - 60]                                  # first seen before the pause
        self.m.alerts.check("service", "php8.4-fpm", True, 2)
        self.service("php8.4-fpm", False)
        for name, bad in (("nginx", False), ("pihole-FTL", True), ("unbound", True), ("unbound", False)):      # ssh stays down
            self.service(name, bad)
            self.now += 60
        self.m.check_pause()
        self.assertEqual(len(self.sent), 2)
        self.assertEqual(len(self.m.alerts.events), 5)                                                   # all of it is in the log
        self.m.save()
        self.m = self.monitor()                                                                          # a restart in between
        self.now += 7200
        self.m.check_pause()
        self.assertIsNone(self.m.until)
        self.assertEqual(sorted(self.sent[2:]), ["Pi: служба nginx знову працює, не працювала 10 хв", "Pi: служба pihole-FTL не працює", "Pi: служба ssh не працює"])
        self.service("pihole-FTL", False)
        self.m.check_pause()
        self.assertEqual(len(self.sent), 6)                                                              # once, and messages come again
        self.m.save()
        self.m = self.monitor()
        self.m.check_pause()
        self.assertEqual(len(self.sent), 6)

    def test_off_ends_it_at_once(self):
        self.pause("30d")
        self.m.check_pause()
        self.service("nginx", True)
        self.assertEqual(self.sent, [])
        self.pause("off")
        self.pause("off")
        self.m.check_pause()
        self.assertEqual(self.sent, ["Pi: служба nginx не працює"])

    def test_mistakes(self):
        for text, said in (("2 weeks", "a time such as"), ("31d", "30d"), ("", "a time such as")):
            with self.assertRaisesRegex(SystemExit, said):
                pm.pause(text)
        os.makedirs(os.path.dirname(pm.PAUSE))
        with open(pm.PAUSE, "w") as f:
            f.write("rubbish")
        self.m.check_pause()
        self.assertIsNone(self.m.until)
        with mock.patch.object(pm.os, "replace", side_effect=PermissionError), self.assertRaisesRegex(SystemExit, "sudo allswell --pause 2h"):
            pm.pause("2h")


class RestartNeeded(unittest.TestCase):
    def test_a_note_at_once_and_a_message_after_a_day(self):
        m, sent, needed = pm.Monitor(tempfile.gettempdir(), True, CONF), [], True
        m.alerts.send = sent.append
        with mock.patch.object(pm, "run", lambda argv: None), mock.patch.object(pm.Services, "states", lambda s: {}), \
                mock.patch.object(pm.os.path, "exists", lambda p: needed and p == "/run/reboot-required"):
            m.check_status()
            self.assertEqual((m.status["restart"], sent), (True, []))
            for _ in range(1438):
                m.check_status()
            self.assertEqual(sent, [])
            m.check_status()
            self.assertEqual(sent, ["Pi: оновлення вже 24 год чекають на перезапуск"])
            needed = False
            m.check_status()
        self.assertFalse(m.status["restart"])
        self.assertEqual(sent[1:], ["Pi: перезапуск більше не потрібен, чекали 1 хв"])


class Languages(unittest.TestCase):
    def test_same_keys_and_placeholders(self):
        holes = lambda t: sorted(re.findall(r"\{[^}]*\}", t)) if isinstance(t, str) else len(t)
        for lang, texts in pm.TEXTS.items():
            self.assertEqual({k: holes(t) for k, t in texts.items()},
                             {k: holes(t) for k, t in pm.TEXTS["uk"].items()}, lang)

    def test_every_message_in_english(self):
        """Each kind with each form of its value; the first letter of a text stays small after the name."""
        conf = pm.load_config(None)
        conf.name = "attic"
        conf.checks = [{"kind": "file", "name": "boiler", "path": "/v/b", "max_age": 5400, "min": 5, "max": 60, "unit": "°C"}]
        m = lambda *a, **k: pm.message(conf, *a, **k)
        self.assertEqual([
            m("sample"), m("temp", v=81.2), m("ram", v=50), m("mount", "/mnt/usb"), m("disk", "/", 95.0),
            m("service", "nginx"), m("throttled", v=0x50005), m("dip", v=0x10000, bits=1), m("file", "boiler"),
            m("file", "boiler", {"age": 9000}), m("file", "boiler", "err"), m("file", "boiler", 4), m("file", "boiler", 61.5),
            m("dns", "Unbound"), m("dns", "Unbound", "SERVFAIL"), m("http", "example.org"), m("http", "example.org", 502), m("restart")], [
            "attic: allswell has had no readings for 5 min, details in journalctl -u allswell",
            "attic: CPU temperature is 81 °C, at or above 80 °C for 5 min",
            "attic: low memory: 50 MB available (limit 100 MB) for 5 min",
            "attic: disk /mnt/usb is not mounted or cannot be read",
            "attic: disk / is 95 % full (limit 90 %)",
            "attic: service nginx is not running",
            "attic: undervoltage, CPU throttled (get_throttled=0x50005)",
            "attic: for a moment between checks: undervoltage (get_throttled=0x10000)",
            "attic: boiler: file /v/b is missing or cannot be read",
            "attic: boiler has not been updated for 2 h 30 min, the limit is 1 h 30 min",
            "attic: boiler: “err” instead of a number",
            "attic: boiler: 4 °C, below 5",
            "attic: boiler: 61.5 °C, above 60",
            "attic: DNS Unbound does not answer",
            "attic: DNS Unbound answers with error SERVFAIL",
            "attic: site example.org does not answer",
            "attic: site example.org answers with error 502",
            "attic: updates have been waiting for a restart for 24 h"])
        for kind in ("sample", "temp", "ram", "mount", "disk", "service", "throttled", "file", "dns", "http", "restart"):
            self.assertRegex(m(kind, "X", 20.0, 7500), "^attic: .* after 2 h 5 min$")


class Fahrenheit(unittest.TestCase):
    """temperature = F: the settings file keeps its limits in °C, the messages give °F."""

    def conf(self, language="en", **check):
        c = pm.load_config(None)
        c.name, c.language, c.page["temperature"] = "attic", language, "f"
        c.checks = [{"kind": "file", "name": "boiler", "path": "/v/b", "max_age": 5400, "min": 5, "max": 60, "unit": "°C", **check}]
        return c

    def test_the_processor(self):
        c = self.conf()
        self.assertEqual(pm.message(c, "temp", v=80), "attic: CPU temperature is 176 °F, at or above 176 °F for 5 min")
        self.assertEqual(pm.message(c, "temp", v=50.0, length=600), "attic: CPU temperature is back to normal, 122 °F, after 10 min")
        c.limits["temp"] = 75.5
        self.assertEqual(pm.message(c, "temp", v=81.2), "attic: CPU temperature is 178 °F, at or above 167.9 °F for 5 min")
        self.assertEqual(pm.message(self.conf("uk"), "temp", v=80), "attic: температура процесора 176 °F, не нижче 176 °F уже 5 хв")
        self.assertEqual(pm.message(self.conf("uk"), "temp", v=50, length=600), "attic: температура процесора знову нормальна, 122 °F, перегрів тривав 10 хв")

    def test_a_check_of_ones_own_in_celsius(self):
        c = self.conf()
        self.assertEqual([pm.message(c, "file", "boiler", v) for v in (61.5, 65.8, 4, "err", {"age": 9000}, None)], [
            "attic: boiler: 142.7 °F, above 140", "attic: boiler: 150.4 °F, above 140", "attic: boiler: 39.2 °F, below 41", "attic: boiler: “err” instead of a number",
            "attic: boiler has not been updated for 2 h 30 min, the limit is 1 h 30 min", "attic: boiler: file /v/b is missing or cannot be read"])
        self.assertEqual(pm.message(self.conf("uk"), "file", "boiler", 61.5), "attic: boiler: 142.7 °F, вище 140")

    def test_other_numbers_stay(self):
        self.assertEqual(pm.message(self.conf(unit="%"), "file", "boiler", 61.5), "attic: boiler: 61.5 %, above 60")
        self.assertEqual(pm.message(self.conf(), "ram", v=50), "attic: low memory: 50 MB available (limit 100 MB) for 5 min")
        self.assertEqual(pm.message(self.conf(), "disk", "/", 95.0), "attic: disk / is 95 % full (limit 90 %)")


class Discovery(unittest.TestCase):
    """What allswell finds without settings, from files captured on real machines."""

    def found(self, machine, edit=lambda text: text):
        files = {n: edit(fixture(f"machines/{machine}/{n}")) for n in ("mountinfo", "diskstats", "route")}
        with mock.patch.object(pm, "read", lambda p: files.get(os.path.basename(p))):
            c = pm.discover(pm.load_config(None))
        return c.mounts, c.disk, c.usb, pm.default_interface(files["route"])

    def test_pi_5_in_the_sandbox_of_the_unit(self):
        """Every mount is "ro" there and the disk of / is listed again at /var/tmp."""
        self.assertEqual(self.found("pi5"), (["/", "/mnt/usb"], "mmcblk0", "sda", "eth0"))

    def test_the_same_from_nvme_over_wifi(self):
        nvme = lambda t: re.sub(r"\b179([ :])", r"259\1", t.replace("mmcblk0", "nvme0n1"))
        self.assertEqual(self.found("pi5", lambda t: re.sub("^eth0.*\n", "", nvme(t), flags=re.M)),
                         (["/", "/mnt/usb"], "nvme0n1", "sda", "wlan0"))

    def test_virtual_machine_with_a_cd_image(self):
        """The CD image at /mnt is 100 % full for ever, so it is not watched."""
        for machine in ("debian12", "debian13"):
            self.assertIn(" /mnt/lima-cidata ", fixture(f"machines/{machine}/mountinfo"))
            self.assertEqual(self.found(machine), (["/"], "vda", None, "eth0"))

    def test_mounts_that_are_not_drives(self):
        """Lines in the form of the captured ones, for what the captured machines do not have."""
        stats = fixture("machines/pi5/diskstats") + " 253 0 dm-0 1 1 1 1 1 1 1 1 1 1 1\n"
        line = "327 290 {} / {} ro,noatime shared:259 master:82 - {} {} rw\n"
        root = line.format("179:2", "/", "ext4", "/dev/mmcblk0p2")
        for number, mount, fstype, source, disk in [
                ("7:1", "/snap/core/1", "squashfs", "/dev/loop1", None), ("8:2", "/mnt/cd", "iso9660", "/dev/sda2", None),
                ("8:1", "/boot/efi", "vfat", "/dev/sda1", None), ("8:3", "/media/pi/STICK", "exfat", "/dev/sda3", None),
                ("8:3", "/home/pi/usb", "ext4", "/dev/sda3", None), ("0:51", "/mnt/nas", "nfs4", "nas:/data", None),
                ("179:2", "/var/lib/docker/x", "ext4", "/dev/mmcblk0p2", None),
                ("8:3", "/media/usb", "ext4", "/dev/sda3", "sda"), ("253:0", "/data", "ext4", "/dev/mapper/vg-data", "dm-0"),
                ("0:40", "/pool", "btrfs", "/dev/sda3", "sda"), ("8:3", "/mnt/my\\040disk", "ext4", "/dev/sda3", "sda")]:
            with self.subTest(mount=mount):
                disks, watched = pm.drives(root + line.format(number, mount, fstype, source), stats)
                mount = mount.replace("\\040", " ")
                self.assertEqual(watched, ["/", mount] if disk else ["/"])
                self.assertEqual(disks.get(mount) if disk else None, disk)

    def test_settings_win(self):
        c = pm.discover(pm.load_config(FULL))
        self.assertEqual((c.name, c.mounts, c.disk, c.usb), ("Pi", ["/", "/mnt/usb"], "mmcblk0", "sda"))

    def test_nothing_found(self):
        with mock.patch.object(pm, "read", lambda p: None), mock.patch.object(pm.socket, "gethostname", lambda: "attic.lan"):
            c = pm.discover(pm.load_config(None))
        self.assertEqual((c.name, c.mounts, c.disk, c.usb), ("attic", ["/"], None, None))
        self.assertIsNone(pm.default_interface(""))


@unittest.skipUnless(shutil.which("curl"), "needs curl")
class ChannelsTest(unittest.TestCase):
    def setUp(self):
        self.logs = []
        patch = mock.patch.object(pm, "log", self.logs.append)
        patch.start()
        self.addCleanup(patch.stop)

    def channels(self, text, conf=CONF):
        path = os.path.join(tempfile.mkdtemp(), "alerts")
        self.addCleanup(shutil.rmtree, os.path.dirname(path))
        with open(path, "w") as f:
            f.write(text)
        c = pm.Channels(path, False, conf)
        c.retry_delay = "1"
        return c

    def capture(self, failures=0):
        """An HTTP server in a thread that takes one request, after answering `failures` others
        with 502; returns its URL, what it got, the thread."""
        srv = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(srv.close)
        got = {}

        def serve():
            for _ in range(failures):
                conn, _ = srv.accept()
                conn.recv(65536)
                conn.sendall(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                conn.close()
            conn, _ = srv.accept()
            data = b""
            while b"\r\n\r\n" not in data:
                data += conn.recv(4096)
            head, body = data.split(b"\r\n\r\n", 1)
            length = int([h for h in head.split(b"\r\n") if h.lower().startswith(b"content-length")][0].split(b":")[1])
            while len(body) < length:
                body += conn.recv(4096)
            got["head"], got["body"] = head.decode(), body.decode()
            conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\n{}")
            conn.close()

        th = threading.Thread(target=serve)
        th.start()
        return f"http://127.0.0.1:{srv.getsockname()[1]}", got, th

    def test_curl_posts_the_text_unchanged(self):
        """The real curl gets its config on stdin and posts the exact text."""
        url, got, th = self.capture()
        t = self.channels('TOKEN="123456:AbC-d_e"\nCHAT_ID="-1001"\n')
        t.api = url
        text = 'Pi: "лапки" \\ слеш\nдругий рядок & 100 %'
        with mock.patch.object(pm.time, "strftime", lambda f: "14:05"):
            t(text)
        th.join(10)
        t.procs[0][1].wait(10)
        t.reap()
        self.assertEqual((t.procs, self.logs[0]), ([], "alerts go to: telegram"))
        self.assertTrue(got["head"].startswith("POST /bot123456:AbC-d_e/sendMessage "))
        self.assertEqual(urllib.parse.parse_qs(got["body"]), {"chat_id": ["-1001"], "text": [text + "\nЧас: 14:05"]})

    def test_keeps_trying_until_it_gets_through(self):
        url, got, th = self.capture(failures=2)
        t = self.channels('TELEGRAM_TOKEN="1:x"\nTELEGRAM_CHAT_ID="1"\n')
        t.api = url
        t("Pi: test")
        self.assertEqual(t.procs[0][1].wait(15), 0)
        th.join(5)
        self.assertIn("text=Pi", got["body"])

    def test_no_connection_is_retried(self):
        """Refused (as with no network at all) must not end curl at once."""
        t = self.channels('NTFY_URL="http://127.0.0.1:1/x"\n')
        t("Pi: test")
        self.addCleanup(t.procs[0][1].wait)
        self.addCleanup(t.procs[0][1].kill)
        with self.assertRaises(subprocess.TimeoutExpired):
            t.procs[0][1].wait(3)

    def test_ntfy(self):
        for token, login in (('NTFY_TOKEN="tk_abc"\n', "authorization: bearer tk_abc"), ("", None)):
            url, got, th = self.capture()
            c = self.channels(f'NTFY_URL="{url}/my-topic"\n{token}', pm.load_config(None))
            with mock.patch.object(pm.time, "strftime", lambda f: "14:05"):
                c('attic: "x" \\ 100 %')
            th.join(10)
            self.assertEqual(c.procs[0][1].wait(10), 0)
            self.assertTrue(got["head"].startswith("POST /my-topic "))
            self.assertEqual(got["body"], 'attic: "x" \\ 100 %\nTime: 14:05')
            self.assertEqual("authorization:" in got["head"].lower(), bool(login))
            self.assertIn(login or "", got["head"].lower())
            self.assertNotIn("my-topic", " ".join(c.procs[0][1].args))

    @unittest.skipUnless(shutil.which("timeout"), "needs coreutils")
    def test_command(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        c = self.channels(f'COMMAND="cat > "{d}/got""\n')
        c("Pi: диск / заповнений")
        self.assertEqual(c.procs[0][1].wait(10), 0)
        with open(d + "/got") as f:
            self.assertRegex(f.read(), r"^Pi: диск / заповнений\nЧас: \d\d:\d\d\n$")
        c = self.channels('COMMAND="exit 3"\n')        # does not read the text
        c("Pi: x")
        c.procs[0][1].wait(10)
        c.reap()
        self.assertEqual(self.logs[-1], "alert not sent: command, exit code 3")

    def test_several_channels_and_none(self):
        c = self.channels('NTFY_URL="http://127.0.0.1:1/x"\nCOMMAND="cat"\nTOKEN="1:x"\n')     # no CHAT_ID
        self.assertEqual([name for name, _, _ in c.jobs("")], ["ntfy", "command"])
        c = self.channels("# nothing\n")
        c("Pi: x")
        self.assertEqual((c.procs, self.logs[-1]), ([], "alert: Pi: x"))

    def web(self, *answers):
        """A server that gives these answers to the requests, one each; returns its address and the request lines."""
        srv, got = socket.create_server(("127.0.0.1", 0)), []
        self.addCleanup(srv.close)

        def serve():
            for answer in answers:
                conn, _ = srv.accept()
                got.append(conn.recv(4096).decode().split("\r\n")[0])
                conn.sendall(answer.encode())
                conn.close()

        threading.Thread(target=serve, daemon=True).start()
        return f"http://127.0.0.1:{srv.getsockname()[1]}", got

    # as hc-ping.com and Uptime Kuma answer (their documents and api-router.js, 2026-12-27)
    OK = "HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nOK"
    UNKNOWN = 'HTTP/1.1 404 Not Found\r\nContent-Length: 58\r\nConnection: close\r\n\r\n{"ok":false,"msg":"Monitor not found or not active."}     '

    def test_heartbeat(self):
        url, got = self.web(self.OK, self.UNKNOWN, self.UNKNOWN, self.OK)
        c = self.channels(f'HEARTBEAT_URL="{url}/api/push/secret?status=up"\n')
        self.assertEqual(self.logs, ["no channel for the alerts: they go to the journal only", "heartbeat: every 5 min"])
        now = 1000.0
        for _ in range(4):
            for extra in (0, 10, 290):                         # one each five minutes, however often it is asked
                c.heartbeat(now + extra)
            self.assertEqual(len(c.procs), 1)
            self.assertNotIn("secret", " ".join(c.procs[0][1].args))
            c.procs[0][1].wait(10)
            c.reap()
            now += 300
        self.assertEqual(got, ["GET /api/push/secret?status=up HTTP/1.1"] * 4)
        self.assertEqual(self.logs[2:], ["heartbeat: sent", "heartbeat: not sent, curl's exit code 22", "heartbeat: sent"])
        for none in (self.channels("# nothing\n"), pm.Channels("/none", True, CONF)):
            none.heartbeat(now)
            self.assertEqual(none.procs, [])

    def test_no_heartbeat_under_dry_run_and_without_fresh_samples(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        with open(d + "/alerts", "w") as f:
            f.write('HEARTBEAT_URL="http://127.0.0.1:1/"\n')
        for dry, fresh, beats in ((True, True, 0), (False, False, 0), (False, True, 1)):
            m = pm.Monitor(d, dry, CONF, d + "/alerts")
            with mock.patch.object(m, "check_status", lambda: None), mock.patch.object(m, "sample", lambda: setattr(m, "last_at", pm.time.monotonic() if fresh else 0)), \
                    mock.patch.object(m, "collect_checks", lambda: None), mock.patch.object(m.channels, "reap", lambda: None):
                m.check_status.__name__ = m.sample.__name__ = m.collect_checks.__name__ = "x"
                m.tick()
            self.assertEqual(len(m.channels.procs), beats, (dry, fresh))
            for _, p in m.channels.procs:
                p.wait(10)

    def test_test_alert_tries_the_heartbeat_too(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        url, got = self.web(self.OK.replace("Length: 2", "Length: 14") + " (not found)", self.UNKNOWN)
        with open(d + "/alerts", "w") as f:
            f.write(f'HEARTBEAT_URL="{url}/x"\n')
        for code, said in ((0, "heartbeat: sent, the answer: OK (not found)"), (1, "heartbeat: NOT sent, exit code 22")):
            with mock.patch("builtins.print") as out:
                self.assertEqual(pm.test_alert(CONF, d + "/alerts"), code)
            self.assertEqual(out.call_args[0][0], said)

    def test_test_alert_reads_the_credential_file(self):
        """--test-alert with a credential in the format set-notify-token.sh writes."""
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        with open(os.path.join(d, "telegram"), "w") as f:     # that script's printf, fake values
            f.write('TOKEN="%s"\nCHAT_ID="%s"\n# вход с этих адресов не уведомляется (домашняя сеть)\n'
                    'IGNORE="192.168.1."\n' % ("1234567890:AAH" + "x" * 32, "987654321"))
        url, got, th = self.capture()
        with mock.patch.object(pm.Channels, "api", url), mock.patch("builtins.print"):
            self.assertEqual(pm.test_alert(CONF, os.path.join(d, "telegram")), 0)
            self.assertEqual(pm.test_alert(CONF, os.path.join(d, "none")), 1)
        th.join(10)
        self.assertTrue(got["head"].startswith("POST /bot1234567890:AAH"))
        self.assertEqual(urllib.parse.parse_qs(got["body"])["chat_id"], ["987654321"])


class HttpTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        self.mon = pm.Monitor(d, True, CONF)
        self.mon.history = HistoryTest().filled(3)
        self.sel = pm.selectors.DefaultSelector()
        self.http = pm.Http("127.0.0.1:0", self.mon, os.path.join(HERE, "..", "static"), self.sel)
        self.addCleanup(self.http.sock.close)

    def get(self, line, *headers, peer="127.0.0.1"):
        raw = self.http.respond((line + "\r\n" + "".join(h + "\r\n" for h in headers) + "\r\n").encode(), peer)
        head, _, body = raw.partition(b"\r\n\r\n")
        lines = head.decode().split("\r\n")
        return int(lines[0].split()[1]), dict(h.split(": ", 1) for h in lines[1:]), body

    def test_page_and_static(self):
        status, h, body = self.get("GET / HTTP/1.1")
        self.assertEqual(status, 200)
        self.assertIn("default-src 'self'", h["Content-Security-Policy"])
        self.assertIn(b"<html", body)
        status, h, _ = self.get("GET /uPlot.min.js HTTP/1.1")
        self.assertEqual((status, h["Content-Type"]), (200, "text/javascript; charset=utf-8"))
        status, _, body = self.get("GET /uPlot.min.js HTTP/1.1", "If-None-Match: " + h["ETag"])
        self.assertEqual((status, body), (304, b""))

    def test_name_and_language_of_the_page(self):
        body = self.get("GET / HTTP/1.1")[2].decode()
        self.assertIn("<title>Pi</title>", body)
        self.assertIn('data-language="uk"', body)
        self.assertNotIn("{", body)

    def test_look_of_the_page(self):
        conf = types.SimpleNamespace(**{**vars(CONF), "page": {"style": "mono", "mode": "", "colour": "own", "blocks": "temp cpu",
                                                                 "temperature": "f", "network": "bits", "clock": "12"}})
        self.mon.conf = conf
        http = pm.Http("127.0.0.1:0", self.mon, os.path.join(HERE, "..", "static"), self.sel)
        self.addCleanup(http.sock.close)
        self.assertIn('data-page-style="mono" data-page-mode="" data-page-colour="own" data-page-blocks="temp cpu" '
                      'data-page-temperature="f" data-page-network="bits" data-page-clock="12"', http.static["/"][1].decode())

    def test_the_settings_and_the_page_have_the_same_choices(self):
        page = {name: self.http.static[path][1].decode() for name, path in (("index.html", "/"), ("theme.js", "/theme.js"))}
        self.assertEqual(tuple(re.findall(r'<article class="tile[^"]*" id="t-(\w+)"', page["index.html"])), pm.BLOCKS)
        for key in ("style", "mode", "colour", "temperature", "network", "clock"):
            words = re.findall(r"\w+", re.search(key + r": \[(.*?)\]", page["theme.js"])[1])
            self.assertEqual(re.findall(f'name="{key}" value="(\\w+)"', page["index.html"]), words)
            for word in words:
                self.assertEqual(pm.SCHEMA["page"][key](word), word)

    def test_font_is_served_as_is(self):
        status, h, body = self.get("GET /JetBrainsMono-Regular.woff2 HTTP/1.1", "Accept-Encoding: gzip")
        self.assertEqual((status, h["Content-Type"]), (200, "font/woff2"))
        self.assertNotIn("Content-Encoding", h)
        self.assertEqual(body[:4], b"wOF2")

    def test_api_and_history(self):
        status, h, body = self.get("GET /api HTTP/1.1")
        self.assertEqual((status, json.loads(body)), (200, {"step": 10, "starting": True, "version": pm.VERSION, "disk": "mmcblk0"}))
        self.assertEqual(h["Cache-Control"], "no-store")
        status, h, body = self.get("GET /api/history?range=30d HTTP/1.1", "Accept-Encoding: gzip, br")
        data = json.loads(gzip.decompress(body)) if h.get("Content-Encoding") == "gzip" else json.loads(body)
        self.assertEqual((status, data["range"], data["step"]), (200, "30d", 600))

    def test_a_foreign_name_gets_nothing(self):
        """DNS rebinding: a page of evil.example points its own name at this address and could read /api."""
        self.mon.conf = types.SimpleNamespace(**{**vars(CONF), "hosts": ["pi.example.com"]})
        lan = "::ffff:192.168.1.5"
        for host in ("evil.example", "evil.example:8090", "1.2.3.4.evil.example", "local.evil.example", "evil-local", "pi.example.com.evil.example"):
            for path in ("/api", "/", "/api/history?range=1h"):
                status, h, body = self.get(f"GET {path} HTTP/1.1", "Host: " + host, peer=lan)
                self.assertEqual(status, 200 if host == "evil-local" else 403, host)
        self.assertIn(b"hosts = pi.example.com.evil.example", body)
        self.assertEqual(h["Content-Type"], "text/plain; charset=utf-8")
        self.assertNotIn(b"<", self.get("GET /api HTTP/1.1", "Host: <b>.x", peer=lan)[2])
        for host in ("192.168.1.50:8090", "192.168.1.50", "[fd00::7]:8090", "pi", "PI:8090", "pi.local", "pi.lan.", "nas.home.arpa", "pi.fritz.box",
                     "x.internal", "x.localhost", "Pi.Example.com", "pi.example.com:443"):
            self.assertEqual(self.get("GET /api HTTP/1.1", "Host: " + host, peer=lan)[0], 200, host)
        self.assertEqual(self.get("GET /api HTTP/1.1", peer=lan)[0], 200)                 # HTTP/1.0 has no Host, a browser always sends one
        for proxy in ("127.0.0.1", "127.0.1.1", "::1", "::ffff:127.0.0.1"):               # a proxy on the same machine
            self.assertEqual(self.get("GET /api HTTP/1.1", "Host: evil.example", peer=proxy)[0], 200, proxy)

    def test_the_address_of_the_other_side_comes_from_the_connection(self):
        with socket.create_connection(self.http.sock.getsockname()) as c, mock.patch.object(pm, "loopback", return_value=False) as asked:
            c.sendall(b"GET /api HTTP/1.1\r\nHost: evil.example\r\n\r\n")
            for _ in range(4):
                for key, events in self.sel.select(1):
                    key.data(key.fileobj, events)
            self.assertTrue(c.recv(4096).startswith(b"HTTP/1.1 403 "))
        asked.assert_called_with("127.0.0.1")

    def test_error_in_reply_gives_500_and_keeps_going(self):
        def broken():
            raise KeyError("x")
        self.mon.api = broken
        a, b = socket.socketpair()
        self.addCleanup(b.close)
        a.setblocking(False)
        self.http.conns[a] = [b"", b"", 1e18, "127.0.0.1"]
        self.sel.register(a, pm.selectors.EVENT_READ, self.http.io)
        b.sendall(b"GET /api HTTP/1.1\r\n\r\n")
        self.http.io(a, pm.selectors.EVENT_READ)
        self.assertTrue(b.recv(4096).startswith(b"HTTP/1.1 500 "))
        self.assertNotIn(a, self.http.conns)

    def test_refusals(self):
        self.assertEqual(self.get("POST /api HTTP/1.1")[0], 405)
        self.assertEqual(self.get("GET /api/history?range=1y HTTP/1.1")[0], 404)
        self.assertEqual(self.get("GET /../allswell HTTP/1.1")[0], 404)
        self.assertEqual(self.get("GET /uPlot.LICENSE HTTP/1.1")[0], 404)
        self.assertEqual(self.get("garbage")[0], 400)
        status, h, body = self.get("HEAD / HTTP/1.1")
        self.assertEqual((status, body), (200, b""))
        self.assertGreater(int(h["Content-Length"]), 0)


if __name__ == "__main__":
    unittest.main()
