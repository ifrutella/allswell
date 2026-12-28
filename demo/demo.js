"use strict";
// Made-up data for the demo page: answers the requests of app.js in place of allswell. The numbers follow from the time
// alone, so the charts of all four periods, the current readings and a reloaded page agree with each other.
(() => {
  const ALERT = new URLSearchParams(location.search).get("case") === "alert";
  const now = () => Math.floor(Date.now() / 10000) * 10, OPENED = now(), HOUR = 3600, DAY = 86400;
  const RANGES = { "1h": [10, HOUR], "24h": [60, DAY], "7d": [600, 7 * DAY], "30d": [600, 30 * DAY] };
  const DECIMALS = { load: 2, cpu: 1, temp: 1, sd: 1, usb: 1, rx: 1, tx: 1, cpu_max: 1, temp_max: 1 };

  function dice(seed) {      // mulberry32: the same numbers for the same seed
    let a = seed >>> 0;
    return () => {
      a = (a + 0x6d2b79f5) >>> 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function sample(t, step) {
    const roll = dice(t / 10), d = new Date(t * 1000), hour = d.getHours() + d.getMinutes() / 60;
    const bell = (width) => width * Math.sqrt(-2 * Math.log(1 - roll())) * Math.cos(2 * Math.PI * roll());
    const calm = (10 / step) ** 0.4;      // an average over a longer step strays less from the mean
    const rare = (mean) => mean * (1 - calm - calm * Math.log(1 - roll())), day = Math.sin(((hour - 9) / 24) * 2 * Math.PI);
    const backup = hour > 4.4 && hour < 4.9 ? 1 : 0;
    const cpu = Math.max(0.6, 4 + 3 * day + bell(1.6) * calm + (roll() < 0.04 ? 5 + 20 * roll() : 0) * calm + 38 * backup);
    const temp = 47 + 3 * day + 0.16 * cpu + bell(0.5) * calm, mem = 612 + 35 * day + 60 * backup + bell(5);
    const p = { cpu, load: cpu / 40, temp, fan: 1500 + 95 * Math.max(0, temp - 42), mem, avail: 1980 - mem, swap: 24, sd: rare(6),
      usb: 9500 * backup + (roll() < 0.03 ? 50 + 850 * roll() : 0), rx: 14 + 9 * day + rare(9), tx: 22 + 12 * day + rare(14) };
    if (step > 10) Object.assign(p, { cpu_max: Math.min(100, cpu + rare(7)), temp_max: temp + 0.5 + 1.9 * roll() });
    for (const k in p) p[k] = +p[k].toFixed(DECIMALS[k] ?? 0);
    return p;
  }

  function history(range) {
    const [step, span] = RANGES[range], end = Math.floor(now() / step) * step, out = { range, step, t: [] };
    for (let t = end - span + step; t <= end; t += step) {
      out.t.push(t);
      for (const [k, v] of Object.entries(sample(t, step))) (out[k] ??= []).push(v);
    }
    return out;
  }

  const event = (kind, name, ago, length, value = null) =>
    ({ kind, name, start: OPENED - ago, end: length == null ? null : OPENED - ago + length, value });
  const LATE = { age: Math.round(2.3 * DAY) };

  function current() {
    const t = now(), p = sample(t, 10), daily = dice(3);
    const checks = [["file", "nightly-backup"], ["file", "photo-sync"], ["file", "boiler", +(47.5 + 2 * Math.sin(t / 900)).toFixed(1), "°C"],
      ["dns", "router"], ["http", "home-assistant", 200], ["http", "blog", 200]]
      .map(([kind, name, value = null, unit = null]) => ({ kind, name, ok: true, value, unit }));
    const services = { ssh: "active", nginx: "active", "home-assistant": "active", mosquitto: "active" };
    const events = [event("service", "nginx", 93000, 180), event("reboot", "", 412000, 0), event("http", "blog", 640000, 720, 502),
      event("temp", "", 1100000, 2400, 82.1)];
    if (ALERT) {
      Object.assign(checks[0], { ok: false, value: LATE });
      services.mosquitto = "inactive";
      events.unshift(event("service", "mosquitto", 1500), event("file", "nightly-backup", 90000, null, LATE));
    }
    const days = Array.from({ length: 31 }, (_, i) => {
      const d = new Date((OPENED - (30 - i) * DAY) * 1000), two = (n) => String(n).padStart(2, "0");
      return [`${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`, Math.round(4.2e8 + 3.4e8 * daily()), Math.round(6e9 + 1.3e10 * daily())];
    });
    return { step: 10, version: "{version}", paused: null, age: 1, t, point: { t, ...p }, load: [p.load, 0.16, 0.14], pwm: 88, mem_total: 1980, swap_total: 1980,
      uptime: t - OPENED + 412000, services, throttled: 0, restart: false, days, checks, events,
      disks: [{ mount: "/", total: 62e9, free: 41e9, pct: 33.9 }, { mount: "/srv", total: 1e12, free: 38e10, pct: 62 }],
      interface: "eth0", disk: "mmcblk0", usb: "sda", has: { temp: true, fan: true, services: true, power: true }, limits: { temp: 80, ram: 100, disk: 90 } };
  }

  window.fetch = async (url) => {
    const u = new URL(url, location.href);
    return new Response(JSON.stringify(u.pathname.endsWith("/api/history") ? history(u.searchParams.get("range")) : current()));
  };
  // The banner, in the language of the page: what allswell is, a link to the other case, a link to the instructions
  const WORDS = {
    uk: ["allswell стежить за невеликим домашнім сервером і пише вам, коли щось ламається. Це демо, числа вигадані.", "Показати збій", "Показати без збоїв", "Встановити"],
    en: ["allswell watches a small home server and messages you when something breaks. This is a demo with made-up numbers.", "See a failure", "See all good", "Install"],
    zh: ["allswell 监控一台小型家用服务器，出问题时会给您发消息。这是演示，数字均为虚构。", "查看故障示例", "查看正常状态", "安装"],
    hi: ["allswell घर के छोटे सर्वर पर नज़र रखता है और कुछ बिगड़ने पर आपको संदेश भेजता है। यह डेमो है, आँकड़े काल्पनिक हैं।", "खराबी देखें", "सब ठीक देखें", "इंस्टॉल करें"],
    es: ["allswell vigila un pequeño servidor doméstico y te avisa con un mensaje cuando algo falla. Esto es una demo con datos inventados.", "Ver un fallo", "Ver sin fallos", "Instalar"],
    ar: ["يراقب allswell خادمًا منزليًا صغيرًا ويرسل إليك رسالة عندما يتعطل شيء. هذا عرض تجريبي بأرقام مختلقة.", "عرض عطل", "عرض الوضع السليم", "التثبيت"],
    fr: ["allswell surveille un petit serveur à la maison et vous envoie un message quand quelque chose tombe en panne. Ceci est une démo, les chiffres sont inventés.", "Voir une panne", "Voir sans panne", "Installer"],
    bn: ["allswell বাড়ির ছোট সার্ভারের ওপর নজর রাখে এবং কিছু বিগড়ালে আপনাকে বার্তা পাঠায়। এটি একটি ডেমো, সংখ্যাগুলো কাল্পনিক।", "ত্রুটি দেখুন", "সব ঠিক দেখুন", "ইনস্টল করুন"],
    pt: ["O allswell vigia um pequeno servidor doméstico e manda uma mensagem quando algo falha. Esta é uma demonstração com números inventados.", "Ver uma falha", "Ver sem falhas", "Instalar"],
    ru: ["allswell следит за небольшим домашним сервером и пишет вам, когда что-то ломается. Это демо, числа выдуманы.", "Показать сбой", "Показать без сбоев", "Установить"],
    id: ["allswell memantau server kecil di rumah dan mengirimi Anda pesan saat ada yang rusak. Ini demo, angkanya rekaan.", "Lihat gangguan", "Lihat saat normal", "Pasang"],
    de: ["allswell überwacht einen kleinen Server zu Hause und schickt Ihnen eine Nachricht, wenn etwas ausfällt. Dies ist eine Demo mit erfundenen Zahlen.", "Störung ansehen", "Ohne Störung ansehen", "Installieren"],
  };
  const link = document.querySelector("#demo-case");
  if (ALERT) link.href = "./";
  const banner = () => {
    const [what, failure, fine, install] = WORDS[allswellSettings.get().lang];
    document.querySelector("#demo-what").textContent = what;
    link.textContent = ALERT ? fine : failure;
    document.querySelector("#demo-install").textContent = install;
  };
  document.addEventListener("allswell-theme", banner);
  banner();
})();
