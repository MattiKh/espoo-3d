// Mallinnettu autoliikenne. Kaikkien ajoteiden (moottori- ja kehätiet rampeineen sekä kadut) autot
// simuloidaan kaistoittain lähikuvassa kartan keskipisteen ympärillä, kuten 3D-puut (pelimaasto.js).
//
// Määrät ja nopeudet tulevat Fintrafficin LAM-pisteistä (lam.js). Jokaisen pisteen mittausta
// verrataan saman päivätyypin ja kellonajan tavalliseen määrään, joka on laskettu kolmen viikon
// raakadatasta (scripts/build_data.py liikennemalli). Liikenne jaetaan koko verkolle sovituksella
// (solveFlows), jossa
//   1) ajoradan määrä pysyy lähellä tavallista kerrottuna lähimpien samaan suuntaan mittaavien
//      pisteiden poikkeamalla (tavallista vilkkaampi piste nostaa ympäristönsä liikennettä),
//   2) mitatun ajoradan määrä vastaa mittausta ja
//   3) liittymään tulee yhtä paljon autoja kuin siitä lähtee,
// joten peräkkäisten pisteiden ero jakautuu niiden välisille rampeille (poistuma tai lisäys). Kadun
// ennakko on Espoon liikennemäärä (arkivuorokausiliikenne) jaettuna pisteiden tavalliseen
// vuorokausivaihteluun, ja lähimpien pisteiden poikkeama ohjaa sitäkin; kaduilla autoja tulee ja
// lähtee varrelta.
// Nopeus tulee lähimmistä samaan suuntaan mittaavista pisteistä suhteessa vapaan liikenteen
// nopeuteen; rampeilla kaarteet hidastavat. Lisäksi bussit (HSL:n HFP, transit.js) mittaavat
// nopeutta: bussin nopeus suhteessa sen vapaaseen nopeuteen ohjaa ajoradan ja sen jatkeiden
// nopeutta, kun bussi ei ole pysäkin, liikennevalojen tai kadun liittymän kohdalla eikä
// bussikaistalla (busSetup, observeBuses). Bussikaistat eivät ole muun liikenteen kaistoja.
//
// Autot ajavat kaistoja pitkin älykkään kuljettajan mallilla (IDM). Liittymässä reitti valitaan
// lähtevien ajoratojen määrien suhteessa, ja kaistaa vaihdetaan reitin, päättyvän kaistan, ohitusten
// ja oikealla pysymisen mukaan. Samalle kaistalle liittyvät vuorottelevat (vetoketju), ja
// liikennevaloissa (OpenStreetMap) saman liittymän valot vuorottelevat pääsuunnittain kierrossa, jonka
// vihreät jaetaan liikennemäärien mukaan (splitSignals); risteysalueelle ei jäädä seisomaan.
// Tasoristeyksissä väistetään tieluokan ja liikenneympyrän mukaan, ja risteys varataan ylitykseen
// (buildJunctions). HSL:n bussit ovat simuloinnissa esteitä, ja valoissa seisova bussi tahdistaa
// valot (updateBusGhosts). Näkyvällä alueella autot eivät katoa eivätkä ilmesty tyhjästä: ne
// pysäköivät pysäköintialueille ja lähtevät niiltä (pysäköinti).
// Autot ovat havainnollisia: yksittäiset autot eivät ole todellisia.

import * as THREE from "https://unpkg.com/three@0.169.0/build/three.module.min.js";
import { deckHeightAt, gameDecksAt, liftedAt, onSurfaceLoad, pendingAt, rawElevationAt } from "./bridges.js";
import { lamValue, watchLam } from "./lam.js";
import { P, Shape, busSamples, col } from "./transit.js";

const MINZOOM = 15; // autot näkyvät tätä lähempää
const RADIUS = 1000; // m: autot piirretään näin kaukana kartan keskipisteestä
const SIM_MARGIN = 500; // m: simuloidaan laajemmalta, jotta näkyvälle alueelle tulevat autot ovat jo liikkeessä
const MOVE = 250; // m: simuloitavat ajoradat valitaan uudelleen, kun keskipiste siirtyy näin paljon
const STEP = 0.1; // s: simuloinnin aika-askel
const MAX_STEPS = 4; // askelta piirtokertaa kohden: pidempi tauko (esim. taustalla) ei kuroudu kiinni
const HEIGHT_STEP = 10; // m: korkeus haetaan näin tiheästi ajoradan varrelta
const HEIGHT_MS = 2; // ms piirtokertaa kohden korkeusprofiileille (ajorata lasketaan kerralla yhteyksineen)
// ms: lähellä olevien ajoratojen korkeudet lasketaan uudelleen varmuuden vuoksi (ladattu maastoruutu ja
// siltojen aineisto käynnistävät laskennan heti).
const HEIGHT_RECHECK = 8000;
// Tien pystykaarevuuden raja: kaltevuus saa muuttua enintään näin paljon (m) HEIGHT_STEP-välillä
// (toinen differenssi; tiesuunnittelun pystykaarteet ovat noin 0,02 m, joten todelliset mäet säilyvät).
const CURVE_MAX = 0.15;
// Profiilin sovitus: suurin kaltevuus (korostettuna; teillä todellisuudessa enintään noin 7 %), yksittäisen
// kohdan suurin veto (m; kannen ja maan ero on suurempi, joten väärä vaihtoehto ei vedä tietä) ja tasojen väli (m).
const GRADE_MAX = 0.1, DATA_CAP = 3, BIN = 0.25;
// m: sovitettu profiili saa alittaa maastomallin enintään tämän verran nostamatta (kumpare); suurempi
// alitus on rakenne (esim. aineistosta puuttuva risteävä silta), jota tie ei nouse.
const UNDERCUT = 1.5;
// m: kaista nostetaan enintään näin paljon kaistojen keskikohdan profiilia ylemmäs, jos maastomalli on
// kaistan kohdalla korkeammalla (keskikaiteen tai luiskan reuna, jonka korkeusmallin tarkkuus levittää kaistalle).
const LANE_LIFT = 0.8;
// m: edeltäjästä ja seuraajasta mukana sovituksessa (pääväylä: leveän eritasoliittymän alla kansi jatkuu
// ~100 m; kadut ovat enimmäkseen maanpinnassa, joten niille riittää lyhyempi).
const CONTEXT = 300, CONTEXT_STREET = 60;
const HEIGHT_RECHECK_STREET = 20000; // ms: katujen korkeudet lasketaan uudelleen harvemmin
// Liitokset: solmun ajoratojen päät, jotka ovat näin lähellä (m) toisiaan, tukevat samaa solmun korkeutta;
// päät taipuvat solmun korkeuteen enintään tällä kaltevuudella, rampin pituus rajattuna (m).
const JOIN_TOL = 0.6, JOIN_GRADE = 0.08, JOIN_MIN = 15, JOIN_MAX = 120;
// ms: sillan tai sen lähellä olevan ajoradan ensimmäinen profiili odottaa siltojen aineistoa (3D-siltojen
// kannet, nostettujen kohtien maa) enintään näin kauan, jottei autoja piirretä ensin väärälle korkeudelle.
const HOLD = 3000;
// Näytetty profiili lähestyy uutta (uudelleen laskettu, esim. tarkempi maastomalli latautui) aikavakiolla
// SHOW_TAU (s), enintään nopeudella SHOW_RATE (m/s), joten muutos ei näy hyppynä.
const SHOW_TAU = 0.4, SHOW_RATE = 3;
// Auton pystyliike: korkeus seuraa tietä jousena (ominaistaajuus rad/s), jonka kiihtyvyys on rajattu
// (m/s², maaston korostus mukana), joten profiilin muutos tai liitos ei näy hyppynä. Tätä suurempi ero
// (m) on aineiston korjaus (esim. siltaruutu latautui), ja auto siirretään heti, jottei se leiju.
const VERTICAL_OMEGA = 6, VERTICAL_ACC = 1.5, VERTICAL_SNAP = 10;
const VERTICAL_SINK = 0.1; // m: auto ei jää tätä enempää tien alle (profiili nousee tai ajoratojen liitos)
const LIFT = 0.15; // m maanpinnan yläpuolella (kuten transit.js)
const MODEL_EVERY = 60000; // ms: liikennemäärät ja nopeudet lasketaan uudelleen (LAM mittaa 1–5 min välein)
const FRESH = 15 * 60000; // ms: tätä vanhempaa mittausta ei käytetä
const NEAR = 3000; // m: ajoradan määrää ja nopeutta ohjaavat näin lähellä samaan suuntaan mittaavat pisteet
const ROUTE_AHEAD = 1500; // m: reitti valitaan näin pitkälle eteenpäin (liittymää varten vaihdetaan kaistaa ajoissa)
const LOOK = 250; // m: edellä ajava haetaan näin kaukaa
const ZIP = 120; // m: samalle kaistalle liittyvät vuorottelevat näin kaukaa liittymästä
const LC_TIME = 3.5; // s: kaistanvaihdon kesto
const LC_CHECK = 1.0; // s: kaistanvaihtoa harkitaan näin usein
const LC_COOLDOWN = 5; // s: vaihdon jälkeen ei vapaaehtoista vaihtoa
// Liikennevalot: saman liittymän valot (enintään SIGNAL_GROUP m toisistaan) ovat yhteisessä kierrossa,
// jossa kaksi pääsuuntaa vuorottelevat. Vihreä jaetaan liikennemäärien mukaan (splitSignals): vaiheet
// saavat aikaa kriittisten kaistojen kuormituksen suhteessa, vähintään MIN_GREEN s, ja kierron pituus on
// Websterin mukainen (vaihtoihin kuluva aika ja kuormitus suhteessa kyllästysvirtaan SATURATION
// ajon./h kaistaa kohden), CYCLE_MIN–CYCLE_MAX s. Vihreän jälkeen on YELLOW s keltaista ja ALL_RED s
// kaikille punaista. Risteysalueen läpi vasemmalle kääntyvillä (erillisten ajoratojen risteys) on oma
// vihreä, kun vastaantulevilla on punainen, jos heitä on vähintään LEFT_FLOW ajon./h kaistaa kohden
// (vähintään MIN_LEFT s): pääsuunnan toinen ajosuunta kääntyy vaiheen alussa (oma suoraan ajava liikenne
// jo vihreällä) ja toinen lopussa (oma vielä vihreällä). Muuten he kääntyvät vihreällä, kun
// vastaantulevien väli riittää. Jako muuttuu enintään SPLIT_STEP s ja kierto CYCLE_STEP s päivityksessä,
// ja uusi jako otetaan käyttöön kierron alussa. Ilman sivusuunnan valoja (esim. pelkkä suojatie)
// pääsuunnalla on CYCLE s:n kierrosta vihreää 65 %.
const CYCLE = 90, CYCLE_MIN = 60, CYCLE_MAX = 120, SATURATION = 1800, CYCLE_STEP = 10;
const SIGNAL_GROUP = 60, YELLOW = 3, ALL_RED = 1.5, MIN_GREEN = 10, MIN_LEFT = 5, LEFT_FLOW = 10, SPLIT_STEP = 5;
// Risteysalue alkaa valosta, joka on enintään AREA m ennen ajoradan loppua, ja jatkuu alle INNER m:n
// ajoratoja pitkin (enintään AREA_LINKS ajorataa) uloskäynnille. Alueelle ajetaan vain, kun sen jälkeen
// on tilaa (roomAhead: uloskäynnillä liikenne virtaa, eli ensimmäinen ajaa yli ROOM_FLOW m/s
// jarruttamatta, tai jonossa on tilaa), joten autot eivät jää seisomaan risteykseen.
const AREA = 40, INNER = 25, AREA_LINKS = 4, ROOM_FLOW = 5;
// Tasoristeys: risteykseen ajava varaa sen omalle suuntaryhmälleen (JUNCTION_SIZE + auton pituus
// ajoaikana); väistävä odottaa, kunnes etuajo-oikeutetun tulijan saapumiseen on vähintään YIELD_GAP s.
// Kauemmin kuin FAIR_WAIT (väistävä FAIR_WAIT_YIELD) odottanut ryhmä pääsee seuraavaksi, jottei tasainen
// virta yhdestä suunnasta pysäytä toista loputtomiin.
const JUNCTION_SIZE = 10, YIELD_GAP = 3.5, APPROACH = 45, STOP_BACK = 2, FAIR_WAIT = 12, FAIR_WAIT_YIELD = 25;
// Kadun ennakko, jos Espoon liikennemäärää ei ole (ajon./vrk suuntaan): pää- ja kokoojakatu, muu
// katu, asuntokatu. Kaduilla autoja tulee ja lähtee varrelta (pihat, pysäköinti), joten niiden
// liittymissä määrän ei tarvitse säilyä.
const STREET_DAILY = { 2: 4000, 3: 1200, 4: 250 };
// ajon./h kaistaa kohden luokittain; kaduilla valo- ja tasoristeykset rajaavat läpäisyä
const CAPACITY = [2100, 1900, 900, 700, 500];
// s: näin kauan seissyt auto poistuu (kääntyy pihaan tai pysäköi); jono ei voi jäädä pysyvästi lukkoon,
// vaikka kysyntä ylittäisi risteysten läpäisyn (vrt. liikennesimulaattorien teleportti). Valojonossa
// odotetaan enintään kaksi pisintä kiertoa.
const STUCK_LIMIT = 240;
const FREE_STREET = 0.95; // kadun keskinopeus rajoitukseen nähden
const A_LAT = 2.2; // m/s²: kaarteen sivukiihtyvyys, josta rampin nopeus
const FREE = 1.03; // vapaan liikenteen keskinopeus nopeusrajoitukseen nähden
// Liittymässä ajoradalta toiselle ajetaan piirrossa kaarta (turnOf), joka alkaa ennen solmua ja päättyy sen
// jälkeen: kaaren säde on suorakulmaisessa käännöksessä TURN_R (pääväylät ja rampit, kadut) ja loivassa
// suurempi (kääntökulmaan kääntäen verrannollinen; loiva mutka solmussa ei ole risteyksen käännös), ja
// matkaa lisää kaistojen sivusiirto (OSM:n rampit alkavat pääväylän keskilinjalta: kolminkertainen matka
// siirtymään nähden), enintään TURN_MAX m ja 45 % ajoradan pituudesta. Yli TURN_MIN rad kääntyvä hidastaa
// kaaren huippuun asti sivukiihtyvyyden TURN_ACC mukaiseen nopeuteen. Kaari taulukoidaan TURN_PTS osaan. Lyhyiden (alle TURN_SHORT m) ajoratojen, kuten
// erillisten ajoratojen risteyksen välikaistojen, yli kaari jatkuu edelliseltä pitkältä ajoradalta
// seuraavalle, jos se poikkeaa kaistojen kautta kulkevasta ajolinjasta enintään TURN_DEV m (esim.
// liikenneympyrässä kaari oikaisisi keskustan yli, joten siellä käännökset tehdään solmuittain).
const TURN_R = [30, 30, 9, 9, 9], TURN_MAX = 15, TURN_MIN = 0.25, TURN_PTS = 12, TURN_SHORT = 15, TURN_DEV = 2.5, TURN_ACC = 3;
const MAX_CARS = 4000;
// Bussit nopeusmittareina. Bussin vapaa nopeus on rajoitus, enintään BUS_VMAX, ja kaarteissa
// BUS_A_LAT:n mukainen; tätä vähintään BUS_FREE-osuudella ajava bussi on vapaassa liikenteessä.
// Pysäkin ympäriltä ei mitata jarrutus- ja kiihdytysmatkalta (BUS_BRAKE, BUS_ACCEL), valojen
// ympäriltä BUS_SIGNAL (ennen, jälkeen) eikä kadun liittymästä BUS_JUNCTION, eikä jyrkemmin kuin
// BUS_ACC kiihdyttävää tai jarruttavaa, ovet auki seisovaa tai BUS_STAND s seissyttä (tauko).
// Havainto ohjaa ajoradan suorinta jatketta kumpaankin suuntaan BUS_SPREAD-matkalle (luokittain),
// ja sen paino vähenee e-kertaisesti BUS_MEMORY sekunnissa. Bussien osuus nopeudesta on w / (w +
// BUS_HALF), kun w on havaintojen paino (noin sekuntia, enintään BUS_CAP), LAM-pisteen omalla
// ajoradallaan LAM_WEIGHT ja kadun oletuksen (vapaa liikenne) STREET_WEIGHT.
const BUS_EVERY = 1000; // ms: uudet bussien sijainnit käsitellään näin usein
const BUS_VMAX = 85 / 3.6, BUS_FREE = 0.85, BUS_A_LAT = 1.5;
const BUS_BRAKE = 1.2, BUS_ACCEL = 0.8, BUS_SIGNAL = [80, 60], BUS_JUNCTION = 25;
const BUS_ACC = 0.5, BUS_STAND = 45, BUS_TURN = 25;
const BUS_SPREAD = [500, 400, 200, 150, 120], BUS_MEMORY = 300, BUS_HALF = 6, BUS_CAP = 20, LAM_WEIGHT = 2, STREET_WEIGHT = 0.3;

// Ajoneuvot: pituus (m), kiihtyvyys ja mukava jarrutus (m/s²), aikaväli edellä ajavaan (s),
// pienin väli (m) ja suurin nopeus (m/s; kuorma-autot 80 km/h). Osuudet tulevat LAM-pisteiden luokista.
// Henkilöautojen jono purkautuu valoista noin 1,9 s:n välein (kyllästysvirta noin 1 900 ajon./h).
const TYPES = [
  { name: "Henkilöauto", len: [4.2, 4.9], a: 2.0, b: 2.5, T: [0.9, 1.4], s0: 2.0, vmax: 40 },
  { name: "Pakettiauto", len: [5.3, 5.3], a: 1.6, b: 2.3, T: [1.1, 1.5], s0: 2.0, vmax: 34 },
  { name: "Kuorma-auto", len: [9.5, 9.5], a: 0.8, b: 2.0, T: [1.6, 2.0], s0: 2.5, vmax: 23 },
  { name: "Rekka", len: [16.5, 16.5], a: 0.6, b: 2.0, T: [1.8, 2.2], s0: 3.0, vmax: 23 },
];
const DEFAULT_SHARES = [80, 30, 30]; // promillea: pakettiautot, kuorma-autot, rekat, jos pisteen tietoja ei ole

const D2R = Math.PI / 180;
const ORIGIN_LON = 24.7, ORIGIN_LAT = 60.2, M_LON = 55462, M_LAT = 111415; // kuten transit.js
const lonOf = (x) => ORIGIN_LON + x / M_LON;
const latOf = (y) => ORIGIN_LAT + y / M_LAT;
const mercX = (lon) => (lon + 180) / 360;
const mercY = (lat) => (1 - Math.log(Math.tan(Math.PI / 4 + (lat * D2R) / 2)) / Math.PI) / 2;
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const smooth = (t) => t * t * (3 - 2 * t);
const rand = (a, b) => a + Math.random() * (b - a);

// ------------------------------------------------------------ aika

// Suomen aika ja päivätyyppi (0 ma–to, 1 pe, 2 la, 3 su tai pyhä), kuten build_data.py:n fi_daytype.
const clock = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Europe/Helsinki", year: "numeric", month: "numeric", day: "numeric", hour: "numeric", minute: "numeric",
  weekday: "short", hourCycle: "h23",
});
const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

function easter(y) {
  const a = y % 19, b = Math.floor(y / 100), c = y % 100, d = Math.floor(b / 4), e = b % 4, f = Math.floor((b + 8) / 25);
  const g = Math.floor((b - f + 1) / 3), h = (19 * a + b - d - g + 15) % 30, i = Math.floor(c / 4), k = c % 4;
  const l = (32 + 2 * e + 2 * i - h - k) % 7, m = Math.floor((a + 11 * h + 22 * l) / 451);
  return Date.UTC(y, Math.floor((h + l - 7 * m + 114) / 31) - 1, ((h + l - 7 * m + 114) % 31) + 1);
}

function localTime(ms) {
  const p = Object.fromEntries(clock.formatToParts(ms).map((x) => [x.type, x.value]));
  const y = +p.year, m = +p.month, d = +p.day, wd = WEEKDAYS.indexOf(p.weekday), day = Date.UTC(y, m - 1, d);
  const e = easter(y), DAY = 86400000;
  const holiday = [e - 2 * DAY, e + DAY, e + 39 * DAY].includes(day)
    || ["1.1", "6.1", "1.5", "6.12", "24.12", "25.12", "26.12"].includes(`${d}.${m}`)
    || (m === 6 && ((wd === 4 && d >= 19 && d <= 25) || (wd === 5 && d >= 20 && d <= 26))) // juhannusaatto ja -päivä
    || (wd === 5 && ((m === 10 && d === 31) || (m === 11 && d <= 6))); // pyhäinpäivä
  const type = holiday || wd === 6 ? 3 : wd === 4 ? 1 : wd === 5 ? 2 : 0;
  return { type, minutes: +p.hour * 60 + +p.minute, text: `${p.hour}.${p.minute.padStart(2, "0")}` };
}

const DAY_NAMES = ["ma–to", "pe", "la", "su"];

// Tavallinen määrä (ajon./h) vartin profiilista: jakso k kuvaa aikaa k · 15 + 7,5 min.
function profileAt(arr, minutes) {
  const f = (((minutes - 7.5) / 15) % 96 + 96) % 96, i = Math.floor(f), j = (i + 1) % 96, u = f - i;
  return arr[i] * (1 - u) + arr[j] * u;
}

// ------------------------------------------------------------ verkko

let links = [], nodeOpen = null, nodeIn = null, nodeOut = null, stationDirs = [], signalGroups = [];
// Solmujen ajoradat ja korkeudet (joinNode; NaN, jos yhdenkään ajoradan profiilia ei ole) ja maaston
// korostus, jolla ne on laskettu. waiting: lataamaton siltojen aineisto lasketun ajoradan kohdalla
// (computeHeights), settling: ajoradat, joiden näytetty profiili lähestyy uutta (settleProfiles).
let nodeLinks = [], nodeZ = null, joinExag = 1;
const waiting = new Set(), settling = new Set();

function loadNetwork(d) {
  links = d.tiet.map((row, i) => {
    const [kind, lanes, o0, w, limit, flags, name, a, b, ...xy] = row;
    const n = xy.length / 2, x = new Float64Array(n), y = new Float64Array(n), s = new Float64Array(n);
    let px = 0, py = 0;
    for (let j = 0; j < n; j++) {
      px += xy[2 * j]; py += xy[2 * j + 1];
      x[j] = px / 10; y[j] = py / 10;
      s[j] = j ? s[j - 1] + Math.hypot(x[j] - x[j - 1], y[j] - y[j - 1]) : 0;
    }
    // Pisteiden normaalit (oikealle) viisteellä kuten roads.js, jotta kaista jatkuu taitekohdan yli.
    const nx = new Float32Array(n), ny = new Float32Array(n);
    const seg = (j) => {
      const dx = x[j + 1] - x[j], dy = y[j + 1] - y[j], l = Math.hypot(dx, dy) || 1;
      return [dy / l, -dx / l];
    };
    for (let j = 0; j < n; j++) {
      const n1 = seg(Math.max(0, j - 1)), n2 = seg(Math.min(n - 2, j));
      const sx = n1[0] + n2[0], sy = n1[1] + n2[1], l = Math.hypot(sx, sy) || 1, k = 1 / Math.max(0.5, (sx * n2[0] + sy * n2[1]) / l);
      nx[j] = (sx / l) * k; ny[j] = (sy / l) * k;
    }
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (let j = 0; j < n; j++) { x0 = Math.min(x0, x[j]); x1 = Math.max(x1, x[j]); y0 = Math.min(y0, y[j]); y1 = Math.max(y1, y[j]); }
    const len = Math.max(0.5, s[n - 1]);
    const L = {
      i, kind, lanes, o0: o0 / 10, w: w / 10, limit, vmax: limit / 3.6, bridge: !!(flags & 1), tunnel: !!(flags & 2),
      roundabout: !!(flags & 4), kavl: null, heavy: null, junction: null, creditLocal: Math.random(),
      name: name >= 0 ? d.nimet[name] : null, a, b, x, y, s, nx, ny, n, len, box: [x0, y0, x1, y1],
      next: [], prev: [], nextMap: new Map(), turns: null, dead: false, deadBox: null, deadLots: null, signals: [], zip: null, area: false, areaOf: null, lots: null, pair: null,
      cars: Array.from({ length: lanes }, () => []), target: null, fit: null, laneZ: null, lift: null, liftEnds: null, heightAt: 0, retryAt: 0,
      shown: null, shownLift: null, wait: null, partial: false, holdAt: 0,
      flow: 0, typical: 0, ratio: 1, speed: (limit / 3.6) * FREE, near: [], dirTo: null,
      inflow: 0, feedLanes: null, credit: Math.random(), lamV: null, lamW: 0,
      busLane: !!(flags & 8), blind: null, ahead: null, behind: null, busW: 0, busR: 0, busAt: 0,
    };
    L.vcurve = curveLimits(L);
    return L;
  });
  d.jatkot.forEach((list, i) => {
    for (const [j, map] of list) {
      links[i].next.push(links[j]);
      links[i].nextMap.set(links[j], map);
      links[j].prev.push(links[i]);
    }
  });
  // Vetoketju: kaista, jolle liittyy kaistoja useammalta tulevalta ajoradalta.
  for (const L of links) {
    for (const P of L.prev) {
      P.nextMap.get(L).forEach((j, lane) => {
        if (j < 0) return;
        L.zip ??= Array.from({ length: L.lanes }, () => []);
        L.zip[j].push([P, lane]);
      });
    }
    if (L.zip) L.zip = L.zip.map((f) => (new Set(f.map(([P]) => P)).size > 1 ? f : null));
  }
  for (const [i, kavl, , , raskas] of d.maarat ?? []) Object.assign(links[i], { kavl, heavy: raskas });
  // Liittymä on avoin (liikennettä voi tulla tai lähteä), jos siihen liittyy muita ajoteitä, verkko
  // päättyy siihen tai siihen liittyy muu kuin pää- tai kokoojakatu (paikallinen liikenne).
  nodeOpen = Uint8Array.from(d.solmut);
  for (const L of links) if (L.kind >= 3) nodeOpen[L.a] = nodeOpen[L.b] = 1;
  nodeLinks = Array.from({ length: d.solmut.length }, () => []);
  for (const L of links) {
    nodeLinks[L.a].push(L);
    if (L.b !== L.a) nodeLinks[L.b].push(L);
  }
  nodeZ = new Float64Array(d.solmut.length).fill(NaN);
  // Valot: saman liittymän valot ovat samassa kierrossa (OSM:ssä tulosuunnilla on usein omat
  // valosolmunsa; enintään SIGNAL_GROUP m toisistaan olevat ovat samaa liittymää). Tulosuunnat jaetaan
  // kahteen pääsuuntaan: vahvimman tulosuunnan (kaistat × kapasiteetti) kanssa yhden- tai vastakkais-
  // suuntaiset (0) ja muut (1). Vihreä jaetaan liikennemäärien mukaan (splitSignals); valoryhmässä,
  // jossa sivusuunnalla ei ole valoja (esim. pelkkä suojatie), pääsuunnalla on vihreää 65 %.
  // Tolppien siirto keskilinjasta oikealle (m) on aineistossa (ajoradan reunan ulkopuolella); null, jos
  // reunaa ei löytynyt (oikea) tai vasemmalla ei ole koroketta.
  const sigs = d.valot.map(([i, s, id, right = null, left = null]) => {
    const L = links[i], sig = {
      L, s: s / 10, axis: 0, side: 0, group: null, moves: [], lefts: new Set(), hold: 0,
      right: right == null ? null : right / 10, left: left == null ? null : left / 10,
    };
    L.signals.push(sig);
    return { L, sig, id, p: posOn(L, s / 10, 0, [0, 0]), t: tangentAt(L, s / 10) };
  });
  const top = sigs.map((_, k) => k), group = (k) => (top[k] === k ? k : (top[k] = group(top[k])));
  for (let a = 0; a < sigs.length; a++) {
    for (let b = a + 1; b < sigs.length; b++) {
      if (Math.hypot(sigs[a].p[0] - sigs[b].p[0], sigs[a].p[1] - sigs[b].p[1]) < SIGNAL_GROUP) top[group(a)] = group(b);
    }
  }
  const groups = new Map();
  sigs.forEach((g, k) => (groups.get(group(k)) ?? groups.set(group(k), []).get(group(k))).push(g));
  signalGroups = [];
  for (const list of groups.values()) {
    const cap = (g) => g.L.lanes * CAPACITY[g.L.kind], main = list.reduce((a, g) => (cap(g) > cap(a) ? g : a));
    // Kierron alku (s) vaihtelee liittymittäin; uusi jako (next) otetaan käyttöön hetkellä switchAt.
    const G = {
      sigs: list.map((g) => g.sig), start: -((Math.min(...list.map((g) => g.id)) * 7919) % CYCLE), cycle: CYCLE,
      green: null, win: null, next: null, nextCycle: CYCLE, switchAt: 0, single: false,
    };
    // Ajosuunta pääsuunnan sisällä: vahvimman tulosuunnan kanssa samaan (0) tai vastakkaiseen (1)
    // suuntaan; sivusuunnalla vertailusuunta on 90° vasemmalle.
    for (const g of list) {
      const dot = g.t[0] * main.t[0] + g.t[1] * main.t[1];
      g.sig.axis = Math.abs(dot) > 0.7 ? 0 : 1;
      g.sig.side = (g.sig.axis ? g.t[1] * main.t[0] - g.t[0] * main.t[1] : dot) > 0 ? 0 : 1;
      g.sig.group = G;
    }
    signalGroups.push(G);
  }
  for (const G of signalGroups) for (const sig of G.sigs) signalMoves(sig);
  // Saman valoryhmän risteysalueen sisällä oleva valo (OSM:ssä suunnaton valosolmu risteyksen
  // jälkeen, esim. toisen suunnan pysäytysviiva) ei koske alueelle jo tulleita: se poistetaan.
  for (const G of signalGroups) {
    G.sigs = G.sigs.filter((sig) => {
      if (!sig.L.areaOf?.has(G)) return true;
      sig.L.signals.splice(sig.L.signals.indexOf(sig), 1);
      return false;
    });
  }
  signalGroups = signalGroups.filter((G) => G.sigs.length);
  for (const G of signalGroups) G.single = !G.sigs.some((sig) => sig.axis === 1);
  buildJunctions();
  for (const G of signalGroups) {
    for (const sig of G.sigs) protectLefts(sig);
    const ph = signalPhases(signalLoad(G));
    G.win = signalWindows(G, fit(ph.want, ph.mins, CYCLE - ph.lost));
  }
  // Haarautumattomat ketjut (solmussa yksi tulija ja yksi lähtijä): ketjun ajoradoilla on sama määrä,
  // joten ennakko painotetaan kerran ketjua kohden (OSM pilkkoo tien esim. siltojen kohdalta).
  const root = links.map((L) => L.i), find = (i) => (root[i] === i ? i : (root[i] = find(root[i])));
  const ins = new Map(), outs = new Map();
  for (const L of links) {
    ins.set(L.b, (ins.get(L.b) ?? 0) + 1);
    outs.set(L.a, (outs.get(L.a) ?? 0) + 1);
  }
  for (const L of links) {
    if (L.next.length === 1 && !nodeOpen[L.b] && ins.get(L.b) === 1 && outs.get(L.b) === 1) root[find(L.i)] = find(L.next[0].i);
  }
  const size = new Map();
  for (const L of links) size.set(find(L.i), (size.get(find(L.i)) ?? 0) + 1);
  for (const L of links) L.chain = size.get(find(L.i));
  // Kapasiteetti (ajon./h): mittaamattoman ajoradan määrä rajataan tähän (solveFlows).
  for (const L of links) L.capacity = L.lanes * CAPACITY[L.kind];

  stationDirs = [];
  for (const st of d.asemat) {
    st.suunnat.forEach((sd, k) => {
      if (!sd) return;
      const L = links[sd.tie], s = sd.s / 10, [px, py] = posOn(L, s, 0, [0, 0]), t = tangentAt(L, s);
      stationDirs.push({
        id: st.id, name: st.nimi, dir: k, link: L, s, x: px, y: py, tx: t[0], ty: t[1], town: sd.kunta,
        free: sd.vapaa ? sd.vapaa / 3.6 : L.vmax * FREE, maara: sd.maara, nopeus: sd.nopeus, luokat: sd.luokat,
        typical: 0, measured: null, measuredAt: 0, ratio: null, vratio: null,
      });
    });
  }
  // Pääväylää ohjaavat lähimmät samaan suuntaan mittaavat pisteet (painona etäisyys ja suuntien
  // yhtenevyys), katua lähimmät pisteet suunnasta riippumatta (alueen liikenteen vaihtelu).
  for (const L of links) {
    const m = Math.floor(L.n / 2), [tx, ty] = tangentAt(L, L.len / 2), cx = L.x[m], cy = L.y[m];
    for (const sd of stationDirs) {
      const dist = Math.hypot(sd.x - cx, sd.y - cy), align = L.kind >= 2 ? 1 : tx * sd.tx + ty * sd.ty;
      if (dist > NEAR * 2 || align < 0.5) continue;
      L.near.push([sd, align * align * Math.exp(-dist / (NEAR / 1.5)), dist]);
    }
    L.near.sort((p, q) => q[1] - p[1]);
    L.near.length = Math.min(L.near.length, 4);
    const own = L.near.find(([sd]) => sd.link === L);
    L.dirTo = (own ?? L.near[0])?.[0].town ?? null;
  }
  busSetup(d.pysakit ?? []);
  // Pysäköintialueet: ruudut [x, y, suunta (rad, pohjoisesta myötäpäivään)] ja kytkennät ajoratoihin
  // (L.lots: [[matka alusta, alue]] matkan mukaan). Umpikujassa käännytään vastakkaiselle ajoradalle (pair).
  const park = d.pysakointi ?? { alueet: [], kytkennat: [] };
  lots = park.alueet.map((row) => {
    const n = row.length / 3, slots = new Float64Array(3 * n);
    for (let k = 0, x = 0, y = 0; k < n; k++) {
      x += row[3 * k];
      y += row[3 * k + 1];
      slots[3 * k] = x / 10;
      slots[3 * k + 1] = y / 10;
      slots[3 * k + 2] = row[3 * k + 2] * D2R;
    }
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (let k = 0; k < n; k++) {
      x0 = Math.min(x0, slots[3 * k]); x1 = Math.max(x1, slots[3 * k]);
      y0 = Math.min(y0, slots[3 * k + 1]); y1 = Math.max(y1, slots[3 * k + 1]);
    }
    // demAt: hetki, jolloin alueen maastomalli viimeksi tarkentui (pysäköityjen korkeudet uudelleen).
    return { slots, cars: new Array(n).fill(null), joins: [], filled: false, box: [x0 - 3, y0 - 3, x1 + 3, y1 + 3], demAt: 0 };
  });
  for (const [i, s, a] of park.kytkennat) {
    (links[i].lots ??= []).push([s / 10, lots[a]]);
    lots[a].joins.push([links[i], s / 10]);
  }
  const ends = new Map(links.map((L) => [`${L.a},${L.b}`, L]));
  for (const L of links) {
    L.lots?.sort((p, q) => p[0] - q[0]);
    L.pair = ends.get(`${L.b},${L.a}`) ?? null;
  }
  // Umpikuja: ajoradalta pääsee eteenpäin vain umpikujiin kääntymättä takaisin vastakkaiselle ajoradalle
  // (myös verkon reuna).
  for (const L of links) L.dead = !L.next.some((N) => N !== L.pair);
  for (let changed = true; changed; ) {
    changed = false;
    for (const L of links) {
      if (!L.dead && L.next.every((N) => N === L.pair || N.dead)) {
        L.dead = true;
        changed = true;
      }
    }
  }
  // Umpikujahaaran ulottuvuus (deadBox) ja pysäköintialueet (deadLots, myös paluusuunnan ajoradoilta):
  // ajoradat, joille siitä pääsee (verkon reunalla haara voi jatkua näkyvän alueen ulkopuolelle, jossa
  // auto poistuu).
  const branch = (L) => {
    if (!L.deadBox) {
      L.deadBox = L.box.slice();
      L.deadLots = [...(L.lots ?? []), ...(L.pair?.lots ?? [])].map(([, lot]) => lot);
      for (const N of L.next) {
        if (N === L.pair || !N.dead) continue;
        const b = branch(N);
        L.deadBox = [Math.min(L.deadBox[0], b[0]), Math.min(L.deadBox[1], b[1]), Math.max(L.deadBox[2], b[2]), Math.max(L.deadBox[3], b[3])];
        for (const lot of N.deadLots) if (!L.deadLots.includes(lot)) L.deadLots.push(lot);
      }
    }
    return L.deadBox;
  };
  for (const L of links) if (L.dead) branch(L);
}

// Bussien mittauksia varten: ajoradan suorin jatke kumpaankin suuntaan (enintään BUS_TURN asteen
// käännös) ja alueet, joilla bussin nopeus ei kerro muusta liikenteestä: pysäkki jarrutus- ja
// kiihdytysmatkoineen, liikennevalot, kadun liittymät (vähintään kolme suuntaa) ja liikenneympyrät.
// Ajoradan pään yli alue jatkuu kaikille edeltäjille tai seuraajille.
function busSetup(stops) {
  const turn = Math.cos(BUS_TURN * D2R);
  for (const L of links) {
    const [tx, ty] = tangentAt(L, L.len);
    let best = turn;
    for (const N of L.next) {
      const [nx, ny] = tangentAt(N, 0), c = tx * nx + ty * ny;
      if (c > best) { best = c; L.ahead = N; }
    }
    const [nx, ny] = tangentAt(L, 0);
    best = turn;
    for (const B of L.prev) {
      const [bx, by] = tangentAt(B, B.len), c = bx * nx + by * ny;
      if (c > best) { best = c; L.behind = B; }
    }
  }
  const blind = (L, s0, s1, depth = 0) => {
    if (s0 < 0 && depth < 4) for (const B of L.prev) blind(B, B.len + s0, B.len, depth + 1);
    if (s1 > L.len && depth < 4) for (const N of L.next) blind(N, 0, s1 - L.len, depth + 1);
    const a = Math.max(0, s0), b = Math.min(L.len, s1);
    if (b > a) (L.blind ??= []).push([a, b]);
  };
  for (const [i, s] of stops) {
    const L = links[i], v = Math.min(L.vmax, BUS_VMAX);
    blind(L, s / 10 - (v * v) / (2 * BUS_BRAKE) - 15, s / 10 + (v * v) / (2 * BUS_ACCEL) + 20);
  }
  const arms = new Map(), street = new Set();
  const arm = (a, b) => (arms.get(a) ?? arms.set(a, new Set()).get(a)).add(b);
  for (const L of links) {
    arm(L.a, L.b);
    arm(L.b, L.a);
    if (L.kind >= 2) { street.add(L.a); street.add(L.b); }
  }
  for (const L of links) {
    for (const sig of L.signals) blind(L, sig.s - BUS_SIGNAL[0], sig.s + BUS_SIGNAL[1]);
    if (street.has(L.b) && arms.get(L.b).size >= 3) blind(L, L.len - BUS_JUNCTION, L.len + BUS_JUNCTION);
    if (L.roundabout) blind(L, -BUS_JUNCTION, L.len + BUS_JUNCTION);
  }
  for (const L of links) {
    if (!L.blind) continue;
    L.blind.sort((p, q) => p[0] - q[0]);
    const merged = [L.blind[0]];
    for (const [a, b] of L.blind.slice(1)) {
      const last = merged[merged.length - 1];
      if (a <= last[1]) last[1] = Math.max(last[1], b);
      else merged.push([a, b]);
    }
    L.blind = merged;
  }
}

// ------------------------------------------------------------ liikennevalot

// Valon tulosuunnan suunnat risteysalueen läpi: reitti uloskäynnille (kullakin askeleella myös
// vaihtoehdot, joiden määrien suhteessa reitti valitaan; U-käännökset eivät ole vaihtoehtoja, kuten
// extendRoute), sitä käyttävät tulosuunnan kaistat (kuten autojen kaistanvalinta, validChain) ja
// kääntyykö se alueen läpi vasemmalle (yli 45°; oma vaihe ratkaistaan protectLefts). Alueen ajoradat
// merkitään (L.area).
function signalMoves(sig) {
  const L = sig.L, area = L.len - sig.s < AREA, [ax, ay] = tangentAt(L, sig.s);
  const back = (N) => {
    const [nx, ny] = tangentAt(N, Math.min(N.len, 10));
    return ax * nx + ay * ny < -0.8;
  };
  const walk = (A, steps) => {
    const cands = A.next.filter((N) => A.nextMap.get(N).some((j) => j >= 0) && !back(N));
    for (const N of cands) {
      const path = [...steps, [N, cands]];
      if (area && N.len < INNER && path.length < AREA_LINKS && N.next.length) {
        N.area = true;
        (N.areaOf ??= new Set()).add(sig.group);
        walk(N, path);
        continue;
      }
      const [ex, ey] = tangentAt(N, Math.min(N.len, 5)), turn = Math.atan2(ax * ey - ay * ex, ax * ex + ay * ey);
      const lanes = validChain([L, ...path.map(([X]) => X)]).flatMap((v, i) => (v ? [i] : []));
      sig.moves.push({ path, lanes, left: path.length > 1 && turn > Math.PI / 4 });
    }
  };
  walk(L, []);
}

// Risteysalueen läpi vasemmalle kääntyvä tarvitsee oman vaiheen, jos se kohtaa alueen liittymässä
// (valon ajoradan tai alueen ajoradan lopussa) vastaantulevat: saman valoryhmän ja pääsuunnan toisen
// ajosuunnan valon ajoradalta tai sen jälkeisiltä alueen ajoradoilta tulevat. Muut suunnat ajavat
// pääsuunnan vihreällä (yksittäisen solmun risteyksessä vastaantulevat ovat samassa suuntaryhmässä).
function protectLefts(sig) {
  const opposing = (Y) => {
    const seen = new Set(), stack = [[Y, 0]];
    while (stack.length) {
      const [X, k] = stack.pop();
      if (seen.has(X)) continue;
      seen.add(X);
      if (X.signals.some((g) => g.group === sig.group && g.axis === sig.axis && g.side !== sig.side)) return true;
      if (X.area && k < AREA_LINKS) for (const P of X.prev) stack.push([P, k + 1]);
    }
    return false;
  };
  for (const m of sig.moves) {
    if (!m.left) continue;
    let A = sig.L, meet = false;
    for (const [N] of m.path) {
      const J = A.junction, g = J?.group.get(A);
      if (J) for (const [Y, gy] of J.group) if (gy !== g && opposing(Y)) meet = true;
      A = N;
    }
    m.left = meet;
    if (meet) sig.lefts.add(m.path[m.path.length - 1][0]);
  }
}

// Jako painojen want suhteessa niin, että kukin saa vähintään miniminsä ja summa on avail.
function fit(want, mins, avail) {
  const out = mins.slice(), open = want.map((w, i) => w > 0 || mins[i] > 0);
  for (let iter = 0; iter < want.length; iter++) {
    let rest = avail, sum = 0, n = 0;
    want.forEach((w, i) => { if (open[i]) { sum += w; n++; } else rest -= out[i]; });
    let low = false;
    want.forEach((w, i) => {
      if (!open[i]) return;
      out[i] = sum > 0 ? (rest * w) / sum : rest / n;
      if (out[i] < mins[i]) { out[i] = mins[i]; open[i] = false; low = true; }
    });
    if (!low) break;
  }
  return out;
}

// Vaiheet pääsuunnittain [alun vasemmalle kääntyvät, molemmat ajosuunnat, lopun vasemmalle kääntyvät]:
// kriittisten kaistojen kuormitus (ajon./h), vähimmäisvihreät ja vaihtoihin kuluva aika (s).
// load[akseli][ajosuunta] = [suoraan ja oikealle, risteysalueen läpi vasemmalle] (ajon./h kaistaa
// kohden). Ajosuunta 0 kääntyy alussa (sen suoraan ajavat ovat vihreällä koko alun ja yhteisen vaiheen
// ajan) ja 1 lopussa.
function signalPhases(load) {
  const want = [], mins = [];
  let lost = 0;
  for (const [[t0, l0], [t1, l1]] of load) {
    const lead = l0 >= LEFT_FLOW ? l0 : 0, lag = l1 >= LEFT_FLOW ? l1 : 0;
    want.push(lead, Math.max(t0 - lead, t1 - lag, 0), lag);
    mins.push(lead ? MIN_LEFT : 0, MIN_GREEN, lag ? MIN_LEFT : 0);
    lost += (YELLOW + ALL_RED) * (1 + (lead ? 1 : 0) + (lag ? 1 : 0));
  }
  return { want, mins, lost };
}

// Kierron pituus (Webster): (1,5 · vaihtoihin kuluva aika + 5) / (1 − kuormitusaste).
function cycleFor({ want, mins, lost }) {
  const y = want.reduce((a, q) => a + q, 0) / SATURATION;
  const c = (1.5 * lost + 5) / Math.max(0.05, 1 - y);
  return clamp(c, Math.max(CYCLE_MIN, lost + mins.reduce((a, m) => a + m, 0)), CYCLE_MAX);
}

// Vihreät ajat kierrossa (s, [alku, loppu]) pääsuunnittain ja ajosuunnittain: suoraan ja oikealle (t)
// sekä risteysalueen läpi vasemmalle (l, tai null, jos omaa vaihetta ei ole).
function signalWindows(G, green) {
  if (G.single) {
    const w = [[0, 0.65 * CYCLE], [0, 0.65 * CYCLE]];
    return { t: [w, w], l: [[null, null], [null, null]] };
  }
  const t = [], l = [], gap = YELLOW + ALL_RED;
  let at = 0;
  for (const a of [0, 1]) {
    const [lead, both, lag] = green.slice(3 * a, 3 * a + 3);
    const start1 = at + (lead > 0 ? lead + gap : 0), end0 = start1 + both, lag0 = end0 + (lag > 0 ? gap : 0);
    const end1 = lag > 0 ? lag0 + lag : end0;
    t.push([[at, end0], [start1, end1]]);
    l.push([lead > 0 ? [at, at + lead] : null, lag > 0 ? [lag0, end1] : null]);
    at = end1 + gap;
  }
  return { t, l };
}

// Kuormitus kaistoittain: tulosuunnan määrä jaetaan suunnille uloskäyntien määrien suhteessa (kuten
// reitit, extendRoute) ja suunnan kaistoille tasan. Kriittinen kaista on ajosuunnan kuormitetuin.
function signalLoad(G) {
  const load = [[[0, 0], [0, 0]], [[0, 0], [0, 0]]];
  for (const sig of G.sigs) {
    const L = sig.L, through = new Float64Array(L.lanes), left = new Float64Array(L.lanes);
    for (const m of sig.moves) {
      let share = L.flow;
      for (const [N, cands] of m.path) {
        let sum = 0;
        for (const X of cands) sum += Math.max(X.flow, 1);
        share *= Math.max(N.flow, 1) / sum;
      }
      for (const i of m.lanes) (m.left ? left : through)[i] += share / m.lanes.length;
    }
    const q = load[sig.axis][sig.side];
    q[0] = Math.max(q[0], ...through);
    q[1] = Math.max(q[1], ...left);
  }
  return load;
}

// Vihreät ja kierron pituus liikennemäärien mukaan (updateModel). Kierto muuttuu enintään CYCLE_STEP s
// ja kukin vihreä enintään SPLIT_STEP s päivityksessä (edellinen jako kierron pituuden suhteessa), ja uusi
// jako otetaan käyttöön kierron alussa (lightAt); ensimmäinen heti.
function splitSignals(t) {
  for (const G of signalGroups) {
    if (G.single) continue;
    const ph = signalPhases(signalLoad(G)), old = G.green, same = old?.every((g, i) => (g > 0) === (ph.want[i] > 0 || ph.mins[i] > 0));
    const cycle = same ? clamp(cycleFor(ph), G.cycle - CYCLE_STEP, G.cycle + CYCLE_STEP) : cycleFor(ph);
    let green = fit(ph.want, ph.mins, cycle - ph.lost);
    if (same) {
      // Kohti tavoitetta enintään SPLIT_STEP; pidennykset ja lyhennykset tasataan, jotta kierto pysyy.
      const k = (cycle - ph.lost) / old.reduce((a, g) => a + g, 0), prev = old.map((g) => g * k);
      const delta = green.map((g, i) => clamp(g - prev[i], -SPLIT_STEP, SPLIT_STEP));
      const up = delta.reduce((a, x) => a + Math.max(x, 0), 0), down = -delta.reduce((a, x) => a + Math.min(x, 0), 0);
      green = prev.map((g, i) => g + delta[i] * (delta[i] > 0 ? (up > down ? down / up : 1) : (down > up ? up / down : 1)));
    }
    G.green = green;
    const win = signalWindows(G, green);
    if (old) {
      G.next = win;
      G.nextCycle = cycle;
      G.switchAt = G.start + Math.ceil((t - G.start) / G.cycle) * G.cycle;
    } else {
      G.win = win;
      G.cycle = cycle;
    }
  }
}

// Valon tila hetkellä t (s) tulosuunnan autolle: 0 vihreä, 1 keltainen, 2 punainen. left: auto kääntyy
// risteysalueen läpi vasemmalle (oma vaihe, jos sellainen on).
function lightAt(sig, t, left) {
  const G = sig.group;
  if (G.next && t >= G.switchAt) {
    G.win = G.next;
    G.next = null;
    G.start = G.switchAt;
    G.cycle = G.nextCycle;
  }
  if (sig.hold > t) return 2; // bussi seisoo valoissa (updateBusGhosts)
  const [a, b] = (left && G.win.l[sig.axis][sig.side]) || G.win.t[sig.axis][sig.side], f = (t - G.start) % G.cycle;
  return f >= a && f < b ? 0 : f >= b && f < b + YELLOW ? 1 : 2;
}

// Kääntyykö auto valon sig jälkeen risteysalueen läpi vasemmalle; reitti valon ajoradan jälkeen
// alkaa kohdasta r0.
function turnsLeft(c, sig, r0) {
  if (!sig.lefts.size) return false;
  for (let r = r0; r < c.route.length && r < r0 + AREA_LINKS; r++) {
    const N = c.route[r];
    if (sig.lefts.has(N)) return true;
    if (!N.area) return false;
  }
  return false;
}

// Aika (s), jossa auto kulkee matkan d kiihdyttäen nykyisestä nopeudesta (kääntyessä enintään 8 m/s).
function travelTime(c, d) {
  const vt = Math.max(c.v, 8), t1 = (vt - c.v) / c.a, d1 = ((c.v + vt) / 2) * t1;
  return d1 >= d ? (Math.sqrt(c.v * c.v + 2 * c.a * d) - c.v) / c.a : t1 + (d - d1) / vt;
}

// Onko auto risteysalueella: alueen ajoradalla tai valon (enintään AREA m ennen ajoradan loppua)
// jälkeen, tai se on jo päättänyt ajaa valosta (keltaisella).
const insideArea = (o) => o.link.area || o.link.signals.some((g) => o.link.len - g.s < AREA && (o.s > g.s || o.go === g));

// Ehtiikö auto risteysalueen läpi pysähtymättä: reitin liittymissä (valon ajoradan ja alueen
// ajoratojen päissä) muiden suuntaryhmien varaus päättyy ennen kuin auto saapuu, eikä alueella jo
// olevia (edellisen vaiheen viimeiset) ole liittymässä samaan aikaan kuin auto. Alueen
// läpi vasemmalle kääntyvä (all) odottaa myös pysäytysviivan takaa tulevia, joilla on vihreä
// (vastaantulevat vasemmalle kääntyvät väistävät toisiaan vasta liittymissä). d: auton matka valon
// ajoradan A loppuun; reitti A:n jälkeen alkaa kohdasta r0.
function pathClear(c, A, d, r0, t, all) {
  for (let X = A, r = r0; ; ) {
    const J = X.junction;
    if (J) {
      const g = J.group.get(X), reach = travelTime(c, d), clear = travelTime(c, d + c.len + JUNCTION_SIZE) + 1.5;
      for (let h = 0; h < J.res.length; h++) if (h !== g && J.res[h] > simTime + reach) return false;
      for (const [Y, gy] of J.group) {
        if (gy === g) continue;
        const stop = Y.signals.find((sg) => Y.len - sg.s < AREA);
        for (const [Z, extra] of [[Y, 0], ...Y.prev.map((P) => [P, Y.len])]) {
          if (!domain.has(Z)) continue;
          for (const list of Z.cars) {
            for (let i = list.length - 1; i >= 0; i--) {
              const o = list[i], dist = Z.len - o.s + extra;
              if (extra && o.route[0] !== Y) continue;
              if (dist > 250) break;
              if (!insideArea(o)) {
                if (!all) break;
                const ol = stop && turnsLeft(o, stop, extra ? 1 : 0);
                if (ol || (stop && lightAt(stop, t, false) === 2)) break;
              }
              const at = dist / Math.max(o.v, 2);
              if (at < clear && at + (o.len + JUNCTION_SIZE) / Math.max(o.v, 2) > reach) return false;
              break;
            }
          }
        }
      }
    }
    const N = c.route[r];
    if (!N || !N.area || r >= r0 + AREA_LINKS) return true;
    d += N.len;
    X = N;
    r++;
  }
}

// Mahtuuko auto risteysalueen jälkeen: uloskäynnillä liikenne virtaa, tai auto ja sen edellä alueella
// (ajoradan A kohdasta s eteenpäin ja alle INNER m:n ajoradoilla) samaa kaistaa ajavat mahtuvat
// uloskäynnille. Uloskäynnin ensimmäisen auton perän lisäksi tilaa on matka, jonka se vielä etenee
// mukavasti jarruttaen (enintään edellä ajavan taakse). Näin autot eivät jää seisomaan risteykseen,
// eikä risteyksen sisäisistä ajoradoista voi tulla lukkiutuvaa kehää. Reitti A:n jälkeen alkaa
// kohdasta r0.
function roomAhead(c, A, lane, s, r0) {
  let need = c.len + c.s0;
  for (const o of A.cars[lane]) if (o !== c && o.s > s && o.s > c.s) need += o.len + o.s0;
  for (let r = r0; r < c.route.length && r < r0 + AREA_LINKS + 1; r++) {
    const N = c.route[r], j = A.nextMap.get(N)[lane];
    if (j < 0 || !domain.has(N)) return true;
    const list = N.cars[j];
    if (N.len >= INNER) {
      const first = list[0];
      if (!first || (first.v > ROOM_FLOW && first.acc > -1)) return true; // tyhjä tai liikenne virtaa
      let room = first.s - first.len;
      if (first.v > 0.5) {
        const lead = list[1];
        room += Math.min((first.v * first.v) / (2 * first.b), lead ? Math.max(0, lead.s - lead.len - first.s - first.s0) : Infinity);
      }
      return room >= need;
    }
    for (const o of list) need += o.len + o.s0;
    A = N;
    lane = j;
  }
  return true;
}

// Tasoristeykset: solmut, joihin tulee useampi ajorata ja joista ainakin yksi on katu (tai joissa on
// valot). Tulijat jaetaan suuntaryhmiin: valoissa pääsuunnittain (pohjois–etelä ja itä–länsi), muualla
// etuajo-oikeutetut (liikenneympyrän kehä, muuten paras tieluokka) yhteen ryhmään ja muut kukin
// omaansa väistämään. Jos kaikki ovat samaa luokkaa, ryhmät ovat pääsuunnat (kumpi ehtii ensin).
function buildJunctions() {
  const ins = new Map();
  for (const L of links) {
    if (!ins.has(L.b)) ins.set(L.b, []);
    ins.get(L.b).push(L);
  }
  const axis = (L) => {
    const [tx, ty] = tangentAt(L, L.len);
    return Math.abs(tx) > Math.abs(ty) ? 1 : 0;
  };
  for (const list of ins.values()) {
    const signal = list.some((L) => L.area || L.signals.some((sig) => L.len - sig.s < AREA));
    if (list.length < 2 || (!signal && list.every((L) => L.kind <= 1))) continue;
    const J = { group: new Map(), yields: new Set(), major: [], res: null, signal };
    const rank = (L) => (L.roundabout ? -1 : L.kind), best = Math.min(...list.map(rank));
    if (signal || list.every((L) => rank(L) === best)) {
      for (const L of list) J.group.set(L, axis(L));
    } else {
      let g = 1;
      for (const L of list) {
        if (rank(L) === best) {
          J.group.set(L, 0);
          J.major.push(L);
        } else {
          J.group.set(L, g++);
          J.yields.add(L);
        }
      }
    }
    J.res = new Float64Array(Math.max(...J.group.values()) + 1);
    J.waiting = new Float64Array(J.res.length).fill(Infinity);
    for (const L of list) L.junction = J;
  }
}

// Kaarteen nopeus pisteittäin (m/s): suunnan muutos 10 m kummallekin puolelle.
function curveLimits(L) {
  const out = new Float32Array(L.n).fill(L.vmax);
  for (let j = 1; j < L.n - 1; j++) {
    const s = L.s[j];
    if (s < 5 || L.len - s < 5) continue;
    const a = tangentAt(L, Math.max(0, s - 10)), b = tangentAt(L, Math.min(L.len, s + 10));
    const turn = Math.acos(clamp(a[0] * b[0] + a[1] * b[1], -1, 1));
    if (turn < 0.02) continue;
    const span = Math.min(s, 10) + Math.min(L.len - s, 10);
    out[j] = Math.min(L.vmax, Math.sqrt(A_LAT * (span / turn)));
  }
  return out;
}

function segmentAt(L, s) {
  if (s <= 0) return 0;
  if (s >= L.len) return L.n - 2;
  let lo = 0, hi = L.n - 2;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (L.s[mid] <= s) lo = mid;
    else hi = mid - 1;
  }
  return lo;
}

function tangentAt(L, s) {
  const j = segmentAt(L, s), dx = L.x[j + 1] - L.x[j], dy = L.y[j + 1] - L.y[j], l = Math.hypot(dx, dy) || 1;
  return [dx / l, dy / l];
}

// Kohta (paikalliset metrit) ajoradan matkalla s ja sivusiirrolla lat (oikealle). Päiden yli jatketaan suoraan.
function posOn(L, s, lat, out) {
  const j = segmentAt(L, s), seg = L.s[j + 1] - L.s[j] || 1, t = (s - L.s[j]) / seg, u = clamp(t, 0, 1);
  const bx = L.x[j] + (L.x[j + 1] - L.x[j]) * t, by = L.y[j] + (L.y[j + 1] - L.y[j]) * t;
  const mx = L.nx[j] + (L.nx[j + 1] - L.nx[j]) * u, my = L.ny[j] + (L.ny[j + 1] - L.ny[j]) * u;
  out[0] = bx + lat * mx;
  out[1] = by + lat * my;
  return out;
}

const laneLat = (L, lane) => L.o0 - lane * L.w;

// Korkeus (absoluuttinen, maaston korostus mukana) matkalla s ja sivusiirrolla lat (kaistan nosto,
// computeHeights) näytetyssä profiilissa (showProfile), tai null, jos sitä ei vielä ole. Profiilin kohdat
// ovat HEIGHT_STEP-välein ja viimeinen ajoradan lopussa, joten viimeinen väli on lyhyempi.
function heightOn(L, s, lat = null) {
  const h = L.shown;
  if (!h) return null;
  const m = h.length - 2, last = L.len - m * HEIGHT_STEP;
  const f = s < m * HEIGHT_STEP ? Math.max(0, s / HEIGHT_STEP) : m + clamp((s - m * HEIGHT_STEP) / Math.max(last, 1e-6), 0, 1);
  const i = Math.min(Math.floor(f), m), j = i + 1, u = f - i;
  let z = h[i] + (h[j] - h[i]) * u;
  if (L.shownLift && lat != null) {
    const g = clamp((L.o0 - lat) / L.w, 0, L.lanes - 1), a = Math.floor(g), b = Math.min(L.lanes - 1, a + 1), v = g - a, n = h.length;
    const at = (k, q) => L.shownLift[k * n + q];
    z += (at(a, i) + (at(a, j) - at(a, i)) * u) * (1 - v) + (at(b, i) + (at(b, j) - at(b, i)) * u) * v;
  }
  return z;
}

// Liittymän käännöksen kaari ajoradan A kaistalta i ajoradan B kaistalle k (välissä lyhyiden ajoratojen
// ketju M: [{ L, i, j }, ...] tai ei mitään; välimuistissa), tai null, jos kaista jatkuu suoraan samaan
// kohtaan tai kaari poikkeaisi ketjun ajolinjasta: { d0, d1, D, pts, v }. Kaari alkaa d0 m ennen A:n
// loppua ja päättyy d1 m B:n alun jälkeen; se on kuutiollinen Bézier-käyrä kaistojen keskeltä niiden
// suuntiin, kahvat ympyränkaaren mukaan. Simuloinnin matka (D = d0 + ketjun pituus + d1) jaetaan
// kaarelle suhteessa: pts on TURN_PTS + 1 pistettä tasavälein kaaren pituuden mukaan. v: nopeus, jolla
// käännöksen ajaa (Infinity, jos kääntymiskulma on alle TURN_MIN). U-käännöksen (yli 2,6 rad) kaari alkaa
// ja päättyy 4 m:n päässä solmusta tai ketjusta (esim. erillisten ajoratojen risteyksen välikaista).
function turnOf(A, i, B, k, M = null) {
  if (!B || i < 0 || k < 0) return null;
  const key = M ? `${M.map((e) => `${e.L.i}.${e.j}.${e.i}`).join(",")}:${B.i}:${i}:${k}` : B.i * 256 + i * 16 + k;
  let T = A.turns?.get(key);
  if (T !== undefined) return T;
  T = null;
  const [ax, ay] = tangentAt(A, A.len), [bx, by] = tangentAt(B, 0), angle = Math.acos(clamp(ax * bx + ay * by, -1, 1));
  const e = posOn(A, A.len, laneLat(A, i), [0, 0]), b = posOn(B, 0, laneLat(B, k), [0, 0]), gap = M ? 0 : Math.hypot(e[0] - b[0], e[1] - b[1]);
  if (M || angle > 0.02 || gap > 0.05) {
    const r = (TURN_R[Math.min(A.kind, B.kind)] * Math.PI) / 2 / Math.max(angle, 0.05);
    const d = angle > 2.6 ? 4 : Math.max(Math.min(r * Math.tan(angle / 2), TURN_MAX), Math.min(3 * gap, TURN_MAX), 1);
    const d0 = Math.min(d, 0.45 * A.len), d1 = Math.min(d, 0.45 * B.len);
    const p0 = posOn(A, A.len - d0, laneLat(A, i), [0, 0]), p1 = posOn(B, d1, laneLat(B, k), [0, 0]);
    const ta = tangentAt(A, A.len - d0), tb = tangentAt(B, d1), chord = Math.hypot(p1[0] - p0[0], p1[1] - p0[1]);
    const h = chord * (angle > 0.02 ? ((2 / 3) * Math.tan(angle / 4)) / Math.sin(angle / 2) : 1 / 3);
    const ctrl = [p0[0], p0[1], p0[0] + ta[0] * h, p0[1] + ta[1] * h, p1[0] - tb[0] * h, p1[1] - tb[1] * h, p1[0], p1[1]];
    const S = 32, xy = new Float64Array(2 * (S + 1)), cum = new Float64Array(S + 1), o = [0, 0, 0, 0];
    for (let q = 0; q <= S; q++) {
      bezier(ctrl, q / S, o);
      xy[2 * q] = o[0];
      xy[2 * q + 1] = o[1];
      if (q) cum[q] = cum[q - 1] + Math.hypot(o[0] - xy[2 * q - 2], o[1] - xy[2 * q - 1]);
    }
    const pts = new Float64Array(2 * (TURN_PTS + 1));
    for (let n = 0, q = 0; n <= TURN_PTS; n++) {
      const want = (n / TURN_PTS) * cum[S];
      while (q < S - 1 && cum[q + 1] < want) q++;
      const u = clamp((want - cum[q]) / (cum[q + 1] - cum[q] || 1), 0, 1);
      pts[2 * n] = xy[2 * q] + (xy[2 * q + 2] - xy[2 * q]) * u;
      pts[2 * n + 1] = xy[2 * q + 1] + (xy[2 * q + 3] - xy[2 * q + 1]) * u;
    }
    const mid = M ? M.reduce((a, e) => a + e.L.len, 0) : 0;
    T = { d0, d1, D: d0 + mid + d1, pts, v: angle > TURN_MIN ? Math.sqrt(TURN_ACC * Math.max(3, cum[S] / angle)) : Infinity };
    // Ketjun ajolinja (kaistojen keskeltä) ei saa poiketa kaaresta enempää kuin TURN_DEV.
    if (M) {
      const line = [];
      for (let x = A.len - d0; x <= A.len; x += 2) line.push(posOn(A, x, laneLat(A, i), [0, 0]));
      for (const e of M) for (let x = 0; x <= e.L.len; x += 2) line.push(posOn(e.L, x, laneLat(e.L, e.j), [0, 0]));
      for (let x = 0; x <= d1; x += 2) line.push(posOn(B, x, laneLat(B, k), [0, 0]));
      for (const [px, py] of line) {
        let best = Infinity;
        for (let q = 0; q <= S; q++) best = Math.min(best, (xy[2 * q] - px) ** 2 + (xy[2 * q + 1] - py) ** 2);
        if (best > TURN_DEV * TURN_DEV) { T = null; break; }
      }
    }
  }
  (A.turns ??= new Map()).set(key, T);
  return T;
}

// Auton reitti käännöksiä varten: edelliset ajoradat (c.trail), nykyinen ja seuraavat, kunnes reitillä on
// pitkä ajorata (enintään kymmenen), kukin { L, i: kaista sen lopussa, j: kaista, jolle auto sille tuli };
// cur: nykyisen indeksi. Tallessa autolla, kunnes ajorata, kaista tai reitti muuttuu.
function pathOf(c) {
  const p = c.path, r0 = c.route[0] ?? null, r1 = c.route[1] ?? null;
  if (p && p.link === c.link && p.lane === c.lane && p.r0 === r0 && p.r1 === r1 && p.t0 === c.trail[0] && p.n === c.route.length) return p;
  const list = [];
  for (let t = c.trail.length - 1; t >= 0; t--) list.push({ L: c.trail[t].link, i: c.trail[t].lane, j: c.trail[t + 1]?.next ?? c.trail[t].lane });
  const cur = list.length;
  list.push({ L: c.link, i: c.lane, j: c.trail[0]?.next ?? c.lane });
  let j = entryLane(c);
  for (let r = 0; r < Math.min(10, c.route.length) && j >= 0; r++) {
    const N = c.route[r];
    list.push({ L: N, i: j, j });
    if (r && N.len >= TURN_SHORT) break;
    j = c.route[r + 1] ? laneInto(N, j, c.route, r + 1) : -1;
  }
  for (let q = 0; q < list.length; q++) turnsOn(list, q);
  return (c.path = { link: c.link, lane: c.lane, r0, r1, t0: c.trail[0], n: c.route.length, list, cur });
}

const isShort = (e) => e.L.len < TURN_SHORT;

// Käännös reitin kohdan q (pathOf) pitkältä ajoradalta: seuraavalle tai lyhyiden ajoratojen ketjun yli
// sitä seuraavalle pitkälle (dir 1), tai edelliseltä tai ketjun yli sitä edelliseltä tälle (dir -1).
function turnFrom(list, q, dir) {
  const X = list[q];
  let b = q + dir;
  while (list[b] && isShort(list[b])) b += dir;
  const E = list[q + dir];
  if (!E) return null;
  if (b !== q + dir && list[b]) {
    const M = dir > 0 ? list.slice(q + 1, b) : list.slice(b + 1, q), T = dir > 0 ? turnOf(X.L, X.i, list[b].L, list[b].j, M) : turnOf(list[b].L, list[b].i, X.L, X.j, M);
    if (T) return T;
  }
  return dir > 0 ? turnOf(X.L, X.i, E.L, E.j) : turnOf(E.L, E.i, X.L, X.j);
}

// Reitin kohdan q ajoradan käännökset valmiiksi (pathOf): mid = [kaari, ketjun pituus ennen tätä], jos
// ajorata on lyhyiden ajoratojen ketjussa, jonka yli kaari kulkee; muuten out (lopun käännös seuraavalle
// tai ketjun yli) ja in (alun käännös edelliseltä tai ketjun yli).
function turnsOn(list, q) {
  const X = list[q];
  X.mid = X.out = X.in = null;
  if (isShort(X)) {
    let a = q - 1, b = q + 1, before = 0;
    while (list[a] && isShort(list[a])) before += list[a--].L.len;
    while (list[b] && isShort(list[b])) b++;
    const T = list[a] && list[b] ? turnOf(list[a].L, list[a].i, list[b].L, list[b].j, list.slice(a + 1, b)) : null;
    if (T) {
      X.mid = [T, before];
      return;
    }
    X.out = list[q + 1] ? turnOf(X.L, X.i, list[q + 1].L, list[q + 1].j) : null;
    X.in = list[q - 1] ? turnOf(list[q - 1].L, list[q - 1].i, X.L, X.j) : null;
    return;
  }
  X.out = turnFrom(list, q, 1);
  X.in = turnFrom(list, q, -1);
}

// Käännöksen kaari, jolla reitin kohdan q ajoradan kohta s on: [kaari, matka kaaren alusta, kaista,
// jonka suhteen sivusiirto lasketaan] (TURN_AT, uudelleenkäytettävä), tai null.
const TURN_AT = [null, 0, 0];
function turnAt(list, q, s) {
  const X = list[q];
  if (X.mid) {
    TURN_AT[0] = X.mid[0]; TURN_AT[1] = X.mid[0].d0 + X.mid[1] + s; TURN_AT[2] = X.i;
    return TURN_AT;
  }
  if (X.out && s > X.L.len - X.out.d0) {
    TURN_AT[0] = X.out; TURN_AT[1] = s - (X.L.len - X.out.d0); TURN_AT[2] = X.i;
    return TURN_AT;
  }
  if (X.in && s < X.in.d1) {
    TURN_AT[0] = X.in; TURN_AT[1] = X.in.D - X.in.d1 + s; TURN_AT[2] = X.j;
    return TURN_AT;
  }
  return null;
}

// Kohta käännöksen kaarella matkan x päässä kaaren alusta (simuloinnin matka; lopun yli jatketaan suoraan)
// ja sivusiirrolla r oikealle (normaali osuuksien keskikohtien välillä tasoitettuna).
function turnPoint(T, x, r, out) {
  const p = T.pts, f = (Math.max(0, x) / T.D) * TURN_PTS, k = Math.min(TURN_PTS - 1, Math.floor(f)), u = f - k;
  const g = clamp(f - 0.5, 0, TURN_PTS - 1), a = Math.min(TURN_PTS - 2, Math.floor(g)), w = clamp(g - a, 0, 1);
  const n = (q) => {
    const dx = p[2 * q + 2] - p[2 * q], dy = p[2 * q + 3] - p[2 * q + 1], l = Math.hypot(dx, dy) || 1;
    return [dy / l, -dx / l];
  };
  const [n0x, n0y] = n(a), [n1x, n1y] = n(a + 1);
  out[0] = p[2 * k] + (p[2 * k + 2] - p[2 * k]) * u + (n0x + (n1x - n0x) * w) * r;
  out[1] = p[2 * k + 1] + (p[2 * k + 3] - p[2 * k + 1]) * u + (n0y + (n1y - n0y) * w) * r;
  return out;
}

// Korkeusvaihtoehdot ajoradan kaistojen keskikohdassa ([korkeus, haitta]; kaksisuuntaisella tiellä
// menosuunnan puolella, jottei rinteessä kulkevan tien sivukaltevuus jätä kaistoja maan alle):
// maastomalli; nostetun sillan kohdalla myös alkuperäinen maanpinta (kannen alla kulkeva tie);
// ajoradan suuntaiset 3D-siltojen kannet (niiden kohdalla maastomalli on auki); OSM:n sillalla
// kantakartan reunaviivojen kansi (3D-sillan ruutu ei ehkä ole vielä ladattu). Maastomalli on
// ensisijainen. Jos ajorata ei ole silta mutta nostettu maastomalli on vieressä olevan sillan kannen
// tasolla (kantakartta), maastomalliin on leivottu risteävän sillan kansi: se jätetään pois, ja profiili
// jatkuu naapurikohdista. Nostamaton maastomalli on maanpinta, vaikka kansi olisi samalla tasolla (sillan
// pää tai OSM:ssä siltana merkitsemätön osuus); sen pois jättäminen jätti profiilin kellumaan sillan
// päähän. Sillan kohdalla lataamaton siltojen aineisto kirjataan (waiting). Null, jos maastomallia ei vielä ole.
function candidatesAt(map, L, s, centerElev, exag) {
  const [x, y] = posOn(L, s, L.o0 - ((L.lanes - 1) * L.w) / 2, [0, 0]), lon = lonOf(x), lat = latOf(y);
  const q = map.queryTerrainElevation([lon, lat]);
  if (q == null) return null;
  // Kansia haetaan vain sillalla tai kantakartan siltaviivan lähellä (3D-kansien haku on raskas).
  const dem = q + centerElev, top = deckHeightAt(lon, lat);
  const out = !L.bridge && top != null && Math.abs(dem - top * exag) < 1.5 * exag && liftedAt(lon, lat) ? [] : [[dem, 0]];
  const raw = rawElevationAt(lon, lat);
  if (raw != null) out.push([raw * exag, 0.3]);
  if (L.bridge || top != null) {
    pendingAt(lon, lat, waiting);
    const [tx, ty] = tangentAt(L, s);
    for (const d of gameDecksAt(lon, lat)) {
      if (d.k === "tie" && Math.abs(d.u[0] * tx + d.u[1] * ty) > 0.8) out.push([d.z * exag, 0.2]);
    }
  }
  if (L.bridge && top != null) out.push([top * exag, 0.4]);
  return out;
}

// Ajoradan korkeusprofiili HEIGHT_STEP-välein vankana sovituksena korkeustasoille (BIN): profiilin
// kaltevuus on rajattu (GRADE_MAX), ja jokainen kohta vetää profiilia lähimpään vaihtoehtoonsa
// (maastomalli, kansi tai sen alla oleva maa) enintään DATA_CAP verran. Siten maastomalliin leivottu
// risteävän sillan kansi tai 3D-sillan aukko ei nosta tai painu tietä, koska tie ei voisi nousta niin
// jyrkästi, mutta kannella kulkeva tie seuraa kantta (dynaaminen ohjelmointi, liukuvan ikkunan minimi).
// Lopuksi pystykaarevuus rajataan (CURVE_MAX). Palauttaa käsiteltyjen kohtien määrän (0, jos
// maastomallia ei vielä ole, ja -1, jos odotetaan siltojen aineistoa).
function computeHeights(map, L, ctx) {
  // Mukaan edeltäjän loppu ja seuraajan alku (vilkkaimmat), jotta lyhyen ajoradan profiili päätetään
  // ympäristön mukaan eikä laskentajärjestys vaikuta (esim. ajorata, jonka puolet on risteävän sillan alla).
  // Yhteys jatkuu ketjuna vilkkaimpia edeltäjiä ja seuraajia pitkin, kunnes CONTEXT täyttyy.
  // Ketju katkeaa kehään (esim. liikenneympyrä), tunnelin suulle (tunnelin kohdalla maastomalli on sen
  // päällä, ja se veti tunnelin suulle tulevan tien kohti tunnelin kattoa) tai 30 ajoradan jälkeen
  // (lyhyet ajoradat).
  const back = [], ahead = [], span = L.kind <= 1 ? CONTEXT : CONTEXT_STREET, seen = new Set([L]);
  for (let X = L, d = 0, k = 0; d < span && k < 30; k++) {
    X = X.prev.reduce((a, p) => (!a || p.flow > a.flow ? p : a), null);
    if (!X || seen.has(X) || X.tunnel !== L.tunnel) break;
    seen.add(X);
    for (let sx = X.len - HEIGHT_STEP; sx > 0 && d < span; sx -= HEIGHT_STEP, d += HEIGHT_STEP) back.push([X, sx]);
  }
  for (let X = L, d = 0, k = 0; d < span && k < 30; k++) {
    X = X.next.reduce((a, x) => (!a || x.flow > a.flow ? x : a), null);
    if (!X || seen.has(X) || X.tunnel !== L.tunnel) break;
    seen.add(X);
    for (let sx = HEIGHT_STEP; sx < X.len && d < span; sx += HEIGHT_STEP, d += HEIGHT_STEP) ahead.push([X, sx]);
  }
  const n = Math.ceil(L.len / HEIGHT_STEP) + 1, pre = back.length, cands = [];
  let lo = Infinity, hi = -Infinity, own = 0;
  waiting.clear();
  const add = (X, sx) => {
    const c = candidatesAt(map, X, sx, ctx.centerElev, ctx.exag);
    for (const [h] of c ?? []) { lo = Math.min(lo, h); hi = Math.max(hi, h); }
    cands.push(c ?? []);
    return c != null;
  };
  for (let k = pre - 1; k >= 0; k--) add(...back[k]);
  for (let i = 0; i < n; i++) own += add(L, Math.min(L.len, i * HEIGHT_STEP)) ? 1 : 0;
  for (const [X, sx] of ahead) add(X, sx);
  if (!own || lo === Infinity) return 0;
  // Siltojen aineisto latautuu vähitellen: ensimmäistä profiilia odotetaan enintään HOLD, eikä valmista
  // lasketa uudelleen puutteellisella aineistolla (esim. siltaruutu ladataan uudelleen). Latautuminen
  // käynnistää laskennan (onSurfaceLoad, wait).
  if (waiting.size && (L.target ? !L.partial : ctx.now - (L.holdAt ||= ctx.now) < HOLD)) {
    L.wait = new Set(waiting);
    if (L.target) L.heightAt = ctx.now;
    else L.retryAt = L.holdAt + HOLD;
    return -1;
  }
  L.partial = waiting.size > 0;
  L.wait = L.partial ? new Set(waiting) : null;
  lo -= 1;
  const M = cands.length, B = Math.ceil((hi + 1 - lo) / BIN) + 1, cap = DATA_CAP * ctx.exag;
  const reach = Math.max(1, Math.floor((GRADE_MAX * ctx.exag * HEIGHT_STEP) / BIN));
  const data = (i, y) => {
    let best = cands[i].length ? cap : 0;
    for (const [h, pen] of cands[i]) best = Math.min(best, Math.abs(y - h) + pen);
    return best;
  };
  let cost = new Float64Array(B), next = new Float64Array(B);
  const from = new Int32Array(M * B), dq = new Int32Array(B);
  for (let b = 0; b < B; b++) cost[b] = data(0, lo + b * BIN);
  for (let i = 1; i < M; i++) {
    // Pienin edellinen kustannus ikkunassa b ± reach (kaltevuusraja).
    let head = 0, tail = 0;
    for (let b = 0; b < B + reach; b++) {
      if (b < B) {
        while (tail > head && cost[dq[tail - 1]] >= cost[b]) tail--;
        dq[tail++] = b;
      }
      const c = b - reach;
      if (c < 0) continue;
      while (dq[head] < c - reach) head++;
      next[c] = cost[dq[head]] + data(i, lo + c * BIN);
      from[i * B + c] = dq[head];
    }
    [cost, next] = [next, cost];
  }
  let b = 0;
  for (let k = 1; k < B; k++) if (cost[k] < cost[b]) b = k;
  const fit = new Float32Array(M);
  for (let i = M - 1; i >= 0; i--) {
    fit[i] = lo + b * BIN;
    if (i) b = from[i * B + b];
  }
  const out = fit.slice(pre, pre + n);
  const lim = CURVE_MAX * ctx.exag;
  for (let it = 0; it < 40; it++) {
    let worst = 0;
    for (let i = 1; i + 1 < n; i++) {
      const d2 = out[i - 1] - 2 * out[i] + out[i + 1];
      if (Math.abs(d2) <= lim) continue;
      out[i] = (out[i - 1] + out[i + 1] - Math.sign(d2) * lim) / 2;
      worst = Math.max(worst, Math.abs(d2) - lim);
    }
    if (worst < 0.01) break;
  }
  // Kumpare, jota kaarevuusraja ei seuraa, jättäisi tien maastomallin alle: enintään UNDERCUT alittavat
  // kohdat nostetaan maastomallin tasolle, ja nosto vähenee molemmin puolin neljä kertaa kaarevuusrajaa
  // jyrkemmin, jottei kapea kumpare nosta autoja leijumaan vierellään. Suuremman alituksen (rakenne)
  // vieressä ei nosteta, sillä se on rakenteen reuna.
  const fitted = out.slice(), under = Array.from({ length: n }, (_, j) => {
    const dem = cands[pre + j].find(([, pen]) => pen === 0)?.[0];
    return dem == null ? 0 : dem - fitted[j];
  });
  for (let j = 0; j < n; j++) {
    const cap = UNDERCUT * ctx.exag;
    if (under[j] < 0.05 * ctx.exag || under[j] > cap || under[j - 1] > cap || under[j + 1] > cap) continue;
    for (let i = 0; i < n; i++) out[i] = Math.max(out[i], fitted[i] + under[j] - 2 * lim * (i - j) ** 2);
  }
  // Kaistojen maastomalli kaistan kohdalla, kun maastomalli on kohdassa kelvollinen (kaistojen nosto, joinShape).
  let laneZ = null;
  if (L.lanes > 1 && !L.bridge) {
    laneZ = new Float32Array(L.lanes * n).fill(NaN);
    const p = [0, 0];
    for (let i = 0; i < n; i++) {
      if (!cands[pre + i].some(([, pen]) => pen === 0)) continue;
      for (let k = 0; k < L.lanes; k++) {
        posOn(L, Math.min(L.len, i * HEIGHT_STEP), laneLat(L, k), p);
        const q = map.queryTerrainElevation([lonOf(p[0]), latOf(p[1])]);
        if (q != null) laneZ[k * n + i] = q + ctx.centerElev;
      }
    }
  }
  L.fit = out;
  L.laneZ = laneZ;
  L.heightAt = ctx.now;
  joinExag = ctx.exag;
  joinNode(map, L.a, ctx);
  joinNode(map, L.b, ctx);
  return M;
}

// Liitokset: ajoradat kohtaavat solmussa samalla korkeudella. Solmun korkeus valitaan sen ajoratojen
// omista sovitetuista päistä (fit) ja solmun kohdan pinnoista (maastomalli, maa nostetun sillan alla,
// 3D-sillan tai kantakartan kansi): pää saa tuen ajoradoilta, joiden pää on JOIN_TOL sisällä (paino
// ajoradan pituus, sillalla kaksinkertainen), ja kaikilta, jos se on pinnalla; pelkkä maanpinta saa kolme
// neljäsosaa kaikkien tuesta. Siten lyhyen tai sillan päässä kelluvan ajoradan pää ei siirrä solmua, ja jos
// ajoratojen päät ovat eri tasoilla eikä kumpikaan ole pinnalla, solmu on maanpinnalla (esim. jyrkän kadun
// mäen harja, jota kaltevuusrajattu sovitus ei saavuta). Sillan kohdalla (kansi tai nostetun kannen alla
// maa) pinnat tukevat vain niihin osuvia päitä, sillä taso voi olla kumpi tahansa: sillan alittavan kadun
// solmu nousi kannelle (Puolikkotie Piispansillan alla 8 m). Tunnelin päätä käytetään vain, jos solmussa
// ei ole muita: tunnelin sovitus seuraa sen päällä olevaa maastoa, ja kannen kohdalla tunnelin pää nosti
// suun solmun 7 m. Tasatilanteessa lähempänä päiden keskiarvoa. Solmun korkeus on tukevien päiden
// painotettu keskiarvo (pelkän maanpinnan tapauksessa pinta), ja solmun ajoratojen profiilit taivutetaan
// siihen (joinShape). Tunnelien välisessä solmussa pintoja ei käytetä (maastomalli on tunnelin päällä).
function joinNode(map, v, ctx) {
  const ends = [], open = nodeLinks[v].some((X) => X.fit && !X.tunnel);
  for (const X of nodeLinks[v]) {
    if (X.fit && !(open && X.tunnel)) ends.push([X.a === v ? X.fit[0] : X.fit[X.fit.length - 1], clamp(X.len, 2, 200) * (X.bridge ? 2 : 1)]);
  }
  const surf = []; // [korkeus, maanpinta ilman siltaa]
  if (open) {
    const X0 = nodeLinks[v][0], k = X0.a === v ? 0 : X0.n - 1, lon = lonOf(X0.x[k]), lat = latOf(X0.y[k]);
    const q = map.queryTerrainElevation([lon, lat]), raw = rawElevationAt(lon, lat), top = deckHeightAt(lon, lat);
    const decks = gameDecksAt(lon, lat).filter((d) => d.k === "tie");
    if (q != null) surf.push([q + ctx.centerElev, raw == null && top == null && !decks.length]);
    if (raw != null) surf.push([raw * ctx.exag, false]);
    if (top != null) surf.push([top * ctx.exag, false]);
    for (const d of decks) surf.push([d.z * ctx.exag, false]);
  }
  const tol = JOIN_TOL * ctx.exag, total = ends.reduce((a, [, w]) => a + w, 0);
  const mean = ends.reduce((a, [e, w]) => a + e * w, 0) / total;
  let z = NaN, best = 0;
  for (const [e, own, ground] of [...ends.map(([e]) => [e, true, false]), ...surf.map(([h, g]) => [h, false, g])]) {
    let w = 0, sum = 0;
    for (const [f, wf] of ends) {
      if (Math.abs(f - e) > tol) continue;
      w += wf;
      sum += wf * f;
    }
    const onSurf = own ? surf.some(([h]) => Math.abs(h - e) <= tol) : true;
    const support = w + (onSurf ? (own || w > 0 ? total : ground ? 0.75 * total : 0) : 0), at = w > 0 ? sum / w : e;
    if (support > best + 1e-9 || (support > best - 1e-9 && Math.abs(at - mean) < Math.abs(z - mean))) { best = support; z = at; }
  }
  nodeZ[v] = z;
  for (const X of nodeLinks[v]) if (X.fit) joinShape(X);
}

// Ajoradan profiili (target) sovituksesta ja päiden solmujen korkeuksista (bend) sekä kaistojen nosto
// (laneLift). Näytetty profiili lähestyy sitä (showProfile).
function joinShape(L) {
  const f = L.fit, n = f.length, za = nodeZ[L.a], zb = nodeZ[L.b];
  L.target = bend(L, f, Number.isNaN(za) ? 0 : za - f[0], Number.isNaN(zb) ? 0 : zb - f[n - 1]);
  L.lift = laneLift(L, L.target);
  showProfile(L);
}

// Profiili f päistä eroilla da ja db taivutettuna: ero tasataan päästä smoothstep-rampilla, jonka pituus
// riippuu erosta (JOIN_GRADE); jos rampit eivät mahdu ajoradalle, ero tasataan lineaarisesti päästä päähän.
function bend(L, f, da, db) {
  const n = f.length, out = new Float32Array(n);
  const ramp = (d) => clamp(Math.abs(d) / (JOIN_GRADE * joinExag), JOIN_MIN, JOIN_MAX), ra = ramp(da), rb = ramp(db);
  const S = (t) => (t <= 0 ? 0 : t >= 1 ? 1 : t * t * (3 - 2 * t));
  for (let i = 0; i < n; i++) {
    const s = Math.min(L.len, i * HEIGHT_STEP);
    out[i] = f[i] + (ra + rb > L.len ? da + (db - da) * (s / L.len) : da * S(1 - s / ra) + db * S(1 - (L.len - s) / rb));
  }
  return out;
}

// Kaistojen nosto (LANE_LIFT) profiilista out: kaistan kohdalla maastomallin ja profiilin ero; ajoradan
// suunnassa suurin kolmesta peräkkäisestä, jottei nosto aaltoile. Solmussa nosto on enintään pienin solmun
// muiden ajoratojen suurimmista nostoista (liftEnds), jottei kaistalta toiselle jatkava auto hyppää
// liitoksessa; se kasvaa ensimmäisellä välillä. Null, jos nostoa ei ole.
function laneLift(L, out) {
  const n = out.length;
  L.liftEnds = [0, 0];
  if (!L.laneZ) return null;
  const raw = new Float32Array(L.lanes * n), cap = LANE_LIFT * joinExag;
  for (let k = 0; k < L.lanes; k++) {
    for (let i = 0; i < n; i++) {
      const d = L.laneZ[k * n + i] - out[i];
      if (d > 0.05 * joinExag && d <= cap) raw[k * n + i] = d;
    }
  }
  if (!raw.some((v) => v > 0)) return null;
  const lift = new Float32Array(L.lanes * n);
  for (let k = 0; k < L.lanes; k++) {
    for (let i = 0; i < n; i++) lift[k * n + i] = Math.max(raw[k * n + i], raw[k * n + Math.max(0, i - 1)], raw[k * n + Math.min(n - 1, i + 1)]);
  }
  for (let k = 0; k < L.lanes; k++) {
    L.liftEnds[0] = Math.max(L.liftEnds[0], lift[k * n]);
    L.liftEnds[1] = Math.max(L.liftEnds[1], lift[k * n + n - 1]);
  }
  for (const [v, i] of [[L.a, 0], [L.b, n - 1]]) {
    let top = Infinity;
    for (const X of nodeLinks[v]) if (X !== L && X.fit && !X.tunnel) top = Math.min(top, X.liftEnds?.[X.a === v ? 0 : 1] ?? 0);
    for (let k = 0; k < L.lanes; k++) lift[k * n + i] = Math.min(lift[k * n + i], top);
  }
  return lift;
}

// Näytetty profiili (shown, shownLift) lähestyy profiilia (target, lift) piirtokerroittain (settleProfiles).
// Uuden ajoradan päät alkavat solmun muiden ajoratojen näytetystä korkeudesta, joten solmun ajoratojen
// päät pysyvät yhdessä: ne lähtevät samasta korkeudesta samaan solmun korkeuteen.
function showProfile(L) {
  if (!L.shown) {
    const n = L.target.length, za = shownEnd(L.a, L), zb = shownEnd(L.b, L);
    L.shown = za == null && zb == null ? L.target.slice() : bend(L, L.target, za == null ? 0 : za - L.target[0], zb == null ? 0 : zb - L.target[n - 1]);
    L.shownLift = L.lift?.slice() ?? null;
  }
  settling.add(L);
}

function shownEnd(v, L) {
  for (const X of nodeLinks[v]) if (X !== L && X.shown) return X.a === v ? X.shown[0] : X.shown[X.shown.length - 1];
  return null;
}

// Näytetyt profiilit kohti profiilia dt s:n verran: ero pienenee aikavakiolla SHOW_TAU, enintään SHOW_RATE.
function settleProfiles(dt) {
  const k = 1 - Math.exp(-dt / SHOW_TAU), cap = SHOW_RATE * joinExag * dt;
  const approach = (a, b) => {
    let left = 0;
    for (let i = 0; i < a.length; i++) {
      const v = b ? b[i] : 0;
      a[i] += clamp((v - a[i]) * k, -cap, cap);
      left = Math.max(left, Math.abs(v - a[i]));
    }
    return left;
  };
  for (const L of settling) {
    if (!L.target || !L.shown) {
      settling.delete(L);
      continue;
    }
    let left = approach(L.shown, L.target);
    if (L.lift || L.shownLift) {
      L.shownLift ??= new Float32Array(L.lift.length);
      left = Math.max(left, approach(L.shownLift, L.lift));
    }
    if (left > 1e-3) continue;
    L.shown.set(L.target);
    L.shownLift = L.lift?.slice() ?? null;
    settling.delete(L);
  }
}

// ------------------------------------------------------------ liikennemäärät ja nopeudet

// Sovitus: minimoi Σ (f − ennakko)² / σ² / ketjun pituus + Σ (f − mittaus)² / σ² ehdolla, että
// jokaiseen suljettuun liittymään tulee yhtä paljon kuin siitä lähtee (A f = 0). Ennakko painotetaan
// kerran haarautumatonta ketjua kohden, jottei OSM:n tien pilkkominen moneen osaan lisää sen painoa
// mittaukseen nähden. Ratkaisu f = u − H⁻¹ Aᵀ λ, missä (A H⁻¹ Aᵀ) λ = A u ratkaistaan liittymille
// liittogradienttimenetelmällä; negatiiviset määrät lukitaan nollaan ja lasketaan uudelleen.
// Mittaamattoman ajoradan kapasiteetin ylitys rajataan lisämittauksella, ja lasketaan uudelleen.
// Kapasiteettirajat jäävät voimaan seuraavaan laskentaan, joten yleensä riittää yksi ratkaisu.
const capped = new Set();
function solveFlows(prior, sigma, obs) {
  const observed = new Set(obs.map(([l]) => l));
  const caps = () => [...capped].filter((l) => !observed.has(l)).map((l) => [l, links[l].capacity, 0.1 * links[l].capacity]);
  let f = solveOnce(prior, sigma, [...obs, ...caps()]);
  for (let round = 0; round < 2; round++) {
    let over = false;
    for (const L of links) {
      if (observed.has(L.i) || f[L.i] <= L.capacity * 1.02 || capped.has(L.i)) continue;
      capped.add(L.i); // mittaus painaa rajaa enemmän
      over = true;
    }
    if (!over) break;
    f = solveOnce(prior, sigma, [...obs, ...caps()]);
  }
  return f;
}

// Liittymäehdot koskevat vain suljettuihin liittymiin liittyviä ajoratoja (pääväylät, rampit ja
// pääkatujen keskinäiset liittymät); niiden indeksit lasketaan kerran. Muiden ajoratojen määrä on
// suoraan painotettu keskiarvo u. Liittogradientti jatkaa edellisestä ratkaisusta.
let solver = null;

function solverSetup() {
  const idx = new Int32Array(nodeOpen.length).fill(-1);
  let M = 0;
  for (let n = 0; n < nodeOpen.length; n++) if (!nodeOpen[n]) idx[n] = M++;
  const list = links.filter((L) => idx[L.a] >= 0 || idx[L.b] >= 0).map((L) => L.i);
  solver = {
    M, list: Int32Array.from(list), e: Int32Array.from(list, (l) => idx[links[l].b]), s: Int32Array.from(list, (l) => idx[links[l].a]),
    warm: new Float64Array(M),
  };
}

function solveOnce(prior, sigma, obs) {
  if (!solver) solverSetup();
  const N = links.length, H = new Float64Array(N), u = new Float64Array(N), b = new Float64Array(N);
  for (let l = 0; l < N; l++) {
    H[l] = 1 / links[l].chain / sigma[l] ** 2;
    b[l] = prior[l] * H[l];
  }
  for (const [l, q, sd] of obs) {
    H[l] += 1 / sd ** 2;
    b[l] += q / sd ** 2;
  }
  const { M, list, e: E, s: S } = solver, K = list.length;
  const fixed = new Uint8Array(N), inv = new Float64Array(K);
  const f = new Float64Array(N);
  for (let round = 0; round < 4; round++) {
    for (let l = 0; l < N; l++) u[l] = fixed[l] ? 0 : b[l] / H[l];
    const rhs = new Float64Array(M), diag = new Float64Array(M);
    for (let k = 0; k < K; k++) {
      const l = list[k], e = E[k], s = S[k];
      inv[k] = fixed[l] ? 0 : 1 / H[l];
      if (e >= 0) { rhs[e] += u[l]; diag[e] += inv[k]; }
      if (s >= 0) { rhs[s] -= u[l]; diag[s] += inv[k]; }
    }
    const lam = conjugateGradient(rhs, diag, (v, out) => {
      out.fill(0);
      for (let k = 0; k < K; k++) {
        const e = E[k], s = S[k], t = ((e >= 0 ? v[e] : 0) - (s >= 0 ? v[s] : 0)) * inv[k];
        if (e >= 0) out[e] += t;
        if (s >= 0) out[s] -= t;
      }
    }, solver.warm);
    solver.warm = lam;
    for (let l = 0; l < N; l++) f[l] = u[l];
    let negative = false;
    for (let k = 0; k < K; k++) {
      const l = list[k], e = E[k], s = S[k];
      f[l] = fixed[l] ? 0 : u[l] - ((e >= 0 ? lam[e] : 0) - (s >= 0 ? lam[s] : 0)) * inv[k];
      if (f[l] < -1) { fixed[l] = 1; negative = true; }
    }
    if (!negative) break;
  }
  for (let l = 0; l < N; l++) f[l] = Math.max(0, f[l]);
  return f;
}

function conjugateGradient(rhs, diag, matvec, start) {
  const M = rhs.length, x = start?.length === M ? Float64Array.from(start) : new Float64Array(M);
  const r = Float64Array.from(rhs), z = new Float64Array(M), p = new Float64Array(M), q = new Float64Array(M);
  const pre = (i) => (diag[i] > 0 ? 1 / diag[i] : 1);
  let norm0 = 0;
  for (let i = 0; i < M; i++) norm0 += rhs[i] * rhs[i];
  if (norm0 === 0) return new Float64Array(M);
  // Alkuarvauksen jäännös r = b − A x.
  matvec(x, q);
  for (let i = 0; i < M; i++) { r[i] -= q[i] + 1e-9 * diag[i] * x[i]; z[i] = r[i] * pre(i); p[i] = z[i]; }
  let rz = 0;
  for (let i = 0; i < M; i++) rz += r[i] * z[i];
  for (let it = 0; it < 400; it++) {
    matvec(p, q);
    let pq = 0;
    for (let i = 0; i < M; i++) pq += p[i] * (q[i] + 1e-9 * diag[i] * p[i]);
    if (pq <= 0) break;
    const alpha = rz / pq;
    let norm = 0;
    for (let i = 0; i < M; i++) {
      x[i] += alpha * p[i];
      r[i] -= alpha * (q[i] + 1e-9 * diag[i] * p[i]);
      norm += r[i] * r[i];
    }
    if (norm < 1e-10 * norm0) break; // suhteellinen jäännös 1e-5 riittää ajoneuvomäärille
    let rz2 = 0;
    for (let i = 0; i < M; i++) { z[i] = r[i] * pre(i); rz2 += r[i] * z[i]; }
    const beta = rz2 / rz;
    rz = rz2;
    for (let i = 0; i < M; i++) p[i] = z[i] + beta * p[i];
  }
  return x;
}

let typicalKey = null, summary = null;

// Tavalliset määrät koko verkolle: pisteiden tavalliset määrät mittauksina, ennakkona lähimpien
// pisteiden tavallinen määrä (pääväylät) tai rampin yleinen vuorokausivaihtelu.
// Kadulle ja pääväylälle ilman lähellä mittaavaa pistettä tavallinen määrä vuorokausimäärästä:
// pisteiden keskimääräinen osuus arkivuorokauden liikenteestä tähän aikaan (ajon./h vuorokauden
// ajoneuvoa kohden; viikonlopun pienempi liikenne mukana, koska vertailu on arkeen).
function dailyShare(t) {
  if (!stationDirs.length) return 1 / 24;
  let sum = 0, n = 0;
  for (const sd of stationDirs) {
    const day = sd.maara[0].reduce((a, v) => a + v, 0) / 4; // ajoneuvoa arkivuorokaudessa
    if (day > 500) { sum += profileAt(sd.maara[t.type], t.minutes) / day; n++; }
  }
  return n ? sum / n : 1 / 24;
}

function solveTypical(t) {
  const shape = stationDirs.length
    ? stationDirs.reduce((acc, sd) => {
      const arr = sd.maara[t.type], mean = arr.reduce((a, v) => a + v, 0) / arr.length;
      return acc + (mean > 0 ? profileAt(arr, t.minutes) / mean : 1);
    }, 0) / stationDirs.length
    : 1;
  const share = dailyShare(t);
  const N = links.length, prior = new Float64Array(N), sigma = new Float64Array(N);
  for (const sd of stationDirs) sd.typical = profileAt(sd.maara[t.type], t.minutes);
  for (const L of links) {
    let p;
    if (L.kind === 0 && L.near.length) {
      const wsum = L.near.reduce((a, [, w]) => a + w, 0);
      p = L.near.reduce((a, [sd, w]) => a + sd.typical * w, 0) / wsum;
      sigma[L.i] = 0.5 * Math.max(p, 300);
    } else if (L.kavl != null || L.kind >= 2) {
      p = (L.kavl ?? STREET_DAILY[L.kind] ?? 1000) * share;
      sigma[L.i] = 0.5 * Math.max(p, 30);
    } else {
      p = (L.kind === 0 ? 900 : 350) * L.lanes * shape;
      sigma[L.i] = (L.kind === 0 ? 0.8 : 1.0) * Math.max(p, 150);
    }
    prior[L.i] = p;
  }
  const obs = stationDirs.map((sd) => [sd.link.i, sd.typical, 0.05 * sd.typical + 30]);
  const f = solveFlows(prior, sigma, obs);
  for (const L of links) L.typical = f[L.i];
}

// Mittaukset ja ennakko nykyhetkelle; tavalliset määrät lasketaan uudelleen vartin välein.
function updateModel(now = Date.now()) {
  const t = localTime(now), key = `${t.type}/${Math.floor(t.minutes / 15)}`;
  if (key !== typicalKey) {
    typicalKey = key;
    solveTypical(t);
  }
  let rsum = 0, wsum = 0;
  for (const sd of stationDirs) {
    const v = lamValue(sd.id), at = v?.times?.[sd.dir] ?? v?.time ?? 0;
    const q = v?.maara?.[sd.dir], speed = v?.nopeus?.[sd.dir];
    sd.measured = null;
    sd.ratio = sd.vratio = null;
    if (q == null || now - at > FRESH) continue;
    const ref = localTime(at - 150000), typ = profileAt(sd.maara[ref.type], ref.minutes);
    sd.measured = q;
    sd.measuredAt = at;
    sd.ratio = clamp((q + 50) / (typ + 50), 0.2, 3);
    if (speed != null && q >= 60) sd.vratio = clamp(speed / 3.6 / sd.free, 0.1, 1.1);
    rsum += sd.ratio * (typ + 50);
    wsum += typ + 50;
  }
  const global = wsum ? rsum / wsum : 1;
  const N = links.length, prior = new Float64Array(N), sigma = new Float64Array(N);
  for (const L of links) {
    let r = global * 0.05, w = 0.05, vr = 0, vw = 0;
    for (const [sd, weight] of L.near) {
      if (sd.ratio != null) { r += sd.ratio * weight; w += weight; }
      if (sd.vratio != null) { vr += sd.vratio * weight; vw += weight; }
    }
    L.ratio = r / w;
    prior[L.i] = L.typical * L.ratio;
    sigma[L.i] = (L.kind === 0 ? 0.3 : L.kind === 1 ? 0.4 : 0.5) * Math.max(prior[L.i], L.kind === 0 ? 200 : L.kind === 1 ? 100 : 30);
    // Pääväylien mittaukset eivät kerro kadun sujuvuudesta.
    L.lamV = L.kind <= 1 && vw > 0.02 ? vr / vw : null;
    L.lamW = vw;
    setSpeed(L, now);
  }
  const obs = stationDirs.filter((sd) => sd.measured != null).map((sd) => [sd.link.i, sd.measured, 0.05 * sd.measured + 30]);
  const f = solveFlows(prior, sigma, obs);
  nodeIn = new Float64Array(nodeOpen.length);
  nodeOut = new Float64Array(nodeOpen.length);
  for (const L of links) {
    L.flow = f[L.i];
    nodeIn[L.b] += L.flow;
    nodeOut[L.a] += L.flow;
  }
  splitSignals(SIM_EPOCH + simTime);
  const stations = new Set(stationDirs.map((sd) => sd.id)), freshStations = new Set(stationDirs.filter((sd) => sd.measured != null).map((sd) => sd.id));
  summary = { fresh: freshStations.size, total: stations.size, ratio: global, time: t };
  updateEntries();
}

// Ajoradan nopeus: vapaa nopeus kerrottuna sujuvuudella, joka on lähimpien LAM-pisteiden (pääväylät;
// kadulla oletuksena vapaa liikenne) ja bussien havaintojen painotettu keskiarvo.
function setSpeed(L, now) {
  const free = L.kind >= 2 ? L.vmax * FREE_STREET : L.vmax * FREE;
  let w = L.lamV != null ? LAM_WEIGHT * Math.min(1, L.lamW) : STREET_WEIGHT, r = (L.lamV ?? 1) * w;
  const bus = busState(L, now);
  if (bus) {
    const c = bus[1] / (bus[1] + BUS_HALF);
    r += bus[0] * c;
    w += c;
  }
  L.speed = (free * r) / w;
}

// Bussien havainnot ajoradalla: [sujuvuus (bussin nopeus suhteessa vapaaseen, 0–1), paino] tai null.
function busState(L, now) {
  if (!L.busW) return null;
  const w = L.busW * Math.exp((L.busAt - now) / (BUS_MEMORY * 1000));
  return w > 0.05 ? [L.busR / L.busW, w] : null;
}

function addBus(L, r, w, now) {
  const k = L.busW ? Math.exp((L.busAt - now) / (BUS_MEMORY * 1000)) : 0, sum = L.busW * k + w;
  const cap = Math.min(1, BUS_CAP / sum); // hitaasti ajavan bussin monet näytteet eivät ohjaa liian kauan
  L.busW = sum * cap;
  L.busR = (L.busR * k + w * r) * cap;
  L.busAt = now;
}

// Bussin sijainti ajoradalle: lähin simuloitavan alueen ajorata, jonka suunta on enintään BUS_TURN
// asteen päässä bussin suunnasta ja jonka kaistoilla bussi on (transit.js siirtää bussin menosuunnan
// oikeanpuoleisimmalle kaistalle). Palauttaa [ajorata, matka alusta, osan indeksi] tai null.
function matchBus(x, y, hx, hy) {
  let best = null;
  for (const L of domain) {
    const m = busOn(L, x, y, hx, hy);
    if (m && (!best || m[3] < best[3])) best = m;
  }
  return best;
}

// Bussin kohta ajoradalla L (matchBus): [ajorata, matka alusta, osan indeksi, poikkeama], tai null.
function busOn(L, x, y, hx, hy) {
  const [x0, y0, x1, y1] = L.box, turn = Math.cos(BUS_TURN * D2R);
  if (x < x0 - 15 || x > x1 + 15 || y < y0 - 15 || y > y1 + 15) return null;
  let best = null;
  for (let j = 0; j < L.n - 1; j++) {
    const ax = L.x[j], ay = L.y[j], dx = L.x[j + 1] - ax, dy = L.y[j + 1] - ay, l = Math.hypot(dx, dy);
    if (l < 0.01) continue;
    const u = ((x - ax) * dx + (y - ay) * dy) / l, align = (dx * hx + dy * hy) / l;
    if (u < -1 || u > l + 1 || align < turn) continue;
    const lat = ((x - ax) * dy - (y - ay) * dx) / l; // oikealle menosuuntaan nähden
    if (lat < L.o0 - (L.lanes - 1) * L.w - 2 || lat > L.o0 + L.w + 2) continue;
    const score = Math.abs(lat - L.o0) + 10 * (1 - align);
    if (!best || score < best[3]) best = [L, L.s[j] + clamp(u, 0, l), j, score];
  }
  return best;
}

const blindAt = (L, s) => !!L.blind?.some(([a, b]) => s >= a && s <= b);

// Bussin näyte havainnoksi: sujuvuus ajoradalle ja painottuen sen suorimmille jatkeille.
function busSample(s, st, now) {
  if (s.stop || s.door || s.hdg == null || Math.abs(s.acc ?? 0) > BUS_ACC) return false;
  if (st.still != null && s.t - st.still > BUS_STAND * 1000) return false;
  const m = matchBus(s.x, s.y, Math.sin(s.hdg * D2R), Math.cos(s.hdg * D2R));
  if (!m) return false;
  const [L, at, j] = m;
  if (L.busLane || blindAt(L, at)) return false;
  const curve = Math.sqrt(BUS_A_LAT / A_LAT), free = Math.min(L.vmax, BUS_VMAX, curve * L.vcurve[j], curve * L.vcurve[j + 1]);
  const r = clamp(s.spd / (BUS_FREE * free), 0, 1), spread = BUS_SPREAD[L.kind];
  addBus(L, r, 1, now);
  let d = L.len - at;
  for (let N = L.ahead, k = 0; N && d < spread && k < 20; d += N.len, N = N.ahead, k++) addBus(N, r, Math.exp((-2 * d) / spread), now);
  d = at;
  for (let B = L.behind, k = 0; B && d < spread && k < 20; d += B.len, B = B.behind, k++) addBus(B, r, Math.exp((-2 * d) / spread), now);
  return true;
}

// Uudet bussien näytteet simuloitavalta alueelta (transit.js:n HFP-syöte).
const busSeen = new WeakMap(); // ajoneuvo → { t: viimeisin käsitelty näyte, still: seisomisen alku }
let busStats = { seen: 0, used: 0 };

function observeBuses(now) {
  if (!domainRef) return;
  const [cx, cy] = domainRef, R = RADIUS + SIM_MARGIN;
  let seen = 0, used = 0;
  for (const [v, samples] of busSamples()) {
    let st = busSeen.get(v), near = false, ok = false;
    if (!st) busSeen.set(v, (st = { t: 0, still: null }));
    for (const s of samples) {
      if (s.t <= st.t) continue;
      st.t = s.t;
      if (s.spd < 0.5) st.still ??= s.t;
      else st.still = null;
      if (Math.hypot(s.x - cx, s.y - cy) > R) continue;
      near = true;
      if (busSample(s, st, now)) ok = true;
    }
    if (near) seen++;
    if (ok) used++;
  }
  busStats = { seen, used };
}

// ------------------------------------------------------------ bussit simuloinnissa

// HSL:n bussit (transit.js:n piirtämä kohta, suunta ja nopeus) ovat simuloinnissa esteitä
// oikeanpuoleisimmalla autokaistalla: mallinnetut autot jonoutuvat pysähtyneen bussin taakse,
// seuraavat hidasta bussia ja ohittavat sen viereiseltä kaistalta. Pysäkillä (HFP:n pysäkki tai ovet
// auki) bussi on pysäkkitaskussa, eikä bussikaistalla ajava ole muiden kaistalla, joten ne eivät
// estä; risteyksen sisäisellä lyhyellä ajoradalla (alle INNER m) bussi vain varaa liittymän (kuten
// crossOver). Bussin kohdalla kaistalla oleva auto siirtyy sen taakse (tai keulasta edelle).
// Valojen edessä (enintään BUS_QUEUE m ennen pysäytysviivaa) pysäkin ulkopuolella seisova bussi
// kertoo, että tulosuunnalla on punainen ja liikenne on paikallaan: valo pidetään punaisena (bussin
// seistessä enintään BUS_HOLD s), joten bussin edessäkin autot pysähtyvät. Kun bussi lähtee,
// valoryhmän kierto tahdistetaan niin, että tulosuunnan vihreä alkoi bussin lähtöhetkellä jonossa
// edellä olevien lähtöviiveellä (BUS_START s jokaista BUS_CAR m:ä kohden ja reaktioaika). Pysäytys-
// viivan punaista vastaan ohittava bussi siirtää kiertoa vähiten mahdollisen niin, että valo on
// sille vihreä. Ryhmä tahdistetaan enintään SYNC_GAP s:n välein.
const BUS_QUEUE = 80, BUS_HOLD = 120, BUS_START = 1.2, BUS_CAR = 7, BUS_LEN = 12, SYNC_GAP = 20;
// Bussin etuoikeus valoissa: uusin HFP-näyte on piirrettyä bussia noin 2 s edellä (transit.js HFP_DELAY),
// joten pysäytysviiva, jonka bussi on jo ylittänyt tai jolle se on matkalla vähintään BUS_COMMIT m/s
// (enintään BUS_SOON s päässä), saa vihreän ennen kuin piirretty bussi ehtii sille; vihreää on silloin
// jäljellä vähintään BUS_GREEN s. Valoissa seissyt bussi saa vihreän, kun uusin näyte liikkuu.
const BUS_GREEN = 4, BUS_COMMIT = 4, BUS_SOON = 2, BUS_MOVE = 1;
const ghosts = new Map(); // ajoneuvo → este

function newGhost(v) {
  return {
    ghost: true, bus: v, id: nextId++, type: -1, len: BUS_LEN, a: 1, b: 2, T: 1.5, s0: 2, fac: 1, vmax: BUS_VMAX,
    link: null, lane: 0, s: 0, v: 0, acc: 0, route: [], routeEnd: true, valid: null, lcFrom: 0, lcT: 1, lcCool: Infinity,
    wants: -1, seek: 0, yieldTo: null, go: null, held: false, passing: null, trail: [], checkAt: Infinity,
    stopT: 0, still: null, hold: null, holdD: 0, on: null, onS: 0,
  };
}

// Este ajoradalle L kohtaan s (tai pois, jos L puuttuu). Samalla ajoradalla este ei peräänny
// (sijainnin heilunta). Kohdalla oleva auto siirretään bussin taakse tai, jos sen keula on bussin
// edellä, bussin eteen.
function placeGhost(g, L, s, v) {
  if (g.link) {
    const list = g.link.cars[0], i = list.indexOf(g);
    if (i >= 0) list.splice(i, 1);
  }
  if (L && L === g.link) s = Math.max(s, g.s - 0.5);
  g.link = L;
  if (!L) return;
  g.s = s;
  g.v = v;
  const list = L.cars[0];
  for (const c of list) {
    if (c.s <= s - BUS_LEN - 0.3 || c.s - c.len >= s + 0.3) continue;
    c.s = c.s > s ? s + c.len + 0.3 : s - BUS_LEN - 0.3;
    c.v = Math.min(c.v, v);
  }
  list.sort((a, b) => a.s - b.s);
  insertSorted(list, g);
}

// Valo, jonka jonossa bussi on: tämän tai suorimman seuraavan ajoradan pysäytysviiva enintään
// BUS_QUEUE m edessä ([valo, matka] tai null).
function signalAhead(L, s) {
  for (const sig of L.signals) if (sig.s >= s - 1 && sig.s - s <= BUS_QUEUE && L.len - sig.s < AREA) return [sig, Math.max(0, sig.s - s)];
  const N = L.ahead;
  for (const sig of N?.signals ?? []) {
    const d = L.len - s + sig.s;
    if (d <= BUS_QUEUE && N.len - sig.s < AREA) return [sig, d];
  }
  return null;
}

// Valoryhmän kierron siirto (s) niin, että hetkellä t kierrossa ollaan kohdassa f; uusi jako vaihtuu
// edelleen kierron alussa.
function shiftCycle(G, t, f, now) {
  let delta = (((t - G.start - f) % G.cycle) + G.cycle) % G.cycle;
  if (delta > G.cycle / 2) delta -= G.cycle;
  if (Math.abs(delta) < 2 || now - (G.syncAt ?? -Infinity) < SYNC_GAP) return;
  G.start += delta;
  G.syncAt = now;
  if (G.next) G.switchAt = G.start + Math.ceil((now - G.start) / G.cycle) * G.cycle;
}

// Valon vaihe hetkellä t ilman bussin pitoa ja jaon vaihtoa (lightAt): 0 vihreä, 1 keltainen, 2 punainen.
function phaseAt(sig, t) {
  const G = sig.group, [a, b] = G.win.t[sig.axis][sig.side], f = (((t - G.start) % G.cycle) + G.cycle) % G.cycle;
  return f >= a && f < b ? 0 : f >= b && f < b + YELLOW ? 1 : 2;
}

// Vihreä bussin suunnalle hetkestä t vähintään BUS_GREEN s: kiertoa siirretään, jos valo ei muuten ole
// silloin vihreä (vihreä alkaa heti tai jatkuu). Ristikkäisen suunnan bussin etuoikeus pidetään, kunnes
// sen vihreä on käytetty.
function greenFor(sig, t) {
  const G = sig.group;
  sig.hold = 0;
  if (lightAt(sig, t, false) === 0 && phaseAt(sig, t + BUS_GREEN) === 0) return;
  if (G.busUntil > t && G.busAxis !== sig.axis) return;
  const [a, b] = G.win.t[sig.axis][sig.side], f = (((t - G.start) % G.cycle) + G.cycle) % G.cycle;
  const target = f >= a && f < b ? Math.max(a + 0.2, b - BUS_GREEN) : a + 0.2;
  let delta = (((t - G.start - target) % G.cycle) + G.cycle) % G.cycle;
  if (delta > G.cycle / 2) delta -= G.cycle;
  G.start += delta;
  G.syncAt = t;
  if (G.next) G.switchAt = G.start + Math.ceil((t - G.start) / G.cycle) * G.cycle;
  G.busUntil = t + BUS_GREEN;
  G.busAxis = sig.axis;
}

// Pysäytysviivat, jotka bussi uusimman näytteen (x, y) mukaan on jo ylittänyt piirretyn kohdan (L, s)
// jälkeen tai joille se on matkalla (nopeus spd vähintään BUS_COMMIT, enintään BUS_SOON s): ajorata ja
// sen kaksi seuraavaa (suorimmat).
function signalsAhead(L, s, x, y, hx, hy, spd) {
  let m = null;
  for (const X of [L, ...L.next, ...(L.ahead?.next ?? [])]) {
    const c = busOn(X, x, y, hx, hy);
    if (c && (!m || c[3] < m[3])) m = c;
  }
  if (!m) return [];
  const [L2, s2] = m, reach = spd >= BUS_COMMIT ? spd * BUS_SOON : 0, out = [];
  const path = L2 === L ? [[L, s, s2 + reach]] : L.next.includes(L2) ? [[L, s, Infinity], [L2, -Infinity, s2 + reach]]
    : L.ahead?.next.includes(L2) ? [[L, s, Infinity], [L.ahead, -Infinity, Infinity], [L2, -Infinity, s2 + reach]] : [];
  for (const [X, from, to] of path) for (const sig of X.signals) if (sig.s > from && sig.s <= to) out.push(sig);
  return out;
}

// Esteet ja valojen tahdistus piirretyistä busseista (piirtokerran alussa, t = simuloinnin aika).
function updateBusGhosts(t) {
  const live = new Set(), wall = Date.now(), [cx, cy] = domainRef, R = RADIUS + SIM_MARGIN;
  for (const [v, S] of busSamples()) {
    const last = S[S.length - 1];
    if (v.x == null || !v.heading || wall - last.t > 30000 || Math.hypot(v.x - cx, v.y - cy) > R) continue;
    let g = ghosts.get(v), m = null;
    // Ensin edellinen ajorata ja sen jatkot (bussi liikkuu vähän piirtokertojen välillä).
    for (const L of g?.on ? [g.on, ...g.on.next] : []) {
      const c = busOn(L, v.x, v.y, v.heading[0], v.heading[1]);
      if (c && (!m || c[3] < m[3])) m = c;
    }
    m ??= matchBus(v.x, v.y, v.heading[0], v.heading[1]);
    if (!m) continue;
    const [L, s] = m, speed = v.vx != null ? Math.hypot(v.vx, v.vy) : last.spd, atStop = last.stop || last.door;
    if (!g) ghosts.set(v, (g = newGhost(v)));
    live.add(v);
    if (g.on && g.on !== L && g.on.junction) {
      const J = g.on.junction, h = J.group.get(g.on);
      J.res[h] = Math.max(J.res[h], simTime + (JUNCTION_SIZE + BUS_LEN) / Math.max(speed, 5));
    }
    placeGhost(g, atStop || L.busLane || L.len < INNER ? null : L, s, speed);
    // Pysäytysviivan ohitus punaista vastaan.
    if (g.on === L && speed > 3) {
      for (const sig of L.signals) if (g.onS < sig.s && s >= sig.s && lightAt(sig, t, false) === 2) {
        const [a, b] = sig.group.win.t[sig.axis][sig.side], f = (t - sig.group.start) % sig.group.cycle;
        shiftCycle(sig.group, t, f > b ? b - 1 : a + 1, t);
      }
    }
    g.on = L;
    g.onS = s;
    // Uusin näyte: jo ylitetyt tai pian ylitettävät pysäytysviivat saavat vihreän.
    const hdg = last.hdg != null ? [Math.sin(last.hdg * D2R), Math.cos(last.hdg * D2R)] : v.heading;
    for (const sig of signalsAhead(L, s, last.x, last.y, hdg[0], hdg[1], last.spd ?? 0)) greenFor(sig, t);
    // Valojen edessä seisova bussi: punainen, kunnes uusin näyte liikkuu (vihreä ennen piirretyn lähtöä).
    if (speed < 0.5 && !atStop) g.still ??= t;
    const queue = speed < 0.5 && !atStop && t - g.still <= BUS_HOLD ? signalAhead(L, s) : null;
    if (queue && (last.spd ?? 0) > BUS_MOVE && !last.stop && !last.door) {
      greenFor(queue[0], t);
      g.hold = null;
    } else if (queue) {
      [g.hold, g.holdD] = queue;
      g.hold.hold = t + 1.5;
    } else if (g.hold && speed > 1.5) {
      const sig = g.hold;
      sig.hold = 0;
      if (t - g.still >= 3) shiftCycle(sig.group, t - 1 - (g.holdD / BUS_CAR) * BUS_START, sig.group.win.t[sig.axis][sig.side][0], t);
      g.hold = null;
    }
    if (speed >= 0.5 || atStop) g.still = null;
  }
  for (const [v, g] of ghosts) {
    if (live.has(v)) continue;
    placeGhost(g, null, 0, 0);
    if (g.hold) g.hold.hold = 0;
    ghosts.delete(v);
  }
}

// ------------------------------------------------------------ pysäköinti

// Näkyvällä alueella (VIEW m kartan keskipisteestä) autot eivät katoa eivätkä ilmesty tyhjästä.
// Reittinsä päättävä henkilö- tai pakettiauto pysäköi reitin varrella (enintään PARK_AHEAD m) olevan
// pysäköintialueen vapaaseen ruutuun (OSM, build_data.py:n traffic_parking); muiden reitti jatkuu
// katuverkkoon poistumatta (stay), kunnes ne ovat alueen ulkopuolella, ja umpikujan päässä auto
// kääntyy takaisin. Pihoista ja katuverkosta alueelle tulevat (updateEntries) lähtevät pysäköinti-
// alueelta; jos pysäköityä autoa ei ole, ne jäävät tulematta. Pysäköintialue täytetään osittain
// (PARK_FILL), kun se tulee simuloitavalle alueelle. Ruutuun ajetaan ajoradalta käyrää pitkin ruudun
// edessä olevaan kohtaan (PARK_AISLE m) ja siitä suoraan, ruudusta peruutetaan sinne kääntyen ja
// ajetaan ajoradalle (PARK_SPEED m/s).
const LOT_REACH = 60; // m: pysäköintialueen ruudut ovat enintään noin näin kaukana kytketystä ajoradasta
const VIEW = RADIUS + 150, PARK_AHEAD = 300, PARK_FILL = [0.3, 0.7], PARK_SPEED = 3, PARK_AISLE = 5, PARK_NEAR = 70;
const PARK_DRAW = 700; // m: pysäköidyt autot piirretään näin lähellä keskipistettä (kauempana ne ovat pieniä)
// Pysäköidyn auton korkeus on maanpinta sen kohdalla: korkein keskikohdasta ja nurkista (puolileveys
// PARK_HALF m), laskettuna piirtokerroittain enintään PARK_HEIGHT_MS ms.
const PARK_HALF = 0.9, PARK_HEIGHT_MS = 1;
const RESERVED = { reserved: true }; // ruutu varattu tulevalle autolle
let lots = [], movers = [], viewRef = null;
const viewPos = [0, 0];
const inView = (x, y) => !!viewRef && (x - viewRef[0]) ** 2 + (y - viewRef[1]) ** 2 < VIEW * VIEW;
const boxInView = ([x0, y0, x1, y1]) => inView(x0, y0) && inView(x0, y1) && inView(x1, y0) && inView(x1, y1);
const boxNearView = ([x0, y0, x1, y1]) => !!viewRef
  && Math.max(x0 - viewRef[0], 0, viewRef[0] - x1) ** 2 + Math.max(y0 - viewRef[1], 0, viewRef[1] - y1) ** 2 < VIEW * VIEW;
const carInView = (c) => { posOn(c.link, c.s, laneLat(c.link, c.lane), viewPos); return inView(viewPos[0], viewPos[1]); };
const slotPose = (lot, k) => [lot.slots[3 * k], lot.slots[3 * k + 1], Math.sin(lot.slots[3 * k + 2]), Math.cos(lot.slots[3 * k + 2])];

// Pysäköity auto ruudussa: ulkonäkö, kohta ja suunta sekä ajorata, jonka korkeus kelpaa sille.
function parkedCar(look, [x, y, hx, hy], J, js) {
  return { type: look.type, model: look.model, len: look.len, color: look.color, box: look.box, x, y, hx, hy, J, js };
}

function fillLot(lot) {
  if (lot.filled) return;
  lot.filled = true;
  const share = rand(...PARK_FILL), [J, js] = lot.joins.find(([L]) => domain.has(L)) ?? lot.joins[0];
  for (let k = 0; k < lot.cars.length; k++) {
    if (!lot.cars[k] && Math.random() < share) lot.cars[k] = parkedCar(vehicleLook(J, true), slotPose(lot, k), J, js);
  }
}

// Reitin loppu näkyvällä alueella: vapaa ruutu reitin varrella olevalta pysäköintialueelta, tai reitti
// jatkuu.
function planEnd(c) {
  if (c.type <= 1) {
    const chain = [c.link, ...c.route];
    for (let k = 0, d = -c.s; k < chain.length && d < PARK_AHEAD; d += chain[k].len, k++) {
      for (const [s, lot] of chain[k].lots ?? []) {
        if ((k === 0 && s < c.s + 15) || d + s > PARK_AHEAD || !lot.filled) continue;
        const slot = lot.cars.indexOf(null);
        if (slot < 0) continue;
        lot.cars[slot] = RESERVED;
        c.park = { L: chain[k], s, lot, slot };
        c.route.length = k;
        c.routeEnd = true;
        c.valid = null;
        return;
      }
    }
  }
  c.routeEnd = false;
  c.stay = true;
  extendRoute(c);
}

// Kuutiollinen Bézier-käyrä (p: x0, y0, …, x3, y3) kohdassa u: [x, y, suunnan x, suunnan y].
function bezier(p, u, out) {
  const v = 1 - u, a = v * v * v, b = 3 * v * v * u, cc = 3 * v * u * u, d = u * u * u;
  const da = -3 * v * v, db = 3 * v * v - 6 * v * u, dc = 6 * v * u - 3 * u * u, dd = 3 * u * u;
  const tx = da * p[0] + db * p[2] + dc * p[4] + dd * p[6], ty = da * p[1] + db * p[3] + dc * p[5] + dd * p[7], l = Math.hypot(tx, ty) || 1;
  out[0] = a * p[0] + b * p[2] + cc * p[4] + d * p[6];
  out[1] = a * p[1] + b * p[3] + cc * p[5] + d * p[7];
  out[2] = tx / l;
  out[3] = ty / l;
  return out;
}

// Käyrä kohdasta A suuntaan ta kohtaan B suunnasta tb.
function curve([ax, ay], [tax, tay], [bx, by], [tbx, tby]) {
  const k = Math.hypot(bx - ax, by - ay) / 3;
  return [ax, ay, ax + tax * k, ay + tay * k, bx - tbx * k, by - tby * k, bx, by];
}

// Suora A → B, auton suunta kääntyy h0:sta h1:een (peruuttaessa).
function line([ax, ay], [bx, by], h0, h1, u, out) {
  const a0 = Math.atan2(h0[0], h0[1]);
  let da = Math.atan2(h1[0], h1[1]) - a0;
  da -= Math.round(da / (2 * Math.PI)) * 2 * Math.PI;
  out[0] = ax + (bx - ax) * u;
  out[1] = ay + (by - ay) * u;
  out[2] = Math.sin(a0 + da * u);
  out[3] = Math.cos(a0 + da * u);
  return out;
}

// Liike (pysäköinti, lähtö tai umpikujassa kääntyminen): osuudet [kesto (s), kohta(u, out)].
function addMover(m) {
  m.t = 0;
  m.total = m.legs.reduce((a, [dur]) => a + dur, 0);
  movers.push(m);
}

// Auto kääntyy ruutuunsa (true), jos se on ruudun lähellä (PARK_NEAR m) ja ruutu on yhä vapaana;
// muuten varaus puretaan.
function startPark(c) {
  const { L, s, lot, slot } = c.park;
  const [sx, sy, hx, hy] = slotPose(lot, slot), h = [hx, hy], S = [sx, sy], Q = [sx - hx * PARK_AISLE, sy - hy * PARK_AISLE];
  const back = Math.max(0, c.s - c.len / 2), R = posOn(c.link, back, laneLat(c.link, c.lane), [0, 0]);
  if (Math.hypot(Q[0] - R[0], Q[1] - R[1]) > PARK_NEAR || (lot.cars[slot] !== RESERVED && lot.cars[slot] !== null)) {
    if (lot.cars[slot] === RESERVED) lot.cars[slot] = null;
    c.park = null;
    return false;
  }
  removeCar(c);
  lot.cars[slot] = RESERVED;
  const p = curve(R, tangentAt(c.link, back), Q, h);
  addMover({
    kind: "park", look: parkedCar(c, [sx, sy, hx, hy], L, s), lot, slot, J: L, js: s,
    legs: [[Math.max(1.5, Math.hypot(Q[0] - R[0], Q[1] - R[1]) / PARK_SPEED), (u, o) => bezier(p, smooth(u), o)],
      [(2 * PARK_AISLE) / PARK_SPEED, (u, o) => line(Q, S, h, h, smooth(u), o)]],
  });
  return true;
}

// Pysäköity auto lähtee ajoradalle L kohtaan s (oikeanpuoleisin kaista; koko auto ajoradalla).
function startUnpark(lot, slot, L, s) {
  const car = lot.cars[slot], h = [car.hx, car.hy], S = [car.x, car.y], Q = [car.x - car.hx * PARK_AISLE, car.y - car.hy * PARK_AISLE];
  s = clamp(s, Math.min(car.len / 2, L.len / 2), Math.max(L.len - car.len / 2 - 0.1, L.len / 2));
  lot.cars[slot] = RESERVED;
  const R = posOn(L, s, laneLat(L, 0), [0, 0]), out = [R[0] - Q[0], R[1] - Q[1]], l = Math.hypot(...out) || 1, dir = [out[0] / l, out[1] / l];
  const p = curve(Q, dir, R, tangentAt(L, s));
  addMover({
    kind: "unpark", look: car, lot, slot, J: L, js: s, to: [L, 0, s + car.len / 2],
    legs: [[(2 * PARK_AISLE) / PARK_SPEED, (u, o) => line(S, Q, h, dir, smooth(u), o)],
      [Math.max(1.5, l / PARK_SPEED), (u, o) => bezier(p, smooth(u), o)]],
  });
}

// Umpikujan päässä käännytään vastakkaiselle ajoradalle (sen oikeanpuoleisimmalle kaistalle).
function startTurn(c) {
  const L = c.link, P = L.pair, back = Math.max(0, L.len - c.len / 2);
  removeCar(c);
  const A = posOn(L, back, laneLat(L, c.lane), [0, 0]), B = posOn(P, c.len / 2 + 1, laneLat(P, 0), [0, 0]), ta = tangentAt(L, back);
  // Kaari ulottuu vain vähän tien pään yli, jottei kääntyvä auto osu sen takana olevaan rakennukseen; jos
  // se silti osuisi, build_data.py on siirtänyt umpikujan päätä taaksepäin (traffic_dead_ends, sama kaari).
  const tb = tangentAt(P, 0), k = 3 * Math.max(2, 0.6 * Math.hypot(B[0] - A[0], B[1] - A[1]));
  const p = [A[0], A[1], A[0] + ta[0] * k / 3, A[1] + ta[1] * k / 3, B[0] - tb[0] * k / 3, B[1] - tb[1] * k / 3, B[0], B[1]];
  addMover({ kind: "turn", look: c, J: L, js: L.len, to: [P, 0, Math.min(c.len + 1, P.len - 0.01)], legs: [[4, (u, o) => bezier(p, u, o)]] });
}

// Liikkeet etenevät; valmis pysäköinti jää ruutuun, ja lähtijä tai kääntyjä siirtyy kaistalle, kun
// siellä on tilaa.
function stepMovers(dt) {
  for (let i = movers.length - 1; i >= 0; i--) {
    const m = movers[i];
    m.t = Math.min(m.t + dt, m.total);
    if (m.t < m.total) continue;
    if (m.kind === "park") {
      m.lot.cars[m.slot] = m.look;
    } else {
      const [L, lane, s] = m.to, list = L.cars[lane];
      if (!domain.has(L) || carCount >= MAX_CARS) {
        if (m.lot) m.lot.cars[m.slot] = m.look; // ei tilaa: jää ruutuun
        movers.splice(i, 1);
        continue;
      }
      if (list.some((o) => o.s > s - m.look.len - 3 && o.s - o.len < s + 3)) continue; // odottaa rakoa
      const c = newCar(L, lane, s, 2, m.look);
      c.origin = m.kind; // pysäköintialueelta tai umpikujasta (vianetsintä)
      insertSorted(list, c);
      carCount++;
      if (m.lot) m.lot.cars[m.slot] = null;
    }
    movers.splice(i, 1);
  }
}

// Kohta liikkeen ajassa: [x, y, hx, hy].
function moverPose(m, out) {
  let t = m.t;
  for (let i = 0; i < m.legs.length; i++) {
    const [dur, at] = m.legs[i];
    if (t <= dur || i === m.legs.length - 1) return at(Math.min(1, t / dur), out);
    t -= dur;
  }
  return out;
}

// Pihasta tai katuverkosta näkyvälle alueelle tuleva: auto lähtee lähimmältä pysäköintialueelta, jolla
// on pysäköityjä autoja, tältä tai enintään PARK_AHEAD m:n päässä olevalta ajoradalta (alueen kautta
// kulkeva liikenne tulee siten lähikaduille).
function unparkFor(L, s) {
  const seen = new Set([L]);
  let ring = [[L, 0]];
  for (let depth = 0; ring.length && depth < 6; depth++) {
    let best = null;
    for (const [A, d] of ring) {
      for (const [js, lot] of A.lots ?? []) {
        const dist = A === L ? Math.abs(js - s) : d;
        if (!lot.filled || dist > PARK_AHEAD || (best && dist >= best[0]) || !domain.has(A)) continue;
        const slot = lot.cars.findIndex((c) => c && c !== RESERVED);
        if (slot >= 0) best = [dist, A, js, lot, slot];
      }
    }
    if (best) {
      // Umpikujaan päin lähtevä kääntyisi sen päässä: lähdetään alueen muulle kytketylle ajoradalle.
      const [, A, js, lot, slot] = best, alt = A.dead ? lot.joins.find(([J]) => !J.dead && domain.has(J)) : null;
      if (alt) startUnpark(lot, slot, alt[0], alt[1]);
      else startUnpark(lot, slot, A, js);
      return true;
    }
    const next = [];
    for (const [A, d] of ring) {
      for (const B of [...A.next, ...A.prev]) {
        const db = d + (A === L ? L.len / 2 : A.len);
        if (seen.has(B) || db > PARK_AHEAD) continue;
        seen.add(B);
        next.push([B, db]);
      }
    }
    ring = next;
  }
  return false;
}

// ------------------------------------------------------------ simulointi

let domain = new Set(), domainRef = null, entries = [], nextId = 1, simTime = 0, carCount = 0;
const SIM_EPOCH = Date.now() / 1000; // liikennevalojen vaihe kulkee simuloinnin ajassa

// Ajoradat keskipisteen ympäriltä; poistuvien autot pois ja uudet täytetään valmiiksi.
function updateDomain(cx, cy) {
  domainRef = [cx, cy];
  const R = RADIUS + SIM_MARGIN, next = new Set();
  for (const L of links) {
    const [x0, y0, x1, y1] = L.box;
    const dx = Math.max(x0 - cx, 0, cx - x1), dy = Math.max(y0 - cy, 0, cy - y1);
    if (dx * dx + dy * dy < R * R) next.add(L);
  }
  for (const L of domain) {
    if (next.has(L)) continue;
    for (const list of L.cars) { carCount -= list.filter((c) => !c.ghost).length; list.length = 0; }
    L.target = L.fit = L.laneZ = L.lift = L.shown = L.shownLift = null;
    // Alueelta poistuvan pysäköintialueen autot ja ruudut tyhjennetään.
    for (const [, lot] of L.lots ?? []) {
      if (!lot.filled || lot.joins.some(([J]) => next.has(J))) continue;
      lot.cars.fill(null);
      lot.filled = false;
    }
  }
  movers = movers.filter((m) => next.has(m.J) && (!m.lot || m.lot.filled));
  const added = [...next].filter((L) => !domain.has(L));
  domain = next;
  for (const L of added) {
    L.target = L.fit = L.laneZ = L.lift = L.shown = L.shownLift = L.wait = null;
    L.retryAt = L.holdAt = 0;
    L.partial = false;
  }
  updateEntries();
  for (const L of added) {
    populate(L);
    for (const [, lot] of L.lots ?? []) fillLot(lot);
  }
}

// Autoja tulee alueelle (1) edeltäjiltä, jotka eivät ole alueella: liittymään tulevista se osa, joka
// jatkaa tälle ajoradalle, ja (2) avoimessa liittymässä (katuverkko, verkon reuna) katuverkosta se
// määrä, jonka liittymästä lähtevät ajoradat saavat enemmän kuin siihen tulee. Vastaavasti avoimessa
// liittymässä osa tulijoista poistuu katuverkkoon (extendRoute).
function updateEntries() {
  entries = [];
  const all = (L) => Array.from({ length: L.lanes }, (_, i) => i);
  for (const L of domain) {
    const a = L.a, inA = nodeIn[a], outA = nodeOut[a], scale = Math.max(inA, outA);
    if (L.flow <= 0 || scale <= 0) continue;
    // Katuverkosta tulevat: asuntokadulla ja muulla kadulla pihoista ajoradan varrelta, muualla alusta.
    const source = nodeOpen[a] ? (L.flow * Math.max(0, outA - inA)) / outA : 0;
    if (source > 0) entries.push({ link: L, rate: source, lanes: all(L), local: L.kind >= 3 });
    let rate = 0;
    const lanes = new Set();
    for (const P of L.prev) {
      if (domain.has(P)) continue;
      rate += (P.flow * L.flow) / scale;
      P.nextMap.get(L).forEach((j) => { if (j >= 0) lanes.add(j); });
    }
    if (rate > 0 && lanes.size) entries.push({ link: L, rate, lanes: [...lanes], local: false });
  }
}

// Kaistojen painot: hiljaisella tiellä oikea kaista on suosituin, ruuhkassa kaikki tasaisesti.
function laneWeights(L, lanes) {
  const perLane = L.flow / Math.max(1, L.lanes), alpha = Math.max(0, 1.2 - perLane / 800);
  return lanes.map((i) => Math.exp(-alpha * i));
}

function pickWeighted(items, weights) {
  let total = weights.reduce((a, w) => a + w, 0), r = Math.random() * total;
  for (let i = 0; i < items.length; i++) {
    r -= weights[i];
    if (r <= 0) return items[i];
  }
  return items[items.length - 1];
}

// Reitti eteenpäin liittymien lähtevien ajoratojen määrien suhteessa. Avoimessa liittymässä osa
// poistuu katuverkkoon (liittymään tulevien ja siitä lähtevien määrien erotus); silloin reitti päättyy.
function extendRoute(c) {
  c.valid = null;
  if (c.routeEnd) return;
  let L = c.route.length ? c.route[c.route.length - 1] : c.link;
  let ahead = c.link.len - c.s + c.route.reduce((a, R) => a + R.len, 0);
  while (ahead < ROUTE_AHEAD) {
    // Ei paluuta reitillä olleelle ajoradalle eikä U-käännöstä lyhyiden ajoratojen kautta (erillisten
    // ajoratojen risteyksessä kaksi vasenta käännöstä): liittymän sisäinen kierto lukitsisi liittymän.
    // Ajorata, jolta pääsee vain kääntymään takaisin (esim. erillisten ajoratojen välinen yhdyskatu), on
    // U-käännös, ja liikenneympyrästä poistutaan viimeistään kolmen neljänneksen kierroksen jälkeen.
    // Viimeisen REVISIT s aikana ajetulle ajoradalle (korttelin kierto) ja kokonaan näkyvän alueen
    // sisällä olevaan umpikujaan ajetaan vain, jos muuta vaihtoehtoa ei ole tai (henkilö- ja
    // pakettiauto) umpikujassa voi pysäköidä; kääntöpaikan silmukkaa ennemmin palataan takaisin
    // tulosuuntaan. Kuorma-auto ja rekka ajavat näkyvälle alueelle ulottuvaan umpikujaan vasta, jos
    // muuta vaihtoehtoa ei ole, äskettäin ajettukaan: niiden U-käännös ei mahdu kadulle osumatta pihoihin
    // ja rakennuksiin. Näkyvää umpikujaa (käännös näkyy, ja autot jonoutuvat sen päähän) ennemmin
    // jatketaan ajoradalle, joka tulkitaan U-käännökseksi (esim. eritasoliittymän ramppi, kun auto ajoi
    // 80 m:n sisällä vastakkaiseen suuntaan), mutta ei suoraan vastakkaiselle ajoradalle.
    const all = L.next.filter((N) => L.nextMap.get(N).some((j) => j >= 0));
    const ring = (N) => N.roundabout && ringTurn(c, N) > RING_MAX;
    const ok = all.filter((N) => !uTurn(c, N) && !leadsBack(c, N) && !ring(N));
    const recent = (N) => c.seen?.get(N) > simTime - REVISIT, fresh = ok.filter((N) => !recent(N));
    const park = (N) => c.type <= 1 && N.deadLots.some((lot) => lot.filled && lot.cars.includes(null));
    const deadOk = (N) => (c.type <= 1 ? !boxInView(N.deadBox) || park(N) : !boxNearView(N.deadBox));
    const open = fresh.filter((N) => !N.dead || deadOk(N)), back = all.filter((N) => !recent(N));
    const thru = c.type > 1 ? ok.filter((N) => !N.dead || deadOk(N)) : [];
    const around = back.filter((N) => N !== L.pair && (!N.dead || deadOk(N)) && !ring(N));
    const cand = open.length ? open : thru.length ? thru : around.length ? around : fresh.length ? fresh : back.length ? back : ok.length ? ok : all;
    const exit = nodeOpen[L.b] && !c.stay ? Math.max(0, nodeIn[L.b] - nodeOut[L.b]) : 0;
    const N = cand.length ? pickWeighted([...cand, null], [...cand.map((n) => Math.max(n.flow, 1)), cand.length ? exit : 1]) : null;
    if (!N) { c.routeEnd = true; break; }
    c.route.push(N);
    ahead += N.len;
    L = N;
  }
  c.valid = null;
}

const U_TURN = 80; // m: näin lyhyen matkan sisällä vastakkaiseen suuntaan kääntyminen on U-käännös
const REVISIT = 120; // s: näin äskettäin ajetulle ajoradalle ei palata, jos muuta vaihtoehtoa on
const RING_MAX = 1.5 * Math.PI; // rad: liikenneympyrässä käännytään enintään näin paljon ennen poistumista

// Reitin jatko ajoradalle N johtaa vain U-käännökseen: jokainen N:n jatko kääntyy takaisin. Umpikuja
// (dead) ei ole tällainen: näkyvän alueen ulkopuolella auto poistuu sen päässä.
function leadsBack(c, N) {
  if (N.dead) return false;
  c.route.push(N);
  const back = N.next.every((M) => uTurn(c, M));
  c.route.pop();
  return back;
}

// Liikenneympyrässä jo käännytty kulma (rad), jos reitti jatkuu ajoradalle N: suunnanmuutos ympyrän
// peräkkäisten ajoratojen alusta N:n loppuun.
function ringTurn(c, N) {
  const chain = [N];
  for (let r = c.route.length - 1; r >= 0 && c.route[r].roundabout; r--) chain.unshift(c.route[r]);
  if (chain.length === c.route.length + 1 && c.link.roundabout) {
    chain.unshift(c.link);
    const trail = c.trail ?? [];
    for (let t = 0; t < trail.length && trail[t].link.roundabout; t++) chain.unshift(trail[t].link);
  }
  let turn = 0, [px, py] = tangentAt(chain[0], 0);
  for (const X of chain) {
    for (const s of [0, X.len]) {
      const [tx, ty] = tangentAt(X, s);
      turn += Math.atan2(px * ty - py * tx, px * tx + py * ty);
      [px, py] = [tx, ty];
    }
  }
  return Math.abs(turn);
}

function uTurn(c, N) {
  if (N === c.link || c.route.includes(N)) return true;
  const [nx, ny] = tangentAt(N, Math.min(N.len, 10));
  let d = 0;
  for (let r = c.route.length - 1; r >= -1 && d < U_TURN; r--) {
    const A = r >= 0 ? c.route[r] : c.link, [ax, ay] = tangentAt(A, Math.max(0, A.len - 10));
    if (ax * nx + ay * ny < -0.8) return true;
    d += r >= 0 ? A.len : c.s;
  }
  return false;
}

// Kaistat, joilta reitti jatkuu vaihtamatta kaistaa (ajoradan kaista → boolean). Jos sellaista ei
// ole, kelpaavat kaistat, jotka jatkuvat seuraavalle ajoradalle (kaistaa vaihdetaan myöhemmin).
function validLanes(c) {
  if (c.valid) return c.valid;
  c.valid = validChain([c.link, ...c.route]);
  return c.valid;
}

// Kelpaavat kaistat ketjun ensimmäisellä ajoradalla (validLanes).
function validChain(chain) {
  let valid = new Array(chain[chain.length - 1].lanes).fill(true);
  for (let r = chain.length - 2; r >= 0; r--) {
    const A = chain[r], m = A.nextMap.get(chain[r + 1]);
    let v = Array.from({ length: A.lanes }, (_, i) => m[i] >= 0 && valid[m[i]]);
    if (!v.some(Boolean)) v = Array.from({ length: A.lanes }, (_, i) => m[i] >= 0);
    if (!v.some(Boolean)) v = new Array(A.lanes).fill(true);
    valid = v;
  }
  return valid;
}

// Matka (m), jonka kaista jatkuu reitillä ilman kaistanvaihtoa.
function laneRunway(c) {
  let d = c.link.len - c.s, lane = c.lane, A = c.link;
  for (const N of c.route) {
    const j = A.nextMap.get(N)[lane];
    if (j < 0) return d;
    d += N.len;
    lane = j;
    A = N;
  }
  return Infinity;
}

// Kaista, jolle auto siirtyy seuraavalle reitin ajoradalle (crossOver), tai -1: kaistan jatko; liittymän
// sisäisellä lyhyellä ajoradalla (erillisten ajoratojen risteys) kaistaa ei ehdi vaihtaa, joten auto ajaa
// suoraan lähimmälle kaistalle, jolta sen reitti jatkuu. Tallessa autolla, kunnes kaista tai reitti muuttuu.
function entryLane(c) {
  const L = c.link, N = c.route[0], e = c.entry;
  if (!N) return -1;
  if (e && e.L === L && e.N === N && e.lane === c.lane) return e.j;
  const j = laneInto(L, c.lane, c.route, 0);
  c.entry = { L, N, lane: c.lane, j };
  return j;
}

// Kaista reitin ajoradalle route[r] ajoradan L kaistalta lane (entryLane).
function laneInto(L, lane, route, r) {
  const N = route[r];
  let j = L.nextMap.get(N)[lane];
  if (j >= 0 && N.len < INNER && route.length > r + 1) {
    const valid = validChain(r ? route.slice(r) : route);
    if (!valid[j]) {
      let best = -1;
      for (let i = 0; i < N.lanes; i++) if (valid[i] && (best < 0 || Math.abs(i - j) < Math.abs(best - j))) best = i;
      if (best >= 0) j = best;
    }
  }
  return j;
}

function vehicleShares(L) {
  // Kadulla Espoon liikennemäärän raskaan liikenteen osuus (puolet kuorma-autoja, puolet rekkoja),
  // asuntokadulla vain vähän pakettiautoja.
  if (L.kind >= 2) return L.heavy != null ? [70, L.heavy * 5, L.heavy * 5] : L.kind === 4 ? [60, 5, 0] : [70, 15, 5];
  const sd = L.near[0]?.[0];
  if (!sd?.luokat) return DEFAULT_SHARES;
  const t = summary?.time ?? localTime(Date.now()), h = Math.floor(t.minutes / 60), arr = sd.luokat[t.type];
  return [arr[h * 3], arr[h * 3 + 1], arr[h * 3 + 2]];
}

const CAR_COLORS = ["#f2f3f1", "#1f2326", "#b9bec3", "#6e757b", "#2f5d8a", "#a8302c", "#1f3550", "#4d6b57", "#d9d4c7", "#e8e8e6", "#2b2b2b", "#8d939a"].map(col);
const CAB_COLORS = ["#f2f3f1", "#c62828", "#1f4e8c", "#e8e8e6", "#2b2f33", "#e07b1a", "#9aa1a8"].map(col);
const BOX_COLORS = ["#f2f3f1", "#e1e4e6", "#c9ced2", "#f2f3f1", "#3b5f8f", "#a33a2d"].map(col);
// Tesla Model 3: osuus henkilöautoista, pituus (m) ja tavalliset värit yleisyyden mukaan (valkoinen,
// musta, hopeanharmaa, sininen, punainen, tummanharmaa).
const TESLA_SHARE = 0.1, TESLA_LEN = 4.72;
const TESLA_COLORS = ["#eef0ee", "#18191b", "#5f6468", "#1d3c78", "#a1121a", "#3b3e42"].map(col), TESLA_WEIGHTS = [30, 20, 20, 14, 8, 8];

// Ajoneuvon laji, malli, pituus ja värit ajoradan osuuksien mukaan (parked: vain henkilö- ja
// pakettiautoja). Henkilöautoista TESLA_SHARE on Tesla Model 3 -malleja Teslan väreissä.
function vehicleLook(L, parked = false) {
  const [pa, ka, rekka] = vehicleShares(L), r = Math.random() * 1000;
  let type = r < rekka ? 3 : r < rekka + ka ? 2 : r < rekka + ka + pa ? 1 : 0;
  if (parked && type > 1) type = 0;
  const T = TYPES[type], tesla = type === 0 && Math.random() < TESLA_SHARE, pick = (arr) => arr[(Math.random() * arr.length) | 0];
  return {
    type, model: tesla ? "tesla" : null, len: tesla ? TESLA_LEN : rand(...T.len),
    color: tesla ? pickWeighted(TESLA_COLORS, TESLA_WEIGHTS) : type === 0 ? pick(CAR_COLORS)
      : type === 1 ? (Math.random() < 0.7 ? CAR_COLORS[0] : pick(CAR_COLORS)) : pick(CAB_COLORS),
    box: pick(BOX_COLORS),
  };
}

function newCar(L, lane, s, v, look = vehicleLook(L)) {
  const T = TYPES[look.type];
  const c = {
    id: nextId++, type: look.type, model: look.model, len: look.len, a: T.a * rand(0.85, 1.15), b: T.b, T: rand(...T.T), s0: T.s0,
    fac: rand(0.93, 1.09), vmax: T.vmax, color: look.color, box: look.box,
    link: L, lane, s, v, acc: 0, route: [], routeEnd: false, valid: null, lcFrom: 0, lcT: 1, lcCool: 0, wants: -1, seek: 0, yieldTo: null,
    go: null, held: false, passing: null, park: null, stay: false,
    trail: [], entry: null, path: null, seen: new Map([[L, simTime]]), checkAt: simTime + Math.random() * LC_CHECK, scr: null, scrAt: 0,
  };
  extendRoute(c);
  return c;
}

function insertSorted(list, c) {
  let i = list.length;
  while (i > 0 && list[i - 1].s > c.s) i--;
  list.splice(i, 0, c);
}

// Ajoradan täyttö sille kuuluvalla määrällä (tiheys = määrä / nopeus), kun se tulee alueelle.
function populate(L) {
  if (L.flow <= 0 || carCount >= MAX_CARS) return;
  const lanes = Array.from({ length: L.lanes }, (_, i) => i), w = laneWeights(L, lanes), wsum = w.reduce((a, x) => a + x, 0);
  const v = Math.max(L.speed, 3);
  for (const i of lanes) {
    const k = (L.flow * (w[i] / wsum)) / 3600 / v; // autoa metrillä
    if (k <= 0) continue;
    let s = Math.random() / k;
    while (s < L.len && carCount < MAX_CARS) {
      const c = newCar(L, i, s, Math.min(v * rand(0.93, 1.07), L.vmax * 1.15));
      // Reitti, jolle auto pääsee omalta kaistaltaan (muuten se joutuisi heti vaihtamaan kaistaa).
      for (let k = 0; k < 4 && !validLanes(c)[i]; k++) {
        c.route = [];
        c.routeEnd = false;
        extendRoute(c);
      }
      insertSorted(L.cars[i], c);
      carCount++;
      s += Math.max(c.len + c.s0 + 0.6 * v * c.T, (1 / k) * rand(0.5, 1.5));
    }
  }
}

function trySpawn(e) {
  const L = e.link, v0 = L.speed;
  // Näkyvällä alueella auto ei ilmesty tyhjästä: se lähtee pysäköintialueelta (unparkFor) tai jää
  // tulematta. Alueen reunan tulijat tulevat näkymän ulkopuolelta.
  const at = e.local ? rand(0.1, 0.9) * L.len : 0;
  posOn(L, at, 0, viewPos);
  if (inView(viewPos[0], viewPos[1])) return unparkFor(L, at);
  const probe = { link: L, s: 0, route: [], routeEnd: false, valid: null };
  extendRoute(probe);
  const valid = validLanes(probe), lanes = e.lanes.filter((i) => valid[i]);
  const pool = lanes.length ? lanes : e.lanes;
  // Reitin kaistat painojen mukaisessa satunnaisjärjestyksessä; jos ne ovat täynnä, muut kaistat
  // (auto vaihtaa kaistaa myöhemmin), jottei määrä vähene.
  const order = [], weights = laneWeights(L, pool), left = [...pool];
  while (left.length) {
    const pick = pickWeighted(left, left.map((i) => weights[pool.indexOf(i)]));
    order.push(pick);
    left.splice(left.indexOf(pick), 1);
  }
  for (const i of e.lanes) if (!order.includes(i)) order.push(i);
  // Pihasta tuleva auto kadun varrelle hiljaisessa kohdassa (lähtee liikkeelle hitaasti).
  if (e.local) {
    const lane = order[0], list = L.cars[lane], s = at;
    const [lead, back] = neighbours(L, lane, s);
    if ((lead && lead.s - lead.len - s < 15) || (back && s - 5 - back.s < 10 + back.v * 2)) return false;
    const c = newCar(L, lane, s, Math.min(v0, 4));
    insertSorted(list, c);
    carCount++;
    return true;
  }
  for (const lane of order) {
    const [gap, vAhead] = spaceAhead(L, lane);
    const v = Math.min(v0, vAhead + 2), room = 4 + 0.6 * v * 1.3;
    if (gap < room) continue;
    if (arriving(L, lane, room + 5)) continue;
    const c = newCar(L, lane, 0, v * rand(0.95, 1.02));
    c.route = probe.route;
    c.routeEnd = probe.routeEnd;
    c.valid = null;
    insertSorted(L.cars[lane], c);
    carCount++;
    return true;
  }
  return false;
}

// Tila kaistan alusta edellä ajavan perään ([m, sen nopeus]); lyhyellä ajoradalla katsotaan myös
// seuraavat ajoradat, joille kaista jatkuu.
function spaceAhead(L, lane, depth = 0) {
  const first = L.cars[lane][0];
  if (first) return [first.s - first.len, first.v];
  if (depth > 2 || L.len > 120) return [Infinity, Infinity];
  let best = [Infinity, Infinity];
  for (const N of L.next) {
    const j = L.nextMap.get(N)[lane];
    if (j < 0 || !domain.has(N)) continue;
    const [g, v] = spaceAhead(N, j, depth + 1);
    if (L.len + g < best[0]) best = [L.len + g, v];
  }
  return best;
}

// Tuleeko alueella olevalta edeltäjältä auto kaistan alkuun lähemmäs kuin d metriä.
function arriving(L, lane, d) {
  for (const P of L.prev) {
    if (!domain.has(P)) continue;
    P.nextMap.get(L).forEach((j, i) => {
      if (j !== lane) return;
      const last = P.cars[i][P.cars[i].length - 1];
      if (last && P.len - last.s < d) d = -1;
    });
    if (d < 0) return true;
  }
  return false;
}

// Liikennevalo punaisella tai keltaisella autolle (left: kääntyy risteysalueen läpi vasemmalle).
const redAt = (sig, t, left = false) => lightAt(sig, t, left) !== 0;

// Onko suuntaryhmällä h autoa liittymän edessä (jonon ensimmäinen enintään 20 m ajoradan lopusta).
function waitingAt(J, h) {
  for (const [X, g] of J.group) {
    if (g !== h || !domain.has(X)) continue;
    for (const list of X.cars) if (list.length && X.len - list[list.length - 1].s < 20) return true;
  }
  return false;
}

// Saako auto ajaa tasoristeykseen: muiden suuntaryhmien varaukset ovat päättyneet, ja väistävällä
// etuajo-oikeutetun tulijan saapumiseen on vähintään YIELD_GAP s (myös sitä edeltävältä ajoradalta).
function mayEnter(c, J) {
  const g = J.group.get(c.link), mine = J.waiting[g];
  for (let h = 0; h < J.res.length; h++) {
    if (h === g) continue;
    if (J.res[h] > simTime) return false;
    // Kauan odottanut toinen ryhmä ensin (väistävää odotetaan pidempään). Valoissa vuorot jakavat valot:
    // punaista odottava ei pysäytä vihreällä ajavia. Odotus unohdetaan, jos ryhmällä ei enää ole autoa
    // liittymän edessä (odottaja poistui muuta kautta).
    if (J.signal) continue;
    const waited = simTime - J.waiting[h];
    if (waited > (J.yields.size && h > 0 ? FAIR_WAIT_YIELD : FAIR_WAIT) && J.waiting[h] < mine) {
      if (waitingAt(J, h)) return false;
      J.waiting[h] = Infinity;
    }
  }
  if (!J.yields.has(c.link) || simTime - mine > FAIR_WAIT_YIELD) return true;
  for (const M of J.major) {
    for (const [X, extra] of [[M, 0], ...M.prev.map((P) => [P, M.len])]) {
      if (!domain.has(X)) continue;
      for (const list of X.cars) {
        const o = list[list.length - 1];
        if (!o || (extra && o.route[0] !== M)) continue;
        const d = X.len - o.s + extra;
        if (d < 12 || d < o.v * YIELD_GAP) return false;
      }
    }
  }
  return true;
}

// Edellä ajava: [väli (m), nopeus]. Ajoradan lopusta jatketaan reitin seuraavalle kaistalle;
// kaista, joka ei jatku reitillä, päättyy esteeseen, ja valot ja vetoketju lisäävät esteitä.
function leaderOf(c, list, k, t) {
  let gap = Infinity, vl = 0;
  if (k + 1 < list.length) {
    const l = list[k + 1];
    gap = l.s - l.len - c.s;
    vl = l.v;
  } else {
    let dist = c.link.len - c.s, lane = c.lane, A = c.link;
    for (let r = 0; r <= c.route.length && dist < LOOK; r++) {
      const N = c.route[r];
      if (!N) break; // reitti päättyy: auto poistuu ajoradan lopussa
      const j = A.nextMap.get(N)[lane];
      if (j < 0) { gap = dist - 1; vl = 0; break; } // kaista päättyy
      if (!domain.has(N)) break;
      const first = N.cars[j][0];
      if (first) { gap = dist + first.s - first.len; vl = first.v; break; }
      dist += N.len;
      lane = j;
      A = N;
    }
  }
  // Valot tällä ja seuraavalla ajoradalla: pysäytysviivalla odotetaan oman suunnan punaisen ja
  // keltaisen ajan (risteysalueen läpi vasemmalle kääntyvä oman vaiheensa), ja vihreälläkin, jos
  // risteysalueen jälkeen ei ole tilaa (roomAhead) tai alueella jo olevat tai vasemmalle kääntyvän
  // vastaantulevat ovat tiellä (pathClear). Keltaisella ajetaan, jos pysähtyminen ei onnistuisi
  // mukavasti; jos tilaa ei ole, jarrutetaan kovemminkin. Odottava ei ole vetoketjussa vuorossa (held).
  c.held = false;
  for (let r = 0; r < 2; r++) {
    const A = r ? c.route[0] : c.link;
    if (!A?.signals.length) continue;
    for (const sig of A.signals) {
      const d = (r ? c.link.len : 0) + sig.s - c.s;
      if (d < 0 || d > 150 || d >= gap || c.go === sig) continue;
      const left = turnsLeft(c, sig, r), red = redAt(sig, t, left);
      let wait = red;
      if (!red && A.len - sig.s < AREA && d < 15 + (c.v * c.v) / (2 * c.b)) {
        const lane = r ? c.link.nextMap.get(A)[c.lane] : c.lane;
        wait = lane >= 0 && (!roomAhead(c, A, lane, sig.s, r) || !pathClear(c, A, d + A.len - sig.s, r, t, left));
      }
      if (!wait) {
        if ((c.v * c.v) / (2 * c.b * 1.6) + 1 > d) c.go = sig; // ajaa valosta: ei enää pysähtyisi mukavasti
        continue;
      }
      if ((c.v * c.v) / (2 * (red ? c.b * 1.6 : 6)) > d) { c.go = sig; continue; } // ei ehdi pysähtyä
      gap = d;
      vl = 0;
      c.held = true;
    }
  }
  // Liittymä ajoradan lopussa: odotetaan, kunnes siihen saa ajaa (mayEnter) ja sen jälkeen on tilaa
  // (roomAhead). Valon edessä odotetaan pysäytysviivalla eikä risteysalueella; alueella jo olevan tila
  // tarkistettiin pysäytysviivalla. Luvan saanut, joka ei enää ehtisi pysähtyä, jatkaa (varaus tehdään
  // risteyksen ylittäessä, crossOver).
  const J = c.link.junction;
  if (J && c.route.length && c.passing !== J) {
    const L = c.link, sig = L.signals.find((g) => g.s > c.s && L.len - g.s < AREA);
    const inside = !sig && (L.area || L.signals.some((g) => L.len - g.s < AREA));
    const dist = (sig ? sig.s : L.len - STOP_BACK) - c.s;
    if (dist < APPROACH && dist < gap) {
      if (mayEnter(c, J) && (inside || roomAhead(c, L, c.lane, sig ? sig.s : L.len, 0))) {
        if (dist < (c.v * c.v) / (2 * c.b) + 4) c.passing = J;
      } else {
        gap = Math.max(0.1, dist);
        vl = 0;
        c.held = true;
        const g = J.group.get(L);
        if (dist < 15 && J.waiting[g] === Infinity) J.waiting[g] = simTime; // jonon ensimmäinen odottaa
      }
    }
  }
  // Viereiseltä kaistalta tälle kaistalle pakosta vaihtava (päättyvä kaista): sille jätetään tilaa.
  const m = c.yieldTo;
  if (m && m.link === c.link && m.wants === c.lane && m.s > c.s) {
    const g = Math.max(m.s - m.len - c.s, 1);
    if (g < gap) { gap = g; vl = Math.min(m.v, c.v); }
  }
  // Vetoketju: saman kaistan muilta tulijoilta liittymää lähempänä oleva.
  const N = c.route[0], dist = c.link.len - c.s;
  if (N && dist < ZIP && N.zip && domain.has(N)) {
    const j = c.link.nextMap.get(N)[c.lane];
    const feeders = j >= 0 ? N.zip[j] : null;
    if (feeders) {
      for (const [F, lane] of feeders) {
        if (F === c.link && lane === c.lane) continue;
        // Lähin, joka on liittymää lähempänä kuin tämä auto ja jatkaa samalle kaistalle (valoissa tai
        // liittymässä odottava ja sen takana jonottavat eivät ole vuorossa).
        let held = -Infinity;
        for (const o of F.cars[lane]) if (o.held) held = o.s;
        for (const o of F.cars[lane]) {
          const rem = F.len - o.s;
          if (rem >= dist || o.route[0] !== N || F.nextMap.get(N)[o.lane] !== j) continue;
          if (o.s <= held) continue;
          const g = dist - rem - o.len;
          if (g < gap) { gap = g; vl = o.v; }
          break;
        }
      }
    }
  }
  return [gap, vl];
}

// Toivenopeus: ajoradan nopeus, kaarteet ja seuraavan ajoradan nopeus ajoissa jarruttaen.
function desiredSpeed(c) {
  const L = c.link;
  let v0 = Math.min(L.speed * c.fac, c.vmax, L.vmax * 1.2) * (1 - (c.seek ?? 0));
  if (c.park?.L === L) v0 = Math.min(v0, PARK_SPEED + Math.sqrt(2 * c.b * Math.max(0, c.park.s - c.s)));
  const j0 = segmentAt(L, c.s);
  for (let j = j0 + 1; j < L.n; j++) {
    const d = L.s[j] - c.s;
    if (d > 150) break;
    if (L.vcurve[j] < v0) v0 = Math.min(v0, Math.sqrt(L.vcurve[j] ** 2 + 2 * c.b * d));
  }
  const N = c.route[0];
  if (N) {
    const vn = Math.min(N.speed * c.fac, N.vcurve[Math.min(1, N.n - 1)]);
    if (vn < v0) v0 = Math.min(v0, Math.sqrt(vn * vn + 2 * c.b * (L.len - c.s)));
  }
  // Liittymän käännös: käännöksen nopeuteen ennen kaaren alkua ja kaarella.
  const path = pathOf(c), T = path.list[path.cur].out, on = turnAt(path.list, path.cur, c.s);
  if (T && T.v < v0) v0 = Math.min(v0, Math.sqrt(T.v * T.v + 2 * c.b * Math.max(0, L.len - T.d0 - c.s)));
  if (on && on[1] < on[0].D / 2) v0 = Math.min(v0, on[0].v);
  return Math.max(v0, 1);
}

function idm(c, v0, gap, vl) {
  const v = c.v;
  const free = v <= v0 ? c.a * (1 - (v / v0) ** 4) : -c.b * (1 - (v0 / v) ** 2);
  if (gap === Infinity) return free;
  const ss = c.s0 + Math.max(0, v * c.T + (v * (v - vl)) / (2 * Math.sqrt(c.a * c.b)));
  return clamp(free - c.a * (ss / Math.max(gap, 0.1)) ** 2, -9, c.a);
}

// Kaistanvaihdon tarkistus: [uusi edellä ajava, uusi takana tuleva] kohdekaistalla.
function neighbours(L, lane, s) {
  const list = L.cars[lane];
  let i = 0;
  while (i < list.length && list[i].s <= s) i++;
  return [list[i] ?? null, list[i - 1] ?? null];
}

function safeChange(c, target, bSafe, minGap, t) {
  const L = c.link, [lead, back] = neighbours(L, target, c.s);
  if (lead && lead.s - lead.len - c.s < minGap) return null;
  if (back && c.s - c.len - back.s < minGap) return null;
  if (back) {
    const accBack = idm(back, desiredSpeed(back), c.s - c.len - back.s, c.v);
    if (accBack < -bSafe) return null;
  }
  const gap = lead ? lead.s - lead.len - c.s : Infinity;
  const own = idm(c, desiredSpeed(c), gap, lead ? lead.v : 0);
  if (own < -bSafe) return null;
  return own;
}

function changeLane(c, target) {
  const L = c.link, list = L.cars[c.lane];
  list.splice(list.indexOf(c), 1);
  const visual = laneLat(L, c.lane) + c.lcFrom * (1 - smooth(c.lcT));
  c.lane = target;
  c.lcFrom = visual - laneLat(L, target);
  c.lcT = 0;
  c.lcCool = simTime + LC_COOLDOWN;
  insertSorted(L.cars[target], c);
}

function considerLaneChange(c, t) {
  const L = c.link;
  if (c.lcT < 1 || L.lanes < 2) return;
  const valid = validLanes(c);
  if (!valid[c.lane]) {
    // Pakollinen vaihto kohti lähintä kelpaavaa kaistaa; mitä lähempänä kaistan loppu, sitä pienempi väli kelpaa.
    let best = -1;
    for (let i = 0; i < L.lanes; i++) if (valid[i] && (best < 0 || Math.abs(i - c.lane) < Math.abs(best - c.lane))) best = i;
    if (best < 0) return;
    const runway = laneRunway(c), target = c.lane + Math.sign(best - c.lane), urgency = clamp(1 - (runway - 40) / 800, 0, 1);
    if (safeChange(c, target, 3 + 4 * urgency, 0.5 + 3 * (1 - urgency), t) != null) {
      changeLane(c, target);
      c.wants = -1;
      c.seek = 0;
      return;
    }
    // Ei mahtunut: hidastetaan hieman, jotta kohdekaistan autot ohittavat ja väliin jää rako.
    c.seek = urgency > 0.2 ? 0.1 + 0.15 * urgency : 0;
    c.wants = urgency > 0.4 ? target : -1; // kiireellisen vaihtajan taakse jätetään tilaa
    // Liittymä on jo kohdalla: ajetaan ohi (toinen reitti, jolle oma kaista jatkuu), jos sellainen on.
    if (runway < 30 && c.route.length) {
      const A = c.route.length > 1 && runway > L.len - c.s ? c.route[0] : L;
      const alt = A.next.find((N) => A.nextMap.get(N)[A === L ? c.lane : L.nextMap.get(c.route[0])[c.lane]] >= 0);
      if (alt) {
        c.route.length = A === L ? 0 : 1;
        c.route.push(alt);
        c.routeEnd = false;
        extendRoute(c);
        c.wants = -1;
      }
    }
    return;
  }
  c.wants = -1;
  c.seek = 0;
  // Vapaaehtoisesti ei vaihdeta liittymän käännöksen kaarella (keula tai perä).
  const path = pathOf(c);
  if (simTime < c.lcCool || L.kind > 2 || L.len - c.s < 60 || c.s < c.len || turnAt(path.list, path.cur, c.s) || turnAt(path.list, path.cur, c.s - c.len)) return;
  const k = L.cars[c.lane].indexOf(c), [gap, vl] = leaderOf(c, L.cars[c.lane], k, t);
  const v0 = desiredSpeed(c), now = idm(c, v0, gap, vl);
  let choice = -1, score = 0;
  for (const target of [c.lane - 1, c.lane + 1]) {
    if (target < 0 || target >= L.lanes || !valid[target]) continue;
    const acc = safeChange(c, target, 2, 3 + 0.3 * c.v, t);
    if (acc == null) continue;
    // Ohitus vasemmalle, kun hidas edellä ajava jarruttaa; oikealle palataan, kun se ei hidasta.
    const gain = target > c.lane ? acc - now - 0.3 : acc - now + 0.25 - (c.v < 0.9 * v0 ? 0.3 : 0);
    if (target > c.lane && c.v > 0.97 * v0) continue;
    if (gain > score) { score = gain; choice = target; }
  }
  if (choice >= 0) changeLane(c, choice);
}

function removeCar(c) {
  const list = c.link.cars[c.lane], i = list.indexOf(c);
  if (i >= 0) list.splice(i, 1);
  carCount--;
  if (c.park?.lot.cars[c.park.slot] === RESERVED) c.park.lot.cars[c.park.slot] = null;
}

// Ajoradan loppu ylitetty: seuraavalle ajoradalle reitin mukaan, tai pois, jos se ei ole alueella.
function crossOver(c) {
  if (!c.route.length) extendRoute(c);
  const L = c.link;
  if (!c.route.length && c.park && startPark(c)) return;
  // Näkyvällä alueella reitti ei pääty: jatketaan (stay) tai käännytään umpikujassa takaisin.
  const shown = inView(L.x[L.n - 1], L.y[L.n - 1]);
  if (!c.route.length && shown) {
    c.routeEnd = false;
    c.stay = true;
    extendRoute(c);
    if (!c.route.length && L.pair && domain.has(L.pair)) { startTurn(c); return; }
  }
  let N = c.route[0], j = N ? L.nextMap.get(N)[c.lane] : -1;
  // Kaista ei jatku reitille: suunta, johon se jatkuu.
  if (N && j < 0) {
    const alt = L.next.find((M) => L.nextMap.get(M)[c.lane] >= 0 && domain.has(M));
    if (alt) {
      c.route = [alt];
      c.routeEnd = false;
      extendRoute(c);
      N = alt;
      j = L.nextMap.get(N)[c.lane];
    }
  }
  if (!N || j < 0 || !domain.has(N)) {
    if (shown && N && j < 0) { c.s = L.len - 0.01; c.v = 0; return; } // odottaa kaistanvaihtoa
    removeCar(c);
    return;
  }
  j = entryLane(c);
  // Liittymässä toiselta ajoradalta juuri tullut on edellä: odotetaan, ettei autoja ole päällekkäin.
  const first = N.cars[j][0];
  if (first && first.s - first.len < c.s - L.len + 0.3) {
    c.s = L.len - 0.01;
    c.v = Math.min(c.v, first.v);
    return;
  }
  const list = L.cars[c.lane];
  list.splice(list.indexOf(c), 1);
  if (L.junction) {
    const J = L.junction, g = J.group.get(L);
    J.res[g] = Math.max(J.res[g], simTime + (JUNCTION_SIZE + c.len) / Math.max(c.v, 5));
    J.waiting[g] = Infinity;
  }
  c.passing = null;
  // Edelliset ajoradat piirtoa varten (auton perä ja liittymän käännöksen kaari, turnOf). Kesken oleva
  // kaistanvaihto jatkuu uudella ajoradalla (sivusiirto kaistan keskeltä).
  c.trail.unshift({ link: L, lane: c.lane, next: j });
  c.trail.length = Math.min(c.trail.length, 8);
  c.s -= L.len;
  c.link = N;
  c.lane = j;
  c.route.shift();
  c.seen.set(N, simTime);
  if (c.seen.size > 40) for (const [X, t] of c.seen) if (t < simTime - REVISIT) c.seen.delete(X);
  c.wants = -1;
  c.seek = 0;
  extendRoute(c);
  // Reitti päättyy tähän näkyvällä alueella: pysäköinti tai jatko heti, jotta seuraava käännös tiedetään.
  if (!c.route.length && !c.park && inView(N.x[N.n - 1], N.y[N.n - 1])) planEnd(c);
  insertSorted(N.cars[j], c);
}

const due = [], stuck = [];

function step(dt) {
  simTime += dt;
  const t = SIM_EPOCH + simTime;
  // Pakosta kaistaa vaihtavan takana kohdekaistalla tuleva jättää sille tilaa.
  for (const L of domain) {
    for (const list of L.cars) {
      for (const c of list) {
        c.yieldTo = null;
        if (c.wants >= 0) due.push(c);
      }
    }
  }
  for (const m of due) {
    // Vieressä ajavat jatkavat ohi; ensimmäinen kokonaan takana oleva jättää tilaa.
    const [, back] = neighbours(m.link, m.wants, m.s - m.len - 0.5);
    if (back && m.s - back.s < 40 + m.len) back.yieldTo = m;
  }
  due.length = 0;
  for (const L of domain) {
    for (const list of L.cars) {
      for (let k = 0; k < list.length; k++) {
        const c = list[k];
        if (c.ghost) continue; // bussi (updateBusGhosts)
        const [gap, vl] = leaderOf(c, list, k, t);
        c.acc = idm(c, desiredSpeed(c), gap, vl);
      }
    }
  }
  const crossing = [];
  for (const L of domain) {
    for (const list of L.cars) {
      for (let k = list.length - 1; k >= 0; k--) {
        const c = list[k];
        if (c.ghost) continue;
        const v = c.v + c.acc * dt;
        if (v < 0) { c.s += (c.v * c.v) / (-2 * c.acc || 1); c.v = 0; } else { c.s += ((c.v + v) / 2) * dt; c.v = v; }
        const lead = list[k + 1];
        if (lead && c.s > lead.s - lead.len - 0.3) { c.s = Math.max(c.s - c.v * dt, lead.s - lead.len - 0.3); c.v = Math.min(c.v, lead.v); }
        if (c.lcT < 1) c.lcT = Math.min(1, c.lcT + dt / LC_TIME);
        c.stopT = c.v < 0.3 ? (c.stopT ?? 0) + dt : 0;
        if (c.stopT > STUCK_LIMIT) stuck.push(c);
        if (c.s > L.len) crossing.push(c);
      }
    }
  }
  crossing.sort((a, b) => b.s - b.link.len - (a.s - a.link.len));
  for (const c of crossing) crossOver(c);
  // Pysäköintialueen kohdalla auto kääntyy ruutuun (planEnd).
  for (const L of domain) {
    for (const list of L.cars) {
      for (let k = list.length - 1; k >= 0; k--) {
        const c = list[k];
        if (c.park?.L === L && c.s >= c.park.s - 1) startPark(c);
      }
    }
  }
  stepMovers(dt);
  // Jumiin jäänyt poistuu, paitsi näkyvällä alueella, jossa se saa uuden reitin.
  for (const c of stuck) {
    if (!carInView(c)) { removeCar(c); continue; }
    c.stopT = 0;
    c.route.length = 0;
    c.routeEnd = false;
    extendRoute(c);
  }
  stuck.length = 0;
  for (const L of domain) for (const list of L.cars) for (const c of list) if (c.checkAt <= simTime) due.push(c);
  for (const c of due) {
    c.checkAt = simTime + LC_CHECK * rand(0.8, 1.2);
    // Reittiä jatketaan auton edetessä (pitkällä ajoradalla se ei alussa ulotu sen loppuun).
    const ahead = c.link.len - c.s + c.route.reduce((a, R) => a + R.len, 0);
    if (!c.routeEnd && ahead < ROUTE_AHEAD) extendRoute(c);
    if (c.stay && !carInView(c)) c.stay = false;
    // Reitti päättyy näkyvällä alueella: pysäköinti tai reitti jatkuu.
    const E = c.route.length ? c.route[c.route.length - 1] : c.link;
    if (c.routeEnd && !c.park && ahead < PARK_AHEAD + 100 && inView(E.x[E.n - 1], E.y[E.n - 1])) planEnd(c);
    considerLaneChange(c, t);
  }
  due.length = 0;
  // Tulevien autojen kertymä on ajoradalla, jotta se säilyy, kun tulijat lasketaan uudelleen.
  for (const e of entries) {
    const L = e.link, key = e.local ? "creditLocal" : "credit";
    L[key] += (e.rate / 3600) * dt * rand(0.4, 1.6);
    if (e.retryAt > simTime) continue;
    while (L[key] >= 1 && carCount < MAX_CARS) {
      if (!trySpawn(e)) {
        L[key] = Math.min(L[key], 3);
        e.retryAt = simTime + 2; // ei tilaa tai pysäköityä autoa: uusi yritys hetken päästä
        break;
      }
      L[key] -= 1;
    }
  }
}

// ------------------------------------------------------------ mallit

// Mallit kuten transit.js: x poikittain, y pituussuunnassa (keula +y), z ylöspäin, origo pohjan
// keskellä. Värillinen kori on valkoinen, ja sen väri tulee instanssista.
function carBody() {
  const s = new Shape(), w = col("#ffffff"), hl = 2.25, hw = 0.9;
  s.box(-hw, hw, -hl, hl, 0.22, 0.76, w);
  s.hexa([[-hw, 0.95, 0.76], [hw, 0.95, 0.76], [hw, hl, 0.76], [-hw, hl, 0.76],
    [-hw, 0.95, 0.96], [hw, 0.95, 0.96], [hw, hl - 0.05, 0.84], [-hw, hl - 0.05, 0.84]], w);
  s.hexa([[-hw, -hl, 0.76], [hw, -hl, 0.76], [hw, -1.4, 0.76], [-hw, -1.4, 0.76],
    [-hw, -hl + 0.05, 0.93], [hw, -hl + 0.05, 0.93], [hw, -1.4, 0.96], [-hw, -1.4, 0.96]], w);
  s.box(-0.7, 0.7, -1.15, 0.3, 1.44, 1.5, w);
  return s.geometry();
}

function carTrim() {
  const s = new Shape(), hl = 2.25, hw = 0.9;
  s.hexa([[-hw + 0.06, -1.42, 0.96], [hw - 0.06, -1.42, 0.96], [hw - 0.06, 0.95, 0.96], [-hw + 0.06, 0.95, 0.96],
    [-0.72, -1.2, 1.45], [0.72, -1.2, 1.45], [0.72, 0.33, 1.45], [-0.72, 0.33, 1.45]], P.glass);
  for (const sx of [-1, 1]) {
    for (const y of [-1.42, 1.42]) s.cyl("x", sx * (hw - 0.1), y, 0.32, 0.32, 0.22, P.tire, 8);
    s.box(sx * 0.42, sx * 0.8, hl - 0.02, hl + 0.03, 0.55, 0.68, P.light);
    s.box(sx * 0.45, sx * 0.85, -hl - 0.03, -hl + 0.02, 0.6, 0.72, P.red);
  }
  return s.geometry();
}

// Tesla Model 3: matala viistoperä ilman maskia (keula viettää alas), korkeampi perä ja yhtenäinen
// lasikatto tuulilasista takalasiin; ei logoja. Pituus 4,72 m, leveys 1,85 m, korkeus 1,44 m.
function teslaBody() {
  const s = new Shape(), w = col("#ffffff"), hl = 2.36, hw = 0.93;
  s.hexa([[-hw, -hl, 0.22], [hw, -hl, 0.22], [hw, hl, 0.22], [-hw, hl, 0.22],
    [-hw, -hl + 0.04, 0.88], [hw, -hl + 0.04, 0.88], [hw, hl - 0.2, 0.66], [-hw, hl - 0.2, 0.66]], w);
  s.box(-hw + 0.06, hw - 0.06, -hl + 0.04, -hl + 0.32, 0.88, 0.92, w); // takaluukun reuna
  return s.geometry();
}

function teslaTrim() {
  const s = new Shape(), hl = 2.36, hw = 0.93;
  s.hexa([[-hw + 0.05, -hl + 0.32, 0.88], [hw - 0.05, -hl + 0.32, 0.88], [hw - 0.05, 0.95, 0.72], [-hw + 0.05, 0.95, 0.72],
    [-0.74, -1.0, 1.4], [0.74, -1.0, 1.4], [0.74, -0.05, 1.44], [-0.74, -0.05, 1.44]], P.glass);
  for (const sx of [-1, 1]) {
    for (const y of [-1.45, 1.43]) s.cyl("x", sx * (hw - 0.1), y, 0.33, 0.33, 0.22, P.tire, 8);
    s.box(sx * 0.5, sx * 0.86, hl - 0.24, hl - 0.12, 0.6, 0.66, P.light);
    s.box(sx * 0.38, sx * 0.88, -hl - 0.03, -hl + 0.02, 0.74, 0.82, P.red);
  }
  return s.geometry();
}

function vanBody() {
  const s = new Shape(), w = col("#ffffff"), hl = 2.65, hw = 0.98;
  s.box(-hw, hw, -hl, 1.55, 0.3, 2.35, w);
  s.hexa([[-hw, 1.55, 0.3], [hw, 1.55, 0.3], [hw, hl, 0.3], [-hw, hl, 0.3],
    [-hw, 1.55, 2.0], [hw, 1.55, 2.0], [hw, hl - 0.05, 1.05], [-hw, hl - 0.05, 1.05]], w);
  return s.geometry();
}

function vanTrim() {
  const s = new Shape(), hl = 2.65, hw = 0.98;
  s.hexa([[-hw - 0.01, 1.62, 1.12], [hw + 0.01, 1.62, 1.12], [hw + 0.01, 2.35, 1.12], [-hw - 0.01, 2.35, 1.12],
    [-hw - 0.01, 1.58, 1.98], [hw + 0.01, 1.58, 1.98], [hw + 0.01, 1.62, 1.98], [-hw - 0.01, 1.62, 1.98]], P.glass);
  for (const sx of [-1, 1]) {
    for (const y of [-1.75, 1.75]) s.cyl("x", sx * (hw - 0.1), y, 0.34, 0.34, 0.24, P.tire, 8);
    s.box(sx * 0.45, sx * 0.85, hl - 0.02, hl + 0.03, 0.7, 0.85, P.light);
    s.box(sx * 0.7, sx * 0.95, -hl - 0.03, -hl + 0.02, 0.6, 1.0, P.red);
  }
  return s.geometry();
}

// Kuorma-auto (9,5 m): värillinen ohjaamo ja valkoinen kori.
function truckCab(len) {
  const s = new Shape(), w = col("#ffffff"), hl = len / 2, hw = 1.25;
  s.box(-hw, hw, hl - 2.3, hl, 0.6, 3.0, w);
  return s.geometry();
}

function truckRest(len, box) {
  const s = new Shape(), hl = len / 2, hw = 1.25;
  if (box) s.box(-hw, hw, -hl, hl - 2.5, 0.9, 3.6, P.white);
  s.box(-0.5, 0.5, -hl + 0.3, hl - 0.2, 0.45, 0.9, P.dark);
  s.box(-hw + 0.05, hw - 0.05, hl - 0.08, hl + 0.02, 1.7, 2.7, P.glass);
  for (const sx of [-1, 1]) {
    for (const y of box ? [hl - 1.4, -hl + 2.0, -hl + 3.3] : [hl - 1.4, -hl + 1.3, -hl + 2.6]) s.cyl("x", sx * (hw - 0.2), y, 0.5, 0.5, 0.4, P.tire, 8);
    s.box(sx * 0.7, sx * 1.1, hl - 0.02, hl + 0.04, 0.75, 0.95, P.light);
  }
  return s.geometry();
}

// Rekan perävaunu (13,6 m): värillinen kori.
function trailerBody() {
  const s = new Shape(), w = col("#ffffff"), hl = 6.8, hw = 1.27;
  s.box(-hw, hw, -hl, hl, 1.15, 4.0, w);
  return s.geometry();
}

function trailerRest() {
  const s = new Shape(), hl = 6.8, hw = 1.27;
  s.box(-0.6, 0.6, -hl + 0.5, hl - 0.5, 0.8, 1.15, P.dark);
  for (const sx of [-1, 1]) {
    for (const y of [-hl + 1.2, -hl + 2.5, -hl + 3.8]) s.cyl("x", sx * (hw - 0.2), y, 0.5, 0.5, 0.4, P.tire, 8);
    s.box(sx * 0.8, sx * 1.15, -hl - 0.03, -hl + 0.02, 0.9, 1.2, P.red);
  }
  return s.geometry();
}

// Liikennevalo-opastin: tolppa ja kolmen lampun kotelo keltareunaisella taustalevyllä, lamput
// liikennettä kohti (+y). Varressa (arm) kotelo on dx m tolpan sivulla (+x on kuljettajan vasen) ja
// kiinni tolpassa varrella, eikä omaa tolppaa ole. Palava lamppu on oma mallinsa (pyöreä tai vasemmalle
// osoittava nuoli), jonka väri tulee instanssista; LAMP_Z: punaisen, keltaisen ja vihreän korkeus (m).
const LAMP_Z = [3.0, 2.7, 2.4];
function signalHead(dx = 0, arm = false) {
  const s = new Shape(), black = col("#16181a"), off = col("#2c2e30"), steel = col("#3a3d40");
  if (arm) s.box(0.06, dx - 0.33, -0.03, 0.03, 2.67, 2.73, steel);
  else s.box(-0.06, 0.06, -0.06, 0.06, 0, 3.3, steel);
  s.box(dx - 0.33, dx + 0.33, 0.06, 0.09, 2.08, 3.32, col("#e8b400"));
  s.box(dx - 0.29, dx + 0.29, 0.09, 0.11, 2.12, 3.28, black);
  s.box(dx - 0.19, dx + 0.19, 0.11, 0.33, 2.17, 3.23, black);
  for (const z of LAMP_Z) s.cyl("y", dx, 0.34, z, 0.11, 0.03, off);
  return s.geometry();
}

function lampRound() {
  const s = new Shape();
  s.cyl("y", 0, 0.355, 0, 0.115, 0.03, col("#ffffff"));
  return s.geometry();
}

// Nuoli kuljettajan vasemmalle (+x, kun opastin on kuljettajaa kohti).
function lampArrow() {
  const s = new Shape(), w = col("#ffffff");
  s.box(-0.1, 0.02, 0.34, 0.37, -0.025, 0.025, w);
  for (let k = 0; k < 4; k++) {
    const x = 0.02 + 0.025 * k, h = 0.085 - 0.02 * k;
    s.box(x, x + 0.025, 0.34, 0.37, -h, h, w);
  }
  return s.geometry();
}

// Hehku: pyöreä, reunoja kohti häipyvä piste, joka näyttää valon tilan kauempaakin.
function glowTexture() {
  const c = document.createElement("canvas");
  c.width = c.height = 64;
  const g = c.getContext("2d"), r = g.createRadialGradient(32, 32, 0, 32, 32, 32);
  r.addColorStop(0, "rgba(255, 255, 255, 1)");
  r.addColorStop(0.3, "rgba(255, 255, 255, 0.85)");
  r.addColorStop(1, "rgba(255, 255, 255, 0)");
  g.fillStyle = r;
  g.fillRect(0, 0, 64, 64);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

const CAPS = { car: 4000, van: 800, truck: 400, semi: 400, tesla: 800, signal: 600 };
const material = new THREE.MeshLambertMaterial({ vertexColors: true });
const LIGHT_COLORS = ["#35e05a", "#ffc61a", "#ff3b30"].map(col); // vihreä, keltainen, punainen
// Opastimet ovat todellista hieman suurempia (SIGNAL_SCALE), jotta ne erottuvat kartalla. Tolppa on
// aineiston mukaan ajoradan reunan ulkopuolella, tai SIGNAL_SIDE m oikeanpuoleisimman kaistan reunasta,
// jos reunaa ei löytynyt. Jos vasemmalla ei ole koroketta, nuoliopastin on oikean tolpan varressa
// SIGNAL_ARM m pääopastimen vieressä ajoradan puolella. Hehku on GLOW_PX kuvapistettä.
const SIGNAL_SCALE = 1.5, SIGNAL_SIDE = 0.8, SIGNAL_ARM = 0.75, GLOW_PX = 12;

function instanced(geometry, cap, colored, mat = material) {
  const mesh = new THREE.InstancedMesh(geometry, mat, cap);
  mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
  mesh.frustumCulled = false;
  mesh.count = 0;
  if (colored) mesh.setColorAt(0, CAR_COLORS[0]);
  return mesh;
}

// ------------------------------------------------------------ piirto ja ohjaus

export async function createTrafficModel(map, { url, visible: startVisible = true }) {
  const data = await fetch(url).then((r) => (r.ok ? r.json() : Promise.reject(new Error(`Liikennemalli ${r.status}`))));
  loadNetwork(data);
  const ids = [...new Set(stationDirs.map((sd) => sd.id))];

  const meshes = {
    car: instanced(carBody(), CAPS.car, true), carTrim: instanced(carTrim(), CAPS.car, false),
    tesla: instanced(teslaBody(), CAPS.tesla, true), teslaTrim: instanced(teslaTrim(), CAPS.tesla, false),
    van: instanced(vanBody(), CAPS.van, true), vanTrim: instanced(vanTrim(), CAPS.van, false),
    truckCab: instanced(truckCab(9.5), CAPS.truck, true), truck: instanced(truckRest(9.5, true), CAPS.truck, false),
    tractorCab: instanced(truckCab(6.2), CAPS.semi, true), tractor: instanced(truckRest(6.2, false), CAPS.semi, false),
    trailer: instanced(trailerBody(), CAPS.semi, true), trailerRest: instanced(trailerRest(), CAPS.semi, false),
  };
  const lampMaterial = new THREE.MeshBasicMaterial({ vertexColors: true });
  const signals = {
    head: instanced(signalHead(), CAPS.signal, false), side: instanced(signalHead(SIGNAL_ARM, true), CAPS.signal, false),
    lamp: instanced(lampRound(), CAPS.signal, true, lampMaterial), arrow: instanced(lampArrow(), CAPS.signal, true, lampMaterial),
  };
  const glowPos = new Float32Array(CAPS.signal * 3), glowCol = new Float32Array(CAPS.signal * 3);
  const glowGeometry = new THREE.BufferGeometry();
  glowGeometry.setAttribute("position", new THREE.BufferAttribute(glowPos, 3).setUsage(THREE.DynamicDrawUsage));
  glowGeometry.setAttribute("color", new THREE.BufferAttribute(glowCol, 3).setUsage(THREE.DynamicDrawUsage));
  const glow = new THREE.Points(glowGeometry, new THREE.PointsMaterial({
    map: glowTexture(), size: GLOW_PX, sizeAttenuation: false, vertexColors: true, transparent: true, depthWrite: false,
    blending: THREE.AdditiveBlending,
  }));
  glow.frustumCulled = false;
  const root = new THREE.Group();
  root.add(...Object.values(meshes), ...Object.values(signals), glow);
  root.visible = false;

  let visible = startVisible, active = false, unwatch = null, lamChanged = true, modelAt = 0, lastFrame = 0, acc = 0, busAt = 0;
  // ms piirtokertaa kohden (malli: viimeisin päivitys, bussit: sekunnin välein tehtävä käsittely)
  const timing = { korkeus: 0, simulointi: 0, piirto: 0, malli: 0, bussit: 0 };
  const listeners = [];
  const emit = () => { for (const fn of listeners) fn(); };

  function setActive(on) {
    if (on === active) return;
    active = on;
    if (on) {
      unwatch = watchLam(ids, () => { lamChanged = true; });
      updateModel();
      modelAt = performance.now();
    } else {
      unwatch?.();
      unwatch = null;
      for (const L of domain) { for (const list of L.cars) list.length = 0; L.target = L.fit = L.laneZ = L.lift = L.shown = L.shownLift = null; }
      for (const g of ghosts.values()) if (g.hold) g.hold.hold = 0;
      ghosts.clear();
      for (const lot of lots) if (lot.filled) { lot.cars.fill(null); lot.filled = false; }
      movers = [];
      domain = new Set();
      domainRef = null;
      entries = [];
      carCount = 0;
    }
    emit();
  }

  // Korkeusprofiilit piirtoalueen ajoradoille piirtokerroittain (HEIGHT_MS) keskipistettä lähimmistä
  // alkaen: puuttuvat (jos maastomallia ei vielä ole, uudelleen 3 s:n päästä) ja lähellä olevat
  // uudelleen HEIGHT_RECHECK-välein. Jono järjestetään sekunnin välein.
  let heightQueue = [], queueAt = -Infinity;
  function fillHeights(ctx, cx, cy) {
    const dist2 = (L) => {
      const [x0, y0, x1, y1] = L.box, dx = Math.max(x0 - cx, 0, cx - x1), dy = Math.max(y0 - cy, 0, cy - y1);
      return dx * dx + dy * dy;
    };
    const near = (RADIUS + 100) ** 2;
    const need = (L) => dist2(L) < near && (L.target
      ? ctx.now - L.heightAt > (L.kind <= 1 ? HEIGHT_RECHECK : HEIGHT_RECHECK_STREET)
      : ctx.now >= L.retryAt);
    if (ctx.now - queueAt > 1000) {
      heightQueue = [...domain].filter(need).map((L) => [dist2(L) + (L.target ? 4e6 : 0), L]).sort((a, b) => a[0] - b[0]).map(([, L]) => L);
      queueAt = ctx.now;
    }
    const t0 = performance.now();
    while (heightQueue.length && performance.now() - t0 < HEIGHT_MS) {
      const L = heightQueue.shift();
      if (!domain.has(L) || !need(L)) continue;
      if (!computeHeights(map, L, ctx)) L.retryAt = ctx.now + 3000; // maastomallia ei vielä ole
    }
  }

  // Maastomalli tarkentuu ruutu kerrallaan: ladatun ruudun alueella ajoratojen korkeusprofiilit ja
  // pysäköityjen autojen korkeudet lasketaan heti uudelleen (eikä vasta HEIGHT_RECHECK-välein), jottei
  // karkeammasta ruudusta laskettu korkeus jätä autoja maan alle.
  map.on("sourcedata", (e) => {
    const t = e.coord?.canonical;
    if (!t || !e.tile || e.sourceId !== map.getTerrain()?.source) return;
    const n = 2 ** t.z, lat = (y) => Math.atan(Math.sinh(Math.PI * (1 - (2 * y) / n))) / D2R;
    const x0 = ((t.x / n) * 360 - 180 - ORIGIN_LON) * M_LON, x1 = (((t.x + 1) / n) * 360 - 180 - ORIGIN_LON) * M_LON;
    const y0 = (lat(t.y + 1) - ORIGIN_LAT) * M_LAT, y1 = (lat(t.y) - ORIGIN_LAT) * M_LAT;
    const hit = ([bx0, by0, bx1, by1]) => bx0 < x1 && bx1 > x0 && by0 < y1 && by1 > y0;
    for (const L of domain) if (L.target && hit(L.box)) L.heightAt = 0;
    const now = performance.now();
    for (const lot of lots) if (lot.filled && hit(lot.box)) lot.demAt = now;
    queueAt = -Infinity;
  });
  // Siltojen aineisto latautui (bridges.js): sitä odottaneet ajoradat lasketaan heti.
  onSurfaceLoad((key) => {
    for (const L of domain) {
      if (!L.wait?.has(key)) continue;
      L.heightAt = 0;
      L.retryAt = 0;
    }
    queueAt = -Infinity;
  });

  const m4 = new THREE.Matrix4(), tmp = [0, 0], tmp2 = [0, 0];

  function put(mesh, colorOf, wx, wy, wz, yaw, pitch, k) {
    const i = mesh.count;
    if (i >= mesh.instanceMatrix.count) return false;
    mesh.count = i + 1;
    const a = mesh.instanceMatrix.array, o = i * 16;
    const cy = Math.cos(yaw), sy = Math.sin(yaw), cp = Math.cos(pitch), sp = Math.sin(pitch);
    a[o] = cy * k; a[o + 1] = sy * k; a[o + 2] = 0; a[o + 3] = 0;
    a[o + 4] = -sy * cp * k; a[o + 5] = cy * cp * k; a[o + 6] = sp * k; a[o + 7] = 0;
    a[o + 8] = sy * sp * k; a[o + 9] = -cy * sp * k; a[o + 10] = cp * k; a[o + 11] = 0;
    a[o + 12] = wx; a[o + 13] = wy; a[o + 14] = wz; a[o + 15] = 1;
    if (colorOf) mesh.setColorAt(i, colorOf);
    return true;
  }

  // Kohta auton keulasta (matkalla front) taaksepäin matkan d päässä sivusiirrolla lat (nykyisellä
  // ajoradalla): [x, y] out-taulukkoon ja korkeus (edellisillä ajoradoilla, jos auto on vasta siirtynyt),
  // tai null. Sivusiirto kaistan keskeltä (kaistanvaihto) on sama kaikilla ajoradoilla, ja liittymän
  // käännöksessä kohta on kaarella (turnOf).
  function pointBack(c, front, d, lat, out) {
    // off: sivusiirto ajoradan L kaistan lane keskeltä; edelliselle ajoradalle siirtyessä se lasketaan
    // kaistasta, jolle auto tuli (next), ja jatkuu sen ajoradan kaistalta, jolta auto lähti.
    let s = front - d, L = c.link, lane = c.lane, off = lat - laneLat(c.link, c.lane), k = -1;
    for (let i = 0; s < 0 && i < c.trail.length; i++) {
      const tr = c.trail[i];
      off += laneLat(L, lane) - laneLat(L, tr.next);
      L = tr.link;
      lane = tr.lane;
      s += L.len;
      k = i;
    }
    if (s < 0) s = Math.max(s, -5); // lyhyitä ajoratoja peräkkäin: jatketaan suoraan
    const la = laneLat(L, lane) + off, path = pathOf(c), t = turnAt(path.list, path.cur - 1 - k, s);
    if (t) turnPoint(t[0], t[1], la - laneLat(L, t[2]), out);
    else posOn(L, s, la, out);
    const h = heightOn(L, clamp(s, 0, L.len), la);
    return h == null ? null : h;
  }

  // off: auton pystyliikkeen ero tien korkeuteen (verticalOffset).
  function placePart(c, s, ctx, front, len, mesh, trim, color, lat, latBack, off) {
    const fz = pointBack(c, s, front, lat, tmp);
    const bz = pointBack(c, s, front + len, latBack, tmp2);
    if (fz == null || bz == null) return null;
    const fx = tmp[0], fy = tmp[1], bx = tmp2[0], by = tmp2[1];
    const mx = (fx + bx) / 2, my = (fy + by) / 2, lon = lonOf(mx), lat2 = latOf(my);
    const k = ctx.cosC / Math.cos(lat2 * D2R);
    const wx = (mercX(lon) - ctx.cmx) / ctx.sc, wy = -(mercY(lat2) - ctx.cmy) / ctx.sc;
    const wz = ((fz + bz) / 2 + off - ctx.centerElev + LIFT) * k;
    const yaw = Math.atan2(-(fx - bx), fy - by), pitch = Math.atan2(fz - bz, len);
    put(mesh, color, wx, wy, wz, yaw, pitch, k);
    put(trim, null, wx, wy, wz, yaw, pitch, k);
    return [wx, wy, wz, k];
  }

  // Auton pystyliike: keskikohdan korkeus seuraa tien korkeutta zc jousena, jonka kiihtyvyys on rajattu
  // (VERTICAL_ACC). Tien nousunopeus (rajattu kaltevuuteen 12 %) on mukana, joten mäessä auto ei jää
  // tiestä jälkeen, mutta profiilin muutos tai ajoratojen liitos tasoittuu; tien alle auto jää enintään
  // VERTICAL_SINK, eli tien noustessa se nousee heti mukana. Palauttaa eron tiehen (m).
  function verticalOffset(c, zc, ctx) {
    const dt = (ctx.now - (c.zAt ?? -Infinity)) / 1000;
    if (c.z == null || dt > 0.5 || Math.abs(zc - c.z) > VERTICAL_SNAP * ctx.exag) {
      c.z = c.zt = zc;
      c.vz = 0;
    } else if (dt > 0) {
      const vmax = Math.max(1, c.v * 0.12 * ctx.exag), vt = clamp((zc - c.zt) / dt, -vmax, vmax), amax = VERTICAL_ACC * ctx.exag;
      const a = clamp(VERTICAL_OMEGA ** 2 * (zc - c.z) + 2 * VERTICAL_OMEGA * (vt - c.vz), -amax, amax);
      c.vz += a * dt;
      c.z += c.vz * dt;
      c.zt = zc;
      if (c.z < zc - VERTICAL_SINK * ctx.exag) {
        c.z = zc - VERTICAL_SINK * ctx.exag;
        c.vz = Math.max(c.vz, vt);
      }
    }
    c.zAt = ctx.now;
    return c.z - zc;
  }

  const meshesFor = (c) => (c.type === 0 ? (c.model === "tesla" ? [meshes.tesla, meshes.teslaTrim] : [meshes.car, meshes.carTrim])
    : c.type === 1 ? [meshes.van, meshes.vanTrim] : [meshes.truckCab, meshes.truck]);

  // Auto vapaaseen kohtaan (keskipiste, suunta, maanpinnan korkeus ja pituuskallistus).
  function placeFree(c, x, y, hx, hy, z, pitch, ctx) {
    const lat = latOf(y), k = ctx.cosC / Math.cos(lat * D2R), [body, trim] = meshesFor(c);
    const wx = (mercX(lonOf(x)) - ctx.cmx) / ctx.sc, wy = -(mercY(lat) - ctx.cmy) / ctx.sc, wz = (z - ctx.centerElev + LIFT) * k;
    const yaw = Math.atan2(-hx, hy);
    put(body, c.color, wx, wy, wz, yaw, pitch, k);
    put(trim, null, wx, wy, wz, yaw, pitch, k);
  }

  // Pysäköidyn auton korkeus ja pituuskallistus maanpinnan mukaan (absoluuttinen, maaston korostus
  // mukana): keula ja perä nurkkiensa korkeimman kohdan tasolla, jottei auto painu rinteessä maan sisään,
  // eikä keskikohta maan alla. [korkeus, kallistus], tai null, jos maastomallia ei vielä ole.
  function groundUnder(x, y, hx, hy, len, ctx) {
    const at = (f, r) => {
      const q = map.queryTerrainElevation([lonOf(x + hx * f * len + hy * r * PARK_HALF), latOf(y + hy * f * len - hx * r * PARK_HALF)]);
      return q == null ? NaN : q + ctx.centerElev;
    };
    const front = Math.max(at(0.5, 1), at(0.5, -1)), back = Math.max(at(-0.5, 1), at(-0.5, -1)), mid = at(0, 0);
    if (Number.isNaN(front + back + mid)) return null;
    return [Math.max(mid, (front + back) / 2), Math.atan2(front - back, len)];
  }

  // Pysäköidyt autot (enintään PARK_DRAW m päässä) ja pysäköinnin liikkeet. Pysäköidyn korkeus on
  // maanpinta sen kohdalla (groundUnder), joka lasketaan uudelleen, kun alueen maastomalli tarkentuu
  // (lot.demAt); sitä ennen kytketyn ajoradan korkeus. Liikkeessä korkeus vaihtuu ajoradan ja ruudun
  // välillä, eikä auto ole maanpinnan alla; umpikujassa kääntyvä on ajoradan korkeudella.
  let drawStamp = 0;
  const pose = [0, 0, 0, 1];
  function drawParked(ctx, cx, cy) {
    const stamp = ++drawStamp, R2 = PARK_DRAW * PARK_DRAW, t0 = performance.now();
    const ground = (p, lot) => {
      if ((p.z == null || p.zAt < lot.demAt) && performance.now() - t0 < PARK_HEIGHT_MS) {
        const g = groundUnder(p.x, p.y, p.hx, p.hy, p.len, ctx);
        if (g) {
          [p.z, p.pitch] = g;
          p.zAt = performance.now();
        }
      }
      return p.z ?? heightOn(p.J, p.js);
    };
    for (const L of domain) {
      const [x0, y0, x1, y1] = L.box, dx = Math.max(x0 - cx, 0, cx - x1), dy = Math.max(y0 - cy, 0, cy - y1);
      if (!L.lots || dx * dx + dy * dy > (PARK_DRAW + LOT_REACH) ** 2) continue;
      for (const [, lot] of L.lots) {
        if (!lot.filled || lot.stamp === stamp) continue;
        lot.stamp = stamp;
        for (const p of lot.cars) {
          if (!p || p === RESERVED || (p.x - cx) ** 2 + (p.y - cy) ** 2 > R2) continue;
          const z = ground(p, lot);
          if (z != null) placeFree(p, p.x, p.y, p.hx, p.hy, z, p.pitch ?? 0, ctx);
        }
      }
    }
    for (const m of movers) {
      if (m.J.tunnel) continue; // umpikujassa kääntyvä tunnelissa
      moverPose(m, pose);
      if ((pose[0] - cx) ** 2 + (pose[1] - cy) ** 2 > R2) continue;
      let z = heightOn(m.J, clamp(m.js, 0, m.J.len)), pitch = 0;
      if (m.lot) {
        const slot = ground(m.look, m.lot), u = smooth(m.t / m.total), w = m.kind === "park" ? u : 1 - u;
        if (z == null) z = slot;
        else if (slot != null) z += (slot - z) * w;
        pitch = (m.look.pitch ?? 0) * w;
        const q = map.queryTerrainElevation([lonOf(pose[0]), latOf(pose[1])]);
        if (z != null && q != null) z = Math.max(z, q + ctx.centerElev);
      }
      if (z != null) placeFree(m.look, pose[0], pose[1], pose[2], pose[3], z, pitch, ctx);
    }
  }

  // ahead: aika (s) viimeisestä simulointiaskeleesta. Askelten välissä paikka lasketaan nopeudesta ja
  // kiihtyvyydestä, jotta autot liikkuvat joka piirtokerralla (askeleita on kymmenen sekunnissa).
  function drawCars(ctx, ahead) {
    for (const mesh of Object.values(meshes)) mesh.count = 0;
    const c0 = map.getCenter(), [cx, cy] = [(c0.lng - ORIGIN_LON) * M_LON, (c0.lat - ORIGIN_LAT) * M_LAT];
    for (const L of domain) {
      if (L.tunnel) continue;
      const [x0, y0, x1, y1] = L.box;
      const dx = Math.max(x0 - cx, 0, cx - x1), dy = Math.max(y0 - cy, 0, cy - y1);
      if (dx * dx + dy * dy > RADIUS * RADIUS) continue;
      for (const list of L.cars) {
        for (const c of list) {
          if (c.ghost) continue; // bussi piirretään transit.js:ssä
          const ds = c.acc < 0 && c.v + c.acc * ahead < 0 ? (c.v * c.v) / (-2 * c.acc) : c.v * ahead + 0.5 * c.acc * ahead * ahead;
          const s = c.s + Math.max(0, ds), lcT = Math.min(1, c.lcT + ahead / LC_TIME);
          const lat = laneLat(L, c.lane) + c.lcFrom * (1 - smooth(lcT));
          // Kaistanvaihdossa perä on vielä vanhemmalla kohdalla: auto kääntyy hieman (enintään noin 9°, jottei
          // hitaasti ajava auto käänny poikittain).
          const slope = lcT < 1 ? clamp((-c.lcFrom * 6 * lcT * (1 - lcT)) / LC_TIME / Math.max(c.v, 1), -0.15, 0.15) : 0;
          posOn(L, s, lat, tmp);
          if ((tmp[0] - cx) ** 2 + (tmp[1] - cy) ** 2 > RADIUS * RADIUS) continue;
          const zc = pointBack(c, s, c.len / 2, lat, tmp2);
          if (zc == null) continue;
          const off = verticalOffset(c, zc, ctx);
          let at;
          if (c.type === 3) {
            at = placePart(c, s, ctx, 0, 6.2, meshes.tractorCab, meshes.tractor, c.color, lat, lat - slope * 6.2, off);
            if (at) placePart(c, s, ctx, 2.9, 13.6, meshes.trailer, meshes.trailerRest, c.box, lat - slope * 2.9, lat - slope * 16.5, off);
          } else {
            const [body, trim] = meshesFor(c);
            at = placePart(c, s, ctx, 0, c.len, body, trim, c.color, lat, lat - slope * c.len, off);
          }
          if (!at) continue;
          const [wx, wy, wz, k] = at, e = ctx.e;
          const w = e[3] * wx + e[7] * wy + e[11] * (wz + k) + e[15];
          if (w > 0) {
            c.scr = [((e[0] * wx + e[4] * wy + e[8] * (wz + k) + e[12]) / w + 1) / 2 * ctx.W, (1 - (e[1] * wx + e[5] * wy + e[9] * (wz + k) + e[13]) / w) / 2 * ctx.H];
            c.scrAt = ctx.now;
          }
        }
      }
    }
    drawParked(ctx, cx, cy);
    for (const mesh of Object.values(meshes)) {
      mesh.instanceMatrix.needsUpdate = true;
      if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
    }
  }

  // Liikennevalot: opastin pysäytysviivan kohdalla ajoradan oikean reunan ulkopuolella ja, jos risteysalueen
  // läpi vasemmalle kääntyvillä on oma vaihe, nuoliopastin vasemmalla korokkeella tai oikean opastimen
  // tolpan varressa sen vieressä. Palava lamppu ja sen hehku valon tilan mukaan (keltainen YELLOW s
  // vihreän jälkeen).
  function drawSignals(ctx) {
    for (const mesh of Object.values(signals)) mesh.count = 0;
    const c0 = map.getCenter(), cx = (c0.lng - ORIGIN_LON) * M_LON, cy = (c0.lat - ORIGIN_LAT) * M_LAT, t = SIM_EPOCH + simTime;
    let n = 0;
    for (const G of signalGroups) {
      for (const sig of G.sigs) {
        const L = sig.L;
        if (L.tunnel || !domain.has(L)) continue;
        const z = heightOn(L, sig.s);
        if (z == null) continue;
        const [tx, ty] = tangentAt(L, sig.s), yaw = Math.atan2(tx, -ty), fx = -Math.sin(yaw), fy = Math.cos(yaw);
        const lefts = sig.lefts.size > 0 && G.win.l[sig.axis][sig.side] != null;
        const right = sig.right ?? laneLat(L, 0) + L.w / 2 + SIGNAL_SIDE;
        for (let h = 0; h < (lefts ? 2 : 1); h++) {
          // Nuoliopastin korokkeella omassa tolpassaan tai oikean tolpan varressa (arm).
          const island = h === 1 && sig.left != null, arm = h === 1 && !island;
          posOn(L, sig.s, island ? sig.left : right, tmp);
          if ((tmp[0] - cx) ** 2 + (tmp[1] - cy) ** 2 > RADIUS * RADIUS) continue;
          const lat = latOf(tmp[1]), k = ctx.cosC / Math.cos(lat * D2R), ks = k * SIGNAL_SCALE;
          const wx = (mercX(lonOf(tmp[0])) - ctx.cmx) / ctx.sc, wy = -(mercY(lat) - ctx.cmy) / ctx.sc, wz = (z - ctx.centerElev + LIFT) * k;
          const state = lightAt(sig, t, h === 1), lz = wz + LAMP_Z[2 - state] * ks, color = LIGHT_COLORS[state];
          // Varren kotelo on SIGNAL_ARM ajoradan puolella (mallin +x).
          const ax = arm ? Math.cos(yaw) * SIGNAL_ARM * ks : 0, ay = arm ? Math.sin(yaw) * SIGNAL_ARM * ks : 0;
          put(arm ? signals.side : signals.head, null, wx, wy, wz, yaw, 0, ks);
          put(h ? signals.arrow : signals.lamp, color, wx + ax, wy + ay, lz, yaw, 0, ks);
          if (n < CAPS.signal) {
            glowPos[3 * n] = wx + ax + fx * 0.4 * ks;
            glowPos[3 * n + 1] = wy + ay + fy * 0.4 * ks;
            glowPos[3 * n + 2] = lz;
            glowCol[3 * n] = color.r;
            glowCol[3 * n + 1] = color.g;
            glowCol[3 * n + 2] = color.b;
            n++;
          }
        }
      }
    }
    for (const mesh of Object.values(signals)) {
      mesh.instanceMatrix.needsUpdate = true;
      if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
    }
    glowGeometry.setDrawRange(0, n);
    glowGeometry.attributes.position.needsUpdate = true;
    glowGeometry.attributes.color.needsUpdate = true;
  }

  function draw(_, ctx) {
    const on = visible && ctx.zoom >= MINZOOM && links.length > 0;
    setActive(on);
    root.visible = on;
    if (!on) return;
    const c = map.getCenter(), cx = (c.lng - ORIGIN_LON) * M_LON, cy = (c.lat - ORIGIN_LAT) * M_LAT;
    viewRef = [cx, cy];
    if ((lamChanged && ctx.now - modelAt > MODEL_EVERY / 2) || ctx.now - modelAt > MODEL_EVERY) {
      lamChanged = false;
      modelAt = ctx.now;
      const t = performance.now();
      updateModel();
      timing.malli = performance.now() - t;
      emit();
    }
    if (!domainRef || Math.hypot(cx - domainRef[0], cy - domainRef[1]) > MOVE) updateDomain(cx, cy);
    if (ctx.now - busAt >= BUS_EVERY) {
      busAt = ctx.now;
      const t = performance.now(), wall = Date.now();
      observeBuses(wall);
      for (const L of domain) setSpeed(L, wall);
      timing.bussit += (performance.now() - t - timing.bussit) * 0.3;
    }
    const t0 = performance.now();
    fillHeights(ctx, cx, cy);
    settleProfiles(lastFrame ? (ctx.now - lastFrame) / 1000 : 0);
    updateBusGhosts(SIM_EPOCH + simTime);
    const t1 = performance.now();
    const dt = lastFrame ? Math.min((ctx.now - lastFrame) / 1000, MAX_STEPS * STEP) : 0;
    lastFrame = ctx.now;
    acc += dt;
    while (acc >= STEP) {
      step(STEP);
      acc -= STEP;
    }
    const t2 = performance.now();
    drawCars(ctx, acc);
    drawSignals(ctx);
    const t3 = performance.now(), k = 0.1; // liukuva keskiarvo
    timing.korkeus += (t1 - t0 - timing.korkeus) * k;
    timing.simulointi += (t2 - t1 - timing.simulointi) * k;
    timing.piirto += (t3 - t2 - timing.piirto) * k;
  }

  // Klikattu auto: lähin piirretty auto enintään 14 px:n päässä.
  function pick(point) {
    if (!active) return null;
    const now = performance.now();
    let best = null, bestD = 14 * 14;
    for (const L of domain) {
      for (const list of L.cars) {
        for (const c of list) {
          if (c.ghost || !c.scr || now - c.scrAt > 400) continue;
          const d = (c.scr[0] - point.x) ** 2 + (c.scr[1] - point.y) ** 2;
          if (d < bestD) { bestD = d; best = c; }
        }
      }
    }
    if (!best) return null;
    const [x, y] = posOn(best.link, best.s, laneLat(best.link, best.lane), [0, 0]);
    return { lngLat: [lonOf(x), latOf(y)], content: carContent(best) };
  }

  const num = (v) => Math.round(v).toLocaleString("fi-FI");
  const el = (tag, attrs = {}, ...children) => {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
    for (const ch of children.flat()) if (ch != null) node.append(ch);
    return node;
  };

  function carContent(c) {
    const L = c.link, t = summary?.time ?? localTime(Date.now());
    const pct = L.typical > 30 ? Math.round((L.flow / L.typical - 1) * 100) : null;
    const own = L.near.find(([sd]) => sd.link === L && sd.measured != null)?.[0];
    const near = own ?? L.near.map(([sd]) => sd).find((sd) => sd.measured != null);
    const dist = near ? Math.hypot(near.x - L.x[0], near.y - L.y[0]) : 0;
    const measured = near ? `LAM-piste ${near.name.replace(/_/g, " ")}, klo ${new Date(near.measuredAt).toLocaleTimeString("fi-FI", { hour: "2-digit", minute: "2-digit" })}`
      + (own ? "" : `, ${(dist / 1000).toLocaleString("fi-FI", { maximumFractionDigits: 1 })} km`) : null;
    const now = Date.now(), bus = busState(L, now), free = L.kind >= 2 ? L.vmax * FREE_STREET : L.vmax * FREE;
    const ago = Math.round((now - L.busAt) / 60000);
    const rows = [
      ["Ajoneuvo", `${c.model === "tesla" ? "Tesla Model 3" : TYPES[c.type].name}, ${num(c.v * 3.6)} km/h`],
      ["Liikennettä nyt", `${num(L.flow)} ajon./h${pct == null ? "" : ` (${pct >= 0 ? "+" : "−"}${Math.abs(pct)} % tavallisesta)`}`],
      ["Tavallisesti", `${num(L.typical)} ajon./h (${DAY_NAMES[t.type]} klo ${t.text})`],
      ["Keskinopeus", `${num(L.speed * 3.6)} km/h (rajoitus ${L.limit} km/h)`],
      L.kind >= 2
        ? ["Lähde", `${L.kavl != null ? `Espoon liikennemäärä ${num(L.kavl)} ajon./vrk suuntaan (arki)` : "Kadun tyypillinen määrä"}`
          + `; vaihtelu lähimmistä LAM-pisteistä${measured ? ` (${near.name.replace(/_/g, " ")})` : ""}`]
        : ["Mittaus", measured ?? "Ei tuoretta mittausta lähellä: tavallinen määrä"],
      bus && bus[1] > 0.5
        ? ["Bussien mukaan", `${num(free * bus[0] * 3.6)} km/h (${ago < 1 ? "juuri nyt" : `${ago} min sitten`})`]
        : null,
    ].filter(Boolean);
    const kindName = ["Pääväylä", "Ramppi", "Katu", "Katu", "Asuntokatu"][L.kind];
    return el("div", { class: "pop" },
      el("div", { class: "kind" }, "Mallinnettu ajoneuvo"),
      el("h3", {}, [L.name ?? kindName, L.kind <= 1 && L.dirTo ? ` · suunta ${L.dirTo}` : ""].join("")),
      el("table", {}, rows.map(([k, v]) => el("tr", {}, el("th", {}, k), el("td", {}, v)))),
      el("p", { class: "more" }, "Autot on mallinnettu: pääväylien määrät ja nopeudet perustuvat Fintrafficin LAM-pisteiden "
        + "mittauksiin (liikenne jaetaan tieverkolle ja rampeille pisteiden välisistä eroista), katujen määrät Espoon "
        + "liikennemääriin ja lähimpien pisteiden vaihteluun. Nopeutta tarkentavat HSL:n bussien reaaliaikaiset "
        + "nopeudet pysäkkien, valojen ja liittymien ulkopuolella. Yksittäiset autot eivät ole todellisia."));
  }

  return {
    drawable: { object: root, draw, animating: () => active && carCount > 0 },
    pick,
    onUpdate(fn) { listeners.push(fn); },
    setVisible(on) {
      visible = on;
      if (!on) setActive(false);
      map.triggerRepaint();
    },
    // Paneelin selite.
    statusText() {
      if (!visible) return "";
      if (!active) return "Autot näkyvät lähikuvassa kaikilla ajoteillä (zoomaa lähemmäs).";
      const s = summary;
      const pct = s ? Math.round((s.ratio - 1) * 100) : 0;
      return `${num(carCount)} autoa mallinnettuna. `
        + (s?.fresh ? `${s.fresh}/${s.total} LAM-pisteen mittaus on tuore; liikennettä on nyt ${pct === 0 ? "tavallinen määrä" : `${Math.abs(pct)} % tavallista ${pct > 0 ? "enemmän" : "vähemmän"}`} (${DAY_NAMES[s.time.type]} klo ${s.time.text}).`
          : "Mittauksia haetaan; määrät ovat tavallisia tähän aikaan.");
    },
    // Mittauksia varten (selaimen konsoli).
    stats() {
      const ms = Object.fromEntries(Object.entries(timing).map(([key, v]) => [key, +v.toFixed(2)]));
      return {
        autoja: carCount, ajoratoja: domain.size, tulijoita: entries.length, asemia: stationDirs.length,
        busseja: busStats.seen, mittaavia: busStats.used, esteita: [...ghosts.values()].filter((g) => g.link).length,
        valoissa: [...ghosts.values()].filter((g) => g.hold).length,
        pysakoityja: lots.reduce((a, lot) => a + (lot.filled ? lot.cars.filter((p) => p && p !== RESERVED).length : 0), 0),
        liikkeita: movers.length, ms, ...summary,
      };
    },
    // Vianetsintää varten (selaimen konsoli): ajoradat ja simuloitava alue.
    inspect: () => ({ links, domain }),
  };
}
