// Sadetutka (Ilmatieteen laitos): sateen voimakkuus pyöreäreunaisina alueina LIFT metriä maanpinnan
// yläpuolella (three.js, transit.js:n 3D-tasolla).
//
// Tutkakuva (useamman tutkan yhdistelmä, CAPPI) on 1 km:n ruudukko TM35FIN-koordinaatistossa
// (EPSG:3067). Se haetaan WMS:stä koko
// kartan alueelta (REGION) täsmälleen tutkan ruudukon mukaisena: yksi kuvapiste on yksi tutkan ruutu,
// joten sama pieni kuva kelpaa kaikilla zoomaustasoilla. Kuvan värit muunnetaan takaisin sateen
// voimakkuudeksi Ilmatieteen laitoksen väriskaalalla (selitteen JSON-muoto), ja voimakkuus väritetään
// omalla skaalalla (RADAR_STOPS: sinisestä tummanpunaiseen), joka erottuu vihreästä maastosta.
// Varjostin pehmentää ruudut kuutiollisella B-splinillä ja leikkaa reunan kohdasta EDGE: yksittäinen
// ruutu on pyöreä läiskä, isommat alueet pyöreäreunaisia, ja voimakkuus liukuu ruudusta toiseen.
// Pinnalla on hitaasti ajelehtivia, tuikkivia pisaroita sateen värisinä ja lähes peittävinä, joten ne
// erottuvat läpikuultavasta pinnasta. Pinnan päällä on voimakkuuden lukemat (mm/h) sateen värisinä
// läpikuultavina teksteinä tasaisin välein.
//
// Sade liikkuu: kahden peräkkäisen tutkakuvan (5 min välein) vertailusta arvioidaan liike 8 km:n
// lohkoittain (estimateMotion), ja sadetta siirretään sen mukaan jatkuvasti kuvan ajasta nykyhetkeen
// (enintään TAU_MAX kuvaväliä). Uusi kuva liukuu edellisen tilalle (FADE_MS), joten sade ei napsahda
// uuteen kohtaan. Lukemat ja pisarat liikkuvat sateen mukana.
//
// Pinta on 500 metrin välein oleva verkko. Sen korkeus on lähiympäristön (±STEP) korkein maanpinta
// korostettuna kuten kartalla + LIFT, joten mäet eivät puhkaise pintaa. Maanpinta luetaan harvasta
// korkeusmallista (Mapterhorn, taso DEM_ZOOM), joka haetaan kerran.
import * as THREE from "https://unpkg.com/three@0.169.0/build/three.module.min.js";
import { RADAR_STOPS } from "./layers.js";

const FMI_WMS = "https://openwms.fmi.fi/geoserver/Radar/wms";
const DEM = (z, x, y) => `https://tiles.mapterhorn.com/${z}/${x}/${y}.webp`;
const REGION = [[22.9, 59.4], [26.6, 61.0]]; // kartan rajat (maxBounds) ja reunus viistoja näkymiä varten
const GRID = 1000, GRID_E = 0, GRID_N = 0; // m: tutkan ruudun koko ja ruutujen reunat (mod GRID) TM35FIN:ssä
const STEP = 500; // m: verkon väli
const LIFT = 60; // m maanpinnan yläpuolella
const OPACITY = [0.2, 0.35]; // pinnan peittävyys heikoimmassa (DRIZZLE) ja voimakkaimmassa sateessa
const DROP_OPACITY = 0.9; // pisaran peittävyys
// Voimakkuus (mm/h) välille 0…1 logaritmisesti: tekstuurissa ja väriskaalassa.
const MM_MIN = 0.01, MM_MAX = 80;
const level = (mm) => Math.min(1, Math.max(0, Math.log(mm / MM_MIN) / Math.log(MM_MAX / MM_MIN)));
// Ilmatieteen laitoksen väriskaala (radar_finland_cappi_rate, GetLegendGraphic JSON): [mm/h, väri].
// Väri liukuu arvojen välillä. Skaala haetaan palvelusta; tämä on varalla.
const FMI_RAMP = [[0.01, "#E5D3F7"], [0.05, "#CDBFF4"], [0.1, "#B1AFF2"], [0.5, "#97A6F0"], [1, "#82ACEF"],
  [2.5, "#6CBCEE"], [5, "#56D4ED"], [7.5, "#5BEDD2"], [10, "#D6ED40"], [15, "#E8D318"], [20, "#DCAF0D"],
  [25, "#C9880A"], [30, "#B66507"], [40, "#A24605"], [65, "#8D2C03"], [100, "#781501"]];
// Heikoin näytettävä sade (mm/h): tutka näyttää sateen 0,01 mm/h:sta (heikompi on kuvassa osittain
// läpinäkyvä). Alle DRIZZLE on tihkua: pinta on haaleampi (peittävyys DRIZZLE_OPACITY:stä OPACITY[0]:aan)
// ja pisaroita on harvemmassa, jottei laaja tihkualue peitä karttaa. Tihkuruutu, jonka naapureista
// alle DRIZZLE_NEAR:ssa sataa, jätetään pois (yksittäiset heikot kaiut ovat usein tutkan kohinaa).
const RAIN_MIN = 0.01, DRIZZLE = 0.1, DRIZZLE_OPACITY = 0.14, DRIZZLE_NEAR = 2;
// Pisarat: solun koko näytöllä (px) kameran kohdalla, ajelehtiminen silloin, kun sateen liikettä ei
// tiedetä (px/s ja suunta), ja kuvion jakso (m), jonka monikertoina solut ja siirtymä pysyvät paikallaan.
const GRAIN_PX = 7, DRIFT_PX = 7, DRIFT_DIR = [Math.cos(-20 * Math.PI / 180), Math.sin(-20 * Math.PI / 180)], PERIOD = 8192;
// Pienin solu (m) ja suurin suurennus, jolla sadepinta (kameraa maanpintaa lähempänä) näkyy lähikuvassa.
const GRAIN_MIN = 0.25, NEAR_MAX = 4;
const ANIMATE_ZOOM = 9; // tätä kauempaa pisaroita ei näy, joten karttaa ei piirretä niiden takia jatkuvasti
// Lukemat: väli näytöllä (px, tutkan ruudukon kahden potenssin monikertoina), tekstirivin korkeus
// (px; teksti on noin 60 % rivistä), kaukaisin zoomaus ja enimmäismäärä.
const LABEL_PX = 280, LABEL_ROW_PX = 30, LABEL_MINZOOM = 8.5, LABEL_CAP = 600;
const LABEL_VALUES = [0.01, 0.02, 0.05, 0.1, 0.2, 0.3, 0.5, 0.7, 1, 1.5, 2, 3, 4, 5, 7, 10, 15, 20, 30, 50, 70, 100];
const EDGE = 0.3; // reuna pehmennetyn peittävyyden kohdassa (0…1); pienempi = alueet hieman suurempia
const DEM_ZOOM = 7; // noin 300 m kuvapiste
const EDGE_FADE = 10; // verkon väliä: alueen reuna häivytetään, jottei sade katkea suoraan viivaan
// Liike: lohkon koko ja suurin liike kuvavälillä (tutkan ruutuina), kuinka monta kuvaväliä kuvan
// ajasta liikettä jatketaan (vanhempi kuva jää paikalleen), uuden kuvan liukuman kesto ja kuvaväli,
// jos edellistä kuvaa ei saatu.
const BLOCK = 8; // 8 km
const VMAX = 8; // 8 km / 5 min ≈ 96 km/h
const TAU_MAX = 3;
const FADE_MS = 4000;
const FRAME_MS = 5 * 60000;

const D2R = Math.PI / 180, EARTH_CIRC = 40075016.686;
const ORIGIN_LON = 24.7, ORIGIN_LAT = 60.2; // paikallinen origo kuten transit.js
const mercX = (lon) => (lon + 180) / 360;
const mercY = (lat) => (1 - Math.log(Math.tan(Math.PI / 4 + (lat * D2R) / 2)) / Math.PI) / 2;
const ORIGIN_MX = mercX(ORIGIN_LON), ORIGIN_MY = mercY(ORIGIN_LAT);

// ETRS-TM35FIN (EPSG:3067) maantieteellisistä koordinaateista (GRS80, Krügerin sarja, JHS 154).
const TM = (() => {
  const a = 6378137, f = 1 / 298.257222101, n = f / (2 - f), e = Math.sqrt(f * (2 - f)), k0 = 0.9996;
  const A1 = (a / (1 + n)) * (1 + n ** 2 / 4 + n ** 4 / 64);
  const h = [
    n / 2 - (2 / 3) * n ** 2 + (5 / 16) * n ** 3 + (41 / 180) * n ** 4,
    (13 / 48) * n ** 2 - (3 / 5) * n ** 3 + (557 / 1440) * n ** 4,
    (61 / 240) * n ** 3 - (103 / 140) * n ** 4,
    (49561 / 161280) * n ** 4,
  ];
  return (lon, lat) => {
    const phi = lat * D2R, l = (lon - 27) * D2R;
    const Q = Math.asinh(Math.tan(phi)) - e * Math.atanh(e * Math.sin(phi)), beta = Math.atan(Math.sinh(Q));
    const eta0 = Math.atanh(Math.cos(beta) * Math.sin(l)), xi0 = Math.asin(Math.sin(beta) * Math.cosh(eta0));
    let xi = xi0, eta = eta0;
    h.forEach((hk, k) => {
      xi += hk * Math.sin(2 * (k + 1) * xi0) * Math.cosh(2 * (k + 1) * eta0);
      eta += hk * Math.cos(2 * (k + 1) * xi0) * Math.sinh(2 * (k + 1) * eta0);
    });
    return [A1 * eta * k0 + 500000, A1 * xi * k0];
  };
})();

// vM: paikka metreinä tutkan ruudukossa kameran lähellä olevasta jakson (PERIOD) monikerrasta
// (uAnchor), jotta pisaroiden kuvio on tarkka eikä hyppää kameran liikkuessa.
const VERTEX = `
  attribute vec2 aGrid;
  attribute float aGround, aInvCos, aEdge;
  uniform vec2 uShift, uAnchor;
  uniform float uInvSc, uCenterElev, uCosC, uExag;
  varying vec2 vGrid, vM;
  varying float vFade;
  void main() {
    vec2 xy = vec2(position.x + uShift.x, -(position.y + uShift.y)) * uInvSc;
    float z = (aGround * uExag + ${LIFT.toFixed(1)} - uCenterElev) * uCosC * aInvCos;
    vGrid = aGrid;
    vM = aGrid * ${GRID.toFixed(1)} - uAnchor;
    vFade = clamp(aEdge / ${EDGE_FADE.toFixed(1)}, 0.0, 1.0);
    gl_Position = projectionMatrix * modelViewMatrix * vec4(xy, z, 1.0);
  }`;

// Pisarat solukoossa g (m): kussakin solussa satunnaisessa kohdassa oleva pieni piste, joka tuikkii
// omassa tahdissaan (ei kuitenkaan katoa kokonaan); osa soluista on tyhjiä (density). Solun tunnus
// toistuu jakson PERIOD välein, joten kuvio ja siirtymä pysyvät jatkuvina. aa: solun koko näytön
// kuvapisteinä käänteisesti.
const DROPS = `
  float hash12(vec2 p) {
    vec3 p3 = fract(vec3(p.xyx) * 0.1031);
    p3 += dot(p3, p3.yzx + 33.33);
    return fract((p3.x + p3.y) * p3.z);
  }
  float drops(vec2 m, float g, float density, float aa) {
    vec2 q = m / g, cell = floor(q), f = q - cell;
    vec2 id = mod(cell, ${PERIOD.toFixed(1)} / g);
    float h = hash12(id), h2 = hash12(id + 17.0), h3 = hash12(id + 41.0);
    vec2 c = 0.25 + 0.5 * vec2(h2, h3);
    float r = 0.21 + 0.1 * h3;
    float d = length(f - c);
    float dotMask = 1.0 - smoothstep(r - 0.6 * aa, r + 0.6 * aa, d); // terävä reuna (noin 1 kuvapiste)
    float twinkle = 0.675 + 0.325 * sin(uTime * (1.1 + 1.6 * h2) + h * 6.2832);
    return dotMask * twinkle * step(h, density) * (1.0 - smoothstep(0.2, 0.45, aa));
  }`;

// Kuutiollinen B-spline neljällä bilineaarisella haulla (GPU Gems 2, luku 20). Tekstuurin punainen
// kanava on voimakkuus (level) kerrottuna peittävyydellä, joten sateettomat ruudut eivät heikennä
// reunojen voimakkuutta; voimakkuus väritetään väriskaalasta (uPalette).
const FRAGMENT = `
  uniform sampler2D uRadar, uRadarOld, uMotion, uMotionOld, uPalette;
  uniform vec2 uSize, uOpacity, uDrift, uMotionUv;
  uniform float uTime, uGrain, uGrainMix, uTau, uTauOld, uFade;
  varying vec2 vGrid, vM;
  varying float vFade;
  ${DROPS}
  vec4 smoothRadar(sampler2D tex, vec2 p) {
    p -= 0.5;
    vec2 i = floor(p), f = p - i, f2 = f * f, f3 = f2 * f;
    vec2 w0 = (1.0 - 3.0 * f + 3.0 * f2 - f3) / 6.0;
    vec2 w1 = (4.0 - 6.0 * f2 + 3.0 * f3) / 6.0;
    vec2 w2 = (1.0 + 3.0 * f + 3.0 * f2 - 3.0 * f3) / 6.0;
    vec2 w3 = f3 / 6.0;
    vec2 g0 = w0 + w1, g1 = w2 + w3;
    vec2 h0 = (i - 0.5 + w1 / g0) / uSize, h1 = (i + 1.5 + w3 / g1) / uSize;
    return g0.y * (g0.x * texture2D(tex, h0) + g1.x * texture2D(tex, vec2(h1.x, h0.y)))
      + g1.y * (g0.x * texture2D(tex, vec2(h0.x, h1.y)) + g1.x * texture2D(tex, h1));
  }
  // Liike (ruutua kuvavälillä) tässä kohdassa; tekstuurissa 128 = 0 ja ±127 = ±VMAX.
  vec2 motion(sampler2D m) { return (texture2D(m, vGrid * uMotionUv).rg * 255.0 - 128.0) * ${(VMAX / 127).toFixed(6)}; }
  void main() {
    // Sade siirrettynä kuvan ajasta nykyhetkeen (uTau kuvaväliä). Uuden kuvan tullessa edellinen
    // (Old, omalla liikkeellään) liukuu sen tilalle (uFade).
    vec4 c = smoothRadar(uRadar, vGrid - motion(uMotion) * uTau);
    if (uFade < 1.0) c = mix(smoothRadar(uRadarOld, vGrid - motion(uMotionOld) * uTauOld), c, uFade);
    float w = fwidth(c.a);
    float cover = smoothstep(${EDGE} - w, ${EDGE} + w, c.a);
    cover *= vFade;
    if (cover <= 0.0) discard;
    float t = clamp((c.r / max(c.a, 1e-3) * 255.0 - 1.0) / 254.0, 0.0, 1.0);
    vec3 col = texture2D(uPalette, vec2(t, 0.5)).rgb;
    // Tihkussa (drizzle < 1, alle DRIZZLE) pinta on haaleampi ja pisaroita harvemmassa; sateessa (rain)
    // peittävyys ja pisaroiden tiheys kasvavat voimakkuuden mukaan.
    float drizzle = clamp(t / ${level(DRIZZLE).toFixed(4)}, 0.0, 1.0);
    float rain = clamp((t - ${level(DRIZZLE).toFixed(4)}) / ${(1 - level(DRIZZLE)).toFixed(4)}, 0.0, 1.0);
    // Pisarat kahdella koolla, joiden välillä liu'utaan zoomauksen mukaan (uGrainMix); yleensä
    // käytössä on vain toinen.
    float mpp = max(fwidth(vM.x), fwidth(vM.y)), density = mix(0.15, 0.3, drizzle) + 0.55 * rain;
    vec2 m = vM + uDrift;
    float g2 = 2.0 * uGrain, grain;
    if (uGrainMix <= 0.0) grain = drops(m, uGrain, density, mpp / uGrain);
    else if (uGrainMix >= 1.0) grain = drops(m, g2, density, mpp / g2);
    else grain = mix(drops(m, uGrain, density, mpp / uGrain), drops(m, g2, density, mpp / g2), uGrainMix);
    // Pisara on sateen värinen mutta lähes peittävä, joten se erottuu läpikuultavasta pinnasta.
    float surface = mix(mix(${DRIZZLE_OPACITY.toFixed(2)}, uOpacity.x, drizzle), uOpacity.y, rain);
    float alpha = cover * mix(surface, ${DROP_OPACITY.toFixed(2)}, grain);
    gl_FragColor = vec4(col, alpha);
  }`;

// Lukemat: sadepinnan kohdalla oleva, näyttöön päin käännetty suorakaide, joka siirtyy sateen
// mukana (aMotion: siirtymä kuvavälillä). Rivin korkeus on uPx
// kuvapistettä kameran kohdan etäisyydellä (uRefW) ja pienenee kauempana, kuten lukemien välitkin.
// Teksti on kuvastossa (uAtlas) valkoisena tummalla reunuksella; väri tulee väriskaalasta.
const LABEL_VERTEX = `
  attribute vec3 aBase;
  attribute vec2 aMotion;
  attribute float aInvCos, aRow, aAspect, aT;
  uniform vec2 uShift, uViewport;
  uniform float uInvSc, uCenterElev, uCosC, uExag, uAtlasW, uRows, uRefW, uPx, uTau;
  varying vec2 vUv;
  varying float vT, vFade;
  void main() {
    float k = uCosC * aInvCos;
    vec2 base = aBase.xy + aMotion * uTau; // lukema liikkuu sateen mukana
    vec2 xy = vec2(base.x + uShift.x, -(base.y + uShift.y)) * uInvSc;
    float z = (aBase.z * uExag + ${(LIFT + 2).toFixed(1)} - uCenterElev) * k;
    vec4 clip = projectionMatrix * modelViewMatrix * vec4(xy, z, 1.0);
    float scale = uRefW / max(clip.w, 1e-6);
    clip.xy += vec2(position.x * aAspect, position.y) * uPx * clamp(scale, 0.35, 1.3) * 2.0 / uViewport * clip.w;
    vUv = vec2((position.x + 0.5) * aAspect / uAtlasW, 1.0 - (aRow + 0.5 - position.y) / uRows);
    vT = aT;
    vFade = smoothstep(0.35, 0.6, scale); // kaukaiset (pienet) lukemat häivytetään
    gl_Position = clip.w > 0.0 ? clip : vec4(2.0, 2.0, 2.0, 1.0);
  }`;

const LABEL_FRAGMENT = `
  uniform sampler2D uAtlas, uPalette;
  varying vec2 vUv;
  varying float vT, vFade;
  void main() {
    vec4 a = texture2D(uAtlas, vUv);
    if (a.a * vFade < 0.02) discard;
    vec3 col = texture2D(uPalette, vec2(vT, 0.5)).rgb;
    float fill = a.r; // 1 teksti, 0 reunus
    gl_FragColor = vec4(mix(col * 0.3, col, fill), a.a * mix(0.4, 0.85, fill) * vFade);
  }`;

const hex = (c) => [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16));

// Väriskaala tekstuurina (256 × 1): RADAR_STOPS liukuvasti voimakkuuden (level) mukaan.
function paletteTexture() {
  const N = 256, data = new Uint8Array(4 * N), stops = RADAR_STOPS.map(([mm, c]) => [level(mm), hex(c)]);
  for (let i = 0; i < N; i++) {
    const t = i / (N - 1);
    let k = 0;
    while (k < stops.length - 2 && t > stops[k + 1][0]) k++;
    const [t0, c0] = stops[k], [t1, c1] = stops[k + 1], f = Math.min(1, Math.max(0, (t - t0) / (t1 - t0)));
    for (let ch = 0; ch < 3; ch++) data[4 * i + ch] = Math.round(c0[ch] + (c1[ch] - c0[ch]) * f);
    data[4 * i + 3] = 255;
  }
  const tex = new THREE.DataTexture(data, N, 1, THREE.RGBAFormat);
  tex.magFilter = tex.minFilter = THREE.LinearFilter;
  tex.wrapS = tex.wrapT = THREE.ClampToEdgeWrapping;
  tex.needsUpdate = true;
  return tex;
}

// Tutkakuvan väri → voimakkuus (mm/h): lähin kohta väriskaalan peräkkäisten värien väliltä. Kuvassa
// on vain kymmeniä eri värejä, joten tulokset muistetaan.
function colorDecoder(ramp) {
  const entries = ramp.map(([mm, c]) => [mm, ...hex(c)]), cache = new Map();
  return (r, g, b) => {
    const key = (r << 16) | (g << 8) | b;
    let mm = cache.get(key);
    if (mm !== undefined) return mm;
    let best = Infinity;
    for (let k = 0; k < entries.length; k++) {
      const a = entries[k], c = entries[k + 1] ?? a;
      const dr = c[1] - a[1], dg = c[2] - a[2], db = c[3] - a[3], L = dr * dr + dg * dg + db * db;
      const f = L ? Math.min(1, Math.max(0, ((r - a[1]) * dr + (g - a[2]) * dg + (b - a[3]) * db) / L)) : 0;
      const er = r - a[1] - f * dr, eg = g - a[2] - f * dg, eb = b - a[3] - f * db, err = er * er + eg * eg + eb * eb;
      if (err < best) { best = err; mm = a[0] + f * (c[0] - a[0]); }
    }
    cache.set(key, mm);
    return mm;
  };
}

// Ilmatieteen laitoksen väriskaala palvelusta (sateen arvot, joiden peittävyys on täysi), tai null.
async function loadRamp(layer) {
  const params = new URLSearchParams({ SERVICE: "WMS", VERSION: "1.1.1", REQUEST: "GetLegendGraphic", LAYER: layer, FORMAT: "application/json" });
  const json = await fetch(`${FMI_WMS}?${params}`).then((r) => r.json());
  const entries = json.Legend?.[0]?.rules?.[0]?.symbolizers?.[0]?.Raster?.colormap?.entries ?? [];
  const ramp = [];
  for (const e of entries) {
    const q = +e.quantity;
    if (+e.opacity < 1 || !/^#[0-9a-f]{6}$/i.test(e.color) || q >= 65530 || ramp.some(([p]) => p === q)) continue;
    ramp.push([q, e.color]);
  }
  return ramp.length >= 3 ? ramp.sort((a, b) => a[0] - b[0]) : null;
}

const labelText = (v) => `${String(v).replace(".", ",")} mm/h`;

// Lukemien tekstit kuvastoksi: yksi rivi kutakin arvoa kohden (LABEL_VALUES), teksti valkoisena
// mustalla reunuksella. Palauttaa tekstuurin ja kunkin rivin leveyden suhteessa korkeuteen.
function labelAtlas() {
  const W = 256, RH = 64, canvas = document.createElement("canvas");
  canvas.width = W;
  canvas.height = RH * LABEL_VALUES.length;
  const g = canvas.getContext("2d");
  g.font = "700 38px system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif";
  g.textBaseline = "middle";
  g.lineJoin = "round";
  const aspects = LABEL_VALUES.map((v, i) => {
    const text = labelText(v), w = Math.min(W - 12, g.measureText(text).width);
    g.lineWidth = 7;
    g.strokeStyle = "#000";
    g.strokeText(text, 6, i * RH + RH / 2, W - 12);
    g.fillStyle = "#fff";
    g.fillText(text, 6, i * RH + RH / 2, W - 12);
    return (w + 12) / RH;
  });
  const tex = new THREE.CanvasTexture(canvas);
  tex.minFilter = THREE.LinearMipmapLinearFilter;
  tex.magFilter = THREE.LinearFilter;
  return { tex, aspects, atlasW: W / RH, rows: LABEL_VALUES.length };
}

// Lähin LABEL_VALUES-arvo logaritmisesti.
function nearestValue(mm) {
  let best = 0;
  for (let i = 1; i < LABEL_VALUES.length; i++) {
    if (Math.abs(Math.log(mm / LABEL_VALUES[i])) < Math.abs(Math.log(mm / LABEL_VALUES[best]))) best = i;
  }
  return best;
}

// Ruudun p naapureista (8) ne, joissa sataa vähintään RAIN_MIN (kuva w × h ruutua).
function wetNeighbours(a, p, w, h) {
  const x = p % w, y = (p - x) / w;
  let n = 0;
  for (let dy = -1; dy <= 1; dy++) {
    for (let dx = -1; dx <= 1; dx++) {
      if ((dx || dy) && x + dx >= 0 && y + dy >= 0 && x + dx < w && y + dy < h && a[p + dy * w + dx] >= RAIN_MIN) n++;
    }
  }
  return n;
}

async function decode(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`${url} ${res.status}`);
  const bmp = await createImageBitmap(await res.blob(), { premultiplyAlpha: "none", colorSpaceConversion: "none" });
  const g = new OffscreenCanvas(bmp.width, bmp.height).getContext("2d", { willReadFrequently: true });
  g.drawImage(bmp, 0, 0);
  return g.getImageData(0, 0, bmp.width, bmp.height);
}

// Maanpinnan korkeus (m) Web Mercator -pisteessä harvasta korkeusmallista (terrarium-koodaus).
async function loadGround() {
  const n = 2 ** DEM_ZOOM;
  const [x0, x1] = [Math.floor(mercX(REGION[0][0]) * n), Math.floor(mercX(REGION[1][0]) * n)];
  const [y0, y1] = [Math.floor(mercY(REGION[1][1]) * n), Math.floor(mercY(REGION[0][1]) * n)];
  const tiles = new Map();
  await Promise.all(Array.from({ length: (x1 - x0 + 1) * (y1 - y0 + 1) }, (_, k) => {
    const x = x0 + (k % (x1 - x0 + 1)), y = y0 + Math.floor(k / (x1 - x0 + 1));
    return decode(DEM(DEM_ZOOM, x, y)).then((img) => tiles.set(`${x}/${y}`, img));
  }));
  // Kuvapisteen (koko kuvaston koordinaateissa) korkeus; Mapterhornissa meri on syvyyksineen.
  const size = tiles.values().next().value.width;
  const at = (px, py) => {
    const img = tiles.get(`${Math.floor(px / size)}/${Math.floor(py / size)}`);
    if (!img) return 0;
    const i = 4 * ((py % size) * size + (px % size)), d = img.data;
    return Math.max(0, d[i] * 256 + d[i + 1] + d[i + 2] / 256 - 32768);
  };
  return { size: size * n, at };
}

// Tutkakuvan alue TM35FIN:ssä ruutujen reunoihin pyöristettynä.
function radarArea(points) {
  let e0 = Infinity, e1 = -Infinity, n0 = Infinity, n1 = -Infinity;
  for (const [e, n] of points) {
    e0 = Math.min(e0, e); e1 = Math.max(e1, e); n0 = Math.min(n0, n); n1 = Math.max(n1, n);
  }
  const down = (v, off) => Math.floor((v - off) / GRID) * GRID + off, up = (v, off) => Math.ceil((v - off) / GRID) * GRID + off;
  const area = { e0: down(e0, GRID_E), e1: up(e1, GRID_E), n0: down(n0, GRID_N), n1: up(n1, GRID_N) };
  return { ...area, w: (area.e1 - area.e0) / GRID, h: (area.n1 - area.n0) / GRID };
}

// ------------------------------------------------------------ liike

// Kuva pienennettynä kertoimella 2 (keskiarvo): { a, w, h }.
function half({ a, w, h }) {
  const W = w >> 1, H = h >> 1, out = new Float32Array(W * H);
  for (let y = 0; y < H; y++) {
    for (let x = 0; x < W; x++) {
      const i = 2 * y * w + 2 * x;
      out[y * W + x] = (a[i] + a[i + 1] + a[i + w] + a[i + w + 1]) / 4;
    }
  }
  return { a: out, w: W, h: H };
}

// Siirtymä (dx, dy) välillä (x0, y0) ± range, jolla edellisen kuvan (P) ikkuna vastaa parhaiten
// nykyisen (C) ikkunaa keskipisteen (cx, cy) ympärillä (puolileveys r): erotusten itseisarvojen
// summa on pienin. Osaruudun tarkkuus paraabelilla minimin ympäriltä. null, jos ikkuna ei mahdu.
function bestShift(P, C, cx, cy, r, x0, y0, range) {
  const n = 2 * range + 1, cost = new Float32Array(n * n).fill(NaN);
  let min = Infinity, best = -1, sum = 0, count = 0;
  if (cx - r < 0 || cy - r < 0 || cx + r > C.w || cy + r > C.h) return null;
  for (let j = 0; j < n; j++) {
    const dy = y0 - range + j;
    for (let i = 0; i < n; i++) {
      const dx = x0 - range + i;
      if (cx - r - dx < 0 || cy - r - dy < 0 || cx + r - dx > P.w || cy + r - dy > P.h) continue;
      let s = 0;
      for (let y = cy - r; y < cy + r; y++) {
        const c = y * C.w, p = (y - dy) * P.w - dx;
        for (let x = cx - r; x < cx + r; x++) s += Math.abs(C.a[c + x] - P.a[p + x]);
      }
      cost[j * n + i] = s;
      sum += s;
      count++;
      if (s < min) { min = s; best = j * n + i; }
    }
  }
  if (best < 0) return null;
  const bi = best % n, bj = (best - bi) / n;
  const at = (i, j) => (i < 0 || j < 0 || i >= n || j >= n ? NaN : cost[j * n + i]);
  const sub = (a, c) => { const d = a + c - 2 * min; return d > 0 ? Math.max(-0.5, Math.min(0.5, (a - c) / (2 * d))) : 0; };
  return {
    dx: x0 - range + bi + sub(at(bi - 1, bj), at(bi + 1, bj)),
    dy: y0 - range + bj + sub(at(bi, bj - 1), at(bi, bj + 1)),
    min, mean: sum / count,
  };
}

// Sateen liike edellisestä kuvasta nykyiseen lohkoittain (BLOCK × BLOCK ruutua). Ikkuna on 16 km;
// siirtymä haetaan ensin karkeasti puolikkaasta kuvasta (2 km:n ruudut, ±VMAX), sitten tarkemmin
// täydestä kuvasta. Lohko
// kelpaa, jos ikkunassa sataa kummassakin kuvassa ja vertailulla on selvä minimi (sateen reunoja
// tai voimakkuuden vaihtelua). Naapureistaan poikkeavat lohkot hylätään, muut täytetään naapureista,
// ja kenttä tasoitetaan. prev, cur: vertailuarvot ruuduittain (0 = ei sadetta). Palauttaa
// { bw, bh, vx, vy, gx, gy } (ruutua kuvavälillä, x itään ja y etelään; gx, gy: koko kuvan mediaani)
// tai null, jos liikettä ei voi arvioida.
function estimateMotion(prev, cur, w, h) {
  const P1 = { a: prev, w, h }, C1 = { a: cur, w, h }, P2 = half(P1), C2 = half(C1);
  const bw = Math.ceil(w / BLOCK), bh = Math.ceil(h / BLOCK), N = bw * bh;
  let vx = new Float32Array(N), vy = new Float32Array(N), ok = new Uint8Array(N);
  const rainy = (img, cx, cy, r) => {
    let n = 0;
    for (let y = Math.max(0, cy - r); y < Math.min(img.h, cy + r); y++) {
      for (let x = Math.max(0, cx - r); x < Math.min(img.w, cx + r); x++) if (img.a[y * img.w + x] > 0.02) n++;
    }
    return n / (4 * r * r);
  };
  for (let by = 0; by < bh; by++) {
    for (let bx = 0; bx < bw; bx++) {
      const cx = (bx + 0.5) * BLOCK, cy = (by + 0.5) * BLOCK, x2 = Math.round(cx / 2), y2 = Math.round(cy / 2);
      if (rainy(C2, x2, y2, 4) < 0.12 || rainy(P2, x2, y2, 4) < 0.12) continue;
      const coarse = bestShift(P2, C2, x2, y2, 4, 0, 0, VMAX / 2);
      if (!coarse || !(coarse.mean > 0) || (coarse.mean - coarse.min) / coarse.mean < 0.25) continue;
      const fine = bestShift(P1, C1, Math.round(cx), Math.round(cy), 8, Math.round(2 * coarse.dx), Math.round(2 * coarse.dy), 2);
      if (!fine) continue;
      const i = by * bw + bx;
      vx[i] = fine.dx;
      vy[i] = fine.dy;
      ok[i] = 1;
    }
  }
  const median = (a) => [...a].sort((p, q) => p - q)[a.length >> 1];
  const around = (i, fn) => {
    const x = i % bw, y = (i - x) / bw;
    for (let dy = -1; dy <= 1; dy++) {
      for (let dx = -1; dx <= 1; dx++) {
        if (x + dx >= 0 && y + dy >= 0 && x + dx < bw && y + dy < bh) fn((y + dy) * bw + x + dx);
      }
    }
  };
  // Poikkeavat: yli 2 km kuvavälillä naapurien mediaanista.
  const keep = ok.slice();
  for (let i = 0; i < N; i++) {
    if (!ok[i]) continue;
    const xs = [], ys = [];
    around(i, (k) => { if (ok[k]) { xs.push(vx[k]); ys.push(vy[k]); } });
    if (xs.length >= 3 && Math.hypot(vx[i] - median(xs), vy[i] - median(ys)) * GRID > 2000) keep[i] = 0;
  }
  ok = keep;
  const valid = [...ok.keys()].filter((i) => ok[i]);
  if (valid.length < 3) return null;
  const gx = median(valid.map((i) => vx[i])), gy = median(valid.map((i) => vy[i]));
  // Puuttuvat lohkot naapurien keskiarvona, kunnes kaikki on täytetty.
  for (let changed = true; changed;) {
    changed = false;
    const next = ok.slice();
    for (let i = 0; i < N; i++) {
      if (ok[i]) continue;
      let sx = 0, sy = 0, n = 0;
      around(i, (k) => { if (ok[k]) { sx += vx[k]; sy += vy[k]; n++; } });
      if (n) { vx[i] = sx / n; vy[i] = sy / n; next[i] = 1; changed = true; }
    }
    ok = next;
  }
  for (let pass = 0; pass < 2; pass++) {
    const sx = new Float32Array(N), sy = new Float32Array(N);
    for (let i = 0; i < N; i++) {
      let n = 0;
      around(i, (k) => { sx[i] += vx[k]; sy[i] += vy[k]; n++; });
      sx[i] /= n;
      sy[i] /= n;
    }
    vx = sx;
    vy = sy;
  }
  return { bw, bh, vx, vy, gx, gy };
}

// Liike (ruutua kuvavälillä) tutkan ruudukon kohdassa (gx, gy): lohkojen keskipisteiden välillä
// lineaarisesti kuten tekstuurissa.
function motionAt(f, gx, gy) {
  const u = Math.min(f.bw - 1, Math.max(0, gx / BLOCK - 0.5)), v = Math.min(f.bh - 1, Math.max(0, gy / BLOCK - 0.5));
  const x0 = Math.floor(u), y0 = Math.floor(v), x1 = Math.min(f.bw - 1, x0 + 1), y1 = Math.min(f.bh - 1, y0 + 1);
  const fx = u - x0, fy = v - y0;
  const lerp = (a) => (a[y0 * f.bw + x0] * (1 - fx) + a[y0 * f.bw + x1] * fx) * (1 - fy)
    + (a[y1 * f.bw + x0] * (1 - fx) + a[y1 * f.bw + x1] * fx) * fy;
  return [lerp(f.vx), lerp(f.vy)];
}

export function createRadar(map, { layer, visible = true, attribution }) {
  // Tyhjä taso tekijätietoja ja näkyvyyttä varten (MapLibre näyttää vain käytössä olevien lähteiden tiedot).
  map.addSource("sadetutka", { type: "geojson", data: { type: "FeatureCollection", features: [] }, attribution });
  map.addLayer({ id: "sadetutka", type: "fill", source: "sadetutka", layout: { visibility: visible ? "visible" : "none" }, paint: { "fill-opacity": 0 } });

  // Verkko tasavälein Web Mercatorissa; kärjille TM35FIN-paikka tutkan kuvapisteinä.
  const cosO = Math.cos(ORIGIN_LAT * D2R), step = STEP / (EARTH_CIRC * cosO);
  const mx0 = mercX(REGION[0][0]), mx1 = mercX(REGION[1][0]), my0 = mercY(REGION[1][1]), my1 = mercY(REGION[0][1]);
  const NX = Math.ceil((mx1 - mx0) / step) + 1, NY = Math.ceil((my1 - my0) / step) + 1, V = NX * NY;
  const pos = new Float32Array(3 * V), invCos = new Float32Array(V), edge = new Float32Array(V), tm = new Float64Array(2 * V);
  for (let j = 0; j < NY; j++) {
    for (let i = 0; i < NX; i++) {
      const v = j * NX + i, mx = mx0 + i * step, my = my0 + j * step;
      const lon = mx * 360 - 180, lat = Math.atan(Math.sinh(Math.PI * (1 - 2 * my))) / D2R;
      pos[3 * v] = mx - ORIGIN_MX;
      pos[3 * v + 1] = my - ORIGIN_MY;
      invCos[v] = 1 / Math.cos(lat * D2R);
      edge[v] = Math.min(i, NX - 1 - i, j, NY - 1 - j);
      [tm[2 * v], tm[2 * v + 1]] = TM(lon, lat);
    }
  }
  const area = radarArea(Array.from({ length: V }, (_, v) => [tm[2 * v], tm[2 * v + 1]]));
  const grid = new Float32Array(2 * V);
  for (let v = 0; v < V; v++) {
    grid[2 * v] = (tm[2 * v] - area.e0) / GRID;
    grid[2 * v + 1] = (area.n1 - tm[2 * v + 1]) / GRID; // kuvan rivit pohjoisesta alkaen
  }
  const index = new Uint32Array(6 * (NX - 1) * (NY - 1));
  for (let j = 0, o = 0; j < NY - 1; j++) {
    for (let i = 0; i < NX - 1; i++, o += 6) {
      const a = j * NX + i;
      index.set([a, a + 1, a + NX, a + 1, a + NX + 1, a + NX], o);
    }
  }
  const geom = new THREE.BufferGeometry();
  geom.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  geom.setAttribute("aInvCos", new THREE.BufferAttribute(invCos, 1));
  geom.setAttribute("aGrid", new THREE.BufferAttribute(grid, 2));
  geom.setAttribute("aEdge", new THREE.BufferAttribute(edge, 1));
  geom.setAttribute("aGround", new THREE.BufferAttribute(new Float32Array(V), 1));
  geom.setIndex(new THREE.BufferAttribute(index, 1));

  // Kaksi paikkaa tutkakuvalle ja sen liikkeelle: nykyinen ja edellinen, joka liukuu pois.
  const bw = Math.ceil(area.w / BLOCK), bh = Math.ceil(area.h / BLOCK);
  const dataTexture = (w, h, fill) => {
    const tex = new THREE.DataTexture(new Uint8Array(4 * w * h).fill(fill), w, h, THREE.RGBAFormat);
    tex.magFilter = tex.minFilter = THREE.LinearFilter;
    tex.wrapS = tex.wrapT = THREE.ClampToEdgeWrapping;
    tex.needsUpdate = true;
    return tex;
  };
  const slots = [0, 1].map(() => ({ radar: dataTexture(area.w, area.h, 0), motion: dataTexture(bw, bh, 128) }));
  const palette = paletteTexture();
  const uniforms = {
    uRadar: { value: slots[0].radar }, uRadarOld: { value: slots[0].radar }, uMotion: { value: slots[0].motion },
    uMotionOld: { value: slots[0].motion }, uMotionUv: { value: new THREE.Vector2(1 / (bw * BLOCK), 1 / (bh * BLOCK)) },
    uTau: { value: 0 }, uTauOld: { value: 0 }, uFade: { value: 1 },
    uPalette: { value: palette }, uSize: { value: new THREE.Vector2(area.w, area.h) },
    uOpacity: { value: new THREE.Vector2(...OPACITY) }, uShift: { value: new THREE.Vector2() }, uAnchor: { value: new THREE.Vector2() },
    uDrift: { value: new THREE.Vector2() }, uTime: { value: 0 }, uGrain: { value: 8 }, uGrainMix: { value: 0 },
    uInvSc: { value: 1 }, uCenterElev: { value: 0 }, uCosC: { value: 0.5 }, uExag: { value: 1 },
  };
  // Värit ovat sRGB-arvoja sellaisenaan kuten MapLibren karttakuvissa (ei värimuunnosta).
  const material = new THREE.ShaderMaterial({
    uniforms, vertexShader: VERTEX, fragmentShader: FRAGMENT,
    // Molemmat puolet: Mercator-muunnoksen peilaus kääntää kolmioiden kiertosuunnan, ja kyydissä
    // pintaa katsotaan alta.
    transparent: true, depthWrite: false, side: THREE.DoubleSide,
  });
  const mesh = new THREE.Mesh(geom, material);
  mesh.frustumCulled = false;
  mesh.renderOrder = 5;
  mesh.visible = false;

  // Lukemat instansseina: paikka ja maanpinta (kuten verkon kärjessä), siirtymä kuvavälillä,
  // kuvaston rivi ja väri.
  const atlas = labelAtlas(), quad = new THREE.PlaneGeometry(1, 1), labelGeom = new THREE.InstancedBufferGeometry();
  labelGeom.setIndex(quad.index);
  labelGeom.setAttribute("position", quad.getAttribute("position"));
  const inst = Object.fromEntries([["aBase", 3], ["aMotion", 2], ["aInvCos", 1], ["aRow", 1], ["aAspect", 1], ["aT", 1]].map(([name, n]) => {
    const attr = new THREE.InstancedBufferAttribute(new Float32Array(n * LABEL_CAP), n).setUsage(THREE.DynamicDrawUsage);
    labelGeom.setAttribute(name, attr);
    return [name, attr];
  }));
  labelGeom.instanceCount = 0;
  const labelUniforms = {
    uAtlas: { value: atlas.tex }, uPalette: { value: palette }, uAtlasW: { value: atlas.atlasW }, uRows: { value: atlas.rows },
    uViewport: { value: new THREE.Vector2(1, 1) }, uRefW: { value: 1 }, uPx: { value: LABEL_ROW_PX },
    uShift: uniforms.uShift, uInvSc: uniforms.uInvSc, uCenterElev: uniforms.uCenterElev, uCosC: uniforms.uCosC, uExag: uniforms.uExag,
    uTau: uniforms.uTau,
  };
  const labels = new THREE.Mesh(labelGeom, new THREE.ShaderMaterial({
    uniforms: labelUniforms, vertexShader: LABEL_VERTEX, fragmentShader: LABEL_FRAGMENT,
    transparent: true, depthWrite: false, side: THREE.DoubleSide,
  }));
  labels.frustumCulled = false;
  labels.renderOrder = 6;
  labels.visible = false;
  const group = new THREE.Group();
  group.add(mesh, labels);

  // Tutkakuvan värit muunnetaan voimakkuudeksi palvelun väriskaalalla (tai oletuksella, FMI_RAMP).
  let decodeColor = colorDecoder(FMI_RAMP);
  const rampReady = loadRamp(layer).then((ramp) => { if (ramp) decodeColor = colorDecoder(ramp); })
    .catch((err) => console.warn("Sadetutkan väriskaalaa ei saatu, käytetään oletusta", err));

  // Kuvat: { time (ms), period (ms kuvien välillä), values (mm/h ruuduittain, 0 = ei sadetta), match
  // (vertailuarvot liikkeen arviointiin), tex, rainCells, field (liike tai null), slot }.
  let current = null, previous = null, latest = null, fadeStart = 0;
  let shown = visible, hasGround = false, labelKey = null, labelLevel = null, lastNow = 0;
  const drift = [0, 0];
  loadGround().then(({ size, at }) => {
    // Korkein maanpinta kärjen ympäriltä (±STEP): verkon kolmiot pysyvät maanpinnan yläpuolella.
    const r = Math.ceil(STEP / ((EARTH_CIRC * cosO) / size)), arr = geom.getAttribute("aGround").array;
    for (let v = 0; v < V; v++) {
      const px = Math.floor((pos[3 * v] + ORIGIN_MX) * size), py = Math.floor((pos[3 * v + 1] + ORIGIN_MY) * size);
      let hi = 0;
      for (let dy = -r; dy <= r; dy++) for (let dx = -r; dx <= r; dx++) hi = Math.max(hi, at(px + dx, py + dy));
      arr[v] = hi;
    }
    geom.getAttribute("aGround").needsUpdate = true;
    hasGround = true;
    map.triggerRepaint();
  }).catch((err) => console.warn("Sadetutkan korkeusmallia ei saatu", err));

  // Tutkakuva annettuun aikaan (sade = täysin peittävät kuvapisteet). Tekstuurin punainen kanava on
  // voimakkuus (1 + 254 · level), alfa peittävyys. Vertailuarvoissa sateen reuna erottuu selvästi
  // heikossakin sateessa.
  async function loadFrame(time) {
    const params = new URLSearchParams({
      SERVICE: "WMS", VERSION: "1.1.1", REQUEST: "GetMap", LAYERS: layer, STYLES: "", SRS: "EPSG:3067",
      BBOX: [area.e0, area.n0, area.e1, area.n1].join(","), WIDTH: area.w, HEIGHT: area.h,
      FORMAT: "image/png", TRANSPARENT: "TRUE", TIME: time,
    });
    const [img] = await Promise.all([decode(`${FMI_WMS}?${params}`), rampReady]);
    const src = img.data, n = area.w * area.h, values = new Float32Array(n), match = new Float32Array(n), tex = new Uint8Array(4 * n);
    // Osittain läpinäkyvät kuvapisteet ovat alle 0,01 mm/h.
    const raw = new Float32Array(n);
    for (let p = 0, i = 0; p < n; p++, i += 4) raw[p] = src[i + 3] === 255 ? decodeColor(src[i], src[i + 1], src[i + 2]) : 0;
    let rainCells = 0;
    for (let p = 0, i = 0; p < n; p++, i += 4) {
      const lone = raw[p] < DRIZZLE && wetNeighbours(raw, p, area.w, area.h) < DRIZZLE_NEAR;
      const rain = raw[p] >= RAIN_MIN && !lone, mm = rain ? raw[p] : 0, lv = level(mm);
      values[p] = mm;
      match[p] = rain ? 0.4 + 0.6 * lv : 0;
      tex[i] = rain ? 1 + Math.round(254 * lv) : 0;
      tex[i + 3] = rain ? 255 : 0;
      if (rain) rainCells++;
    }
    return { timeStr: time, time: Date.parse(time), values, match, tex, rainCells };
  }

  // Uusin kuva (time) ja sen liike edellisestä kuvasta (prevTime). Uusi kuva vaihtuu edellisen tilalle
  // liukuen, ja kumpikin liikkuu omalla liikkeellään.
  async function setTime(time, prevTime) {
    const frame = await loadFrame(time);
    const before = !prevTime ? null : latest?.timeStr === prevTime ? latest : await loadFrame(prevTime).catch(() => null);
    frame.period = before && frame.time > before.time ? frame.time - before.time : FRAME_MS;
    frame.field = before && frame.time > before.time ? estimateMotion(before.match, frame.match, area.w, area.h) : null;
    latest = frame;
    frame.slot = current?.slot === 0 ? 1 : 0;
    const slot = slots[frame.slot], m = slot.motion.image.data;
    slot.radar.image.data.set(frame.tex);
    slot.radar.needsUpdate = true;
    const f = frame.field, enc = (v) => Math.round(128 + Math.max(-1, Math.min(1, v / VMAX)) * 127);
    for (let i = 0; i < bw * bh; i++) {
      m[4 * i] = f ? enc(f.vx[i]) : 128;
      m[4 * i + 1] = f ? enc(f.vy[i]) : 128;
    }
    slot.motion.needsUpdate = true;
    previous = current;
    current = frame;
    fadeStart = performance.now();
    labelKey = null;
    map.triggerRepaint();
  }

  // Liike kuvan ajasta nykyhetkeen kuvaväleinä (enintään TAU_MAX).
  const tauOf = (frame) => Math.min(TAU_MAX, Math.max(0, (Date.now() - frame.time) / frame.period));

  // Tutkan ruudukon siirtymä (dx, dy ruutua) verkon paikkana (Mercator) kärjen v kohdalla
  // naapurikärkien avulla.
  function gridToPos(v, dx, dy) {
    const i = v % NX, j = (v - i) / NX, a = i < NX - 1 ? v + 1 : v - 1, b = j < NY - 1 ? v + NX : v - NX;
    const g11 = grid[2 * a] - grid[2 * v], g21 = grid[2 * a + 1] - grid[2 * v + 1];
    const g12 = grid[2 * b] - grid[2 * v], g22 = grid[2 * b + 1] - grid[2 * v + 1], det = g11 * g22 - g12 * g21;
    const di = (g22 * dx - g12 * dy) / det, dj = (g11 * dy - g21 * dx) / det;
    return [(pos[3 * a] - pos[3 * v]) * di + (pos[3 * b] - pos[3 * v]) * dj, (pos[3 * a + 1] - pos[3 * v + 1]) * di + (pos[3 * b + 1] - pos[3 * v + 1]) * dj, di, dj];
  }

  // Lukemat kameran ympäriltä verkon kärjistä s kärjen välein, joka toinen rivi puolikkaan välin
  // sivussa. Lukema tulee kärkeen, jos sen ruudussa ja ainakin kuudessa ympäröivässä ruudussa sataa
  // (ei yksittäisiin läiskiin eikä reunoille); arvo on niiden geometrinen keskiarvo. Lukema liikkuu
  // sateen mukana; sen korkeus on kärjen ja TAU_MAX:n päässä olevan kärjen maanpinnasta korkeampi.
  function buildLabels(ci, cj, s) {
    const ground = geom.getAttribute("aGround").array, R = 10 * s, { values, field } = current;
    let n = 0;
    for (let j = Math.max(0, Math.ceil((cj - R) / s) * s); j <= Math.min(NY - 1, cj + R) && n < LABEL_CAP; j += s) {
      const off = (j / s) % 2 ? s / 2 : 0;
      for (let i = Math.max(0, Math.ceil((ci - R - off) / s)) * s + off; i <= Math.min(NX - 1, ci + R) && n < LABEL_CAP; i += s) {
        const v = j * NX + i, px = Math.floor(grid[2 * v]), py = Math.floor(grid[2 * v + 1]);
        if (px < 1 || py < 1 || px >= area.w - 1 || py >= area.h - 1 || !(values[py * area.w + px] > 0)) continue;
        let count = 0, sum = 0;
        for (let dy = -1; dy <= 1; dy++) {
          for (let dx = -1; dx <= 1; dx++) {
            const mm = values[(py + dy) * area.w + px + dx];
            if (mm > 0) { count++; sum += Math.log(mm); }
          }
        }
        if (count < 7) continue;
        const mm = Math.exp(sum / count), row = nearestValue(mm);
        const [mx, my] = field ? motionAt(field, grid[2 * v], grid[2 * v + 1]) : [0, 0];
        const [ox, oy, di, dj] = gridToPos(v, mx, my);
        const i2 = Math.min(NX - 1, Math.max(0, i + Math.round(di * TAU_MAX))), j2 = Math.min(NY - 1, Math.max(0, j + Math.round(dj * TAU_MAX)));
        inst.aBase.setXYZ(n, pos[3 * v], pos[3 * v + 1], Math.max(ground[v], ground[j2 * NX + i2]));
        inst.aMotion.setXY(n, ox, oy);
        inst.aInvCos.setX(n, invCos[v]);
        inst.aRow.setX(n, row);
        inst.aAspect.setX(n, atlas.aspects[row]);
        inst.aT.setX(n, level(mm));
        n++;
      }
    }
    labelGeom.instanceCount = n;
    for (const a of Object.values(inst)) a.needsUpdate = true;
  }

  function draw(map, ctx) {
    const on = shown && hasGround && current != null;
    mesh.visible = on;
    labels.visible = on && ctx.zoom >= LABEL_MINZOOM;
    if (!on) return;
    uniforms.uShift.value.set(ORIGIN_MX - ctx.cmx, ORIGIN_MY - ctx.cmy);
    uniforms.uInvSc.value = 1 / ctx.sc;
    uniforms.uCenterElev.value = ctx.centerElev;
    uniforms.uCosC.value = ctx.cosC;
    uniforms.uExag.value = ctx.exag;
    const fade = previous ? Math.min(1, (ctx.now - fadeStart) / FADE_MS) : 1;
    if (fade >= 1) previous = null;
    const old = previous ?? current;
    uniforms.uRadar.value = slots[current.slot].radar;
    uniforms.uMotion.value = slots[current.slot].motion;
    uniforms.uTau.value = tauOf(current);
    uniforms.uRadarOld.value = slots[old.slot].radar;
    uniforms.uMotionOld.value = slots[old.slot].motion;
    uniforms.uTauOld.value = tauOf(old);
    uniforms.uFade.value = fade;

    // Pisarat: solukoko kahden potenssina (m) kameran kohdan mittakaavasta, ajelehtiminen ja kameran
    // kohta tutkan ruudukossa jakson monikertaan pyöristettynä (uAnchor).
    const c = map.getCenter(), mpp = (EARTH_CIRC * Math.cos(c.lat * D2R)) / (512 * 2 ** ctx.zoom);
    const dt = lastNow ? Math.min(0.2, Math.max(0, (ctx.now - lastNow) / 1000)) : 0;
    lastNow = ctx.now;
    uniforms.uTime.value = (ctx.now / 1000) % 3600;
    // Sadepinta on LIFT m maanpinnan yläpuolella, joten lähikuvassa se on kameraa selvästi lähempänä
    // kuin maanpinta, ja pisarat näkyisivät suurennettuina (kameran korkeus / korkeus sadepinnasta).
    // Solun koko lasketaan siksi sadepinnan mittakaavasta.
    const camH = map.transform.cameraToCenterDistance * mpp * Math.cos(map.getPitch() * D2R);
    const near = camH / Math.max(camH - LIFT, camH / NEAR_MAX);
    const L = Math.log2(Math.max(GRAIN_MIN, (GRAIN_PX * mpp) / near)), g0 = 2 ** Math.min(11, Math.floor(L));
    uniforms.uGrain.value = g0;
    // Koosta toiseen vaihdetaan vain lyhyellä zoomausvälillä, sillä vaihdon aikana molemmat kuviot
    // näkyvät puoliksi ja pisarat sulautuvat pintaan.
    const f = Math.min(1, Math.max(0, (L - Math.log2(g0) - 0.35) / 0.3));
    uniforms.uGrainMix.value = f * f * (3 - 2 * f);
    const field = current.field;
    if (field && tauOf(current) < TAU_MAX) {
      // Sateen mukana (koko kuvan mediaaniliike; kuvio näytetään kohdasta vM - siirtymä).
      const k = (GRID * 1000 * dt) / current.period;
      drift[0] = (drift[0] - field.gx * k) % PERIOD;
      drift[1] = (drift[1] - field.gy * k) % PERIOD;
    } else if (!field) {
      drift[0] = (drift[0] + DRIFT_DIR[0] * DRIFT_PX * mpp * dt) % PERIOD;
      drift[1] = (drift[1] - DRIFT_DIR[1] * DRIFT_PX * mpp * dt) % PERIOD; // ruudukon rivit kasvavat etelään
    }
    uniforms.uDrift.value.set(drift[0], drift[1]);
    const [E, N] = TM(c.lng, c.lat);
    uniforms.uAnchor.value.set(Math.floor((E - area.e0) / PERIOD) * PERIOD, Math.floor((area.n1 - N) / PERIOD) * PERIOD);

    if (!labels.visible) return;
    // Kameran kohdan etäisyys (leikkauskoordinaattien w) lukemien koon mittapuuksi. Lukemien väli
    // vaihtuu kahden potenssein (viiveellä, jottei vaihda edestakaisin).
    labelUniforms.uViewport.value.set(ctx.W, ctx.H);
    labelUniforms.uRefW.value = ctx.e[15];
    const kf = Math.log2((LABEL_PX * mpp) / STEP);
    if (labelLevel == null || Math.abs(kf - labelLevel) > 0.65) labelLevel = Math.max(1, Math.round(kf));
    const s = 2 ** labelLevel;
    const ci = Math.round((mercX(c.lng) - mx0) / step), cj = Math.round((mercY(c.lat) - my0) / step);
    const key = `${s}/${Math.round(ci / (2 * s))}/${Math.round(cj / (2 * s))}`;
    if (key !== labelKey) {
      labelKey = key;
      buildLabels(ci, cj, s);
    }
  }

  return {
    // Sade ja pisarat liikkuvat, joten sateen ollessa näkyvissä kartta piirretään jatkuvasti (lähes
    // aina niin tehdään joka tapauksessa ajoneuvojen takia). Kaukaa pisaroita ei näy, mutta kuvan
    // vaihtuminen näytetään.
    drawable: {
      object: group, draw,
      animating: () => shown && hasGround && current != null && (previous != null || (current.rainCells > 0 && map.getZoom() >= ANIMATE_ZOOM)),
    },
    setTime,
    // Selitteeseen: sateen liike (koko alueen mediaani) tai tieto vanhasta kuvasta.
    motionText() {
      if (!current) return "";
      if (Date.now() - current.time > TAU_MAX * current.period) return "Uudempaa tutkakuvaa ei ole saatavilla, joten sade on pysäytetty.";
      const f = current.field;
      if (!f) return "";
      const kmh = (Math.hypot(f.gx, f.gy) * GRID) / 1000 / (current.period / 3600000);
      if (kmh < 3) return "Sade pysyy lähes paikallaan.";
      const dirs = ["pohjoiseen", "koilliseen", "itään", "kaakkoon", "etelään", "lounaaseen", "länteen", "luoteeseen"];
      return `Sade liikkuu noin ${Math.round(kmh)} km/h ${dirs[Math.round(((Math.atan2(f.gx, -f.gy) / D2R + 360) % 360) / 45) % 8]}.`;
    },
    setVisible(on) {
      shown = on;
      map.setLayoutProperty("sadetutka", "visibility", on ? "visible" : "none");
      map.triggerRepaint();
    },
  };
}
