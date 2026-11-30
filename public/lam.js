// Fintrafficin LAM-pisteiden (liikenteen automaattiset mittauspisteet, Digitraffic) mittaukset
// yhteisenä syötteenä liikennelaskureille (liikennelaskurit.js) ja pääväylien liikennemallille
// (liikennemalli.js). Kaikkien pisteiden viimeisimmät arvot haetaan ensin yhdellä haulla, ja sen
// jälkeen ne tulevat yhdestä MQTT-yhteydestä (tms-v2/piste/anturi) heti, kun piste mittaa (minuutin
// tai viiden minuutin välein). Yhteys tilaa vain niiden pisteiden anturit, joita jokin käyttäjä
// kulloinkin tarvitsee, ja suljetaan, kun käyttäjiä ei ole.
// Rajapinnat sallivat selaimen suorat haut (CORS). Lisenssi CC BY 4.0 (Fintraffic / digitraffic.fi).

import mqtt from "https://unpkg.com/mqtt@5.10.1/dist/mqtt.esm.js";

export const LAM_API = "https://tie.digitraffic.fi/api/tms/v1/stations";
export const LAM_HEADERS = { "Digitraffic-User": "Espoo3D" };
const MQTT_URL = "wss://tie.digitraffic.fi:443/mqtt";
const QUIET = 3 * 60 * 1000; // ms: jos syötteestä ei ole tullut näin pitkään mitään, arvot haetaan uudelleen
const CHECK = 60 * 1000; // ms: syötteen tarkistusväli
const NOTIFY_MS = 500; // ms: käyttäjille kerrotaan muutoksista enintään näin usein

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

// Pisteen arvot: { maara: [suunta 1, suunta 2], nopeus, sujuvuus, time: mittausaika (ms), times: suunnittain }.
const values = new Map();
const users = new Set(); // { ids: Set, fn }
let client = null, topics = new Set(), lastMessage = 0, lastFetch = 0, notifyTimer = null, checkTimer = null;

export const lamValue = (id) => values.get(id);

function setValue(id, sensor, value, time) {
  const [key, dir] = SENSORS[sensor];
  let v = values.get(id);
  if (!v) values.set(id, (v = { maara: [null, null], nopeus: [null, null], sujuvuus: [null, null], time: 0, times: [0, 0] }));
  v[key][dir] = value;
  v.time = Math.max(v.time, time);
  v.times[dir] = Math.max(v.times[dir], time);
}

function notify() {
  notifyTimer ??= setTimeout(() => {
    notifyTimer = null;
    for (const u of users) u.fn();
  }, NOTIFY_MS);
}

// Kaikkien pisteiden viimeisimmät arvot yhdellä haulla (alussa ja syötteen hiljennyttyä).
async function fetchAll() {
  lastFetch = Date.now();
  try {
    const data = await fetch(`${LAM_API}/data`, { headers: LAM_HEADERS }).then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.status))));
    for (const st of data.stations) {
      for (const sv of st.sensorValues ?? []) {
        const sensor = SENSOR_NAMES[sv.name];
        if (sensor) setValue(st.id, sensor, sv.value, Date.parse(sv.measuredTime) || 0);
      }
    }
    notify();
  } catch (err) {
    console.warn("LAM-pisteiden arvoja ei saatu", err);
  }
}

const topicsOf = (ids) => [...ids].flatMap((id) => Object.keys(SENSORS).map((sensor) => `tms-v2/${id}/${sensor}`));

// Tilaukset vastaamaan käyttäjien pisteitä; yhteys auki vain, kun pisteitä tarvitaan.
function sync() {
  const wanted = new Set(topicsOf(new Set([...users].flatMap((u) => [...u.ids]))));
  if (!wanted.size) {
    client?.end(true);
    client = null;
    topics = new Set();
    clearInterval(checkTimer);
    checkTimer = null;
    return;
  }
  if (!client) {
    client = mqtt.connect(MQTT_URL, { reconnectPeriod: 5000, connectTimeout: 15000, resubscribe: false });
    client.on("connect", () => {
      topics = new Set();
      sync();
    });
    client.on("message", (topic, payload) => {
      const [, id, sensor] = topic.split("/");
      try {
        const { value, time } = JSON.parse(payload.toString());
        setValue(Number(id), Number(sensor), value, time * 1000);
        lastMessage = Date.now();
        notify();
      } catch {
        // rikkinäinen viesti ohitetaan
      }
    });
    client.on("error", (err) => console.warn("LAM-syöte", err));
    checkTimer = setInterval(() => {
      if (document.hidden) return;
      if (Date.now() - Math.max(lastMessage, lastFetch) > QUIET) fetchAll();
      else notify(); // vanhenevat mittaukset
    }, CHECK);
    if (Date.now() - lastFetch > QUIET) fetchAll();
    return;
  }
  if (!client.connected) return; // tilataan, kun yhteys aukeaa
  const add = [...wanted].filter((t) => !topics.has(t)), drop = [...topics].filter((t) => !wanted.has(t));
  if (add.length) client.subscribe(add);
  if (drop.length) client.unsubscribe(drop);
  topics = wanted;
}

document.addEventListener("visibilitychange", () => {
  if (!document.hidden && client && Date.now() - Math.max(lastMessage, lastFetch) > QUIET) fetchAll();
});

// Pisteiden (tunnukset) mittaukset käyttöön: fn kutsutaan, kun arvoja tulee. Palauttaa funktion,
// joka lopettaa käytön.
export function watchLam(ids, fn) {
  const user = { ids: new Set(ids), fn };
  users.add(user);
  sync();
  if (Date.now() - lastFetch < QUIET) setTimeout(fn, 0); // aiemmin haetut arvot heti
  return () => {
    users.delete(user);
    sync();
  };
}
