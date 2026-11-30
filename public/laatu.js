// Automaattinen laatutaso hitaille koneille (vähätehoiset kannettavat, puhelimet).
//
// Sujuvuutta mitataan selaimen ruutujen välistä (requestAnimationFrame) lyhyinä jaksoina. Kun kone
// ei ehdi piirtää karttaa, ruutujen väli kasvaa. Jos välin mediaani on kahdella peräkkäisellä
// jaksolla yli SLOW_MS, laskeudutaan seuraavalle tasolle (LEVELS): ensin kuvan tarkkuus pienenee
// (pixelRatio: tarkoilla näytöillä kuvapisteitä piirretään vähemmän), alimmalla tasolla myös
// ajoneuvojen ja pisaroiden animaatio harvenee. Taso ei nouse saman käynnin aikana. Saavutettu taso
// muistetaan selaimessa, ja seuraava käynti alkaa yhtä tasoa ylempää, jottei tilapäinen kuorma jää
// pysyväksi. Alimmalla tasolla reunojen pehmennys (antialias) jätetään pois seuraavalla käynnillä,
// sillä sen voi valita vain kartan luonnissa.
//
// Testaus: osoitteen kysely ?laatu=0…3 lukitsee tason (automaattinen säätö pois).

const LEVELS = [
  { ratio: Infinity, slowAnim: false }, // täysi
  { ratio: 2, slowAnim: false }, // vaikuttaa vain yli 2× näytöillä (esim. puhelimet)
  { ratio: 1.5, slowAnim: false },
  { ratio: 1, slowAnim: true },
];
const SLOW_MS = 30; // ruutujen välin mediaani, jota pidempi nykii (alle noin 33 ruutua sekunnissa)
const WINDOW_MS = 2000, PAUSE_MS = 10000, SETTLE_MS = 3000; // mittausjakso, väli ja tauko tason vaihdon jälkeen
const THROTTLED_MS = 250; // tätä pidempi väli: ikkuna on peitossa tai taustalla, joten jaksoa ei käytetä
const STORE_KEY = "espoo3d.laatutaso";

const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const median = (a) => [...a].sort((x, y) => x - y)[Math.floor(a.length / 2)];

function stored() {
  try { return Math.min(LEVELS.length - 1, Math.max(0, parseInt(localStorage.getItem(STORE_KEY), 10) || 0)); } catch { return 0; }
}
function store(level) {
  try { localStorage.setItem(STORE_KEY, String(level)); } catch { /* yksityinen ikkuna tms. */ }
}

// Ruutujen välit yhden mittausjakson ajalta, tai null, jos jaksoa ei voi käyttää.
function sample() {
  return new Promise((resolve) => {
    const gaps = [];
    let start = null, prev = null;
    const step = (t) => {
      if (prev != null) gaps.push(t - prev);
      start ??= t;
      prev = t;
      if (t - start < WINDOW_MS) return requestAnimationFrame(step);
      // Taustalla tai peitossa olevan ikkunan ruutuja harvennetaan, mikä ei kerro koneesta mitään.
      const throttled = gaps.some((g) => g > THROTTLED_MS) && !document.hasFocus();
      resolve(document.visibilityState === "visible" && !throttled && gaps.length >= 5 ? gaps : null);
    };
    requestAnimationFrame(step);
  });
}

// Taso valitaan ennen kartan luontia (antialias, pixelRatio). attach(map, onLevel) käynnistää seurannan;
// onLevel({ ratio, slowAnim }) kutsutaan heti ja aina tason vaihtuessa.
export function createQuality() {
  const forced = new URLSearchParams(location.search).get("laatu");
  const auto = forced == null || !/^[0-3]$/.test(forced);
  const last = stored();
  let level = auto ? Math.max(0, last - 1) : +forced;
  if (auto) store(level);
  let map = null, onLevel = () => {};

  // Kuvan tarkkuus näytön mukaan (näyttö voi vaihtua, kun ikkunaa siirretään).
  function applyRatio() {
    const ratio = Math.min(devicePixelRatio, LEVELS[level].ratio);
    if (map.getPixelRatio() !== ratio) map.setPixelRatio(ratio);
  }
  function watchDisplay() {
    matchMedia(`(resolution: ${devicePixelRatio}dppx)`).addEventListener("change", () => {
      applyRatio();
      watchDisplay();
    }, { once: true });
  }

  // Seuraava taso, joka tällä näytöllä oikeasti keventää (esim. 2× näytöllä raja 2 ei muuta mitään).
  function nextLevel() {
    const cur = LEVELS[level], ratio = Math.min(devicePixelRatio, cur.ratio);
    for (let i = level + 1; i < LEVELS.length; i++) {
      if (Math.min(devicePixelRatio, LEVELS[i].ratio) < ratio || LEVELS[i].slowAnim !== cur.slowAnim) return i;
    }
    return null;
  }

  async function watch() {
    let slow = 0;
    await wait(PAUSE_MS);
    for (;;) {
      const next = nextLevel();
      if (next == null) return;
      const gaps = await sample();
      const ms = gaps && median(gaps);
      slow = ms > SLOW_MS ? slow + 1 : 0;
      if (slow >= 2) {
        console.info(`Kartta piirtyy hitaasti (ruutujen väli ${Math.round(ms)} ms): laatutaso ${level} → ${next}`);
        level = next;
        store(level);
        applyRatio();
        onLevel(LEVELS[level]);
        slow = 0;
        await wait(SETTLE_MS);
      } else if (!slow) {
        await wait(PAUSE_MS);
      }
    }
  }

  return {
    get level() { return level; },
    antialias: (auto ? last : level) < LEVELS.length - 1,
    pixelRatio: Math.min(devicePixelRatio, LEVELS[level].ratio),
    attach(m, fn) {
      map = m;
      onLevel = fn;
      applyRatio();
      watchDisplay();
      onLevel(LEVELS[level]);
      if (auto) watch();
    },
  };
}
