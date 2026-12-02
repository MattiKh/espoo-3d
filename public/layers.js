// Karttatasojen määrittelyt. Vektoritasot tulevat paikallisista tiilistä
// (scripts/build_data.py), WMS-tasot suoraan Espoon palvelimelta.

// Kaikki tässä käytetyt WMS-tasot on tarkistettu avoimiksi; osa Espoon tasoista
// (esim. maaperäkartta, yleiskaava, johtokartta) vaatii tunnukset eikä ole mukana.
// GTK:n palvelua ei tällä hetkellä käytetä.
export const WMS_SERVICES = {
  espoo: "https://kartat.espoo.fi/teklaogcweb/wms.ashx",
  gtk: "https://gtkdata.gtk.fi/arcgis/services/Rajapinnat/GTK_Maapera_WMS/MapServer/WMSServer",
};
export const ESPOO_WMS = WMS_SERVICES.espoo;

// Maaston korostus; korkeusmalli on aina käytössä ilman rinnevarjostusta.
export const TERRAIN_EXAGGERATION = 1.5;

// Lähikuvassa 3D-rakennukset, katot ja latausten salamat piirretään vain näkymän keskipisteen
// ympäriltä, jotta kartta pysyy sujuvana; kauempana näkyy vain maaston pinta. Säde (m) zoomaustason
// mukaan: 4 km tasolla 14, 2,8 km tasolla 15 ja 2 km lähempää; null = ei rajausta.
export const DETAIL_MINZOOM = 14;
export const detailRadius = (zoom) => (zoom < DETAIL_MINZOOM ? null : Math.max(2000, 4000 * 2 ** ((DETAIL_MINZOOM - zoom) / 2)));

// ---------------------------------------------------------------- värit

export const BUILDING_CLASSES = [
  ["pientalo", "Pientalo", "#e9c46a"],
  ["rivitalo", "Rivi- tai ketjutalo", "#f4a261"],
  ["kerrostalo", "Kerrostalo", "#e76f51"],
  ["asuin_muu", "Muu asuinrakennus", "#d4a373"],
  ["liike", "Liike tai toimisto", "#4f8fd6"],
  ["julkinen", "Julkinen palvelu", "#9b6fd6"],
  ["teollisuus", "Teollisuus tai varasto", "#8d99ae"],
  ["liikenne", "Liikenne tai pysäköinti", "#6c7a89"],
  ["vapaa_aika", "Vapaa-ajan asunto", "#90be6d"],
  ["talous", "Talousrakennus", "#cbbfa8"],
  ["muu", "Muu tai tuntematon", "#bdbdbd"],
];

export const BUILDING_YEAR_STOPS = [
  [1900, "#3b0f70"], [1940, "#8c2981"], [1960, "#de4968"], [1980, "#fe9f6d"], [2000, "#fcfdbf"], [2025, "#ffffff"],
];
export const BUILDING_HEIGHT_STOPS = [[3, "#d9ed92"], [10, "#76c893"], [20, "#34a0a4"], [40, "#1a759f"], [80, "#184e77"]];

export const LANDUSE_CLASSES = [
  ["asuminen", "Asuminen (A)", "#f6c26b"],
  ["keskusta", "Keskusta (C)", "#c9184a"],
  ["liike", "Liike ja toimisto (K)", "#e05a5a"],
  ["palvelu", "Palvelut (P)", "#f28fad"],
  ["julkinen", "Julkiset palvelut (Y)", "#b185db"],
  ["teollisuus", "Teollisuus ja varasto (T)", "#9a8c98"],
  ["liikenne", "Liikenne (L)", "#c0c4c8"],
  ["erityis", "Erityisalueet (E)", "#7d8597"],
  ["virkistys", "Virkistys (V)", "#74c69d"],
  ["suojelu", "Suojelu (S)", "#2d6a4f"],
  ["maa_metsa", "Maa- ja metsätalous (M)", "#b7e4c7"],
  ["loma", "Loma ja matkailu (R)", "#ffe5b4"],
  ["vesi", "Vesialue (W)", "#4ea8de"],
  ["muu", "Muu", "#dddddd"],
];

const match = (prop, classes, fallback) => ["match", ["get", prop], ...classes.flatMap(([k, , c]) => [k, c]), fallback];

export const landuseColor = match("luokka", LANDUSE_CLASSES, "#dddddd");

const trafficVolume = ["max",
  ["to-number", ["get", "Liikennemäärä_KAVL_2025"], 0], ["to-number", ["get", "Liikennemäärä_KAVL_2024"], 0],
  ["to-number", ["get", "Liikennemäärä_KAVL_2023"], 0], ["to-number", ["get", "Liikennemäärä_KAVL_2022"], 0],
  ["to-number", ["get", "Liikennemäärä_KAVL_2021"], 0]];

// ---------------------------------------------------------------- tasot
//
// Valittavat aineistot paneelin järjestyksessä. Karttakuvat (WMS) piirretään tässä järjestyksessä
// alimmasta ylimpään, ja vektoritasot niiden päälle. on = päällä oletuksena.
//
// Vektoritaso: { id, title, vector: [MapLibre-tasomäärittelyt ilman id:tä ja lähdettä] }
//   source-layer on oletuksena id.
// WMS-taso:   { id, title, wms: "TASO", service: "espoo", params: {...}, paint: {...} }
//   service on oletuksena Espoon karttapalvelu; params lisää kyselyyn palvelukohtaisia
//   parametreja, ja paint täydentää karttakuvan tyyliä.
// Nimitaso:   { id, title, labels: "data/TIEDOSTO.geojson" }
//   pisteiden nimi (kenttä nimi) näytetään tekstinä kaiken muun päällä.

export const LAYERS = [
  // Nimi on kaupunginosan rakennusten keskellä, koska rajat ulottuvat usein merelle (build_data.py).
  { id: "kaupunginosat_nimet", title: "Kaupunginosien nimet", on: true, labels: "data/kaupunginosat_nimet.geojson" },
  {
    id: "maankaytto", title: "Asemakaavan käyttötarkoitukset", legend: "landuse",
    vector: [
      { type: "fill", paint: { "fill-color": landuseColor, "fill-opacity": 0.55 } },
      { type: "line", minzoom: 13, paint: { "line-color": "#5a4a3a", "line-width": 0.4, "line-opacity": 0.6 } },
    ],
  },
  {
    id: "kaavahankkeet", title: "Vireillä olevat kaavat",
    vector: [
      { type: "fill", paint: { "fill-color": "#ff006e", "fill-opacity": 0.18 } },
      { type: "line", paint: { "line-color": "#ff006e", "line-width": 2, "line-dasharray": [2, 1.5] } },
    ],
  },
  { id: "wms_ajantasa", title: "Ajantasa-asemakaava", wms: "Ajantasa_asemakaava_vektori" },
  { id: "wms_maankayttokartta", title: "Maankäyttökartta", wms: "Maankayttokartta" },
  // Purot ja joet (streams.js, data/purot.json): uomat maaston pinnalla ja lähikuvassa alavirtaan
  // liikkuva virtaus. Virtaama mitataan Espoonjoesta; muiden uomien virtaama on arvio.
  { id: "purot", title: "Purot ja joet", streams: true, on: true, legend: "streams" },
  {
    id: "vaesto", title: "Asukkaat 250 m ruuduissa (3D)", legend: "population",
    vector: [{
      type: "fill-extrusion",
      paint: {
        "fill-extrusion-color": ["interpolate", ["linear"], ["get", "asukkaita"],
          0, "#ffffcc", 200, "#a1dab4", 600, "#41b6c4", 1200, "#2c7fb8", 2500, "#253494"],
        "fill-extrusion-height": ["*", ["get", "asukkaita"], 0.2],
        "fill-extrusion-opacity": 0.85,
      },
    }],
  },
  {
    id: "autoliikenne", title: "Autoliikenne (ajon./vrk)", legend: "traffic",
    vector: [{
      type: "line",
      layout: { "line-cap": "round" },
      paint: {
        "line-color": ["interpolate", ["linear"], trafficVolume, 0, "#ffd166", 10000, "#f77f00", 30000, "#d62828", 70000, "#6a040f"],
        "line-width": ["interpolate", ["linear"], trafficVolume, 0, 1.5, 10000, 3, 30000, 6, 70000, 10],
      },
    }],
  },
  { id: "wms_melu_tie", title: "Tieliikenteen melu (Lden)", wms: "Espoo_tieliikenne Lden_EU (kadut ja maantiet)" },
  { id: "wms_melu_raide", title: "Raideliikenteen melu (Lden)", wms: "Espoo_rautatieliikenne Lden_EU (juna)" },
  { id: "wms_kiinteistot", title: "Kiinteistörajat", wms: "PKSkiinteistokartta" },
  { id: "wms_kantakartta", title: "Kantakartan maastotiedot", wms: "KantakartanMaastotiedot" },
  // Ilmatieteen laitoksen sadetutka: sateen voimakkuus (mm/h), päivittyy viiden minuutin välein.
  { id: "sadetutka", title: "Sadetutka", radar: "radar_finland_cappi_rate", on: false, legend: "radar" },
  // Tieliikenteen kelikamerat (kelikamerat.js, Fintraffic / Digitraffic): kuvat aukeavat kameraa klikkaamalla.
  { id: "kelikamerat", title: "Kelikamerat", cameras: true, on: false, legend: "cameras" },
  // Liikennelaskurit (liikennelaskurit.js): autojen määrät ja nopeudet Fintrafficin LAM-pisteistä
  // reaaliaikaisesti, pyöräilijät ja jalankulkijat Espoon laskureista eiliseltä päivältä.
  { id: "liikennelaskurit", title: "Liikennelaskurit", counters: true, on: false, legend: "counters" },
];

// Liikennelaskurien merkkien värit: autojen pisteissä keskinopeus prosentteina vapaan liikenteen
// nopeudesta hitaamman suunnan mukaan (liikennelaskurit.js).
export const COUNTER_CLASSES = [
  ["sujuva", "Sujuva (yli 90 %)", "#2e9e4f"],
  ["hidas", "Hidastunut (75–90 %)", "#e3b12f"],
  ["ruuhka", "Ruuhkautunut (50–75 %)", "#ef7a22"],
  ["jono", "Jonoa (alle 50 %)", "#d62828"],
  ["ei", "Ei tuoretta mittausta", "#8a8a8a"],
  ["pyora", "Pyöräily ja jalankulku", "#2a7fd4"],
];

// Espoon ja Kauniaisen rajat (HSY:n seutukartta) näkyvät aina mustana katkoviivana, ja Kauniainen
// (oma kaupunkinsa Espoon sisällä) on läpikuultavasti tummennettu (build_data.py, build_kuntarajat).
export const KUNTARAJAT = "data/kuntarajat.geojson";

// Sadetutkan väriskaala ja selite sateen voimakkuuden (mm/h) mukaan: tihkun vaaleansinisestä
// violetin ja purppuran kautta tummanpunaiseen, jotta sade erottuu vihreästä maastosta (sadetutka.js).
export const RADAR_STOPS = [
  [0.01, "#b5d6ff"], [0.1, "#6aaeff"], [0.3, "#3f86f5"], [0.9, "#3552e0"], [2.2, "#6a3fd8"],
  [4, "#a23ccf"], [10, "#d63794"], [25, "#cf1d3a"], [50, "#780a1e"],
];

// Maamerkit, jotka näytetään omana 3D-mallinaan (landmarks.js), koska rakennusaineiston pohja ei
// kuvaa niiden muotoa. building on korvattavan rakennuksen tunnus, joka piilotetaan 3D-rakennuksista.
export const LANDMARKS = [
  {
    id: "haukilahden_vesitorni", name: "Haukilahden vesitorni", lon: 24.764875, lat: 60.161524, building: 1023766320,
    rows: [["Valmistunut", "1968"], ["Korkeus", "45,3 m (76,3 m merenpinnasta)"], ["Huipulla", "Ravintola Haikaranpesä"]],
  },
  {
    id: "otaniemen_vesitorni", name: "Otaniemen vesitorni", lon: 24.819906, lat: 60.181197, building: "101572394U",
    rows: [["Valmistunut", "1972"], ["Arkkitehti", "Alvar Aalto"], ["Korkeus", "52 m"], ["Vesisäiliöt", "6 000 m³"]],
  },
  // Espoon 3D-kaupunkimallin (LOD2) pinnoista valokuvatekstuureineen piirrettävät maamerkit
  // (lod2: scripts/build_data.py, LANDMARK_BUILDINGS). building voi olla luettelo rakennuksista.
  {
    id: "dipoli", name: "Dipoli", lon: 24.8325532, lat: 60.1850541, building: "101562558J", lod2: "data/maamerkit/dipoli.json",
    rows: [["Valmistunut", "1966"], ["Arkkitehdit", "Raili ja Reima Pietilä"], ["Nykyään", "Aalto-yliopiston päärakennus"]],
  },
  {
    id: "haltia", name: "Suomen luontokeskus Haltia", lon: 24.5571574, lat: 60.2938653, building: ["1013191301", "1035754429"],
    lod2: "data/maamerkit/haltia.json",
    rows: [["Avattu", "2013"], ["Arkkitehdit", "Lahdelma & Mahlamäki"], ["Rakenne", "Puu (CLT-elementit)"]],
  },
  {
    id: "keilaniemen_torni", name: "Keilaniemen torni (Accountor Tower)", lon: 24.8308043, lat: 60.1749368,
    building: ["101572454S", "101572455T"], lod2: "data/maamerkit/keilaniemen_torni.json",
    rows: [["Valmistunut", "1976"], ["Tunnetaan myös", "Neste-torni, Raaden hammas, Fortum-torni"], ["Huipulla", "Ravintola Lucy in the Sky"]],
  },
  {
    id: "tapiolan_kirkko", name: "Tapiolan kirkko", lon: 24.8091153, lat: 60.1776209, building: "1008940880",
    lod2: "data/maamerkit/tapiolan_kirkko.json",
    rows: [["Valmistunut", "1965"], ["Arkkitehti", "Aarno Ruusuvuori"]],
  },
];

// Ponnahdusikkunan otsikot ja kenttien nimet tutuimmille tasoille.
export const POPUP_TITLES = {
  rakennukset: (p) => p.osoite || "Rakennus",
  maankaytto: (p) => `Käyttötarkoitus ${p.KAYTTOTARKOITUS ?? ""}`,
  kaavahankkeet: (p) => p.KaavanNimi || "Kaavahanke",
  vaesto: (p) => `${p.asukkaita} asukasta`,
  autoliikenne: (p) => p.Nimi || "Liikennemäärä",
};

export const FIELD_LABELS = {
  korkeus: "Korkeus (m)", raystas: "Räystäs (m)", kerrokset: "Kerroksia", vuosi: "Valmistunut", kaytto: "Käyttötarkoitus",
  asunnot: "Asuntoja", rakenne: "Kantava rakenne", tunnus: "Rakennustunnus", osoite: "Osoite",
  asukkaita: "Asukkaita", asumisvaljyys: "Asumisväljyys (m²/as.)",
  ika0_9: "0–9-vuotiaat", ika10_19: "10–19-vuotiaat", ika20_29: "20–29-vuotiaat", ika30_39: "30–39-vuotiaat",
  ika40_49: "40–49-vuotiaat", ika50_59: "50–59-vuotiaat", ika60_69: "60–69-vuotiaat", ika70_79: "70–79-vuotiaat",
  ika_yli80: "Yli 80-vuotiaat",
};

export const HIDDEN_FIELDS = new Set(["luokka", "arvio", "osa", "keski", "seina", "katto", "ClassId", "KARTTALAJI", "selvitys_id", "_Type", "ID", "VALUE"]);
