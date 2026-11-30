// Pienkartta kyytinäkymässä (ride.js): leveällä näytöllä oikeassa alakulmassa pieni, suoraan
// ylhäältä katsottu kartta pohjoinen ylöspäin, josta näkee kauempaa, missä kulkuneuvo menee.
// Kulkuneuvo on keskellä nuolena menosuunnan mukaan, ja sen kulkema matka kyydin alusta näkyy
// viivana. Zoomaus hiiren rullalla. Taustakartta on OpenFreeMapin Positron (OpenStreetMap).
// Kartta luodaan vasta ensimmäisessä kyydissä, ja sen näkymää siirretään enintään UPDATE_MS
// välein: kaukaa katsottuna kulkuneuvo liikkuu ruudulla vain muutaman kuvapisteen sekunnissa.

const STYLE = "https://tiles.openfreemap.org/styles/positron";
const ZOOM = 12, MIN_ZOOM = 9, MAX_ZOOM = 15; // 12: noin 2,5 km pienkartan leveydeltä
const UPDATE_MS = 100;
const TRAIL_STEP = 20; // m: jäljen pisteiden väli
const TRAIL_MAX = 3000; // jäljen pisteitä enintään (vanhimmat pois)
// Vain leveällä ja riittävän korkealla näytöllä (kapealla paneeli ja kyytipalkki vievät tilan).
const WIDE = matchMedia("(min-width: 701px) and (min-height: 520px)");

const D2R = Math.PI / 180;
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const metres = (a, b) => Math.hypot((b[0] - a[0]) * Math.cos(a[1] * D2R), b[1] - a[1]) * 111320;

// MapLibren ohjain (IControl) kartan oikeaan alakulmaan; start, update ja stop ride.js:ltä.
export function createMinimap(mainMap) {
  const box = document.createElement("div");
  box.className = "minimap maplibregl-ctrl";
  box.hidden = true;
  box.title = "Pienkartta: zoomaa rullalla";
  const inner = document.createElement("div");
  box.append(inner);

  let map = null, marker = null, arrow = null, trail = [], active = false, lastAt = 0, zoom = ZOOM;
  const trailData = () => ({ type: "Feature", geometry: { type: "LineString", coordinates: trail }, properties: {} });

  function create(center) {
    map = new maplibregl.Map({
      container: inner, style: STYLE, center, zoom, interactive: false,
      attributionControl: false, pixelRatio: Math.min(devicePixelRatio, mainMap.getPixelRatio()),
      fadeDuration: 0,
    });
    // Tekijätiedot pienkartan kulmassa painikkeena (avautuu klikkaamalla).
    map.addControl(new maplibregl.AttributionControl({ compact: true }), "bottom-left");
    map.once("load", () => {
      inner.querySelector(".maplibregl-compact-show")?.classList.remove("maplibregl-compact-show");
      map.addSource("jalki", { type: "geojson", data: trailData() });
      map.addLayer({
        id: "jalki", type: "line", source: "jalki", layout: { "line-join": "round", "line-cap": "round" },
        paint: { "line-color": box.style.getPropertyValue("--vehicle"), "line-width": 3, "line-opacity": 0.75 },
      });
    });
    arrow = document.createElement("div");
    arrow.className = "minimap-vehicle";
    arrow.innerHTML = '<svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><circle cx="12" cy="12" r="10"/><path d="M12 5.5 17 16.5 12 14 7 16.5Z"/></svg>';
    marker = new maplibregl.Marker({ element: arrow, rotationAlignment: "map", pitchAlignment: "map" }).setLngLat(center).addTo(map);
  }

  function setColor(color) {
    box.style.setProperty("--vehicle", color);
    if (map?.getLayer("jalki")) map.setPaintProperty("jalki", "line-color", color);
  }

  box.addEventListener("wheel", (e) => {
    e.preventDefault();
    if (!map) return;
    zoom = clamp(zoom - (e.deltaY * (e.deltaMode === 1 ? 33 : 1)) / 300, MIN_ZOOM, MAX_ZOOM);
    map.jumpTo({ zoom });
  }, { passive: false });

  // Pienkartta näkyviin vain, jos tila riittää (näytön koko voi muuttua kyydin aikana).
  function show(on) {
    box.hidden = !on;
    if (on) map?.resize();
  }
  WIDE.addEventListener("change", () => active && show(WIDE.matches));

  return {
    onAdd: () => box,
    onRemove: () => box.remove(),
    // Kyytiin (tai toiseen kulkuneuvoon): jälki alkaa alusta. pose: { lon, lat, heading } (rad).
    start(pose, color) {
      active = true;
      trail = [[pose.lon, pose.lat]];
      lastAt = 0;
      box.style.setProperty("--vehicle", color);
      show(WIDE.matches);
      if (!WIDE.matches) return;
      if (!map) create([pose.lon, pose.lat]);
      setColor(color);
      map.getSource("jalki")?.setData(trailData());
      this.update(pose);
    },
    update(pose) {
      if (!active || !pose) return;
      const now = performance.now(), p = [pose.lon, pose.lat];
      if (metres(trail[trail.length - 1], p) >= TRAIL_STEP) {
        trail.push(p);
        if (trail.length > TRAIL_MAX) trail.shift();
        map?.getSource("jalki")?.setData(trailData());
      }
      if (box.hidden || now - lastAt < UPDATE_MS) return;
      if (!map) create(p);
      lastAt = now;
      map.jumpTo({ center: p });
      marker.setLngLat(p).setRotation(pose.heading / D2R);
    },
    stop() {
      active = false;
      box.hidden = true;
    },
  };
}
