// Liikennelaskurit. Autojen määrät ja nopeudet tulevat Fintrafficin LAM-pisteistä (Digitraffic):
// pisteiden sijainnit haetaan kerran asemaluettelosta, ja kartalle otetaan Espoon rajan sisällä
// olevat (sama raja kuin kelikameroilla). Kaikkien pisteiden viimeisimmät arvot haetaan ensin
// yhdellä haulla, ja sen jälkeen ne tulevat MQTT-syötteestä (tms-v2/piste/anturi) heti, kun
// piste mittaa (minuutin tai viiden minuutin välein). Merkin väri kertoo sujuvuuden: keskinopeus
// prosentteina vapaan liikenteen nopeudesta hitaamman suunnan mukaan.
// Pyöräilijöiden ja jalankulkijoiden määrät tulevat Espoon liikennelaskureista (avoin WFS
// GIS:EcoCounter), jotka päivittyvät kerran vuorokaudessa: eilinen päivä, kuluva kuukausi ja vuosi.
// Rajapinnat sallivat selaimen suorat haut (CORS). Lisenssi CC BY 4.0 (Fintraffic / digitraffic.fi).

import mqtt from "https://unpkg.com/mqtt@5.10.1/dist/mqtt.esm.js";
import { COUNTER_CLASSES } from "./layers.js";

const API = "https://tie.digitraffic.fi/api/tms/v1/stations";
const MQTT_URL = "wss://tie.digitraffic.fi:443/mqtt";
const HEADERS = { "Digitraffic-User": "Espoo3D" };
const ESPOO_WFS = "https://kartat.espoo.fi/teklaogcweb/wfs.ashx";
const GIS_NS = "http://www.tekla.com/schemas/GIS";
const GML_NS = "http://www.opengis.net/gml";
const MINZOOM = 10;
const LABEL_ZOOM = 13; // määrät merkkien alla tästä lähempää
const STALE = 20 * 60 * 1000; // ms: tätä vanhempi mittaus on harmaa
const QUIET = 3 * 60 * 1000; // ms: jos syötteestä ei ole tullut näin pitkään mitään, arvot haetaan uudelleen
const MIN_FLOW = 60; // ajon./h: hiljaisemman suunnan nopeudesta ei päätellä sujuvuutta
const REFRESH = 60 * 1000; // ms: avoinna olevan ikkunan päivitys
const COLOR = Object.fromEntries(COUNTER_CLASSES.map(([k, , c]) => [k, c]));
export const ATTR_COUNTERS = 'Liikennelaskurit © <a href="https://www.digitraffic.fi/tieliikenne/" target="_blank" rel="noopener">Fintraffic / digitraffic.fi</a> (CC BY 4.0), Espoon kaupunki';

// Anturit: OHITUKSET_5MIN_LIUKUVA_SUUNTA1/2 (viiden minuutin määrä tuntia kohden),
// KESKINOPEUS_5MIN_LIUKUVA_SUUNTA1/2 (km/h) ja niiden VVAPAAS-versiot (% vapaan liikenteen nopeudesta).
const SENSORS = {
  5116: ["maara", 0], 5119: ["maara", 1],
  5122: ["nopeus", 0], 5125: ["nopeus", 1],
  5158: ["sujuvuus", 0], 5161: ["sujuvuus", 1],
};
const SENSOR_NAMES = {
  OHITUKSET_5MIN_LIUKUVA_SUUNTA1: 5116, OHITUKSET_5MIN_LIUKUVA_SUUNTA2: 5119,
  KESKINOPEUS_5MIN_LIUKUVA_SUUNTA1: 5122, KESKINOPEUS_5MIN_LIUKUVA_SUUNTA2: 5125,
  KESKINOPEUS_5MIN_LIUKUVA_SUUNTA1_VVAPAAS1: 5158, KESKINOPEUS_5MIN_LIUKUVA_SUUNTA2_VVAPAAS2: 5161,
};

const el = (tag, attrs = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else if (v != null) node.setAttribute(k, v);
  }
  for (const c of children.flat()) if (c != null) node.append(c);
  return node;
};

const num = (v) => Math.round(v).toLocaleString("fi-FI");
const timeText = (t) => new Date(t).toLocaleTimeString("fi-FI", { hour: "2-digit", minute: "2-digit" });
const rowsTable = (rows) => el("table", {}, rows.map(([k, v]) => el("tr", {}, el("th", {}, k), el("td", {}, v))));

// Onko piste rajan (GeoJSON-monikulmiot) sisällä.
function insideOf(boundary) {
  const rings = boundary.features.flatMap((f) => (f.geometry.type === "Polygon" ? [f.geometry.coordinates] : f.geometry.coordinates));
  const inRing = (ring, x, y) => {
    let inside = false;
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const [xi, yi] = ring[i], [xj, yj] = ring[j];
      if (yi > y !== yj > y && x < xi + ((y - yi) * (xj - xi)) / (yj - yi)) inside = !inside;
    }
    return inside;
  };
  return ([x, y]) => rings.some((poly) => inRing(poly[0], x, y) && !poly.slice(1).some((hole) => inRing(hole, x, y)));
}

// Merkki: värillinen ympyrä ja valkoinen auto tai polkupyörä (kaksinkertainen tarkkuus).
function counterIcon(color, glyph) {
  const s = 48, c = new OffscreenCanvas(s, s), g = c.getContext("2d");
  g.fillStyle = color;
  g.strokeStyle = "#ffffff";
  g.lineWidth = 3;
  g.beginPath();
  g.arc(s / 2, s / 2, s / 2 - 3, 0, 2 * Math.PI);
  g.fill();
  g.stroke();
  g.fillStyle = g.strokeStyle = "#ffffff";
  if (glyph === "auto") {
    g.beginPath();
    g.moveTo(15, 23);
    g.lineTo(18.5, 15.5);
    g.lineTo(29.5, 15.5);
    g.lineTo(33, 23);
    g.closePath();
    g.fill();
    g.beginPath();
    g.roundRect(11, 22, 26, 9, 3);
    g.fill();
    g.beginPath();
    g.arc(17, 32, 3.5, 0, 2 * Math.PI);
    g.arc(31, 32, 3.5, 0, 2 * Math.PI);
    g.fill();
  } else {
    g.lineWidth = 2.5;
    g.lineJoin = g.lineCap = "round";
    g.beginPath();
    g.arc(15, 29, 6, 0, 2 * Math.PI);
    g.moveTo(39, 29);
    g.arc(33, 29, 6, 0, 2 * Math.PI);
    g.moveTo(15, 29);
    g.lineTo(21, 19);
    g.lineTo(30, 19);
    g.lineTo(33, 29);
    g.moveTo(15, 29);
    g.lineTo(24, 29);
    g.lineTo(30, 19);
    g.moveTo(21, 19);
    g.lineTo(19.5, 15.5);
    g.moveTo(17, 15.5);
    g.lineTo(22, 15.5);
    g.moveTo(30, 19);
    g.lineTo(29, 15);
    g.lineTo(32, 15);
    g.stroke();
  }
  return g.getImageData(0, 0, s, s);
}

// Sujuvuusluokka: hitaamman suunnan keskinopeus prosentteina vapaan liikenteen nopeudesta.
// Hyvin hiljaisen suunnan (alle MIN_FLOW) nopeutta ei käytetä, koska se on yksittäisten autojen nopeus.
function condition(v) {
  if (!v || Date.now() - v.time > STALE) return "ei";
  const p = [0, 1].filter((d) => v.maara[d] >= MIN_FLOW && v.sujuvuus[d] != null).map((d) => v.sujuvuus[d]);
  if (!p.length) return v.maara.some((n) => n != null) ? "sujuva" : "ei";
  const worst = Math.min(...p);
  return worst >= 90 ? "sujuva" : worst >= 75 ? "hidas" : worst >= 50 ? "ruuhka" : "jono";
}

// Espoon pyöräilyn ja jalankulun laskurit. Kuormittunut WFS vastaa joskus tyhjällä
// kokoelmalla, joten tyhjä vastaus haetaan kerran uudelleen.
async function fetchBikeCounters(retry = true) {
  const params = new URLSearchParams({ service: "WFS", version: "1.1.0", request: "GetFeature", typeName: "GIS:EcoCounter", srsName: "EPSG:4326" });
  const xml = await fetch(`${ESPOO_WFS}?${params}`).then((r) => (r.ok ? r.text() : Promise.reject(new Error(`Pyörälaskurit ${r.status}`))));
  const doc = new DOMParser().parseFromString(xml, "application/xml");
  const counters = [...doc.getElementsByTagNameNS(GIS_NS, "EcoCounter")].map((node) => {
    const field = (name) => node.getElementsByTagNameNS(GIS_NS, name)[0]?.textContent?.trim();
    const count = (name) => (field(name) ? Number(field(name)) : null);
    let [x, y] = (node.getElementsByTagNameNS(GML_NS, "pos")[0]?.textContent ?? "").trim().split(/\s+/).map(Number);
    if (x > y) [x, y] = [y, x]; // akselijärjestys lat lon
    return {
      name: field("name"), coordinates: [x, y],
      pp: ["EILINENPP", "KKPP", "VUOSIPP", "EDVUOSIPP"].map(count), jk: ["EILINENJK", "KKJK", "VUOSIJK", "EDVUOSIJK"].map(count),
    };
  }).filter((c) => Number.isFinite(c.coordinates[0]) && Number.isFinite(c.coordinates[1]));
  if (!counters.length && retry) {
    await new Promise((resolve) => setTimeout(resolve, 3000));
    return fetchBikeCounters(false);
  }
  return counters;
}

export async function createCounters(map, { boundaryUrl, visible }) {
  const [list, boundary, bikes] = await Promise.all([
    fetch(API, { headers: HEADERS }).then((r) => (r.ok ? r.json() : Promise.reject(new Error(`LAM-pisteet ${r.status}`)))),
    fetch(boundaryUrl).then((r) => r.json()),
    fetchBikeCounters().catch((err) => {
      console.warn("Pyöräilyn laskureita ei saatu haettua", err);
      return [];
    }),
  ]);
  const inside = insideOf(boundary);
  const stations = list.features
    .filter((f) => f.properties.collectionStatus === "GATHERING" && inside(f.geometry.coordinates))
    .map((f) => ({ id: f.properties.id, coordinates: f.geometry.coordinates.slice(0, 2) }));
  const ids = new Set(stations.map((s) => s.id));
  const values = new Map(); // id → { maara: [s1, s2], nopeus, sujuvuus, time }

  for (const [kind, glyph] of [["sujuva", "auto"], ["hidas", "auto"], ["ruuhka", "auto"], ["jono", "auto"], ["ei", "auto"], ["pyora", "pyora"]]) {
    map.addImage(`laskuri-${kind}`, counterIcon(COLOR[kind], glyph), { pixelRatio: 2 });
  }
  map.addSource("liikennelaskurit", { type: "geojson", data: { type: "FeatureCollection", features: [] }, attribution: ATTR_COUNTERS });
  map.addLayer({
    id: "liikennelaskurit", type: "symbol", source: "liikennelaskurit", minzoom: MINZOOM,
    layout: {
      visibility: visible ? "visible" : "none", "icon-image": ["concat", "laskuri-", ["get", "luokka"]], "icon-allow-overlap": true,
      "icon-size": ["interpolate", ["exponential", 1.5], ["zoom"], MINZOOM, 0.35, 14, 0.6, 16, 0.9, 18, 1.2], // pieni kaukaa
      "text-field": ["step", ["zoom"], "", LABEL_ZOOM, ["get", "teksti"]], "text-font": ["Noto Sans Bold"], "text-size": 11.5,
      "text-anchor": "top", "text-offset": [0, 1.1], "text-optional": true,
    },
    paint: { "text-color": "#1d2733", "text-halo-color": "rgba(255,255,255,0.92)", "text-halo-width": 1.6 },
  });

  const bikeFeatures = bikes.map((b, i) => ({
    type: "Feature", geometry: { type: "Point", coordinates: b.coordinates },
    properties: { pyora: i, luokka: "pyora", teksti: b.pp[0] != null ? `${num(b.pp[0])} pyöräilijää eilen` : "" },
  }));

  const listeners = [];
  let pending = null;
  function render() {
    pending = null;
    const features = stations.map((s) => {
      const v = values.get(s.id), luokka = condition(v);
      const total = luokka === "ei" ? null : v.maara.reduce((a, n) => a + (n ?? 0), 0);
      return {
        type: "Feature", geometry: { type: "Point", coordinates: s.coordinates },
        properties: { lam: s.id, luokka, teksti: total == null ? "" : `${num(total)} ajon./h` },
      };
    });
    map.getSource("liikennelaskurit")?.setData({ type: "FeatureCollection", features: [...features, ...bikeFeatures] });
    for (const fn of listeners) fn();
  }
  const scheduleRender = () => { pending ??= setTimeout(render, 500); };

  function setValue(id, sensor, value, time) {
    const [key, dir] = SENSORS[sensor];
    let v = values.get(id);
    if (!v) values.set(id, (v = { maara: [null, null], nopeus: [null, null], sujuvuus: [null, null], time: 0 }));
    v[key][dir] = value;
    v.time = Math.max(v.time, time);
  }

  // Kaikkien pisteiden viimeisimmät arvot yhdellä haulla (alussa ja syötteen katkettua).
  let lastFetch = 0;
  async function fetchAll() {
    lastFetch = Date.now();
    try {
      const data = await fetch(`${API}/data`, { headers: HEADERS }).then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.status))));
      for (const st of data.stations) {
        if (!ids.has(st.id)) continue;
        for (const sv of st.sensorValues ?? []) {
          const sensor = SENSOR_NAMES[sv.name];
          if (sensor) setValue(st.id, sensor, sv.value, Date.parse(sv.measuredTime) || 0);
        }
      }
      render();
    } catch (err) {
      console.warn("LAM-pisteiden arvoja ei saatu", err);
    }
  }

  // MQTT-syöte vain, kun taso on näkyvissä.
  let client = null, lastMessage = 0;
  function start() {
    if (client) return;
    client = mqtt.connect(MQTT_URL, { reconnectPeriod: 5000, connectTimeout: 15000, resubscribe: false });
    client.on("connect", () => client.subscribe(stations.flatMap((s) => Object.keys(SENSORS).map((sensor) => `tms-v2/${s.id}/${sensor}`))));
    client.on("message", (topic, payload) => {
      const [, id, sensor] = topic.split("/");
      try {
        const { value, time } = JSON.parse(payload.toString());
        setValue(Number(id), Number(sensor), value, time * 1000);
        lastMessage = Date.now();
        scheduleRender();
      } catch {
        // rikkinäinen viesti ohitetaan
      }
    });
    client.on("error", (err) => console.warn("LAM-syöte", err));
    if (Date.now() - lastFetch > QUIET) fetchAll();
  }
  function stop() {
    client?.end(true);
    client = null;
  }

  // Merkit harmaiksi vanhentuneista mittauksista; hiljaisen syötteen arvot haetaan uudelleen.
  setInterval(() => {
    if (!client || document.hidden) return;
    if (Date.now() - Math.max(lastMessage, lastFetch) > QUIET) fetchAll();
    else render();
  }, REFRESH);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && client && Date.now() - Math.max(lastMessage, lastFetch) > QUIET) fetchAll();
  });
  render();
  if (visible) start();

  // Pisteen ikkuna: suuntien nimet asemaluettelosta, arvot pisteen omasta hausta.
  const meta = new Map();
  async function stationDetails(id) {
    if (!meta.has(id)) {
      meta.set(id, fetch(`${API}/${id}`, { headers: HEADERS }).then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.status))))
        .catch((err) => { meta.delete(id); throw err; }));
    }
    const [station, data] = await Promise.all([meta.get(id),
      fetch(`${API}/${id}/data`, { headers: HEADERS }).then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.status))))]);
    return { p: station.properties, sensors: new Map((data.sensorValues ?? []).map((s) => [s.name, s])) };
  }

  function stationContent(id) {
    const title = el("h3", {}, "Liikenteen mittauspiste");
    const body = el("div", {}, el("p", { class: "more" }, "Haetaan mittauksia…"));
    const node = el("div", { class: "pop counter" }, el("div", { class: "kind" }, "Liikennelaskuri (autot)"), title, body,
      el("p", { class: "more" }, "Ajoneuvomäärä on viimeisen 5 minuutin määrä tuntia kohden. Lähde Fintraffic / digitraffic.fi, CC BY 4.0."));
    const draw = () => stationDetails(id).then(({ p, sensors }) => {
      title.textContent = p.names?.fi ?? p.name;
      const val = (name) => sensors.get(name)?.value;
      const sections = [1, 2].map((d) => {
        const n = val(`OHITUKSET_5MIN_LIUKUVA_SUUNTA${d}`), v = val(`KESKINOPEUS_5MIN_LIUKUVA_SUUNTA${d}`);
        const pct = val(`KESKINOPEUS_5MIN_LIUKUVA_SUUNTA${d}_VVAPAAS${d}`);
        const hour = sensors.get(`OHITUKSET_60MIN_KIINTEA_SUUNTA${d}`), hourSpeed = val(`KESKINOPEUS_60MIN_KIINTEA_SUUNTA${d}`);
        if (n == null && hour == null) return null;
        const rows = [];
        if (n != null) rows.push(["Nyt", `${num(n)} ajon./h${v ? ` · ${num(v)} km/h` : ""}`]);
        if (pct != null && n >= MIN_FLOW) rows.push(["Sujuvuus", `${num(pct)} % vapaan liikenteen nopeudesta${p[`freeFlowSpeed${d}`] ? ` (${num(p[`freeFlowSpeed${d}`])} km/h)` : ""}`]);
        if (hour?.timeWindowStart) {
          const h = (iso) => new Date(iso).toLocaleTimeString("fi-FI", { hour: "numeric" });
          rows.push([`Klo ${h(hour.timeWindowStart)}–${h(hour.timeWindowEnd)}`, `${num(hour.value)} ajon.${hourSpeed ? ` · ${num(hourSpeed)} km/h` : ""}`]);
        }
        const dirName = p[`direction${d}Municipality`];
        return el("div", {}, el("div", { class: "kind" }, `Suunta ${d}${dirName ? ` · ${dirName}` : ""}`), rowsTable(rows));
      }).filter(Boolean);
      const measured = Math.max(0, ...[...sensors.values()].map((s) => Date.parse(s.measuredTime) || 0));
      body.replaceChildren(...sections, el("p", { class: "more" }, measured ? `Mitattu klo ${timeText(measured)}.` : "Pisteellä ei ole tuoreita mittauksia."));
    }).catch(() => body.replaceChildren(el("p", { class: "more" }, "Mittauksia ei juuri nyt saatu haettua.")));
    draw();
    // Avoinna oleva ikkuna päivitetään, kunnes se suljetaan.
    const timer = setInterval(() => (node.isConnected ? draw() : clearInterval(timer)), REFRESH);
    return node;
  }

  function bikeContent(b) {
    const both = (i) => [b.pp[i] != null && `${num(b.pp[i])} pyöräilijää`, b.jk[i] != null && `${num(b.jk[i])} jalankulkijaa`].filter(Boolean).join(", ");
    const rows = [["Eilen", 0], ["Tässä kuussa", 1], ["Tänä vuonna", 2], ["Viime vuonna", 3]].map(([k, i]) => [k, both(i)]).filter(([, v]) => v);
    return el("div", { class: "pop counter" }, el("div", { class: "kind" }, "Liikennelaskuri (pyöräily ja jalankulku)"), el("h3", {}, b.name ?? "Laskuri"),
      rowsTable(rows), el("p", { class: "more" }, "Luvut päivittyvät kerran vuorokaudessa. Lähde Espoon kaupunki."));
  }

  return {
    count: stations.length + bikes.length,
    // Paneelin selite: pisteiden määrät ja tuoreiden mittausten osuus.
    legendText() {
      const fresh = stations.filter((s) => condition(values.get(s.id)) !== "ei").length;
      return `${fresh}/${stations.length} autojen mittauspistettä (Fintraffic) päivittyy minuutin tai viiden minuutin välein; `
        + `${bikes.length} pyöräilyn ja jalankulun laskuria (Espoo) kertoo eilisen määrän. Väri on keskinopeus prosentteina `
        + "vapaan liikenteen nopeudesta. Klikkaa laskuria nähdäksesi suunnat.";
    },
    onUpdate(fn) {
      listeners.push(fn);
    },
    setVisible(on) {
      map.setLayoutProperty("liikennelaskurit", "visibility", on ? "visible" : "none");
      if (on) start();
      else stop();
    },
    // Klikatun laskurin ikkunan paikka ja sisältö, tai null.
    pick(point) {
      if (map.getLayoutProperty("liikennelaskurit", "visibility") === "none") return null;
      const [f] = map.queryRenderedFeatures([[point.x - 4, point.y - 4], [point.x + 4, point.y + 4]], { layers: ["liikennelaskurit"] });
      if (!f) return null;
      const content = f.properties.lam != null ? stationContent(f.properties.lam) : bikeContent(bikes[f.properties.pyora]);
      return { lngLat: f.geometry.coordinates, content };
    },
  };
}
