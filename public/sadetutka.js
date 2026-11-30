// Sadetutka (Ilmatieteen laitos): sateen voimakkuus pyöreäreunaisina alueina LIFT metriä maanpinnan
// yläpuolella (three.js, transit.js:n 3D-tasolla).
//
// Tutkakuva on 500 metrin ruudukko TM35FIN-koordinaatistossa (EPSG:3067). Se haetaan WMS:stä koko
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
// Pinta on 500 metrin välein oleva verkko. Sen korkeus on lähiympäristön (±STEP) korkein maanpinta
// korostettuna kuten kartalla + LIFT, joten mäet eivät puhkaise pintaa. Maanpinta luetaan harvasta
// korkeusmallista (Mapterhorn, taso DEM_ZOOM), joka haetaan kerran.
import * as THREE from "https://unpkg.com/three@0.169.0/build/three.module.min.js";
import { RADAR_STOPS } from "./layers.js";

const FMI_WMS = "https://openwms.fmi.fi/geoserver/Radar/wms";
const DEM = (z, x, y) => `https://tiles.mapterhorn.com/${z}/${x}/${y}.webp`;
const REGION = [[22.9, 59.4], [26.6, 61.0]]; // kartan rajat (maxBounds) ja reunus viistoja näkymiä varten
const GRID = 500, GRID_E = 400, GRID_N = 150; // m: tutkan ruudun koko ja ruutujen reunat (mod 500) TM35FIN:ssä
const STEP = 500; // m: verkon väli
const LIFT = 90; // m maanpinnan yläpuolella
const OPACITY = [0.3, 0.5]; // pinnan peittävyys heikoimmassa ja voimakkaimmassa sateessa
const DROP_OPACITY = 0.9; // pisaran peittävyys
// Voimakkuus (mm/h) välille 0…1 logaritmisesti: tekstuurissa ja väriskaalassa.
const MM_MIN = 0.07, MM_MAX = 80;
const level = (mm) => Math.min(1, Math.max(0, Math.log(mm / MM_MIN) / Math.log(MM_MAX / MM_MIN)));
// Ilmatieteen laitoksen väriskaala (suomi_rr_eureffin, GetLegendGraphic JSON): [määrä (0,01 mm/h), väri].
// Väri liukuu arvojen välillä. Skaala haetaan palvelusta; tämä on varalla.
const FMI_RAMP = [[7, "#6CEBF3"], [14, "#58C797"], [34, "#409857"], [86, "#F1F35A"], [216, "#DFC40A"],
  [398, "#EB951A"], [1000, "#E85616"], [2513, "#CE0202"], [6313, "#830A46"]];
// Pisarat: solun koko näytöllä (px) kameran kohdalla, ajelehtiminen (px/s, suunta itä-kaakkoon)
// ja kuvion jakso (m), jonka monikertoina solut ja siirtymä pysyvät paikallaan.
const GRAIN_PX = 7, DRIFT_PX = 7, DRIFT_DIR = [Math.cos(-20 * Math.PI / 180), Math.sin(-20 * Math.PI / 180)], PERIOD = 8192;
const ANIMATE_ZOOM = 9; // tätä kauempaa pisaroita ei näy, joten karttaa ei piirretä niiden takia jatkuvasti
// Lukemat: väli näytöllä (px, tutkan ruudukon kahden potenssin monikertoina), tekstirivin korkeus
// (px; teksti on noin 60 % rivistä), kaukaisin zoomaus ja enimmäismäärä.
const LABEL_PX = 280, LABEL_ROW_PX = 30, LABEL_MINZOOM = 8.5, LABEL_CAP = 600;
const LABEL_VALUES = [0.1, 0.2, 0.3, 0.5, 0.7, 1, 1.5, 2, 3, 4, 5, 7, 10, 15, 20, 30, 50, 70, 100];
const EDGE = 0.3; // reuna pehmennetyn peittävyyden kohdassa (0…1); pienempi = alueet hieman suurempia
const DEM_ZOOM = 7; // noin 300 m kuvapiste
const EDGE_FADE = 10; // verkon väliä: alueen reuna häivytetään, jottei sade katkea suoraan viivaan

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
  uniform sampler2D uRadar, uPalette;
  uniform vec2 uSize, uOpacity, uDrift;
  uniform float uTime, uGrain, uGrainMix;
  varying vec2 vGrid, vM;
  varying float vFade;
  ${DROPS}
  vec4 smoothRadar(vec2 p) {
    p -= 0.5;
    vec2 i = floor(p), f = p - i, f2 = f * f, f3 = f2 * f;
    vec2 w0 = (1.0 - 3.0 * f + 3.0 * f2 - f3) / 6.0;
    vec2 w1 = (4.0 - 6.0 * f2 + 3.0 * f3) / 6.0;
    vec2 w2 = (1.0 + 3.0 * f + 3.0 * f2 - 3.0 * f3) / 6.0;
    vec2 w3 = f3 / 6.0;
    vec2 g0 = w0 + w1, g1 = w2 + w3;
    vec2 h0 = (i - 0.5 + w1 / g0) / uSize, h1 = (i + 1.5 + w3 / g1) / uSize;
    return g0.y * (g0.x * texture2D(uRadar, h0) + g1.x * texture2D(uRadar, vec2(h1.x, h0.y)))
      + g1.y * (g0.x * texture2D(uRadar, vec2(h0.x, h1.y)) + g1.x * texture2D(uRadar, h1));
  }
  void main() {
    vec4 c = smoothRadar(vGrid);
    float w = fwidth(c.a);
    float cover = smoothstep(${EDGE} - w, ${EDGE} + w, c.a);
    cover *= vFade;
    if (cover <= 0.0) discard;
    float t = clamp((c.r / max(c.a, 1e-3) * 255.0 - 1.0) / 254.0, 0.0, 1.0);
    vec3 col = texture2D(uPalette, vec2(t, 0.5)).rgb;
    // Pisarat kahdella koolla, joiden välillä liu'utaan zoomauksen mukaan (uGrainMix); yleensä
    // käytössä on vain toinen.
    float mpp = max(fwidth(vM.x), fwidth(vM.y)), density = 0.3 + 0.55 * t;
    vec2 m = vM + uDrift;
    float g2 = 2.0 * uGrain, grain;
    if (uGrainMix <= 0.0) grain = drops(m, uGrain, density, mpp / uGrain);
    else if (uGrainMix >= 1.0) grain = drops(m, g2, density, mpp / g2);
    else grain = mix(drops(m, uGrain, density, mpp / uGrain), drops(m, g2, density, mpp / g2), uGrainMix);
    // Pisara on sateen värinen mutta lähes peittävä, joten se erottuu läpikuultavasta pinnasta.
    float alpha = cover * mix(mix(uOpacity.x, uOpacity.y, t), ${DROP_OPACITY.toFixed(2)}, grain);
    gl_FragColor = vec4(col, alpha);
  }`;

// Lukemat: sadepinnan kohdalla oleva, näyttöön päin käännetty suorakaide. Rivin korkeus on uPx
// kuvapistettä kameran kohdan etäisyydellä (uRefW) ja pienenee kauempana, kuten lukemien välitkin.
// Teksti on kuvastossa (uAtlas) valkoisena tummalla reunuksella; väri tulee väriskaalasta.
const LABEL_VERTEX = `
  attribute vec3 aBase;
  attribute float aInvCos, aRow, aAspect, aT;
  uniform vec2 uShift, uViewport;
  uniform float uInvSc, uCenterElev, uCosC, uExag, uAtlasW, uRows, uRefW, uPx;
  varying vec2 vUv;
  varying float vT, vFade;
  void main() {
    float k = uCosC * aInvCos;
    vec2 xy = vec2(aBase.x + uShift.x, -(aBase.y + uShift.y)) * uInvSc;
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
  const entries = ramp.map(([q, c]) => [q / 100, ...hex(c)]), cache = new Map();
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

  const texture = new THREE.DataTexture(new Uint8Array(4 * area.w * area.h), area.w, area.h, THREE.RGBAFormat);
  texture.magFilter = texture.minFilter = THREE.LinearFilter;
  texture.wrapS = texture.wrapT = THREE.ClampToEdgeWrapping;
  const palette = paletteTexture();
  const uniforms = {
    uRadar: { value: texture }, uPalette: { value: palette }, uSize: { value: new THREE.Vector2(area.w, area.h) },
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

  // Lukemat instansseina: paikka ja maanpinta (kuten verkon kärjessä), kuvaston rivi ja väri.
  const atlas = labelAtlas(), quad = new THREE.PlaneGeometry(1, 1), labelGeom = new THREE.InstancedBufferGeometry();
  labelGeom.setIndex(quad.index);
  labelGeom.setAttribute("position", quad.getAttribute("position"));
  const inst = Object.fromEntries([["aBase", 3], ["aInvCos", 1], ["aRow", 1], ["aAspect", 1], ["aT", 1]].map(([name, n]) => {
    const attr = new THREE.InstancedBufferAttribute(new Float32Array(n * LABEL_CAP), n).setUsage(THREE.DynamicDrawUsage);
    labelGeom.setAttribute(name, attr);
    return [name, attr];
  }));
  labelGeom.instanceCount = 0;
  const labelUniforms = {
    uAtlas: { value: atlas.tex }, uPalette: { value: palette }, uAtlasW: { value: atlas.atlasW }, uRows: { value: atlas.rows },
    uViewport: { value: new THREE.Vector2(1, 1) }, uRefW: { value: 1 }, uPx: { value: LABEL_ROW_PX },
    uShift: uniforms.uShift, uInvSc: uniforms.uInvSc, uCenterElev: uniforms.uCenterElev, uCosC: uniforms.uCosC, uExag: uniforms.uExag,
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
  const values = new Float32Array(area.w * area.h); // mm/h tutkan ruuduittain (0 = ei sadetta)

  let shown = visible, hasGround = false, hasImage = false, rainCells = 0, labelKey = null, labelLevel = null, lastNow = 0;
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
  // voimakkuus (1 + 254 · level), alfa peittävyys.
  async function setTime(time) {
    const params = new URLSearchParams({
      SERVICE: "WMS", VERSION: "1.1.1", REQUEST: "GetMap", LAYERS: layer, STYLES: "", SRS: "EPSG:3067",
      BBOX: [area.e0, area.n0, area.e1, area.n1].join(","), WIDTH: area.w, HEIGHT: area.h,
      FORMAT: "image/png", TRANSPARENT: "TRUE", TIME: time,
    });
    const [img] = await Promise.all([decode(`${FMI_WMS}?${params}`), rampReady]);
    const src = img.data, dst = texture.image.data;
    rainCells = 0;
    for (let i = 0, p = 0; i < src.length; i += 4, p++) {
      const rain = src[i + 3] >= 128, mm = rain ? decodeColor(src[i], src[i + 1], src[i + 2]) : 0;
      values[p] = mm;
      dst[i] = rain ? 1 + Math.round(254 * level(mm)) : 0;
      dst[i + 1] = dst[i + 2] = 0;
      dst[i + 3] = rain ? 255 : 0;
      if (rain) rainCells++;
    }
    texture.needsUpdate = true;
    hasImage = true;
    labelKey = null;
    map.triggerRepaint();
  }

  // Lukemat kameran ympäriltä verkon kärjistä s kärjen välein, joka toinen rivi puolikkaan välin
  // sivussa. Lukema tulee kärkeen, jos sen ruudussa ja ainakin kuudessa ympäröivässä ruudussa sataa
  // (ei yksittäisiin läiskiin eikä reunoille); arvo on niiden geometrinen keskiarvo.
  function buildLabels(ci, cj, s) {
    const ground = geom.getAttribute("aGround").array, R = 10 * s;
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
        inst.aBase.setXYZ(n, pos[3 * v], pos[3 * v + 1], ground[v]);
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
    const on = shown && hasGround && hasImage;
    mesh.visible = on;
    labels.visible = on && ctx.zoom >= LABEL_MINZOOM;
    if (!on) return;
    uniforms.uShift.value.set(ORIGIN_MX - ctx.cmx, ORIGIN_MY - ctx.cmy);
    uniforms.uInvSc.value = 1 / ctx.sc;
    uniforms.uCenterElev.value = ctx.centerElev;
    uniforms.uCosC.value = ctx.cosC;
    uniforms.uExag.value = ctx.exag;

    // Pisarat: solukoko kahden potenssina (m) kameran kohdan mittakaavasta, ajelehtiminen ja kameran
    // kohta tutkan ruudukossa jakson monikertaan pyöristettynä (uAnchor).
    const c = map.getCenter(), mpp = (EARTH_CIRC * Math.cos(c.lat * D2R)) / (512 * 2 ** ctx.zoom);
    const dt = lastNow ? Math.min(0.2, Math.max(0, (ctx.now - lastNow) / 1000)) : 0;
    lastNow = ctx.now;
    uniforms.uTime.value = (ctx.now / 1000) % 3600;
    const L = Math.log2(Math.max(1, GRAIN_PX * mpp)), g0 = 2 ** Math.min(11, Math.floor(L));
    uniforms.uGrain.value = g0;
    // Koosta toiseen vaihdetaan vain lyhyellä zoomausvälillä, sillä vaihdon aikana molemmat kuviot
    // näkyvät puoliksi ja pisarat sulautuvat pintaan.
    const f = Math.min(1, Math.max(0, (L - Math.log2(g0) - 0.35) / 0.3));
    uniforms.uGrainMix.value = f * f * (3 - 2 * f);
    drift[0] = (drift[0] + DRIFT_DIR[0] * DRIFT_PX * mpp * dt) % PERIOD;
    drift[1] = (drift[1] - DRIFT_DIR[1] * DRIFT_PX * mpp * dt) % PERIOD; // ruudukon rivit kasvavat etelään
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
    // Pisarat liikkuvat, joten sateen ollessa näkyvissä kartta piirretään jatkuvasti (lähes aina
    // niin tehdään joka tapauksessa ajoneuvojen takia). Kaukaa pisaroita ei näy.
    drawable: { object: group, draw, animating: () => shown && hasGround && hasImage && rainCells > 0 && map.getZoom() >= ANIMATE_ZOOM },
    setTime,
    setVisible(on) {
      shown = on;
      map.setLayoutProperty("sadetutka", "visibility", on ? "visible" : "none");
      map.triggerRepaint();
    },
  };
}
