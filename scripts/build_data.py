#!/usr/bin/env python3
"""Lataa Espoon ja HSY:n avoimet paikkatietoaineistot ja muuntaa ne GeoJSONiksi.

Käyttö:  python3 scripts/build_data.py [aineisto ...]

Raakavastaukset tallentuvat kansioon cache/, joten ajon voi keskeyttää ja
jatkaa. Valmiit GeoJSON-tiedostot menevät kansioon data/, ja niistä tehdään
vektoritiilet kansioon public/tiles/ (tippecanoe); rakennusten katot ovat kansiossa
public/tiles/katot ja siltojen kohdalla nostetut korkeusmallin tiilet kansiossa
public/tiles/korkeus. Selain tarvitsee kansiosta public/data/ vain tiedostot manifest.json,
espoo_raja.geojson, kaupunginosat_nimet.geojson, sillat.json, raiteet.json, ajotiet.json ja lataus.json.
"""
import collections
import concurrent.futures as cf
import datetime
import gzip
import hashlib
import heapq
import io
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, "cache")
OUT = os.path.join(ROOT, "data")  # välivaiheen GeoJSONit, ei julkaista
PUBLIC_DATA = os.path.join(ROOT, "public", "data")
TILES = os.path.join(ROOT, "public", "tiles")

ESPOO_WFS = "https://kartat.espoo.fi/teklaogcweb/wfs.ashx"
HSY_WFS = "https://kartta.hsy.fi/geoserver/wfs"
STATFI_WFS = "https://geo.stat.fi/geoserver/tilastointialueet/wfs"
OVERPASS = "https://overpass-api.de/api/interpreter"
UA = "espoo3d-data-builder/1.0 (paikallinen avoimen datan katselin)"

# Espoon alue (lon/lat), hieman WMS-palvelun ilmoittamaa laajuutta väljempänä.
ESPOO_LONLAT = (24.47, 60.04, 24.90, 60.42)

GML = "{http://www.opengis.net/gml}"
R = 6378137.0

# id, WFS-tyyppi, kuvaus. Kaikki Espoon avoimesta WFS-rajapinnasta.
ESPOO_DATASETS = [
    ("maankaytto", "GIS:Maankayttoalueet", "Asemakaavan käyttötarkoitusalueet"),
    ("asemakaavat", "GIS:Asemakaavat", "Asemakaava-alueiden rajat"),
    ("kaavahankkeet", "GIS:Kaavoitushankkeet", "Vireillä olevat kaavahankkeet"),
    ("kaupunginosat", "GIS:Kaupunginosat", "Kaupunginosat"),
    ("pienalueet", "GIS:Tilastoalueet", "Tilastolliset alueet"),
    ("postinumerot", "GIS:Postinumeroalueet", "Postinumeroalueet"),
    ("vesialueet", "GIS:Vesialueet", "Vesialueet"),
    ("norot", "GIS:Norot", "Norot"),
    ("lahteet", "GIS:Lahteita", "Lähteet"),
    ("virtavedet", "GIS:ArvokkaatVirtavedet", "Arvokkaat virtavedet"),
    ("herkat_vesikohteet", "GIS:Herkat_vesikohteet", "Herkät vesikohteet"),
    ("pohjavesialueet", "GIS:Pohjavesialueet", "Pohjavesialueet"),
    ("luontokohteet", "GIS:ArvokkaatLuontokohteet", "Arvokkaat luontokohteet"),
    ("luonnonsuojelu", "GIS:LuonnonsuojelunToimenpideohjelma", "Luonnonsuojelun toimenpideohjelma"),
    ("lintualueet_valtak", "GIS:Valtakunnallisesti_tarkeat_lintualueet", "Valtakunnallisesti tärkeät lintualueet"),
    ("lintualueet_maak", "GIS:Maakunnallisesti_tarkeat_lintualueet", "Maakunnallisesti tärkeät lintualueet"),
    ("luonnonmuistomerkit", "GIS:Luonnonmuistomerkit", "Luonnonmuistomerkit"),
    ("geologiset", "GIS:Geologiset_kohteet", "Geologiset kohteet"),
    ("perinneymparistot", "GIS:Perinneymparistot", "Perinneympäristöt"),
    ("metsaverkosto", "GIS:Ekologinen_verkosto_Metsaverkosto", "Ekologinen metsäverkosto"),
    ("sulfaattimaat", "GIS:Potentiaaliset_happamat_sulfaattimaat", "Potentiaaliset happamat sulfaattimaat"),
    ("luontopolut", "GIS:Luontopolut", "Luontopolut"),
    ("rantaraitti", "GIS:Rantaraitti", "Rantaraitti"),
    ("autoliikenne", "GIS:Autoliikennemaarat", "Autoliikennemäärät"),
]

BUILDING_TYPE = "bldg:building_lod0"
# Espoo jaetaan ruutuihin, jotta yksittäiset kyselyt pysyvät pieninä. Mercator-metreinä;
# 60. leveyspiirillä 6000 m on maastossa noin 3 km.
BUILDING_TILE = 6000
# Rakennusrekisteri: kattavampi kuin 3D-malli, mutta ilman mitattua korkeutta.
REGISTER_TYPE = "GIS:Rakennukset"
# Kantakartan sillat: reunaviivat, joiden jokaisella pisteellä on mitattu korkeus (N2000).
BRIDGE_TYPE = "kanta:Silta"
# Siltaviivoista puuttuu usein toinen reuna (esim. Otasolmun kiertoliittymästä on vain sisäkaaret),
# jolloin kansialuetta ei synny. Siltojen lähellä kannet täydennetään ajoväylien reunaviivoista,
# joissa on mitattu korkeus (bridge_strips).
BRIDGE_ROAD_TYPES = ("kanta:Liikennevayla", "kanta:Kevyenliikenteenvayla")
BRIDGE_CELL = 1500  # Web Mercator -yksikköä: reunaviivat haetaan siltojen ympäriltä ruuduittain
BRIDGE_ZONE = 40  # m: kaistaleita muodostetaan näin lähellä siltaviivoja
STRIP_STEP = 2.0  # m: reunaviivan näytteiden väli
STRIP_REACH = 40  # m: kaistaleen leveys enintään
# m: kaistaleen reunojen korkeusero enintään. Siltaviiva on usein reunapalkin päällä metrin tai
# puolitoista ajoradan reunaa ylempänä; sillan alittava tie on yleensä vähintään neljä metriä alempana.
STRIP_DZ = 2.0
STRIP_DECK = 30  # m: kaistale otetaan mukaan, jos näin lähellä on siltaviiva samalla korkeudella (STRIP_DZ)
# Siltaviivan ja ajoradan reunan väli (reunapalkki, kaide, jalkakäytävä) on kantta, vaikka siinä ei
# kulje tietä, kun se on enintään näin leveä (m).
STRIP_EDGE = 8
# Raiteiden keskilinjat korkeuksineen (kantakartta) täyttävät korkeusmallin kuopat raiteilla (esim.
# siltojen päissä, joista korkeusmallissa on poistettu penkereen pää). Raiteelle tehdään kaistale.
RAIL_TYPE = "kanta:Raide"
RAIL_HALF = 7.0  # m: kaistaleen puolileveys: raide (RAIL_CORE) ja sen penkereen luiskat
RAIL_STEP = 5.0  # m: kaistaleen pisteväli
RAIL_SMOOTH = 10.0  # m: korkeus mediaanina näin pitkältä kummaltakin puolelta (mittausten hajonta)
# 3D-malli kattomuotoineen. Raskas, joten sitä haetaan vain rakennuksille, joiden korkeus
# LOD0-mallissa on epäilyttävä (ks. fix_heights).
LOD2_TYPE = "bldg:building_lod2"
BLDG = "{http://www.opengis.net/citygml/building/2.0}"
GEN = "{http://www.opengis.net/citygml/generics/2.0}"


def log(*a):
    print(*a, flush=True)


def http_get(url, params, dest, timeout=300, retries=3):
    """Hakee URL:n välimuistitiedostoon, ellei se jo ole siellä."""
    if os.path.exists(dest) and os.path.getsize(dest) > 0:
        return dest
    full = url + "?" + urllib.parse.urlencode(params)
    for attempt in range(retries):
        try:
            req = urllib.request.Request(full, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r, open(dest + ".part", "wb") as f:
                shutil.copyfileobj(r, f, 1 << 20)
            os.replace(dest + ".part", dest)
            return dest
        except Exception as e:  # verkko- tai palvelinvirhe: yritä uudelleen
            log(f"  virhe ({attempt + 1}/{retries}): {e}")
            if "SSL" in str(e) and shutil.which("curl"):
                # macOS:n järjestelmä-Pythonin TLS ei kelpaa kaikille palvelimille; curl kelpaa.
                subprocess.run(["curl", "-sf", "-A", UA, "-o", dest + ".part", full], check=True, timeout=timeout)
                os.replace(dest + ".part", dest)
                return dest
            time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"Lataus epäonnistui: {full}")


def bbox_filter(minx, miny, maxx, maxy):
    # Palvelin tulkitsee rajauksen aina samassa koordinaatistossa kuin srsName-tulosteen,
    # joten Envelope annetaan Web Mercatorina.
    return (
        '<ogc:Filter xmlns:ogc="http://www.opengis.net/ogc" xmlns:gml="http://www.opengis.net/gml">'
        "<ogc:BBOX><ogc:PropertyName>Geometry</ogc:PropertyName>"
        f'<gml:Envelope srsName="EPSG:3857"><gml:lowerCorner>{minx} {miny}</gml:lowerCorner>'
        f"<gml:upperCorner>{maxx} {maxy}</gml:upperCorner></gml:Envelope></ogc:BBOX></ogc:Filter>"
    )


def espoo_params(type_name, flt=None):
    # Koordinaatit pyydetään Web Mercatorina (EPSG:3857): se on konforminen, joten
    # kaavojen kaarisegmentit voi tihentää ympyränkaariksi metreissä.
    p = {
        "service": "WFS",
        "version": "1.1.0",
        "request": "GetFeature",
        "typeName": type_name,
        "srsName": "EPSG:3857",
    }
    if flt:
        p["filter"] = flt
    return p


# ---------------------------------------------------------------- geometria


def lonlat_to_merc(lon, lat):
    return R * math.radians(lon), R * math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))


def merc_to_lonlat(x, y):
    lon = math.degrees(x / R)
    lat = math.degrees(2 * math.atan(math.exp(y / R)) - math.pi / 2)
    return [round(lon, 7), round(lat, 7)]


def local(tag):
    return tag.rsplit("}", 1)[-1]


def read_positions(el):
    """Palauttaa elementin suorat pos/posList-koordinaatit [(x, y), ...] (z jätetään pois)."""
    pts = []
    for c in el:
        t = local(c.tag)
        if t == "pos":
            v = c.text.split()
            pts.append((float(v[0]), float(v[1])))
        elif t == "posList":
            dim = int(c.get("srsDimension") or el.get("srsDimension") or 2)
            v = [float(s) for s in c.text.split()]
            pts.extend((v[i], v[i + 1]) for i in range(0, len(v), dim))
        elif t == "pointProperty":
            pts.extend(read_positions(c.find(GML + "Point")))
    return [q for q in (fix_position(p) for p in pts) if q]


def fix_position(p):
    """Korjaa Espoon WFS:n muunnosvirheet. Pyydetyssä EPSG:3857-tulosteessa osa pisteistä
    jää ETRS-GK25-koordinaateiksi (yleensä renkaan ensimmäinen piste), ja osa on roskaa
    (INF tai lähellä nollaa). GK25-pisteet muunnetaan itse, roskat jätetään pois."""
    x, y = p
    if not (math.isfinite(x) and math.isfinite(y)):
        return None
    if 25_000_000 < x < 26_000_000 and 6_500_000 < y < 6_900_000:
        return lonlat_to_merc(*gk25_to_lonlat(x, y))
    if abs(x) < 1_000_000 and abs(y) < 1_000_000:
        return None
    return p


def gk25_to_lonlat(e, n_):
    """ETRS-GK25 (EPSG:3879) → ETRS89-maantieteelliset koordinaatit, JHS 154 -kaavat."""
    f = 1 / 298.257222101
    a = 6378137.0
    n = f / (2 - f)
    a1 = a / (1 + n) * (1 + n ** 2 / 4 + n ** 4 / 64)
    ecc = math.sqrt(2 * f - f * f)
    h = (
        n / 2 - 2 * n ** 2 / 3 + 37 * n ** 3 / 96 - n ** 4 / 360,
        n ** 2 / 48 + n ** 3 / 15 - 437 * n ** 4 / 1440,
        17 * n ** 3 / 480 - 37 * n ** 4 / 840,
        4397 * n ** 4 / 161280,
    )
    xi = n_ / a1
    eta = (e - 25_500_000) / a1
    xi_p = xi - sum(h[i] * math.sin(2 * (i + 1) * xi) * math.cosh(2 * (i + 1) * eta) for i in range(4))
    eta_p = eta - sum(h[i] * math.cos(2 * (i + 1) * xi) * math.sinh(2 * (i + 1) * eta) for i in range(4))
    beta = math.asin(math.sin(xi_p) / math.cosh(eta_p))
    l = math.asin(math.tanh(eta_p) / math.cos(beta))
    q = math.asinh(math.tan(beta))
    qp = q + ecc * math.atanh(ecc * math.tanh(q))
    for _ in range(5):
        qp = q + ecc * math.atanh(ecc * math.tanh(qp))
    return 25 + math.degrees(l), math.degrees(math.atan(math.sinh(qp)))


def densify_arc(p1, p2, p3, step=1.5):
    """Kolmen pisteen kautta kulkeva ympyränkaari pisteiksi (metreinä)."""
    (x1, y1), (x2, y2), (x3, y3) = p1, p2, p3
    d = 2 * (x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2))
    if abs(d) < 1e-9:
        return [p1, p2, p3]
    ux = ((x1 * x1 + y1 * y1) * (y2 - y3) + (x2 * x2 + y2 * y2) * (y3 - y1) + (x3 * x3 + y3 * y3) * (y1 - y2)) / d
    uy = ((x1 * x1 + y1 * y1) * (x3 - x2) + (x2 * x2 + y2 * y2) * (x1 - x3) + (x3 * x3 + y3 * y3) * (x2 - x1)) / d
    r = math.hypot(x1 - ux, y1 - uy)
    a1 = math.atan2(y1 - uy, x1 - ux)
    a2 = math.atan2(y2 - uy, x2 - ux)
    a3 = math.atan2(y3 - uy, x3 - ux)
    tau = 2 * math.pi
    ccw = (a2 - a1) % tau < (a3 - a1) % tau  # kulkeeko kaari vastapäivään p2:n kautta
    sweep = (a3 - a1) % tau if ccw else -((a1 - a3) % tau)
    n = max(4, min(128, int(abs(sweep) * r / step)))
    return [(ux + r * math.cos(a1 + sweep * i / n), uy + r * math.sin(a1 + sweep * i / n)) for i in range(n + 1)]


def curve_points(el):
    t = local(el.tag)
    if t in ("LineString", "LineStringSegment", "LinearRing"):
        return read_positions(el)
    if t in ("Arc", "ArcString"):
        p = read_positions(el)
        out = []
        for i in range(0, len(p) - 2, 2):
            seg = densify_arc(p[i], p[i + 1], p[i + 2])
            out.extend(seg if not out else seg[1:])
        return out
    if t == "Curve":
        out = []
        for seg in el.find(GML + "segments"):
            pts = curve_points(seg)
            out.extend(pts if not out else pts[1:])
        return out
    if t == "Ring":
        out = []
        for cm in el.findall(GML + "curveMember"):
            for c in cm:
                pts = curve_points(c)
                out.extend(pts if not out else pts[1:])
        return out
    if t == "CompositeCurve":
        out = []
        for cm in el.findall(GML + "curveMember"):
            for c in cm:
                pts = curve_points(c)
                out.extend(pts if not out else pts[1:])
        return out
    return []


def signed_area(ring):
    return sum(ring[i][0] * ring[i + 1][1] - ring[i + 1][0] * ring[i][1] for i in range(len(ring) - 1)) / 2


def to_ring(pts, outer):
    if len(pts) < 3:
        return None
    if pts[0] != pts[-1]:
        pts = pts + [pts[0]]
    if len(pts) < 4:
        return None
    # GeoJSON (RFC 7946): ulkoreuna vastapäivään, reiät myötäpäivään.
    a = signed_area(pts)
    if (outer and a < 0) or (not outer and a > 0):
        pts = pts[::-1]
    return [merc_to_lonlat(x, y) for x, y in pts]


def polygon_coords(el):
    rings = []
    for part, outer in (("exterior", True), ("outerBoundaryIs", True), ("interior", False), ("innerBoundaryIs", False)):
        for b in el.findall(GML + part):
            for ring_el in b:
                ring = to_ring(curve_points(ring_el), outer)
                if ring:
                    rings.append(ring)
    return rings if rings and rings[0] else None


def to_geojson(el):
    """GML-geometria → (tyyppi, koordinaatit) tai None."""
    t = local(el.tag)
    if t == "Point":
        p = read_positions(el)
        return ("Point", merc_to_lonlat(*p[0])) if p else None
    if t in ("LineString", "Curve", "CompositeCurve"):
        pts = curve_points(el)
        return ("LineString", [merc_to_lonlat(x, y) for x, y in pts]) if len(pts) > 1 else None
    if t in ("Polygon", "PolygonPatch"):
        rings = polygon_coords(el)
        return ("Polygon", rings) if rings else None
    if t in ("Surface", "MultiSurface", "MultiPolygon", "PolyhedralSurface", "CompositeSurface"):
        polys = []
        for p in el.iter():
            if local(p.tag) in ("Polygon", "PolygonPatch"):
                c = polygon_coords(p)
                if c:
                    polys.append(c)
        return ("MultiPolygon", polys) if polys else None
    if t in ("MultiCurve", "MultiLineString"):
        lines = []
        for m in el:
            for c in m:
                pts = curve_points(c)
                if len(pts) > 1:
                    lines.append([merc_to_lonlat(x, y) for x, y in pts])
        return ("MultiLineString", lines) if lines else None
    if t == "MultiPoint":
        pts = [merc_to_lonlat(*p) for m in el for c in m for p in read_positions(c)]
        return ("MultiPoint", pts) if pts else None
    return None


GEOM_TAGS = {
    "Point", "LineString", "Curve", "CompositeCurve", "Polygon", "Surface", "MultiSurface", "MultiPolygon",
    "PolyhedralSurface", "CompositeSurface", "MultiCurve", "MultiLineString", "MultiPoint",
}


def merge_geoms(geoms):
    """Yhdistää saman kohteen useat geometriat (esim. viiva + alue) yhdeksi."""
    if len(geoms) == 1:
        return {"type": geoms[0][0], "coordinates": geoms[0][1]}
    polys, lines, points = [], [], []
    for t, c in geoms:
        if t == "Polygon":
            polys.append(c)
        elif t == "MultiPolygon":
            polys.extend(c)
        elif t == "LineString":
            lines.append(c)
        elif t == "MultiLineString":
            lines.extend(c)
        elif t == "Point":
            points.append(c)
        elif t == "MultiPoint":
            points.extend(c)
    # Alue riittää karttaesitykseen; viivat ovat usein vain sen rajoja.
    if polys:
        return {"type": "MultiPolygon", "coordinates": polys} if len(polys) > 1 else {"type": "Polygon", "coordinates": polys[0]}
    if lines:
        return {"type": "MultiLineString", "coordinates": lines}
    return {"type": "MultiPoint", "coordinates": points}


def convert_value(v):
    v = v.strip()
    if len(v) > 300:
        v = v[:300] + "…"
    try:
        if v and (v.lstrip("-").replace(".", "", 1).isdigit()) and not (len(v) > 1 and v[0] == "0" and v[1] != "."):
            f = float(v)
            return int(f) if f.is_integer() and "." not in v else round(f, 3)
    except ValueError:
        pass
    return v


def parse_features(path, geom_prefer=None):
    """Lukee Espoon WFS:n GML-vastauksen ja palauttaa GeoJSON-kohteet."""
    feats = []
    for _, el in ET.iterparse(path, events=("end",)):
        if el.tag != GML + "featureMember":
            continue
        for f in el:
            props, geoms = {}, []
            fid = f.get(GML + "id")
            for c in f:
                name = local(c.tag)
                if name.endswith("Attribute") and c.get("name"):
                    v = c.find("{http://www.opengis.net/citygml/generics/1.0}value")
                    if v is None:
                        v = next(iter(c), None)
                    if v is not None and v.text:
                        props[c.get("name")] = convert_value(v.text)
                    continue
                gchild = next((g for g in c.iter() if g.tag.startswith(GML) and local(g.tag) in GEOM_TAGS), None)
                if gchild is not None:
                    if geom_prefer and name not in geom_prefer:
                        continue
                    g = to_geojson(gchild)
                    if g:
                        geoms.append(g)
                elif len(c) == 0 and c.text and c.text.strip() and not name.startswith("_"):
                    props[name] = convert_value(c.text)
            if geoms:
                feat = {"type": "Feature", "properties": props, "geometry": merge_geoms(geoms)}
                if fid:
                    feat["id_gml"] = fid
                feats.append(feat)
        el.clear()
    return feats


def write_geojson(name, feats, folder=OUT):
    path = os.path.join(folder, name + ".geojson")
    for f in feats:
        f.pop("id_gml", None)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"type": "FeatureCollection", "features": feats}, fh, ensure_ascii=False, separators=(",", ":"))
    log(f"  → {name}.geojson: {len(feats)} kohdetta, {os.path.getsize(path) / 1e6:.1f} Mt")
    return path


# ------------------------------------------------------------- aineistot


def build_simple(ds_id, type_name):
    log(f"{ds_id} ({type_name})")
    raw = http_get(ESPOO_WFS, espoo_params(type_name), os.path.join(CACHE, ds_id + ".xml"))
    feats = parse_features(raw)
    if ds_id == "maankaytto":
        for f in feats:
            f["properties"]["luokka"] = landuse_class(str(f["properties"].get("KAYTTOTARKOITUS", "")))
    return write_geojson(ds_id, feats)


LANDUSE = [  # asemakaavamerkinnän alkukirjaimet → pääluokka
    ("W", "vesi"), ("SL", "suojelu"), ("S", "suojelu"), ("V", "virkistys"), ("E", "erityis"),
    ("L", "liikenne"), ("T", "teollisuus"), ("Y", "julkinen"), ("P", "palvelu"), ("K", "liike"),
    ("A", "asuminen"), ("M", "maa_metsa"), ("R", "loma"), ("C", "keskusta"),
]


def landuse_class(code):
    code = code.strip().upper()
    for prefix, cls in LANDUSE:
        if code.startswith(prefix):
            return cls
    return "muu"


def fetch_tiled(type_name, subdir):
    """Lataa aineiston Espoon alueelta ruuduittain välimuistiin ja palauttaa tiedostopolut."""
    minx, miny = (int(v) for v in lonlat_to_merc(ESPOO_LONLAT[0], ESPOO_LONLAT[1]))
    maxx, maxy = (int(v) + 1 for v in lonlat_to_merc(ESPOO_LONLAT[2], ESPOO_LONLAT[3]))
    tiles = [
        (x, y, min(x + BUILDING_TILE, maxx), min(y + BUILDING_TILE, maxy))
        for x in range(minx, maxx, BUILDING_TILE)
        for y in range(miny, maxy, BUILDING_TILE)
    ]

    def fetch(t):
        dest = os.path.join(CACHE, subdir, f"{t[0]}_{t[1]}.xml")
        return http_get(ESPOO_WFS, espoo_params(type_name, bbox_filter(*t)), dest, timeout=600)

    os.makedirs(os.path.join(CACHE, subdir), exist_ok=True)
    paths, done = [], 0
    with cf.ThreadPoolExecutor(max_workers=3) as ex:  # maltillinen rinnakkaisuus palvelimen takia
        for p in ex.map(fetch, tiles):
            paths.append(p)
            done += 1
            if done % 20 == 0 or done == len(tiles):
                log(f"  {type_name}: ladattu {done}/{len(tiles)} ruutua")
    return paths


def build_buildings():
    log(f"rakennukset ({BUILDING_TYPE} + {REGISTER_TYPE}), ruudut {BUILDING_TILE} m")
    seen, feats = set(), []
    for p in fetch_tiled(BUILDING_TYPE, "rakennukset"):
        for f in parse_features(p, geom_prefer={"lod0FootPrint"}):
            if f.get("id_gml") in seen:
                continue  # ruutujen rajalla olevat rakennukset tulevat kahdesti
            seen.add(f.get("id_gml"))
            feats.append(building_props(f))
    register, seen = [], set()
    for p in fetch_tiled(REGISTER_TYPE, "rakennusrekisteri"):
        for f in parse_features(p):
            key = f["properties"].get("PYSYVARAKENNUSTUNNUS") or f.get("id_gml")
            if key in seen:
                continue
            seen.add(key)
            register.append(f)
    feats += register_supplement(feats, register)
    feats = fix_heights(feats)
    path = write_geojson("rakennukset", feats)
    make_building_tiles(path)


def suspicious_height(p):
    """LOD0-mallissa rakennuksella on vain yksi korkeus: korkein mitattu kohta. Kirkon torni,
    jalustan päällä oleva tornitalo tai mittausvirhe (esim. nosturi) nostaa silloin koko
    rakennuksen liian korkeaksi. Epäilyttävä on rakennus, joka on selvästi korkeampi kuin
    kerrosluku antaa olettaa, tai yli 25 m korkea rakennus ilman kerroslukua."""
    h, floors = p.get("korkeus") or 0, p.get("kerrokset") or 0
    return (floors >= 1 and h > 4.5 * floors + 8) or (floors < 1 and h > 25)


def lod2_roof_parts(f):
    """Rakennuksen osat LOD2-mallin kattopinnoista: kukin kattopinta nostetaan omaan
    korkeuteensa maanpinnasta (kattopinnan keskikorkeus). Mukaan otetaan vain kattopinnat,
    joiden keskipiste on LOD0-pohjan sisällä, koska LOD2-rakennus voi kattaa useamman
    LOD0-rakennuksen. Palauttaa [(rengas, korkeus), ...] tai None, jos LOD2-mallista ei löydy
    samaa rakennusta (rakennustunnus)."""
    tunnus = str(f["properties"].get("tunnus") or "")
    if not tunnus:
        return None
    merc = [lonlat_to_merc(*q) for poly in geom_polygons(f["geometry"]) for q in poly[0]]
    box = (min(p[0] for p in merc) - 2, min(p[1] for p in merc) - 2, max(p[0] for p in merc) + 2, max(p[1] for p in merc) + 2)
    raw = http_get(ESPOO_WFS, espoo_params(LOD2_TYPE, bbox_filter(*box)), os.path.join(CACHE, "lod2", tunnus + ".xml"), timeout=300)
    building = None
    for _, el in ET.iterparse(raw):
        if el.tag == BLDG + "Building":
            attrs = {a.get("name"): a.findtext(GEN + "value") for a in el.iter(GEN + "stringAttribute")}
            if attrs.get("rakennustunnus") == tunnus:
                building = el
                break
    if building is None:
        return None
    walls = [z for w in building.iter(BLDG + "WallSurface") for r in w.iter(GML + "LinearRing") for _, _, z in read_positions_3d(r)]
    if not walls:
        return None
    footprint = geom_polygons(f["geometry"])
    ground, parts = min(walls), []
    for roof in building.iter(BLDG + "RoofSurface"):
        for ring in roof.iter(GML + "LinearRing"):
            pts = read_positions_3d(ring)
            if len(pts) < 3:
                continue
            lonlat = [merc_to_lonlat(x, y) for x, y, _ in pts]
            if lonlat[0] != lonlat[-1]:
                lonlat.append(lonlat[0])
            x0, y0 = lonlat[0]  # pinta-ala metreinä ensimmäisen pisteen suhteen (tarkkuus)
            if abs(signed_area([((x - x0) * 55462, (y - y0) * 111415) for x, y in lonlat])) < 0.5:
                continue  # pystysuora tai olematon pinta
            cx, cy = sum(x for x, _ in lonlat[:-1]) / (len(lonlat) - 1), sum(y for _, y in lonlat[:-1]) / (len(lonlat) - 1)
            if not any(point_in_polygon(cx, cy, poly) for poly in footprint):
                continue
            parts.append((lonlat, max(1.0, sum(z for _, _, z in pts) / len(pts) - ground)))
    return parts or None


def fix_heights(feats):
    """Epäilyttävät korkeudet korjataan LOD2-mallista: rakennus jaetaan kattopintojensa
    mukaisiin osiin, joilla kullakin on oma korkeutensa. Jos LOD2-mallia ei löydy, korkeus
    rajataan kerrosluvun mukaiseksi."""
    cands = [i for i, f in enumerate(feats) if not f["properties"].get("arvio") and suspicious_height(f["properties"])]
    log(f"  korjataan {len(cands)} epäilyttävää korkeutta LOD2-mallin kattopinnoista")
    os.makedirs(os.path.join(CACHE, "lod2"), exist_ok=True)
    with cf.ThreadPoolExecutor(max_workers=3) as ex:
        parts = dict(zip(cands, ex.map(lambda i: lod2_roof_parts(feats[i]), cands)))
    out, split, capped = [], 0, 0
    for i, f in enumerate(feats):
        if i not in parts:
            out.append(f)
        elif parts[i]:
            split += 1
            for ring, h in parts[i]:
                props = {**f["properties"], "korkeus": round(h, 1), "osa": 1}
                out.append({"type": "Feature", "properties": props, "geometry": {"type": "Polygon", "coordinates": [ring]}})
        else:
            floors = f["properties"].get("kerrokset") or 0
            if floors >= 1:
                f["properties"]["korkeus"] = round(floors * 3.5 + 4, 1)
                f["properties"]["arvio"] = 1
                capped += 1
            out.append(f)
    log(f"  LOD2-osiin jaettu {split}, kerrosluvun mukaan rajattu {capped}")
    return out


def register_supplement(lod0, register):
    """3D-mallista (LOD0) puuttuu kokonaisia alueita, esim. Etelä-Leppävaaran pientaloalue.
    Rakennusrekisterin rakennukset, joita ei löydy mallista tunnuksen eikä sijainnin
    perusteella, lisätään. Niiden korkeus arvioidaan kerrosluvusta: arvo on mallissa
    olevien saman kerrosluvun rakennusten mitattujen korkeuksien mediaani."""
    ids = {f["properties"].get("tunnus") for f in lod0}
    cell = lambda x, y: (int(x * 200), int(y * 400))  # noin 250 m ruudut
    grid = collections.defaultdict(list)
    for f in lod0:
        polys = geom_polygons(f["geometry"])
        xs = [p[0] for poly in polys for p in poly[0]]
        ys = [p[1] for poly in polys for p in poly[0]]
        for cx in range(cell(min(xs), 0)[0], cell(max(xs), 0)[0] + 1):
            for cy in range(cell(0, min(ys))[1], cell(0, max(ys))[1] + 1):
                grid[(cx, cy)].append(polys)

    heights = collections.defaultdict(list)
    for f in lod0:
        p = f["properties"]
        if isinstance(p.get("kerrokset"), (int, float)) and p["kerrokset"] > 0:
            heights[min(int(p["kerrokset"]), 30)].append(p["korkeus"])
    median = {k: sorted(v)[len(v) // 2] for k, v in heights.items() if len(v) >= 5}
    all_h = sorted(h for v in heights.values() for h in v)
    fallback = all_h[len(all_h) // 2] if all_h else 6.0

    added = []
    for f in register:
        p = f["properties"]
        polys = geom_polygons(f["geometry"])
        if not polys or p.get("PYSYVARAKENNUSTUNNUS") in ids:
            continue
        ring = polys[0][0]
        x = sum(q[0] for q in ring[:-1]) / (len(ring) - 1)
        y = sum(q[1] for q in ring[:-1]) / (len(ring) - 1)
        if any(point_in_polygon(x, y, poly) for polys in grid.get(cell(x, y), []) for poly in polys):
            continue
        floors = p.get("KERROSLUKU") if isinstance(p.get("KERROSLUKU"), (int, float)) and p["KERROSLUKU"] > 0 else None
        height = median.get(min(int(floors), 30), floors * 3.2) if floors else fallback
        year = p.get("VALMISTUNUTYYYYMMDD")
        year = year // 10000 if isinstance(year, int) and year > 10000 else None
        number = p.get("OSOITENUMERO2") or p.get("OSOITENUMERO")
        address = f"{p['OSOITE']} {number}, {p.get('POSTINUMERO', '')} ESPOO" if p.get("OSOITE") else None
        props = {
            "korkeus": round(float(height), 1),
            "arvio": 1,
            "kerrokset": floors,
            "vuosi": None if year == 1900 else year,
            "kaytto": p.get("KAYTTOTARKOITUS"),
            "osoite": address,
            "asunnot": int(p["HUONEISTOT"]) if isinstance(p.get("HUONEISTOT"), (int, float)) else None,
            "rakenne": p.get("KANTAVARAKENNE"),
            "tunnus": p.get("PYSYVARAKENNUSTUNNUS"),
        }
        props = {k: v for k, v in props.items() if v not in (None, "", "Ei arvoa")}
        props["luokka"] = building_class(str(props.get("kaytto", "")))
        added.append({"type": "Feature", "properties": props, "geometry": f["geometry"]})
    log(f"  rekisteristä lisätty {len(added)} rakennusta, joita 3D-mallissa ei ole (korkeus arvioitu)")
    return added


def geom_polygons(g):
    return [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"] if g["type"] == "MultiPolygon" else []


def building_props(f):
    p = f["properties"]
    height = p.get("measuredHeight")
    floors = p.get("kerrosluku") if isinstance(p.get("kerrosluku"), (int, float)) else p.get("storeysAboveGround")
    if not isinstance(height, (int, float)) or height <= 0:
        height = (floors * 3.2) if isinstance(floors, (int, float)) and floors > 0 else 4.0
    # Valmistumispäivä on muotoa pp.kk.vvvv tai vvvv-kk-pp. CityGML:n yearOfConstruction
    # on 1900 silloinkin, kun vuotta ei tiedetä, joten sitä ei käytetä.
    # Myös valmistumispäivissä vuosi 1900 on lähes aina tuntemattoman vuoden paikka-arvo.
    year = None
    v = str(p.get("valmistumispvm", ""))
    if len(v) >= 4 and v[-4:].isdigit():
        year = int(v[-4:])
    elif v[:4].isdigit():
        year = int(v[:4])
    if year == 1900:
        year = None
    f["properties"] = {
        k: v for k, v in {
            "korkeus": round(float(height), 1),
            "kerrokset": floors if isinstance(floors, (int, float)) else None,
            "vuosi": year,
            "kaytto": p.get("kayttotarkoitus"),
            "osoite": p.get("osoite"),
            "asunnot": p.get("asunnot"),
            "rakenne": p.get("kantavarakenne"),
            "tunnus": p.get("rakennustunnus"),
        }.items() if v not in (None, "", "Ei arvoa")
    }
    f["properties"]["luokka"] = building_class(str(f["properties"].get("kaytto", "")))
    return f


def building_class(use):
    u = use.lower()
    for keys, cls in (
        (("kerrostalo",), "kerrostalo"),
        (("rivitalo", "ketjutalo"), "rivitalo"),
        (("pientalo", "omakotitalo", "erillinen", "paritalo", "yhden asunnon", "kahden asunnon"), "pientalo"),
        (("vapaa-ajan", "loma"), "vapaa_aika"),
        (("liike", "toimisto", "myymälä", "kauppa", "hotelli", "ravintola"), "liike"),
        (("teollisuus", "varasto", "tuotanto", "energia", "huolto", "kierrätys"), "teollisuus"),
        (("pysäköinti", "liikenne", "asema", "autotalli", "autosuoja", "kulkuneuvo"), "liikenne"),
        (("koulu", "opetus", "oppilaitos", "päiväkod", "terveys", "hoito", "sairaala", "laitos", "avopalvelu",
          "kuntoutus", "kirkko", "seurakunta", "uskonno", "seura-", "kokoontumis", "kirjasto", "museo",
          "teatteri", "näyttely", "urheilu", "liikunta", "halli", "julkinen"), "julkinen"),
        (("talous", "sauna", "maatalous", "maa- metsä", "talli", "karja", "sikala", "lantala", "kasvihuone", "eläin"), "talous"),
        (("asuin", "asunto"), "asuin_muu"),
    ):
        if any(k in u for k in keys):
            return cls
    return "muu"


def make_building_tiles(geojson_path):
    exe = shutil.which("tippecanoe")
    if not exe:
        log("  tippecanoe puuttuu – rakennukset näytetään suoraan GeoJSONista")
        return
    shutil.rmtree(os.path.join(TILES, "rakennukset"), ignore_errors=True)
    # Tiilet jäävät gzip-pakatuiksi; server.py lisää niihin Content-Encoding-otsakkeen.
    cmd = [
        exe, "--output-to-directory", "public/tiles/rakennukset", "--force",
        "-l", "rakennukset", "-Z", "11", "-z", "15", "--no-feature-limit", "--no-tile-size-limit",
        "--no-simplification-of-shared-nodes", "--simplification", "2", "--quiet",
        os.path.relpath(geojson_path, ROOT),
    ]
    run_tippecanoe(cmd)
    log("  → tiles/rakennukset (z11–15)")


# ---------------------------------------------------------------- katot

# LOD0-mallissa rakennuksella on vain yksi korkeus, joten kaikki katot piirtyisivät tasakattoina.
# Kaltevakattoisten rakennusten seinät piirretään räystään korkeuteen (ominaisuus raystas), ja
# 3D-mallin (LOD2) kattopinnat sekä räystään yläpuoliset seinänosat (päätykolmiot, korkeampien
# osien seinät) piirretään niiden päälle kolmioina (public/roofs.js).
ROOF_CELL = 1500  # mercator-m (noin 750 m maastossa): 3D-malli haetaan näin suurissa ruuduissa
ROOF_TILE_ZOOM = 14  # selaimen kattotiedostojen ruutujako (Web Mercator -tiilet, noin 1,2 km)
ROOF_FLAT_NZ = math.cos(math.radians(10))  # tätä loivempi kattopinta on tasainen
ROOF_MIN_PITCHED = 0.15  # katto piirretään, jos vähintään tämä osuus sen alasta on kaltevaa
ROOF_MIN_AREA = 0.05  # m²: pienemmät kolmiot jätetään pois
# Selain nostaa katon maastoon hieman eri tavalla kuin MapLibre 3D-rakennuksen (keskipiste ja
# korkeusmallin tarkkuus), joten seinät jatkuvat räystään alle, jottei väliin jää rakoa. Jatke on
# hieman sisempänä, jottei se välky 3D-rakennuksen seinän kanssa.
ROOF_SKIRT = 2.0  # m
ROOF_INSET = 0.03  # m
# Tasakattoinen rakennus, jonka LOD0-korkeus (korkein kohta) on selvästi kattojen keskikorkeutta
# suurempi, on monitasoinen (esim. matala osa ja korkeampi osa) ja piirtyisi liian korkeaksi. Se
# jaetaan kattopintojen mukaisiin osiin, jos osat kattavat vähintään tämän osuuden pohjasta;
# muuten korkeudeksi otetaan kattojen pinta-alalla painotettu keskikorkeus.
ROOF_PART_COVER = 0.8


def build_roofs():
    """Kaltevat katot 3D-mallista. Rakennus tunnistetaan rakennustunnuksesta. LOD2-pinnat on
    CityGML:n tapaan kierretty ulospäin, joten kolmioiden kiertosuunta säilytetään (katot
    käännetään silti aina ylöspäin). Tiedostot public/tiles/katot/14/x/y.bin (gzip) jakavat
    rakennukset keskipisteen mukaan, ja index.json luettelee ne. Rakennusaineistoon lisätään
    räystään korkeus, monitasoiset tasakattoiset rakennukset korjataan (overtall_fix), ja
    rakennustiilet tehdään uudelleen."""
    log(f"katot ({LOD2_TYPE}), ruudut {ROOF_CELL} m")
    path = os.path.join(OUT, "rakennukset.geojson")
    with open(path, encoding="utf-8") as fh:
        feats = json.load(fh)["features"]
    targets = roof_targets(feats)
    # Korjattavat: 3D-mallissa olevat, joita ei ole jo jaettu osiin (fix_heights tai aiempi ajo).
    split = {str(f["properties"].get("tunnus")) for f in feats if f["properties"].get("osa")}
    footprints = collections.defaultdict(list)
    for f in feats:
        p = f["properties"]
        if p.get("tunnus") and not p.get("arvio") and str(p["tunnus"]) not in split:
            footprints[str(p["tunnus"])].extend(geom_polygons(f["geometry"]))
    cells = sorted({(int(t["mx"] // ROOF_CELL), int(t["my"] // ROOF_CELL)) for t in targets.values()})
    os.makedirs(os.path.join(CACHE, "lod2_ruudut"), exist_ok=True)

    def fetch(cell):
        x0, y0 = cell[0] * ROOF_CELL, cell[1] * ROOF_CELL
        dest = os.path.join(CACHE, "lod2_ruudut", f"{cell[0]}_{cell[1]}.xml")
        return http_get(ESPOO_WFS, espoo_params(LOD2_TYPE, bbox_filter(x0, y0, x0 + ROOF_CELL, y0 + ROOF_CELL)), dest, timeout=900)

    roofs, flat, fixes = {}, set(), {}
    with cf.ThreadPoolExecutor(max_workers=3) as ex:  # maltillinen rinnakkaisuus palvelimen takia
        for i, raw in enumerate(ex.map(fetch, cells), 1):
            for tunnus, roof, fix in parse_roofs(raw, targets, footprints):
                if roof:
                    roofs.setdefault(tunnus, roof)  # ruutujen rajalla olevat rakennukset tulevat kahdesti
                else:
                    flat.add(tunnus)
                if fix:
                    fixes.setdefault(tunnus, fix)
            if i % 25 == 0 or i == len(cells):
                log(f"  {i}/{len(cells)} ruutua: kaltevia kattoja {len(roofs)}, tasakattoja tai ilman kattopintoja {len(flat - set(roofs))}")
    feats = apply_height_fixes(feats, fixes)
    for f in feats:
        roof = roofs.get(str(f["properties"].get("tunnus")))
        if roof:
            f["properties"]["raystas"] = roof["raystas"]
    write_roof_tiles(roofs, targets)
    make_building_tiles(write_geojson("rakennukset", feats))


def roof_targets(feats):
    """LOD0-rakennukset tunnuksittain: kärkipisteiden keskipiste (MapLibre nostaa 3D-rakennuksen
    katon sen maastokorkeudelle), suurin korkeus, luokka ja valmistumisvuosi. Rekisteristä
    täydennetyt rakennukset (arvio) puuttuvat 3D-mallista."""
    acc = {}
    for f in feats:
        p = f["properties"]
        if not p.get("tunnus") or p.get("arvio"):
            continue
        a = acc.setdefault(str(p["tunnus"]), {"sx": 0.0, "sy": 0.0, "n": 0, "korkeus": 0.0, "luokka": p.get("luokka"), "vuosi": p.get("vuosi")})
        for poly in geom_polygons(f["geometry"]):
            for x, y in poly[0][:-1]:
                a["sx"] += x
                a["sy"] += y
                a["n"] += 1
        a["korkeus"] = max(a["korkeus"], p.get("korkeus") or 0)
    out = {}
    for tunnus, a in acc.items():
        if a["n"]:
            lon, lat = a["sx"] / a["n"], a["sy"] / a["n"]
            mx, my = lonlat_to_merc(lon, lat)
            out[tunnus] = {"lon": lon, "lat": lat, "mx": mx, "my": my, "korkeus": a["korkeus"],
                           "luokka": a["luokka"] or "muu", "vuosi": a["vuosi"]}
    return out


def parse_roofs(path, targets, footprints):
    """Ruudun LOD2-tiedoston rakennukset: (tunnus, katto tai None tasakatolle, korkeuden korjaus
    tai None). Korjaus haetaan vain tasakattoisille rakennuksille, joiden LOD0-pohja on annettu."""
    for _, el in ET.iterparse(path):
        if el.tag != BLDG + "Building":
            continue
        attrs = {a.get("name"): a.findtext(GEN + "value") for a in el.iter(GEN + "stringAttribute")}
        tunnus = attrs.get("rakennustunnus")
        if tunnus in targets:
            roof = roof_mesh(el, targets[tunnus])
            fix = overtall_fix(el, targets[tunnus], footprints[tunnus]) if not roof and tunnus in footprints else None
            yield tunnus, roof, fix
        el.clear()


def overtall_fix(el, t, polys):
    """Monitasoisen tasakattoisen rakennuksen korjaus: ("osat", [(rengas, korkeus), ...]) tai
    ("keski", korkeus), tai None, jos LOD0-korkeus vastaa kattoja. Kukin kattopinta on osa, jonka
    korkeus on pinnan keskikorkeus maanpinnasta (kuten lod2_roof_parts); mukaan otetaan pinnat,
    joiden keskipiste on LOD0-pohjan sisällä."""
    roofs, walls = surface_rings(el, "RoofSurface", t), surface_rings(el, "WallSurface", t)
    if not roofs or not walls:
        return None
    ground = min(z for r in walls for _, _, z in r)
    parts, area, hsum = [], 0.0, 0.0
    for r in roofs:
        a = abs(newell(r)[2]) / 2  # vaakaprojektion ala (m²)
        if a < 0.5:
            continue
        h = sum(z for _, _, z in r) / len(r) - ground
        area += a
        hsum += a * h
        parts.append((r, max(1.0, h), a))
    if not area:
        return None
    mean = hsum / area
    if t["korkeus"] - mean <= max(3.0, 0.25 * t["korkeus"]):
        return None
    k = math.cos(math.radians(t["lat"]))
    kept, kept_area = [], 0.0
    for r, h, a in parts:
        ring = [merc_to_lonlat(t["mx"] + x / k, t["my"] + y / k) for x, y, _ in r]
        cx, cy = sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring)
        if any(point_in_polygon(cx, cy, poly) for poly in polys):
            kept.append((ring + [ring[0]], round(h, 1)))
            kept_area += a
    foot = sum(abs(signed_area([((x - t["lon"]) * 111320 * k, (y - t["lat"]) * 111320) for x, y in poly[0]])) for poly in polys)
    if kept and kept_area >= ROOF_PART_COVER * foot:
        return ("osat", kept)
    return ("keski", round(max(1.0, mean), 1))


def apply_height_fixes(feats, fixes):
    """Korvaa monitasoisten rakennusten LOD0-pohjat kattopintojen mukaisilla osilla tai laskee
    korkeuden kattojen keskikorkeuteen (overtall_fix)."""
    out, done = [], set()
    for f in feats:
        p = f["properties"]
        tunnus = str(p.get("tunnus"))
        fix = fixes.get(tunnus)
        if not fix:
            out.append(f)
        elif fix[0] == "keski":
            p["korkeus"], p["keski"] = fix[1], 1
            out.append(f)
        elif tunnus not in done:  # saman rakennuksen muut LOD0-pohjat jäävät pois
            done.add(tunnus)
            for ring, h in fix[1]:
                out.append({"type": "Feature", "properties": {**p, "korkeus": h, "osa": 1},
                            "geometry": {"type": "Polygon", "coordinates": [ring]}})
    kinds = collections.Counter(fix[0] for fix in fixes.values())
    log(f"  monitasoisia tasakattoisia: osiin jaettu {kinds['osat']}, keskikorkeuteen laskettu {kinds['keski']}")
    return out


def surface_rings(el, kind, t):
    """Pintojen ulkoreunat metreinä rakennuksen keskipisteestä (x itään, y pohjoiseen, z N2000)."""
    k = math.cos(math.radians(t["lat"]))  # Web Mercatorin metrit maaston metreiksi
    out = []
    for surface in el.iter(BLDG + kind):
        for poly in surface.iter(GML + "Polygon"):
            ring = poly.find(f"{GML}exterior/{GML}LinearRing")
            pts = read_positions_3d(ring) if ring is not None else []
            if len(pts) > 3 and pts[0] == pts[-1]:
                pts = pts[:-1]
            if len(pts) >= 3:
                out.append([((x - t["mx"]) * k, (y - t["my"]) * k, z) for x, y, z in pts])
    return out


def roof_mesh(el, t):
    """Räystään yläpuolinen osa rakennuksesta kolmioina tai None, jos katto on tasainen.
    Kärkipisteet ovat desimetreinä (x, y keskipisteestä, z maanpinnasta), ja kukin pinta saa omat
    kärkipisteensä, jotta selain voi varjostaa pinnat erikseen."""
    roofs, walls = surface_rings(el, "RoofSurface", t), surface_rings(el, "WallSurface", t)
    if not roofs or not walls:
        return None
    ground = min(z for r in surface_rings(el, "GroundSurface", t) or walls for _, _, z in r)
    flat = slope = 0.0
    for i, r in enumerate(roofs):
        nx, ny, nz = newell(r)
        if nz < 0:
            roofs[i] = r[::-1]
            nz = -nz
        area = math.sqrt(nx * nx + ny * ny + nz * nz) / 2
        if nz >= ROOF_FLAT_NZ * 2 * area:
            flat += area
        else:
            slope += area
    if slope < ROOF_MIN_PITCHED * (flat + slope):
        return None
    eave = min(z for r in roofs for _, _, z in r)
    ground = min(ground, eave)  # esim. maanalaisen pysäköintitilan katto maanpinnan tasolla
    if eave - ground > t["korkeus"] - 0.3:
        return None  # LOD0-mallin mukaan räystään yläpuolella ei ole mitään
    verts, tris = [], ([], [])
    skirt = max(ground, eave - ROOF_SKIRT)
    for kind, rings in ((0, roofs), (1, [clip_above(inset(r, ROOF_INSET), skirt) for r in walls])):
        for ring in rings:
            index = {}
            for tri in triangulate(ring):
                if triangle_area(*tri) < ROOF_MIN_AREA:
                    continue
                ids = []
                for x, y, z in tri:
                    key = (round(x * 10), round(y * 10), round((z - ground) * 10))
                    if key not in index:
                        index[key] = len(verts)
                        verts.append(key)
                    ids.append(index[key])
                tris[kind].append(ids)
    if not tris[0] or len(verts) > 65535 or any(abs(v) > 32767 for p in verts for v in p):
        return None
    return {"raystas": round(eave - ground, 1), "verts": verts, "katto": tris[0], "seinat": tris[1]}


def newell(pts):
    """Monikulmion normaali (pituus = kaksi kertaa pinta-ala)."""
    nx = ny = nz = 0.0
    for (x1, y1, z1), (x2, y2, z2) in zip(pts, pts[1:] + pts[:1]):
        nx += (y1 - y2) * (z1 + z2)
        ny += (z1 - z2) * (x1 + x2)
        nz += (x1 - x2) * (y1 + y2)
    return nx, ny, nz


def inset(poly, d):
    """Monikulmio siirrettynä matkan d normaalinsa vastaiseen suuntaan (ulospäin kierretty pinta: sisään)."""
    nx, ny, nz = newell(poly)
    n = math.sqrt(nx * nx + ny * ny + nz * nz) or 1
    return [(x - nx / n * d, y - ny / n * d, z - nz / n * d) for x, y, z in poly]


def triangle_area(a, b, c):
    ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
    return math.sqrt((uy * vz - uz * vy) ** 2 + (uz * vx - ux * vz) ** 2 + (ux * vy - uy * vx) ** 2) / 2


def clip_above(poly, zc):
    """Monikulmion osa tason z = zc yläpuolella (Sutherland–Hodgman, kiertosuunta säilyy)."""
    out = []
    for i, a in enumerate(poly):
        b = poly[(i + 1) % len(poly)]
        if a[2] >= zc:
            out.append(a)
        if (a[2] >= zc) != (b[2] >= zc):
            s = (zc - a[2]) / (b[2] - a[2])
            out.append((a[0] + s * (b[0] - a[0]), a[1] + s * (b[1] - a[1]), zc))
    return out if len(out) >= 3 else []


def triangulate(poly):
    """Tasomaisen monikulmion kolmiot korvanleikkauksella. Monikulmio projisoidaan tasoon, jonka
    normaalin suuntaa se on lähimpänä, niin että kolmioiden kiertosuunta säilyy."""
    return [(poly[a], poly[b], poly[c]) for a, b, c in triangulate_index(poly)]


def triangulate_index(poly):
    """Kuten triangulate, mutta palauttaa kolmiot kärkipisteiden indekseinä."""
    n = newell(poly)
    ax = max(range(3), key=lambda i: abs(n[i]))
    u, v = ((1, 2), (2, 0), (0, 1))[ax]
    if n[ax] < 0:
        u, v = v, u
    p = [(q[u], q[v]) for q in poly]
    cross = lambda a, b, c: (p[b][0] - p[a][0]) * (p[c][1] - p[a][1]) - (p[b][1] - p[a][1]) * (p[c][0] - p[a][0])

    def inside(q, a, b, c):
        return cross(a, b, q) >= 0 and cross(b, c, q) >= 0 and cross(c, a, q) >= 0

    # Samalla suoralla olevat ja toistuvat pisteet pois (m²: kolmion ala lähes nolla).
    idx = list(range(len(poly)))
    i = 0
    while len(idx) > 3 and i < len(idx):
        if abs(cross(idx[i - 1], idx[i], idx[(i + 1) % len(idx)])) < 1e-4:
            idx.pop(i)
            i = max(0, i - 1)
        else:
            i += 1
    tris = []
    while len(idx) > 3:
        reflex = [idx[i] for i in range(len(idx)) if cross(idx[i - 1], idx[i], idx[(i + 1) % len(idx)]) < 0]
        for i in range(len(idx)):
            a, b, c = idx[i - 1], idx[i], idx[(i + 1) % len(idx)]
            if cross(a, b, c) <= 0 or any(inside(q, a, b, c) for q in reflex if q not in (a, b, c)):
                continue
            tris.append((a, b, c))
            idx.pop(i)
            break
        else:
            break  # rappeutunut monikulmio: loput jätetään pois
    if len(idx) == 3 and cross(*idx) > 0:
        tris.append(tuple(idx))
    return tris


def write_roof_tiles(roofs, targets):
    """Katot tiilittäin pakattuina binääritiedostoina. Rakennus: tunnus (u8 pituus + UTF-8),
    luokka (u8, index.json:n luokat), valmistumisvuosi (u16, 0 = ei tiedossa), keskipiste
    (i32 lon, lat × 10⁷), korkeus ja räystäs (u16 dm), kärkipisteiden, kattokolmioiden ja
    seinäkolmioiden määrät (u16), kärkipisteet (i16 x, y, z dm) ja kolmiot (u16)."""
    root = os.path.join(TILES, "katot")
    shutil.rmtree(root, ignore_errors=True)
    n = 2 ** ROOF_TILE_ZOOM
    classes = sorted({t["luokka"] for t in targets.values()})
    groups = collections.defaultdict(list)
    for tunnus, r in roofs.items():
        t = targets[tunnus]
        lat = math.radians(t["lat"])
        tx = int((t["lon"] + 180) / 360 * n)
        ty = int((1 - math.log(math.tan(lat) + 1 / math.cos(lat)) / math.pi) / 2 * n)
        groups[(tx, ty)].append((tunnus, t, r))
    size = 0
    for (tx, ty), items in groups.items():
        buf = bytearray(b"KAT1") + struct.pack("<I", len(items))
        for tunnus, t, r in items:
            name = tunnus.encode("utf-8")
            buf += struct.pack("<B", len(name)) + name
            dm = lambda v: min(65535, max(0, round(v * 10)))
            buf += struct.pack("<BHiiHHHHH", classes.index(t["luokka"]), min(65535, max(0, t["vuosi"] or 0)),
                               round(t["lon"] * 1e7), round(t["lat"] * 1e7), dm(t["korkeus"]),
                               dm(r["raystas"]), len(r["verts"]), len(r["katto"]), len(r["seinat"]))
            buf += struct.pack(f"<{3 * len(r['verts'])}h", *(v for p in r["verts"] for v in p))
            buf += struct.pack(f"<{3 * (len(r['katto']) + len(r['seinat']))}H", *(i for tri in r["katto"] + r["seinat"] for i in tri))
        path = os.path.join(root, str(ROOF_TILE_ZOOM), str(tx), f"{ty}.bin")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(gzip.compress(bytes(buf), 9, mtime=0))  # sama sisältö = sama tiedosto (versionhallinta)
        size += os.path.getsize(path)
    with open(os.path.join(root, "index.json"), "w", encoding="utf-8") as fh:
        json.dump({"zoom": ROOF_TILE_ZOOM, "luokat": classes, "tiilet": sorted(f"{x}/{y}" for x, y in groups)}, fh)
    log(f"  → tiles/katot: {len(roofs)} kattoa, {len(groups)} tiiltä, {size / 1e6:.1f} Mt")


# ---------------------------------------------------------------- rakennusten värit

# Rakennusten luonnolliset värit (väritys "Luonnolliset värit", app.js). Rakennusrekisterissä tai
# 3D-mallin materiaaleissa ei ole väriä, mutta 3D-mallin (LOD2) jokaisella katto- ja seinäpinnalla
# on oma valokuvatekstuuri vuoden 2024 ilmakuvista. Rakennukselta haetaan suurimman kaltevan
# kattopinnan ja kahden seinän kuvat (tasakatot näytetään bitumikatteen harmaina, app.js): suurimman seinän ja suurimman sen vastakkaiselta sivulta, koska auringon
# puoleinen seinä on viistokuvissa usein ylivalottunut (esim. Otakaari 1:n punatiili näkyy
# itäseinällä vaaleanpunaisena ja varjoisalla länsiseinällä tiilenruskeana). Kuvassa näkyy pinnan
# ympäristöäkin, joten väri lasketaan vain pinnan alueelta (tekstuurikoordinaatit), ja siitä jätetään
# pois kasvillisuus ja varjojen tummimmat kohdat (color_pixels).
APP = "{http://www.opengis.net/citygml/appearance/2.0}"
COLOR_PARALLEL = 16  # samanaikaista kuvahakua
COLOR_SAMPLE = 48  # px: pinnan alue tallennetaan välimuistiin enintään tämän kokoisena
COLOR_BIN = 16  # yleisimmän värin väriruudun leveys (0–255)
COLOR_WARM = 0.3  # seinä on lämmin (tiili, punamulta, rappaus), jos tätä suurempi osa on lämmintä
COLOR_WARM_BOOST = 2.0  # lämpimän seinän kylläisyyden kerroin: viistokuvissa värit ovat haaleita
COLOR_ROOF_SHADE = 0.75  # katon värin kerroin: ilmakuvissa katot ovat todellista vaaleampia (#999 → #777)


def color_surfaces(path):
    """Ruudun LOD2-rakennuksilta värinäytteiksi valitut pinnat: tunnus → [(laji, kuvan osoite,
    tekstuurikoordinaatit [(u, v)])], laji 0 katto ja 1 seinä. Katoista mukana ovat vain kaltevat."""
    out = {}
    for _, el in ET.iterparse(path):
        if el.tag != BLDG + "Building":
            continue
        tunnus = {a.get("name"): a.findtext(GEN + "value") for a in el.iter(GEN + "stringAttribute")}.get("rakennustunnus")
        if tunnus and tunnus not in out:
            textures = {}
            for tex in el.iter(APP + "ParameterizedTexture"):
                for target in tex.iter(APP + "target"):
                    uv = [float(v) for v in (target.findtext(f"{APP}TexCoordList/{APP}textureCoordinates") or "").split()]
                    if target.get("uri") and len(uv) >= 6:
                        textures[target.get("uri").lstrip("#")] = (tex.findtext(APP + "imageURI"), list(zip(uv[::2], uv[1::2])))
            found = {0: [], 1: []}  # laji → [(ala, vaakanormaali, kuva, uv)]
            for kind, name in ((0, "RoofSurface"), (1, "WallSurface")):
                for surface in el.iter(BLDG + name):
                    for poly in surface.iter(GML + "Polygon"):
                        tex, ring = textures.get(poly.get(GML + "id")), poly.find(f"{GML}exterior/{GML}LinearRing")
                        pts = read_positions_3d(ring) if tex and ring is not None else []
                        if len(pts) < 3:
                            continue
                        k = 1 / math.cosh(pts[0][1] / R)  # Web Mercatorin metrit maaston metreiksi (kaltevuus)
                        nx, ny, nz = newell([(x * k, y * k, z) for x, y, z in pts])
                        size, h = math.sqrt(nx * nx + ny * ny + nz * nz), math.hypot(nx, ny)
                        if size and (kind or abs(nz) < ROOF_FLAT_NZ * size):
                            found[kind].append((size, (nx / h, ny / h) if h else (0.0, 0.0), *tex))
            picked = []
            if found[0]:  # kaltevista katoista suurin, etelään päin oleva painotettuna (ortokuvassa valossa)
                roof = max(found[0], key=lambda f: f[0] * (1 + max(0.0, -f[1][1])))
                picked.append((0, *roof[2:]))
            if found[1]:
                walls = sorted(found[1], key=lambda f: -f[0])
                (ax, ay) = walls[0][1]
                back = next((w for w in walls[1:] if w[1][0] * ax + w[1][1] * ay < -0.5), None)
                picked += [(1, *w[2:]) for w in (walls[0], back) if w]
            if picked:
                out[tunnus] = picked
        el.clear()
    return out


def texture_sample(uri, uv):
    """Pinnan alue tekstuurikuvasta välimuistiin PNG-kuvana (läpinäkyvä pinnan ulkopuolella),
    enintään COLOR_SAMPLE px kokoisena. Palauttaa polun tai None, jos kuvaa ei ole."""
    from PIL import Image, ImageDraw
    dest = os.path.join(CACHE, "rakennusvarit", uri.rsplit("/", 1)[-1].rsplit(".", 1)[0] + ".png")
    if os.path.exists(dest):
        return dest if os.path.getsize(dest) else None
    data = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(uri, headers={"User-Agent": UA}), timeout=60) as r:
                data = r.read()
            break
        except urllib.error.HTTPError as e:
            if e.code == 404:
                open(dest, "wb").close()  # kuvaa ei ole: ei haeta uudelleen
                return None
            time.sleep(5 * (attempt + 1))
        except Exception:  # verkkovirhe: yritä uudelleen (seuraavalla ajolla, jos ei nytkään)
            time.sleep(5 * (attempt + 1))
    if data is None:
        return None
    try:
        im = Image.open(io.BytesIO(data)).convert("RGB")
    except Exception:
        open(dest, "wb").close()
        return None
    # Tekstuurikoordinaattien origo on kuvan vasen alakulma.
    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).polygon([(u * im.width, (1 - v) * im.height) for u, v in uv], fill=255)
    box = mask.getbbox()
    if not box:
        open(dest, "wb").close()
        return None
    im = im.crop(box)
    im.putalpha(mask.crop(box))
    k = COLOR_SAMPLE / max(im.size)
    if k < 1:
        im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.NEAREST)
    im.save(dest + ".part", "PNG")
    os.replace(dest + ".part", dest)
    return dest


def color_pixels(paths, kind):
    """Näytekuvien (texture_sample) pinnan pikselit (n × 3) ilman kasvillisuutta (kellanvihreä tai
    tumma vihreä; kuparikatto jää) ja mustimpia varjoja. Kokonaan vihreä katto (esim. maalattu
    pelti) jää, puiden peittämästä seinästä ei jää mitään."""
    import numpy as np
    from PIL import Image
    px = [np.asarray(Image.open(p).convert("RGBA")).reshape(-1, 4) for p in paths]
    if not px:
        return np.zeros((0, 3))
    rgb = np.concatenate(px)
    rgb = rgb[rgb[:, 3] > 127, :3].astype(float)
    r, g, b = rgb.T
    lum = rgb @ np.array([0.299, 0.587, 0.114])
    keep = ~((g >= r) & (g >= b) & (2 * g - r - b > 10) & ((r > b) | (lum < 90))) & (lum > 20)
    return rgb[keep] if keep.sum() >= 20 or kind == 1 else rgb


def dominant_color(rgb):
    """Yleisin väri: tiheimmän kohdan (väriruutu naapureineen) pikselien mediaani. Tiiliseinässä se
    on tiili, vaikka ikkunat olisivat vaaleampia ja varjot tummempia."""
    import numpy as np
    n = 256 // COLOR_BIN
    q = (rgb // COLOR_BIN).astype(int)
    hist = np.zeros((n, n, n))
    np.add.at(hist, (q[:, 0], q[:, 1], q[:, 2]), 1)
    pad = np.pad(hist, 1)
    density = sum(pad[1 + i:1 + i + n, 1 + j:1 + j + n, 1 + k:1 + k + n] for i in (-1, 0, 1) for j in (-1, 0, 1) for k in (-1, 0, 1))
    best = np.array(np.unravel_index(np.argmax(density), density.shape))
    return np.median(rgb[np.all(np.abs(q - best) <= 1, axis=1)], axis=0)


def color_hex(c):
    """Väri "#rgb"-muodossa. Pyöristys 16 tasoon kanavaa kohden (4 096 sävyä): samat arvot toistuvat
    tiilissä ja pakkautuvat, joten rakennustiilet kasvavat värien takia noin 10 % eikä 35 %."""
    return None if c is None else "#" + "".join("%x" % round(min(255, max(0, v)) / 17) for v in c)


def roof_color(paths):
    rgb = color_pixels(paths, 0)
    return color_hex(dominant_color(rgb) * COLOR_ROOF_SHADE) if len(rgb) >= 20 else None


def wall_color(paths):
    """Seinien väri. Lämpimän seinän (tiili, punamulta, rappaus) sävy ja kylläisyys otetaan
    värikkäimmältä seinältä (varjossa väri näkyy, auringossa se haalistuu) ja kirkkaus valoisimmalta.
    Viistokuvissa värit ovat haaleita (Otakaari 1:n punatiili näkyy auringossa vaalean
    harmaanruskeana), joten kylläisyys kerrotaan COLOR_WARM_BOOSTilla ja punaista tai ruskeaa
    väriä tummennetaan, koska tiili on kuvaa tummempi (keltainen jää vaaleaksi). Neutraali seinä (valkoinen, harmaa betoni) saa
    valoisimman seinän yleisimmän värin."""
    import colorsys
    import numpy as np
    warm, plain = [], []
    for p in paths:
        rgb = color_pixels([p], 1)
        if len(rgb) < 20:
            continue  # puiden takana
        r, g, b = rgb.T
        hot = (r - b > 12) & (r >= g)
        if hot.mean() >= COLOR_WARM:
            warm.append(colorsys.rgb_to_hsv(*(np.median(rgb[hot], axis=0) / 255)))
        plain.append(dominant_color(rgb))
    if warm:
        h, s, _ = max(warm, key=lambda c: c[1])
        s = min(1.0, s * COLOR_WARM_BOOST)
        v = max(c[2] for c in warm) * (1 - 0.5 * s if h < 0.1 else 1)  # sävy alle 36°
        return color_hex(np.array(colorsys.hsv_to_rgb(h, s, v)) * 255)
    return color_hex(max(plain, key=lambda c: c.sum())) if plain else None


def build_building_colors():
    """Rakennusten seinien ja kattojen värit (ominaisuudet seina ja katto) rakennusaineistoon,
    kattotiiliin (color_roof_tiles) ja välimuistiin maamerkkejä varten (build_landmarks). 3D-malli
    on välimuistissa kattojen jäljiltä (build_roofs), ja pintojen näytteet jäävät välimuistiin, joten
    vain ensimmäinen ajo hakee kuvia (noin 170 000, pari tuntia)."""
    log("rakennusten värit (3D-mallin valokuvatekstuurit)")
    path = os.path.join(OUT, "rakennukset.geojson")
    with open(path, encoding="utf-8") as fh:
        feats = json.load(fh)["features"]
    wanted = {str(f["properties"]["tunnus"]) for f in feats if f["properties"].get("tunnus")}
    folder = os.path.join(CACHE, "lod2_ruudut")
    cells = sorted(os.path.join(folder, n) for n in os.listdir(folder) if n.endswith(".xml"))
    surfaces = {}
    with cf.ProcessPoolExecutor() as ex:
        for found in ex.map(color_surfaces, cells, chunksize=4):
            for tunnus, picked in found.items():
                if tunnus in wanted:
                    surfaces.setdefault(tunnus, picked)  # ruutujen rajalla olevat rakennukset tulevat kahdesti
    os.makedirs(os.path.join(CACHE, "rakennusvarit"), exist_ok=True)
    jobs = [(tunnus, kind, uri, uv) for tunnus, picked in surfaces.items() for kind, uri, uv in picked]
    textures = {}
    for _, _, uri, uv in jobs:
        textures.setdefault(uri, uv)  # sama kuva voi olla usean pinnan tekstuuri (esim. osiin jaettu seinä)
    log(f"  {len(surfaces)} rakennusta, {len(jobs)} pintaa, {len(textures)} kuvaa")
    fetched = {}
    with cf.ThreadPoolExecutor(max_workers=COLOR_PARALLEL) as ex:
        for i, (uri, sample) in enumerate(zip(textures, ex.map(lambda item: texture_sample(*item), textures.items())), 1):
            fetched[uri] = sample
            if i % 10000 == 0:
                log(f"  {i}/{len(textures)} kuvaa")
    samples = collections.defaultdict(lambda: ([], []))
    for tunnus, kind, uri, _ in jobs:
        if fetched[uri]:
            samples[tunnus][kind].append(fetched[uri])
    colors = {}
    for tunnus, (roofs, walls) in samples.items():
        c = [wall_color(walls), roof_color(roofs)]
        if any(c):
            colors[tunnus] = c
    with open(os.path.join(CACHE, "rakennusvarit.json"), "w", encoding="utf-8") as fh:
        json.dump(colors, fh)
    for f in feats:
        p = f["properties"]
        wall, roof = colors.get(str(p.get("tunnus")), (None, None))
        if "raystas" not in p:
            roof = None  # piirretään tasakattona (bitumikatteen harmaa, app.js)
        for key, value in (("seina", wall), ("katto", roof)):
            p.pop(key, None)
            if value:
                p[key] = value
    log(f"  värit {len(colors)} rakennukselle: seinä {sum(1 for c in colors.values() if c[0])}, "
        f"katto {sum(1 for c in colors.values() if c[1])}, kattoväri käytössä {sum(1 for f in feats if 'katto' in f['properties'])} osalla")
    color_roof_tiles(colors)
    make_building_tiles(write_geojson("rakennukset", feats))


def color_roof_tiles(colors):
    """Kattotiilten rakennuksiin seinän ja katon väri (KAT2): kolme tavua kumpikin kärkipisteiden ja
    kolmioiden määrien perään, musta = ei tiedossa (write_roof_tiles tekee KAT1-tiilet)."""
    rgb = lambda c: bytes(int(ch, 16) * 17 for ch in c[1:]) if c else b"\0\0\0"  # "#rgb"
    for folder, _, names in os.walk(os.path.join(TILES, "katot", str(ROOF_TILE_ZOOM))):
        for name in names:
            path = os.path.join(folder, name)
            with open(path, "rb") as fh:
                buf = gzip.decompress(fh.read())
            extra = 6 if buf[:4] == b"KAT2" else 0
            out, o = bytearray(b"KAT2") + buf[4:8], 8
            for _ in range(struct.unpack_from("<I", buf, 4)[0]):
                head = o + 1 + buf[o] + 21
                wall, roof = colors.get(buf[o + 1:o + 1 + buf[o]].decode("utf-8"), (None, None))
                nv, n_roof, n_wall = struct.unpack_from("<HHH", buf, head - 6)
                body = 6 * nv + 6 * (n_roof + n_wall)
                out += buf[o:head] + rgb(wall) + rgb(roof) + buf[head + extra:head + extra + body]
                o = head + extra + body
            with open(path, "wb") as fh:
                fh.write(gzip.compress(bytes(out), 9, mtime=0))


# ---------------------------------------------------------------- maamerkit

# Tunnetut rakennukset, jotka piirretään kokonaan 3D-mallin (LOD2) pinnoista muiden rakennusten
# väreillä (public/landmarks.js). Tunnukset vastaavat layers.js:n LANDMARKS-määrittelyjä, joissa
# rakennukset piilotetaan 3D-rakennuksista; ensimmäisen rakennuksen keskipiste on mallin origo, ja
# sen luokka, valmistumisvuosi ja korkeus määräävät värin.
LANDMARK_BUILDINGS = {
    "dipoli": ["101562558J"],
    "haltia": ["1013191301", "1035754429"],
    "keilaniemen_torni": ["101572454S", "101572455T"],
    "tapiolan_kirkko": ["1008940880"],
}


def build_landmarks():
    """Maamerkkien mallit: public/data/maamerkit/<id>.json = { lon, lat, korkeus (mallin huippu),
    luokka, vuosi, rakennuskorkeus (LOD0), seina ja katto (värit, build_building_colors), pinnat:
    [[laji (0 katto, 1 seinä), [x, y, z, ...] dm, [kolmiot]], ...] }. Kärkipisteet ovat desimetreinä
    origosta (x itään, y pohjoiseen) ja alimmasta maanpinnasta."""
    log("maamerkit (LOD2-pinnat)")
    colors = {}
    if os.path.exists(os.path.join(CACHE, "rakennusvarit.json")):
        with open(os.path.join(CACHE, "rakennusvarit.json"), encoding="utf-8") as fh:
            colors = json.load(fh)
    with open(os.path.join(OUT, "rakennukset.geojson"), encoding="utf-8") as fh:
        targets = roof_targets(json.load(fh)["features"])
    folder = os.path.join(PUBLIC_DATA, "maamerkit")
    os.makedirs(folder, exist_ok=True)
    for lid, ids in LANDMARK_BUILDINGS.items():
        origin = targets[ids[0]]
        found = {}
        for t in ids:
            cell = f"{int(targets[t]['mx'] // ROOF_CELL)}_{int(targets[t]['my'] // ROOF_CELL)}.xml"
            for _, el in ET.iterparse(os.path.join(CACHE, "lod2_ruudut", cell)):
                if el.tag != BLDG + "Building":
                    continue
                if t not in found and {a.get("name"): a.findtext(GEN + "value") for a in el.iter(GEN + "stringAttribute")}.get("rakennustunnus") == t:
                    found[t] = landmark_surfaces(el, origin)
                el.clear()
        surfaces = [s for t in ids for s in found.get(t, [])]
        ground = min(z for kind, pts in surfaces if kind == 1 for _, _, z in pts)
        pinnat = []
        for kind, pts in surfaces:
            tris = triangulate_index(pts)
            if tris:
                pinnat.append([kind, [v for x, y, z in pts for v in (round(x * 10), round(y * 10), round((z - ground) * 10))],
                               [i for tri in tris for i in tri]])
        top = max(z for _, pts in surfaces for _, _, z in pts) - ground
        path = os.path.join(folder, lid + ".json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"lahde": "Espoon 3D-kaupunkimalli (LOD2), Espoon kaupunki",
                       "lon": round(origin["lon"], 7), "lat": round(origin["lat"], 7), "korkeus": round(top, 1),
                       "luokka": origin["luokka"], "vuosi": origin["vuosi"], "rakennuskorkeus": origin["korkeus"],
                       **dict(zip(("seina", "katto"), colors.get(ids[0], ()))), "pinnat": pinnat}, fh, ensure_ascii=False, separators=(",", ":"))
        log(f"  → maamerkit/{lid}.json: {len(found)}/{len(ids)} rakennusta, {len(pinnat)} pintaa, "
            f"korkeus {top:.1f} m, {os.path.getsize(path) / 1e3:.0f} kt")


def landmark_surfaces(el, origin):
    """Rakennuksen katto- ja seinäpinnat: [(laji, pisteet metreinä origosta)]."""
    k = math.cos(math.radians(origin["lat"]))
    out = []
    for kind, name in ((0, "RoofSurface"), (1, "WallSurface")):
        for points in surface_rings(el, name, origin):
            local = [(x, y, z) for x, y, z in points]
            if kind == 0 and newell(local)[2] < 0:  # katto aina ylöspäin
                local = local[::-1]
            out.append((kind, local))
    return out


def build_population():
    log("vaesto (HSY väestötietoruudukko 2025, 250 m)")
    params = {
        "service": "WFS", "version": "2.0.0", "request": "GetFeature",
        "typeNames": "asuminen_ja_maankaytto:Vaestotietoruudukko_2025",
        "outputFormat": "application/json", "srsName": "EPSG:4326",
        "bbox": ",".join(map(str, (ESPOO_LONLAT[1], ESPOO_LONLAT[0], ESPOO_LONLAT[3], ESPOO_LONLAT[2]))) + ",urn:ogc:def:crs:EPSG::4326",
    }
    raw = http_get(HSY_WFS, params, os.path.join(CACHE, "vaesto.json"))
    with open(raw, encoding="utf-8") as fh:
        data = json.load(fh)
    espoo = espoo_polygons()
    feats = []
    for f in data["features"]:
        ring = f["geometry"]["coordinates"][0]
        cx = sum(p[0] for p in ring[:-1]) / (len(ring) - 1)
        cy = sum(p[1] for p in ring[:-1]) / (len(ring) - 1)
        if espoo and not any(point_in_polygon(cx, cy, poly) for poly in espoo):
            continue  # ruudun keskipiste naapurikunnassa
        p = f["properties"]
        ages = {k: v for k, v in p.items() if k.startswith("ika") and v != 99}  # 99 = suojattu pieni luku
        f["properties"] = {"asukkaita": p.get("asukkaita"), "asumisvaljyys": p.get("asvaljyys"), **ages}
        feats.append(f)
    return write_geojson("vaesto", feats)


def build_boundary():
    """Espoon ja Kauniaisen rajat, joiden avulla kartalle otetaan vain Espoon alueella
    kulkevat joukkoliikenteen ajoneuvot. Kauniainen on mukana, koska se on Espoon sisällä."""
    log("raja (Tilastokeskus, kunnat 1:1 000 000)")
    params = {
        "service": "WFS", "version": "2.0.0", "request": "GetFeature",
        "typeName": "tilastointialueet:kunta1000k", "outputFormat": "application/json",
        "srsName": "EPSG:4326", "CQL_FILTER": "nimi IN ('Espoo','Kauniainen')",
    }
    raw = http_get(STATFI_WFS, params, os.path.join(CACHE, "kuntarajat.json"))
    with open(raw, encoding="utf-8") as fh:
        data = json.load(fh)
    feats = []
    for f in data["features"]:
        g = f["geometry"]
        polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
        coords = [[[[round(x, 5), round(y, 5)] for x, y in ring] for ring in poly] for poly in polys]
        feats.append({"type": "Feature", "properties": {"nimi": f["properties"]["nimi"]},
                      "geometry": {"type": "MultiPolygon", "coordinates": coords}})
    write_geojson("espoo_raja", feats, PUBLIC_DATA)


# HSY:n seutukartan kuntarajat: tarkat maarajat, ja vesialueet kuuluvat kuntaan.
HSY_MUNICIPALITIES = {
    "service": "WFS", "version": "2.0.0", "request": "GetFeature", "outputFormat": "application/json",
    "typeNames": "taustakartat_ja_aluejaot:seutukartta_kunta_2021", "srsName": "EPSG:4326",
}


def build_kuntarajat():
    """Espoon ja Kauniaisen rajat kartalle: Kauniaisen alue (tummennus) ja rajaviivat. Tilastokeskuksen
    1:1 000 000 -raja on karkea (Kauniaisessa 11 pistettä), joten rajat otetaan HSY:n seutukartasta,
    joka osuu Espoon kaupunginosarajoihin muutaman metrin tarkkuudella. Espoon viivana on vain
    ulkoreuna, koska sen reikä on Kauniaisen raja (sama viiva kahdesti sotkisi katkoviivan)."""
    log("Espoon ja Kauniaisen rajat (HSY:n seutukartan kuntarajat)")
    raw = http_get(HSY_WFS, HSY_MUNICIPALITIES, os.path.join(CACHE, "hsy_kunnat.json"))
    with open(raw, encoding="utf-8") as fh:
        kunnat = {f["properties"].get("nimi"): f for f in json.load(fh)["features"]}
    coords = lambda nimi: [[[[round(x, 6), round(y, 6)] for x, y in ring] for ring in poly]
                           for poly in geom_polygons(kunnat[nimi]["geometry"])]
    kauniainen = coords("Kauniainen")
    feats = [
        {"type": "Feature", "properties": {"nimi": "Kauniainen"}, "geometry": {"type": "MultiPolygon", "coordinates": kauniainen}},
        {"type": "Feature", "properties": {"raja": "Espoo"},
         "geometry": {"type": "MultiLineString", "coordinates": [poly[0] for poly in coords("Espoo")]}},
        {"type": "Feature", "properties": {"raja": "Kauniainen"},
         "geometry": {"type": "MultiLineString", "coordinates": [poly[0] for poly in kauniainen]}},
    ]
    write_geojson("kuntarajat", feats, PUBLIC_DATA)


def build_bridges():
    """Siltojen reunaviivat korkeuksineen ja korkeusmallin tiilet, joissa sillat on nostettu kannen
    tasolle (build_dem). Selain ohjaa reunaviivojen avulla ajoneuvot kannelle tai sen alle."""
    log(f"sillat ({BRIDGE_TYPE})")
    lines = {}
    for path in fetch_tiled(BRIDGE_TYPE, "sillat"):
        for _, el in ET.iterparse(path):
            if local(el.tag) != "Silta":
                continue
            fid = el.get(GML + "id")  # sama silta voi tulla useasta ruudusta
            for ls in el.iter(GML + "LineString"):
                pts = read_positions_3d(ls)
                if len(pts) >= 2 and any(z for _, _, z in pts):  # korkeus 0 = korkeus puuttuu
                    lines.setdefault(fid, []).append(
                        [v for x, y, z in pts for v in (*merc_to_lonlat(x, y), round(z, 2))])
            el.clear()
    viivat = [line for group in lines.values() for line in group]
    for line in viivat:
        line[:] = [round(v, 6) for v in line]
    kannet = bridge_decks(viivat)
    edges, ways = bridge_road_edges(viivat), bridge_osm_ways(viivat)
    kaistat = bridge_strips(viivat, edges, [(a, b) for _, pts in ways for a, b in zip(pts, pts[1:])])
    raiteet = rail_strips()
    tiet, tiealat, reunat = road_cuts(viivat, edges, ways)
    log(f"  {len(viivat)} reunaviivaa, {len(kannet)} kantta, {len(kaistat)} ajoväylän kaistaletta, {len(raiteet)} raidetta, "
        f"{len(tiet)} korjattavaa tienpintaa")
    # Pelillisen maaston sillat: OSM:n siltojen kohdalla olevat kannet ja siltojen jatkeet niiden matkalle.
    osm = landcover_osm()[0]
    decks = dem_decks(kannet, kaistat, raiteet, tiet, tiealat, bridge_footprints(osm))
    mark_bridge_pieces(decks)
    jatkeet = bridge_extensions(decks, osm)
    osm = split_bridge_ways(osm, jatkeet)
    decks = dem_decks(kannet, kaistat, raiteet, tiet, tiealat, bridge_footprints(osm), road_footprints(osm, decks, edges))
    mark_bridge_pieces(decks)
    korkeus, korkeus_peli, korkeus_peli_alkup = build_dem(decks, reunat)
    path = os.path.join(PUBLIC_DATA, "sillat.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"lahde": "Espoon kantakartta (kanta:Silta, Liikennevayla, Kevyenliikenteenvayla, Raide), tiet © OpenStreetMap",
                   "viivat": viivat, "korkeus": korkeus, "korkeus_peli": korkeus_peli, "korkeus_peli_alkup": korkeus_peli_alkup,
                   "jatkeet": jatkeet}, fh, separators=(",", ":"))
    log(f"  → sillat.json: {os.path.getsize(path) / 1e6:.2f} Mt")
    # Maastoeditorin korjaukset (erotukset, korjaukset/maasto) leivotaan uusien pohjatiilten päälle.
    import maastokorjaus
    maastokorjaus.migrate(log=log)
    if maastokorjaus.delta_tiles():
        maastokorjaus.bake_all(log=log)


def bridge_decks(viivat):
    """Kansialueet reunaviivapareista. Aineistossa ei kerrota, mitkä viivat ovat saman kannen
    reunoja, joten kannen reunoiksi tulkitaan kaksi samansuuntaista, samalla korkeudella
    olevaa viivaa 3–40 metrin päässä toisistaan. Kullekin viivalle otetaan lähin pari
    kummaltakin puolelta. Korkeusmalli nostetaan kannen tasolle vain siellä, missä maasto on
    kantta alempana (build_dem), joten tasaisella maalla väärä pari ei muuta mitään."""
    lon0, lat0, kx, ky = 24.7, 60.2, 55462.0, 111415.0
    edges = []
    for line in viivat:
        pts = [((line[i] - lon0) * kx, (line[i + 1] - lat0) * ky, line[i + 2]) for i in range(0, len(line), 3)]
        (x0, y0, _), (x1, y1, _) = pts[0], pts[-1]
        length = math.hypot(x1 - x0, y1 - y0)
        if length < 6:  # tukipilarit ja muut suljetut tai lyhyet viivat
            continue
        edges.append({"line": line, "pts": pts, "x0": x0, "y0": y0, "ux": (x1 - x0) / length, "uy": (y1 - y0) / length,
                      "len": length, "z": sum(p[2] for p in pts) / len(pts),
                      "mx": sum(p[0] for p in pts) / len(pts), "my": sum(p[1] for p in pts) / len(pts)})
    grid = collections.defaultdict(list)
    for i, e in enumerate(edges):
        grid[(int(e["mx"] // 100), int(e["my"] // 100))].append(i)
    pairs = set()
    for i, a in enumerate(edges):
        best = {}
        cx, cy = int(a["mx"] // 100), int(a["my"] // 100)
        for j in (j for gx in range(cx - 2, cx + 3) for gy in range(cy - 2, cy + 3) for j in grid[(gx, gy)]):
            b = edges[j]
            if j == i or abs(a["ux"] * b["ux"] + a["uy"] * b["uy"]) < 0.966 or abs(a["z"] - b["z"]) > 1.5:  # 15°
                continue
            across = [(x - a["x0"]) * -a["uy"] + (y - a["y0"]) * a["ux"] for x, y, _ in b["pts"]]
            along = [(x - a["x0"]) * a["ux"] + (y - a["y0"]) * a["uy"] for x, y, _ in b["pts"]]
            t = sum(across) / len(across)
            overlap = min(a["len"], max(along)) - max(0.0, min(along))
            if not 3 <= abs(t) <= 40 or max(across) - min(across) > 8 or overlap < 0.5 * min(a["len"], b["len"]):
                continue
            side = t > 0
            if side not in best or abs(t) < best[side][0]:
                best[side] = (abs(t), j)
        for _, j in best.values():
            pairs.add((min(i, j), max(i, j)))
    decks = []
    for i, j in sorted(pairs):
        a, b = edges[i]["line"], edges[j]["line"]
        if edges[i]["ux"] * edges[j]["ux"] + edges[i]["uy"] * edges[j]["uy"] < 0:  # sama kulkusuunta
            b = [v for k in range(len(b) - 3, -1, -3) for v in b[k:k + 3]]
        decks.append([a, b])
    return decks


def bridge_cells(viivat):
    """Siltojen ympäristö Web Mercator -ruuduittain: ruudun siltaviivojen rajaus laajennettuna,
    jotta mukaan tulevat kaistaleiden kaikki reunat."""
    pad = 2 * (BRIDGE_ZONE + STRIP_REACH)  # Web Mercatorin yksikkö on 60. leveyspiirillä noin puoli metriä
    cells = {}
    for line in viivat:
        for i in range(0, len(line), 3):
            x, y = lonlat_to_merc(line[i], line[i + 1])
            c = cells.setdefault((int(x // BRIDGE_CELL), int(y // BRIDGE_CELL)), [x, y, x, y])
            c[:] = [min(c[0], x), min(c[1], y), max(c[2], x), max(c[3], y)]
    return {k: (b[0] - pad, b[1] - pad, b[2] + pad, b[3] + pad) for k, b in cells.items()}


def bridge_road_edges(viivat):
    """Ajoväylien ja kevyen liikenteen väylien reunaviivat siltojen ympäriltä paikallisina metreinä
    [(x, y, z), ...]."""
    cells = bridge_cells(viivat)
    os.makedirs(os.path.join(CACHE, "sillat_tiet"), exist_ok=True)

    def fetch(job):
        type_name, (cx, cy), bbox = job
        dest = os.path.join(CACHE, "sillat_tiet", f"{type_name.split(':')[1]}_{cx}_{cy}.xml")
        return http_get(ESPOO_WFS, espoo_params(type_name, bbox_filter(*bbox)), dest, timeout=600)

    jobs = [(t, k, b) for t in BRIDGE_ROAD_TYPES for k, b in sorted(cells.items())]
    edges, seen = [], set()
    with cf.ThreadPoolExecutor(max_workers=3) as ex:
        for n, path in enumerate(ex.map(fetch, jobs), 1):
            if n % 100 == 0 or n == len(jobs):
                log(f"  ajoväylien reunat: ladattu {n}/{len(jobs)} ruutua")
            for _, el in ET.iterparse(path):
                if local(el.tag) not in ("Liikennevayla", "Kevyenliikenteenvayla"):
                    continue
                if el.get(GML + "id") not in seen:  # sama viiva voi tulla useasta ruudusta
                    seen.add(el.get(GML + "id"))
                    for ls in el.iter(GML + "LineString"):
                        pts = [(*stream_xy(*merc_to_lonlat(x, y)), z) for x, y, z in read_positions_3d(ls) if z]
                        if len(pts) >= 2:
                            edges.append(pts)
                el.clear()
    return edges


def bridge_osm_ways(viivat):
    """OpenStreetMapin tiet, väylät ja raiteet (esim. raitiotiesillat) siltojen ympäriltä:
    [(tagit, [(x, y), ...])] paikallisina metreinä."""
    boxes = []
    for x0, y0, x1, y1 in bridge_cells(viivat).values():
        (w, s), (e, n) = merc_to_lonlat(x0, y0), merc_to_lonlat(x1, y1)
        bbox = f"({s:.5f},{w:.5f},{n:.5f},{e:.5f});"
        boxes.append('way["highway"]' + bbox + 'way["railway"~"^(rail|tram|light_rail|subway|narrow_gauge)$"]' + bbox)
    query = "[out:json][timeout:300];(" + "".join(boxes) + ");out geom;"
    with open(overpass_post(query, os.path.join(CACHE, "sillat_vaylat.json")), encoding="utf-8") as fh:
        ways = [el for el in json.load(fh)["elements"] if el["type"] == "way"]
    return [(w.get("tags", {}), [stream_xy(g["lon"], g["lat"]) for g in w["geometry"]]) for w in ways]


def bridge_strips(viivat, edges, osm):
    """Kansialueita täydentävät kaistaleet. Siltojen lähellä (BRIDGE_ZONE) kunkin reunaviivan
    näytteelle haetaan lähin samansuuntainen viiva kummaltakin puolelta (3–STRIP_REACH m). Jos se
    on samalla korkeudella (STRIP_DZ), niiden väli on ajoratapintaa; muuten (esim. alla kulkevan
    tien reuna) kaistaletta ei tule. Kaistaleen keskellä tai reunalla on oltava samansuuntainen
    OSM:n tie tai raide, jottei kahden eri tien välistä luiskaa tai rinnakkaisten siltojen väliä täytetä;
    siltaviivan ja ajoradan reunan välinen kapea kaista (STRIP_EDGE) kelpaa ilmankin.
    Mukaan otetaan vain kannen tasolla olevat kaistaleet (siltaviiva samalla korkeudella enintään
    STRIP_DECK metrin päässä); muut, kuten sillan alittavat tiet, eivät nostaisi mitään. Tasaisella
    maalla kaistaleet eivät muuta mitään, sillä maastoa nostetaan vain siellä, missä se on
    kaistaletta selvästi alempana (build_dem). Palauttaa kannet kuten bridge_decks."""
    bridge = [[(*stream_xy(l[i], l[i + 1]), l[i + 2]) for i in range(0, len(l), 3)] for l in viivat]
    zone, deck_pts = set(), collections.defaultdict(list)
    for line in bridge:
        for a, b in zip(line, line[1:]):
            n = max(1, int(math.hypot(b[0] - a[0], b[1] - a[1]) // 5))
            for k in range(n + 1):
                x, y, z = (a[c] + (b[c] - a[c]) * k / n for c in range(3))
                deck_pts[(int(x // 20), int(y // 20))].append((x, y, z))
                zone.update((i, j) for i in range(int((x - BRIDGE_ZONE) // 10), int((x + BRIDGE_ZONE) // 10) + 1)
                            for j in range(int((y - BRIDGE_ZONE) // 10), int((y + BRIDGE_ZONE) // 10) + 1))

    def deck_level(x, y, z):
        r = STRIP_DECK
        return any(abs(qz - z) <= STRIP_DZ and (qx - x) ** 2 + (qy - y) ** 2 <= r * r
                   for i in range(int((x - r) // 20), int((x + r) // 20) + 1)
                   for j in range(int((y - r) // 20), int((y + r) // 20) + 1) for qx, qy, qz in deck_pts.get((i, j), ()))
    return edge_strips(bridge + edges, len(bridge), osm, zone, lambda run: any(deck_level(*s[:3]) for s, _ in run))


def edge_strips(lines, nb, osm, zone, accept, dz=STRIP_DZ):
    """Kaistaleet samalla korkeudella olevien samansuuntaisten reunaviivojen väleistä (ks. bridge_strips).
    lines: viivat [(x, y, z), ...] paikallisina metreinä, joista nb ensimmäistä ovat siltaviivoja; osm:
    OSM:n tiet janoina; zone: 10 metrin ruudut, joilla näytteitä otetaan; accept(run): otetaanko
    yhtenäinen kaistale (näytteet ja niiden parit) mukaan; dz: reunojen korkeusero enintään.
    Palauttaa kannet kuten bridge_decks."""
    grid, roads = collections.defaultdict(list), collections.defaultdict(list)
    for li, line in enumerate(lines):
        for si, (a, b) in enumerate(zip(line, line[1:])):
            ends = (si == 0, si == len(line) - 2)  # viivan alku- ja loppupää
            for i in range(int(min(a[0], b[0]) // 20), int(max(a[0], b[0]) // 20) + 1):
                for j in range(int(min(a[1], b[1]) // 20), int(max(a[1], b[1]) // 20) + 1):
                    grid[(i, j)].append((li, a, b, ends))
    for a, b in osm:
        for i in range(int(min(a[0], b[0]) // 20), int(max(a[0], b[0]) // 20) + 1):
            for j in range(int(min(a[1], b[1]) // 20), int(max(a[1], b[1]) // 20) + 1):
                roads[(i, j)].append((a, b))

    def nearest(x, y, a, b):
        dx, dy = b[0] - a[0], b[1] - a[1]
        l2 = dx * dx + dy * dy
        t = max(0.0, min(1.0, ((x - a[0]) * dx + (y - a[1]) * dy) / l2)) if l2 else 0.0
        return a[0] + t * dx, a[1] + t * dy, t, dx, dy, math.sqrt(l2)

    def road_inside(x, y, ux, uy, width):
        """Kulkeeko kaistaleen kohdalla samansuuntainen OSM:n tie (keskeltä enintään puolet leveydestä + 1 m)?"""
        r = width / 2 + 1
        for i in range(int((x - r) // 20), int((x + r) // 20) + 1):
            for j in range(int((y - r) // 20), int((y + r) // 20) + 1):
                for a, b in roads.get((i, j), ()):
                    px, py, _, dx, dy, ln = nearest(x, y, a, b)
                    if ln and math.hypot(px - x, py - y) <= r and abs(dx * ux + dy * uy) >= 0.85 * ln:
                        return True
        return False

    to_ll = lambda p: [round(p[0] / 55462.0 + 24.7, 6), round(p[1] / 111415.0 + 60.2, 6), round(p[2], 1)]
    strips = []
    for li, line in enumerate(lines):
        samples = []
        for a, b in zip(line, line[1:]):
            ln = math.hypot(b[0] - a[0], b[1] - a[1])
            if not ln:
                continue
            n = max(1, math.ceil(ln / STRIP_STEP))
            for k in range(n):
                x, y = a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n
                ok = (int(x // 10), int(y // 10)) in zone
                samples.append((x, y, a[2] + (b[2] - a[2]) * k / n, (b[0] - a[0]) / ln, (b[1] - a[1]) / ln) if ok else None)
        matches = []
        for s in samples:
            best = {}
            if s:
                x, y, z, ux, uy = s
                near = {}
                for i in range(int((x - STRIP_REACH) // 20), int((x + STRIP_REACH) // 20) + 1):
                    for j in range(int((y - STRIP_REACH) // 20), int((y + STRIP_REACH) // 20) + 1):
                        for lj, a, b, ends in grid.get((i, j), ()):
                            if lj == li:
                                continue
                            px, py, t, dx, dy, ln = nearest(x, y, a, b)
                            dist = math.hypot(px - x, py - y)
                            if ln and dist < near.get(lj, (math.inf,))[0]:
                                near[lj] = (dist, px, py, a[2] + (b[2] - a[2]) * t, abs(dx * ux + dy * uy) / ln,
                                            (px - x) * -uy + (py - y) * ux, (t <= 0 and ends[0]) or (t >= 1 and ends[1]))
                for lj, (dist, px, py, pz, parallel, side, at_end) in near.items():
                    if (1.5 if li < nb or lj < nb else 3) <= dist <= STRIP_REACH and parallel >= 0.9:
                        k = side > 0
                        if k not in best or dist < best[k][1]:
                            best[k] = (lj, dist, px, py, pz, at_end)
                # Lähin kohta toisen viivan päässä: viivat eivät ole tässä vierekkäin.
                best = {k: m for k, m in best.items() if not m[5] and abs(m[4] - z) <= dz
                        and ((li < nb or m[0] < nb) and m[1] <= STRIP_EDGE
                             or road_inside((x + m[2]) / 2, (y + m[3]) / 2, ux, uy, m[1]))}
            matches.append(best)
        for side in (True, False):
            run = []
            for s, m in zip(samples + [None], matches + [{}]):
                if s and side in m and (not run or run[-1][1][0] == m[side][0]):
                    run.append((s, m[side]))
                    continue
                if len(run) * STRIP_STEP >= 6 and accept(run):
                    a = [(p[0], p[1], p[2]) for p, _ in run]
                    b = [(q[2], q[3], q[4]) for _, q in run]
                    keep = sorted(set(simplify_indices([p[:2] for p in a], 0.3)) | set(simplify_indices([p[:2] for p in b], 0.3)))
                    strips.append([[v for k in keep for v in to_ll(a[k])], [v for k in keep for v in to_ll(b[k])]])
                run = [(s, m[side])] if s and side in m else []
    return strips


def rail_strips():
    """Raiteiden kaistaleet kuten bridge_strips: keskilinjan molemmin puolin RAIL_HALF metriä,
    pisteet RAIL_STEP metrin välein ja korkeus mediaanina (RAIL_SMOOTH). Maan alla kulkevat
    raiteet (metro) eivät muuta mitään, sillä maastoa nostetaan vain kaistaleen alapuolelta."""
    lines, seen = [], set()
    for path in fetch_tiled(RAIL_TYPE, "kanta_raiteet"):
        for _, el in ET.iterparse(path):
            if local(el.tag) != "Raide":
                continue
            if el.get(GML + "id") not in seen:  # sama raide voi tulla useasta ruudusta
                seen.add(el.get(GML + "id"))
                for ls in el.iter(GML + "LineString"):
                    pts = [(*stream_xy(*merc_to_lonlat(x, y)), z) for x, y, z in read_positions_3d(ls) if z]
                    if len(pts) >= 2:
                        lines.append(pts)
            el.clear()
    to_ll = lambda x, y, z: [round(x / 55462.0 + 24.7, 6), round(y / 111415.0 + 60.2, 6), round(z, 1)]
    strips = []
    for pts in lines:
        s = [0.0]
        for a, b in zip(pts, pts[1:]):
            s.append(s[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
        if s[-1] < RAIL_STEP:
            continue
        a, b = [], []
        n = int(s[-1] // RAIL_STEP) + 1
        for k in range(n + 1):
            t, i = min(k * RAIL_STEP, s[-1]), 0
            i = max(0, min(len(pts) - 2, next((j for j in range(len(s) - 1) if s[j + 1] >= t), len(pts) - 2)))
            f = (t - s[i]) / (s[i + 1] - s[i]) if s[i + 1] > s[i] else 0.0
            x = pts[i][0] + (pts[i + 1][0] - pts[i][0]) * f
            y = pts[i][1] + (pts[i + 1][1] - pts[i][1]) * f
            z = sorted(p[2] for p, sp in zip(pts, s) if abs(sp - t) <= RAIL_SMOOTH)
            z = z[len(z) // 2] if z else pts[i][2]
            ux, uy = pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]
            ln = math.hypot(ux, uy) or 1.0
            a.append((x - uy / ln * RAIL_HALF, y + ux / ln * RAIL_HALF, z, t))
            b.append((x + uy / ln * RAIL_HALF, y - ux / ln * RAIL_HALF, z, t))
        # Suorilta ja tasaisilta osuuksilta pisteet pois (sijainti 0,3 m ja korkeus 0,1 m tarkkuudella).
        keep = sorted(set(simplify_indices([p[:2] for p in a], 0.3)) | set(simplify_indices([p[:2] for p in b], 0.3))
                      | set(simplify_indices([(p[3], p[2]) for p in a], 0.1)))
        strips.append([[v for k in keep for v in to_ll(*a[k][:3])], [v for k in keep for v in to_ll(*b[k][:3])]])
    log(f"  raiteet: {len(lines)} keskilinjaa, {sum(len(x[0]) // 3 for x in strips)} pistettä")
    return strips


# Korkeusmalli (Mapterhorn, Terrarium-koodaus). Siitä on poistettu sillat, joten kansien kohdalla
# tiilet nostetaan valmiiksi kannen tasolle (build_dem). Selain hakee nostetut tiilet kansiosta
# public/tiles/korkeus ja muut suoraan Mapterhornista.
DEM_URL = "https://tiles.mapterhorn.com/{z}/{x}/{y}.webp"
DEM_ZOOMS = (13, 14, 15)  # karkeammissa tiilissä kansi on vain muutama pikseli
# Kaistaleita on myös tasaisella maalla tien kohdalla, joten ne ovat maanpinnan yläpuolella vasta,
# jos maasto on selvästi alempana (m). Siltaviivojen kansilla riittää pieni ero.
DECK_MIN, STRIP_MIN = 0.05, 0.5
LEVEL_GAP = 3.0  # m: näin paljon ylempänä oleva pinta on eri taso (silta toisen yllä)
QUAD_LEN = 4.0  # m: kannen reunat jaetaan tasavälein (lähimmän kohdan haku)
PIECE_QUADS = 40  # pitkät kannet (raiteet) paloiksi, jotta tiileen osuu vain lähellä oleva osa
# Raiteen kaistale on raiteen kohdalla (RAIL_CORE m keskilinjasta) mitatulla korkeudella; sen
# ulkopuolella maasto laskee penkereen luiskana (RAIL_SLOPE m/m) maanpintaan. Luiska täyttää vain
# kuoppia (enintään PIT_MAX m) eikä peitä muita kansia (korkeusmalli voi olla ajalta ennen raidetta).
RAIL_CORE, RAIL_SLOPE, SLOPE_MIN, PIT_MAX = 1.6, 0.3, 0.1, 4.5
# Pelillisessä maastossa sillat ovat 3D-malleja OSM:n siltaosuuksista, mutta OSM:n silta on usein
# kantakartan kantta lyhyempi tai kapeampi (esim. Turvesuontie Kehä I:n yllä: kansi jatkuu rampin yli
# noin 20 m). Sillan kohdalla oleva kansi avataan siksi koko matkalta, missä se on vähintään OPEN_MIN
# maanpinnan yläpuolella (mark_bridge_pieces), ja OSM:n siltaa jatketaan tien suuntaan avatun kannen
# matkalle (bridge_extensions, enintään BRIDGE_EXT_MAX; kansi enintään BRIDGE_EXT_DZ edellisestä).
OPEN_MIN = 2.0  # m
BRIDGE_EXT_MAX, BRIDGE_EXT_STEP, BRIDGE_EXT_DZ = 60.0, 2.0, 1.5  # m
# Korkeusmallista on poistettu sillat ja niiden alue täytetty alemmasta maasta, joten kannen pään
# ulkopuolelle voi jäädä kuoppa. Kannen vapaan pään ulkopuolella maa nostetaan END_FILL metrin matkalle
# kannen pään korkeudesta END_SLOPE kaltevuudella laskevaksi penkereeksi, jos maa on END_FILL + 2 m
# päässä enintään END_DROP kannen pään alapuolella (tie jatkuu kannen tasolla, ei esim. portaita alas).
END_FILL, END_SLOPE, END_DROP = 12.0, 0.25, 1.5
# Korkeusmalli on paikoin vanhempi kuin tie: esim. Kehä I:n Laajalahden kohta on parannettu
# keilauksen jälkeen, ja tie kulkee nyt metrejä korkeusmallia alempana. Siellä, missä ajoväylien
# mitatut reunat ovat selvästi korkeusmallin alapuolella, tienpinta lasketaan reunoista (road_cuts).
CUT_CELL = 20  # m: vertailuruutu
CUT_MIN = 1.0  # m: reunapisteiden mediaani vähintään näin paljon korkeusmallin alapuolella
CUT_POINTS = 4  # reunapisteitä ruudussa vähintään
CUT_CELLS = 3  # yhtenäisellä alueella ruutuja vähintään (yksittäiset ruudut ovat usein mittausvirheitä)
CUT_PAD = 40  # m: alueen laajennus, jotta koko tieosuus tulee mukaan (myös sillan ali, jonka kohdalla ei verrata)
CUT_NEAR = 20  # m: siltojen ja tunnelien läheltä ei verrata
ROAD_MIN = 0.3  # m: tienpintaa korjataan, jos korkeusmalli poikkeaa siitä enemmän
ROAD_DZ = 1.0  # m: tienpinnan reunojen korkeusero enintään (sivukaltevuus); suurempi ero on eri ajorata
# Tiealueen puolileveys (m) OSM:n tien tyypin mukaan: mitattu tienpinta levitetään kaistaleiden väliin
# jääviin aukkoihin (esim. rampin erkanemiskohta, josta reunaviivapari puuttuu).
ROAD_HALF = {"motorway": 6.0, "trunk": 6.0, "primary": 5.0, "secondary": 4.5, "tertiary": 4.0, "unclassified": 3.5,
             "residential": 3.5, "living_street": 3.0, "service": 2.5, "pedestrian": 3.0, "busway": 3.5}
ROAD_SPREAD = 10  # m: näin kauas mitattu tienpinta levitetään tiealueella
CUT_SLOPE, CUT_BAND = 0.67, 15  # tien ulkopuolella luiska (1:1,5) enintään CUT_BAND metrin leveydeltä
EARTH_CIRC = 40075016.686


def merc_unit(lon, lat):
    """Web Mercator -yksiköt 0–1 kuten karttatiilissä."""
    return (lon + 180) / 360, (1 - math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)) / math.pi) / 2


def dem_tile(z, x, y):
    """Korkeusmallin tiili välimuistista (ladataan tarvittaessa): polku."""
    os.makedirs(os.path.join(CACHE, "korkeus", str(z)), exist_ok=True)
    return http_get(DEM_URL.format(z=z, x=x, y=y), {}, os.path.join(CACHE, "korkeus", str(z), f"{x}_{y}.webp"))


def dem_read(path):
    """Tiilen RGB-taulukko ja korkeudet metreinä (Terrarium)."""
    import numpy as np
    from PIL import Image
    rgb = np.array(Image.open(path).convert("RGB"))
    return rgb, rgb[..., 0] * 256.0 + rgb[..., 1] + rgb[..., 2] / 256 - 32768


def road_cuts(viivat, edges, ways):
    """Tienpinnat siellä, missä korkeusmalli on vanhempi kuin tie. Ajoväylien reunapisteiden korkeutta
    verrataan korkeusmalliin (z15) CUT_CELL-ruuduittain; jos reunat ovat mediaanina vähintään CUT_MIN
    korkeusmallia alempana yhtenäisellä alueella (CUT_CELLS), tie on rakennettu tai laskettu keilauksen
    jälkeen. Siltojen ja tunnelien lähellä ei verrata: silta puuttuu korkeusmallista, ja tunnelin
    päällä on maata. Alueella (CUT_PAD) tienpinnat ovat samalla korkeudella olevien reunaviivojen
    välisiä kaistaleita (edge_strips), joissa on OSM:n tie. Palauttaa tienpinnat ja alueen OSM:n
    teiden tiealueet (ROAD_HALF) kannet kuten bridge_decks (tiealueen korkeus 0) sekä alueen mitatut
    reunapisteet ([lon, lat, z, ...] metrin välein), jotka pidetään omalla korkeudellaan."""
    import numpy as np
    excl = set()

    def mark(x, y):
        for i in range(int((x - CUT_NEAR) // 10), int((x + CUT_NEAR) // 10) + 1):
            for j in range(int((y - CUT_NEAR) // 10), int((y + CUT_NEAR) // 10) + 1):
                excl.add((i, j))

    covered = lambda t: (t.get("tunnel") not in (None, "no") or t.get("covered") not in (None, "no")
                         or t.get("layer", "0").startswith("-"))
    for l in viivat:
        for i in range(0, len(l), 3):
            mark(*stream_xy(l[i], l[i + 1]))
    for tags, pts in ways:
        if covered(tags):
            for (ax, ay), (bx, by) in zip(pts, pts[1:]):
                n = max(1, int(math.hypot(bx - ax, by - ay) // 5))
                for k in range(n + 1):
                    mark(ax + (bx - ax) * k / n, ay + (by - ay) * k / n)
    by_tile = collections.defaultdict(list)
    for e in edges:
        for x, y, z in e:
            if (int(x // 10), int(y // 10)) not in excl:
                X, Y = merc_unit(x / 55462.0 + 24.7, y / 111415.0 + 60.2)
                by_tile[(int(X * 2 ** 15), int(Y * 2 ** 15))].append((x, y, z, X * 2 ** 15, Y * 2 ** 15))
    with cf.ThreadPoolExecutor(max_workers=4) as ex:
        paths = dict(zip(by_tile, ex.map(lambda k: dem_tile(15, *k), by_tile)))
    cells = collections.defaultdict(list)
    for (tx, ty), pts in by_tile.items():
        _, elev = dem_read(paths[(tx, ty)])
        H, W = elev.shape
        for x, y, z, X, Y in pts:
            cells[(int(x // CUT_CELL), int(y // CUT_CELL))].append(elev[int((Y - ty) * H), int((X - tx) * W)] - z)
    high = {c for c, v in cells.items() if len(v) >= CUT_POINTS and np.median(v) >= CUT_MIN}
    zone, seen, areas = set(), set(), 0
    for c in high:
        if c in seen:
            continue
        comp, stack = [], [c]
        seen.add(c)
        while stack:
            p = stack.pop()
            comp.append(p)
            for q in ((p[0] + dx, p[1] + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)):
                if q in high and q not in seen:
                    seen.add(q)
                    stack.append(q)
        if len(comp) < CUT_CELLS:
            continue
        areas += 1
        r = CUT_PAD // 10 + CUT_CELL // 10
        for cx, cy in comp:
            for i in range(cx * CUT_CELL // 10 - r, cx * CUT_CELL // 10 + r + 1):
                for j in range(cy * CUT_CELL // 10 - r, cy * CUT_CELL // 10 + r + 1):
                    zone.add((i, j))
    log(f"  korkeusmallia vanhemmat tiet: {areas} aluetta")
    osm = [(a, b) for tags, pts in ways if not covered(tags) for a, b in zip(pts, pts[1:])]
    to_ll = lambda x, y: [round(x / 55462.0 + 24.7, 6), round(y / 111415.0 + 60.2, 6), 0]
    areas = []
    for tags, pts in ways:
        kind = (tags.get("highway") or "").replace("_link", "")
        if kind not in ROAD_HALF or covered(tags) or not any((int(x // 10), int(y // 10)) in zone for x, y in pts):
            continue
        half = ROAD_HALF[kind] * (0.8 if tags["highway"].endswith("_link") else 1)
        if tags.get("lanes", "").isdigit():
            half = max(half, int(tags["lanes"]) * 1.75 + 0.5)
        a, b = [], []
        for k, (x, y) in enumerate(pts):
            (x0, y0), (x1, y1) = pts[max(0, k - 1)], pts[min(len(pts) - 1, k + 1)]
            ln = math.hypot(x1 - x0, y1 - y0) or 1.0
            nx, ny = -(y1 - y0) / ln, (x1 - x0) / ln
            a += to_ll(x + nx * half, y + ny * half)
            b += to_ll(x - nx * half, y - ny * half)
        areas.append([a, b])
    anchors = []
    for e in edges:
        for (ax, ay, az), (bx, by, bz) in zip(e, e[1:]):
            if (int(ax // 10), int(ay // 10)) in zone and (int(bx // 10), int(by // 10)) in zone:
                n = max(1, math.ceil(math.hypot(bx - ax, by - ay)))
                for k in range(n):
                    anchors += [round((ax + (bx - ax) * k / n) / 55462.0 + 24.7, 7), round((ay + (by - ay) * k / n) / 111415.0 + 60.2, 7),
                                round(az + (bz - az) * k / n, 2)]
    return edge_strips(edges, 0, osm, zone, lambda run: True, ROAD_DZ), areas, anchors


def dem_decks(kannet, kaistat, raiteet, tiet, tiealat, siltaalat=(), tiealueet=()):
    """Kannet ja kaistaleet korkeusmallin nostoa varten: reunat A ja B Web Mercator -yksiköissä
    samaan määrään pisteitä jaettuina (vastakkaiset osat) ja pitkät paloiksi (ends: palan alku ja
    loppu ovat kannen päät)."""
    import numpy as np

    def resample(P, n):
        s = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(P[:, :2], axis=0).T))])
        t = np.linspace(0.0, s[-1], n)
        return np.stack([np.interp(t, s, P[:, c]) for c in range(3)], axis=1)

    out = []
    for kind, decks in (("kansi", kannet), ("kaista", kaistat), ("raide", raiteet), ("tie", tiet), ("tieala", tiealat),
                        ("siltaala", siltaalat), ("tiealue", tiealueet)):
        for a, b in decks:
            A = np.array([(*merc_unit(a[i], a[i + 1]), a[i + 2]) for i in range(0, len(a), 3)])
            B = np.array([(*merc_unit(b[i], b[i + 1]), b[i + 2]) for i in range(0, len(b), 3)])
            unit = EARTH_CIRC * math.cos(math.radians(a[1]))  # m Web Mercator -yksikköä kohden
            length = max(np.hypot(*np.diff(P[:, :2], axis=0).T).sum() for P in (A, B)) * unit
            n = max(2, math.ceil(length / QUAD_LEN) + 1)
            A, B = resample(A, n), resample(B, n)
            for s in range(0, n - 1, PIECE_QUADS):
                e = min(n - 1, s + PIECE_QUADS)
                ring = np.concatenate([A[s:e + 1, :2], B[e::-1, :2] if s == 0 else B[e:s - 1:-1, :2]])
                out.append({"A": A[s:e + 1], "B": B[s:e + 1], "ring": ring, "kind": kind, "ends": (s == 0, e == n - 1),
                            "bbox": (*ring.min(axis=0), *ring.max(axis=0))})
    return out


def dem_patch(elev, z, x, y, decks, anchors=()):
    """Korkeusmallin tiilen (H × W, metreinä) nosto kansien kohdalla. Pikselin pinta on alin
    maanpinnan yläpuolella oleva kansi tai kaistale: päällekkäiset kannet ja kaistaleet ovat samaa
    ajorataa (alempi on ajoradan pinta, ylempi esim. siltaviivan reunapalkki). Jos sen yllä on
    LEVEL_GAP ylempänä toinen taso (silta toisen yllä), pinta on ylempi kuten ilmakuvassa. Ensin
    korjataan tienpinnat (road_cuts; anchors: mitatut reunapisteet (I, J, z) tiilen pikseleinä), joten
    kannet nostetaan korjatun maanpinnan yläpuolelle.
    Palauttaa uudet korkeudet, maskin nostetuista pikseleistä, korjatun maanpinnan sekä maskit OSM:n
    siltojen alueesta (siltaala) ja niiden kohdalla olevista kansista (mark_bridge_pieces) muiden
    teiden ja raiteiden ulkopuolelta (tiealue)."""
    import numpy as np
    H, W = elev.shape
    n = 2 ** z
    tx0, ty0, size = x / n, y / n, 1 / n
    unit = EARTH_CIRC * math.cos(math.atan(math.sinh(math.pi * (1 - 2 * (ty0 + size / 2)))))
    surf, upper, slope = (np.full((H, W), np.nan) for _ in range(3))
    strip = np.zeros((H, W), bool)

    def nearest(P, X, Y):  # etäisyys reunaan ja reunan korkeus lähimmässä kohdassa
        ax, ay, az = P[:-1, 0], P[:-1, 1], P[:-1, 2]
        dx, dy, dz = np.diff(P[:, 0]), np.diff(P[:, 1]), np.diff(P[:, 2])
        l2 = dx * dx + dy * dy
        t = ((X[:, None] - ax) * dx + (Y[:, None] - ay) * dy) / np.where(l2 > 0, l2, 1.0)
        t = np.clip(np.where(l2 > 0, t, 0.0), 0.0, 1.0)
        d = np.hypot(ax + t * dx - X[:, None], ay + t * dy - Y[:, None])
        k, r = d.argmin(axis=1), np.arange(len(X))
        return d[r, k], az[k] + dz[k] * t[r, k]

    def contains(ring, X, Y):
        inside, (xj, yj) = np.zeros(X.shape, bool), ring[-1]
        with np.errstate(divide="ignore", invalid="ignore"):
            for xi, yi in ring:
                inside ^= ((yi > Y) != (yj > Y)) & (X < (xj - xi) * (Y - yi) / (yj - yi) + xi)
                xj, yj = xi, yi
        return inside

    def raster(d):  # kannen pikselit ja niiden kannen korkeus (reunojen välissä etäisyyksien suhteessa)
        x0, y0, x1, y1 = d["bbox"]
        i0, i1 = max(0, math.floor((x0 - tx0) / size * W)), min(W - 1, math.floor((x1 - tx0) / size * W))
        j0, j1 = max(0, math.floor((y0 - ty0) / size * H)), min(H - 1, math.floor((y1 - ty0) / size * H))
        if i0 > i1 or j0 > j1:
            return None
        J, I = np.mgrid[j0:j1 + 1, i0:i1 + 1]
        X, Y = tx0 + (I + 0.5) / W * size, ty0 + (J + 0.5) / H * size
        inside = contains(d["ring"], X, Y)
        if not inside.any():
            return None
        I, J, X, Y = I[inside], J[inside], X[inside], Y[inside]
        (da, za), (db, zb) = nearest(d["A"], X, Y), nearest(d["B"], X, Y)
        return I, J, np.where(da + db > 0, (za * db + zb * da) / np.where(da + db > 0, da + db, 1.0), za), da, db

    # Tienpinnat (vanhentunut korkeusmalli): tie mitatulle korkeudelle, ja tien ulkopuolella maasto
    # liittyy siihen luiskana (CUT_SLOPE), leikkauksena tai penkereenä.
    road = np.full((H, W), np.nan)
    for d in decks:
        if d["kind"] == "tie" and (r := raster(d)):
            I, J, zd = r[:3]
            cur = road[J, I]
            # Päällekkäisistä saman tien pinnoista alempi; yli LEVEL_GAP ylempänä oleva on toinen tie
            # (esim. uusi silta, jota ei ole siltaviivoissa), ja se on pinnalla kuten ilmakuvassa.
            road[J, I] = np.where(np.isnan(cur) | (zd > cur + LEVEL_GAP), zd, np.where(zd < cur - LEVEL_GAP, cur, np.fmin(cur, zd)))
    if len(anchors):  # mitatut reunat omalle korkeudelleen, jottei viereisen tien pinta leviä niille
        I, J, Z = anchors
        m = np.isnan(road[J, I])
        road[J[m], I[m]] = Z[m]
    area, bridge_area, bridge_deck, road_area = (np.zeros((H, W), bool) for _ in range(4))
    for d in decks:
        if d["kind"] in ("tieala", "siltaala", "tiealue") and (r := raster(d)):
            {"tieala": area, "siltaala": bridge_area, "tiealue": road_area}[d["kind"]][r[1], r[0]] = True
    px = unit * size / W  # m pikseliä kohden

    def spread(zr, steps, where):  # arvot naapuripikseleihin (keskiarvo), askel kerrallaan
        for k in range(1, steps + 1):
            nb = np.pad(zr, 1, constant_values=np.nan)
            nb = np.stack([nb[dj:dj + H, di:di + W] for dj in range(3) for di in range(3)])
            cnt = (~np.isnan(nb)).sum(axis=0)
            new = np.isnan(zr) & (cnt > 0) & where
            zr[new] = np.nansum(nb, axis=0)[new] / cnt[new]
            yield k, new

    if area.any() and not np.isnan(road).all():
        for _ in spread(road, int(ROAD_SPREAD / px), area):  # tienpinta tiealueen aukkoihin
            pass
    ground = elev.copy()
    with np.errstate(invalid="ignore"):
        fix = np.abs(road - elev) > ROAD_MIN
    if fix.any():
        ground[fix] = road[fix]
        zr = np.where(fix, road, np.nan)
        for k, new in spread(zr, int(CUT_BAND / px), True):
            m = new & np.isnan(road)  # muut tienpinnat ovat jo oikealla korkeudella
            ground[m] = np.clip(ground[m], zr[m] - k * px * CUT_SLOPE, zr[m] + k * px * CUT_SLOPE)

    for d in decks:
        if d["kind"] in ("tie", "tieala", "siltaala", "tiealue") or not (r := raster(d)):
            continue
        I, J, zd, da, db = r
        if d.get("silta"):
            bridge_deck[J, I] = True
        if d["kind"] == "kaista":  # korjatulla tienpinnalla kaistale on turha (ja reunapalkin korkuinen)
            m = np.isnan(road[J, I])
            I, J, zd, da, db = I[m], J[m], zd[m], da[m], db[m]
        e = ground[J, I]
        if d["kind"] == "raide":
            off = np.abs(da - db) * unit / 2 - RAIL_CORE  # m raiteen ulkopuolella
            side = off > 0
            zs = zd - off * RAIL_SLOPE
            m = side & (zs > e + SLOPE_MIN)
            slope[J[m], I[m]] = np.fmax(slope[J[m], I[m]], zs[m])
            I, J, zd, e = I[~side], J[~side], zd[~side], e[~side]
        m = zd > e + (DECK_MIN if d["kind"] == "kansi" else STRIP_MIN)  # muuten esim. penger
        I, J, zd = I[m], J[m], zd[m]
        cur = surf[J, I]
        low = np.isnan(cur) | (zd < cur)
        m = low & (zd < cur - LEVEL_GAP)
        upper[J[m], I[m]] = np.fmin(upper[J[m], I[m]], cur[m])
        surf[J[low], I[low]] = zd[low]
        strip[J[low], I[low]] = d["kind"] == "kaista"
        m = ~low & (zd > cur + LEVEL_GAP)
        upper[J[m], I[m]] = np.fmin(upper[J[m], I[m]], zd[m])
    with np.errstate(invalid="ignore"):
        fill = np.isnan(surf) & (slope - ground <= PIT_MAX)  # luiska vain sinne, missä ei ole muuta pintaa
    surf[fill] = slope[fill]
    # Kuoppa kannen vapaan pään ulkopuolella penkereeksi (END_FILL), jos maa ei ole muun pinnan alla.
    for d in decks:
        if d["kind"] != "kansi" or len(d["A"]) < 2:
            continue
        for end, k, k2 in ((d["ends"][0], 0, 1), (d["ends"][1], -1, -2)):
            A0, B0 = d["A"][k], d["B"][k]
            ux, uy = (A0[:2] - d["A"][k2][:2] + B0[:2] - d["B"][k2][:2]) / 2
            ln = math.hypot(ux, uy) * unit  # ulospäin, metri Web Mercator -yksiköinä
            if not end or not ln:
                continue
            ux, uy = ux / ln, uy / ln
            fi = math.floor(((A0[0] + B0[0]) / 2 + ux * (END_FILL + 2) - tx0) / size * W)
            fj = math.floor(((A0[1] + B0[1]) / 2 + uy * (END_FILL + 2) - ty0) / size * H)
            if not (0 <= fi < W and 0 <= fj < H) or ground[fj, fi] < min(A0[2], B0[2]) - END_DROP:
                continue
            beyond = lambda P: np.array([P[0] + ux * END_FILL, P[1] + uy * END_FILL, P[2] - END_FILL * END_SLOPE])
            ring = np.array([A0[:2], beyond(A0)[:2], beyond(B0)[:2], B0[:2]])
            q = {"A": np.array([A0, beyond(A0)]), "B": np.array([B0, beyond(B0)]), "ring": ring, "bbox": (*ring.min(axis=0), *ring.max(axis=0))}
            if r := raster(q):
                I, J, zf = r[:3]
                m = np.isnan(surf[J, I]) & (zf > ground[J, I] + 0.3)
                ground[J[m], I[m]] = zf[m]
    # Kaistaleiden pikselit siistitään avauksella (kuroutus ja laajennus 3 × 3 -ikkunassa): tukimuurin
    # tai luiskan reunalle osuvat 1–2 pikselin kaistat jäävät pois, mutta kansi säilyy. Tiilen
    # ulkopuoli lasketaan pinnaksi, jottei tiilten rajoille jää uria.
    on = np.pad(~np.isnan(surf), 1, constant_values=True)
    core = np.ones((H, W), bool)
    for dj in range(3):
        for di in range(3):
            core &= on[dj:dj + H, di:di + W]
    core = np.pad(core, 1, constant_values=False)
    near = np.zeros((H, W), bool)
    for dj in range(3):
        for di in range(3):
            near |= core[dj:dj + H, di:di + W]
    lifted = ~np.isnan(surf) & (~strip | near)
    top = np.where(np.isnan(upper), surf, upper)
    # Muiden teiden ja raiteiden kohdalla (tiealue) siltojen kansia ei avata, jottei tie katkea aukkoon.
    return np.where(lifted, top, ground), lifted, ground, bridge_area, bridge_deck & ~road_area


def build_dem(decks, reunat):
    """Korkeusmallin tiilet (DEM_ZOOMS), joissa tienpinnat on korjattu ja kannet ja kaistaleet
    nostettu maanpinnan yläpuolelle (dem_patch), kansioon public/tiles/korkeus/z/x/y.webp.
    Tarkimmista tiilistä tallennetaan nostettujen pikselien maanpinta (korkeus/maa/x/y.webp; muualla
    musta), jotta selain voi pitää sillan ali kulkevat ajoneuvot ja uomat alla olevalla pinnalla.
    Pelillistä maastoa varten tallennetaan lisäksi versio, jossa nostot ovat auki OSM:n siltojen
    kohdalla (siltaala ja mark_bridge_pieces; sillat ovat 3D-malleja) (korkeus/peli/z/x/y.webp), mutta vain niistä tiilistä,
    joissa jotain avataan; muualla pelillinen tiili on sama kuin tavallinen. Palauttaa tiilten luettelot
    {z: [x, y, ...]}: muutetut, pelilliset ja ne, joissa pelillinen on sama kuin alkuperäinen (kaikki
    nostot avattu)."""
    import numpy as np
    from PIL import Image

    def terrarium(h):
        v = h + 32768
        return np.stack([v // 256, np.floor(v) % 256, np.floor((v - np.floor(v)) * 256)], axis=-1).astype(np.uint8)

    pins = np.array(reunat, float).reshape(-1, 3)  # mitatut reunapisteet Web Mercator -yksiköissä
    pins[:, 0], pins[:, 1] = (pins[:, 0] + 180) / 360, (1 - np.log(np.tan(np.pi / 4 + np.radians(pins[:, 1]) / 2)) / np.pi) / 2
    out = os.path.join(TILES, "korkeus")
    shutil.rmtree(out, ignore_errors=True)
    index, game_index, game_orig, size = {}, {}, {}, 0
    for z in DEM_ZOOMS:
        n = 2 ** z
        tiles = collections.defaultdict(list)
        for d in decks:
            x0, y0, x1, y1 = d["bbox"]
            for tx in range(int(x0 * n), int(x1 * n) + 1):
                for ty in range(int(y0 * n), int(y1 * n) + 1):
                    tiles[(tx, ty)].append(d)
        with cf.ThreadPoolExecutor(max_workers=4) as ex:
            paths = dict(zip(tiles, ex.map(lambda k: dem_tile(z, *k), tiles)))
        index[z], game_index[z], game_orig[z] = [], [], []
        pin_tiles = collections.defaultdict(list)
        for k, key in enumerate(map(tuple, np.floor(pins[:, :2] * n).astype(int))):
            pin_tiles[key].append(k)
        for (tx, ty), hits in sorted(tiles.items()):
            rgb, elev = dem_read(paths[(tx, ty)])
            p = pins[pin_tiles.get((tx, ty), [])]
            H, W = elev.shape
            anchors = ((p[:, 0] * n - tx) * W).astype(int), ((p[:, 1] * n - ty) * H).astype(int), p[:, 2]
            new, lifted, ground, bridge_area, bridge_deck = dem_patch(elev, z, tx, ty, hits, anchors if len(p) else ())
            opened = lifted & (bridge_area | (bridge_deck & (new - ground >= OPEN_MIN)))
            if opened.any():
                # Pelillisen maaston korkeusmalli: siltojen kohdalla (OSM:n sillat, jotka ovat 3D-malleja, ja
                # niiden kohdalla olevat korkeat kannet) nostot auki, muualla täytettyinä kuten ennen.
                # Avattua kohtaa laajennetaan sillan alueella noin 3,5 m (z15: 3 pikseliä), jottei sen
                # reunaan jää rosoista täytön seinämää.
                for _ in range({15: 3, 14: 2}.get(z, 1)):
                    grown = opened.copy()
                    grown[1:] |= opened[:-1]
                    grown[:-1] |= opened[1:]
                    grown[:, 1:] |= opened[:, :-1]
                    grown[:, :-1] |= opened[:, 1:]
                    opened = grown & lifted & (bridge_area | bridge_deck)
                game = np.where(opened, ground, new)
                gch = np.abs(game - elev) > 1e-6
                if gch.any():
                    grgb = rgb.copy()
                    grgb[gch] = terrarium(game[gch])
                    path = os.path.join(out, "peli", str(z), str(tx), f"{ty}.webp")
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    Image.fromarray(grgb).save(path, "WEBP", lossless=True, method=6)
                    size += os.path.getsize(path)
                    game_index[z] += [tx, ty]
                else:
                    game_orig[z] += [tx, ty]
            changed = np.abs(new - elev) > 1e-6
            if not changed.any():
                continue
            if z == DEM_ZOOMS[-1]:  # myös ilman nostoja, jotta selain löytää jokaiselle tiilelle maanpinnan
                raw = np.zeros_like(rgb)
                raw[lifted] = terrarium(ground[lifted])
                path = os.path.join(out, "maa", str(tx), f"{ty}.webp")
                os.makedirs(os.path.dirname(path), exist_ok=True)
                Image.fromarray(raw).save(path, "WEBP", lossless=True, method=6)
                size += os.path.getsize(path)
            rgb[changed] = terrarium(new[changed])
            path = os.path.join(out, str(z), str(tx), f"{ty}.webp")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            Image.fromarray(rgb).save(path, "WEBP", lossless=True, method=6)
            size += os.path.getsize(path)
            index[z] += [tx, ty]
        log(f"  korkeusmalli z{z}: {len(index[z]) // 2}/{len(tiles)} tiiltä muutettu, pelilliseen {len(game_index[z]) // 2} "
            f"(+ {len(game_orig[z]) // 2} alkuperäisinä)")
    log(f"  → tiles/korkeus: {size / 1e6:.1f} Mt")
    return index, game_index, game_orig


def read_positions_3d(el):
    """Kuten read_positions, mutta palauttaa myös korkeuden: [(x, y, z), ...]."""
    out = []
    for c in el:
        t = local(c.tag)
        dim = int(c.get("srsDimension") or el.get("srsDimension") or 2)
        if dim < 3 or t not in ("pos", "posList"):
            continue
        v = [float(s) for s in c.text.split()]
        for i in range(0, len(v) - 2, 3):
            q = fix_position((v[i], v[i + 1]))
            if q and math.isfinite(v[i + 2]):
                out.append((q[0], q[1], v[i + 2]))
    return out


def build_rails():
    """Junien, metron ja raitiovaunujen raiteet sekä pysähtymispaikat (OpenStreetMap).
    Selain pitää junat ja vaunut raiteilla, jatkaa niiden liikettä raidetta pitkin, jos
    sijainti katkeaa, ja pysäyttää ne asemille. Varikko- ja ratapiharaiteet jätetään pois.

    Tiedosto: solmut [lon, lat, ...], raiteet [[laji, solmuindeksi, ...], ...] (laji 0 =
    rautatie, 1 = metro, 2 = raitiotie), pysakit [solmuindeksi, ...]."""
    log("raiteet (OpenStreetMap)")
    bbox = "60.04,24.45,60.41,24.90"
    query = (f'[out:json][timeout:180];way["railway"~"^(rail|subway|tram|light_rail)$"]({bbox})->.t;'
             '.t out body geom;(node(w.t)["public_transport"="stop_position"];'
             'node(w.t)["railway"~"^(stop|tram_stop|halt)$"];);out body;')
    raw = http_get(OVERPASS, {"data": query}, os.path.join(CACHE, "raiteet_osm.json"))
    with open(raw, encoding="utf-8") as fh:
        elements = json.load(fh)["elements"]
    kinds = {"rail": 0, "subway": 1, "tram": 2, "light_rail": 2}
    index, solmut, raiteet = {}, [], []
    for w in (e for e in elements if e["type"] == "way"):
        if w["tags"].get("service") in ("yard", "spur"):
            continue
        refs = []
        for node_id, pt in zip(w["nodes"], w["geometry"]):
            if node_id not in index:
                index[node_id] = len(solmut) // 2
                solmut += [round(pt["lon"], 6), round(pt["lat"], 6)]
            refs.append(index[node_id])
        raiteet.append([kinds[w["tags"]["railway"]], *refs])
    pysakit = sorted({index[e["id"]] for e in elements if e["type"] == "node" and e["id"] in index})
    path = os.path.join(PUBLIC_DATA, "raiteet.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"lahde": "© OpenStreetMap-tekijät (ODbL)", "solmut": solmut, "raiteet": raiteet, "pysakit": pysakit},
                  fh, separators=(",", ":"))
    log(f"  → raiteet.json: {len(raiteet)} raidetta, {len(solmut) // 2} solmua, {len(pysakit)} pysähtymispaikkaa, "
        f"{os.path.getsize(path) / 1e3:.0f} kt")


# Bussien ajotiet: selain siirtää bussit tielle ja menosuunnan oikealle kaistalle (public/roads.js).
BUS_ROAD_TOL = 0.3  # m: tien muoto yksinkertaistetaan näin tarkaksi (risteyssolmut säilyvät)
BUS_MINOR_LANE = 3.0  # m: kaistan leveys teillä, joilla ei ole kaistaviivoja (kuten carriageway_half)
BUS_JOIN_TURN = 30  # astetta: loivemmin yhtyvä tie on jatkoa (ramppi, ajoradan jatke), jyrkemmin risteävä


def bus_allowed(tags):
    """Saako bussi ajaa väylällä: bus- tai psv-lupa ohittaa yleisen kiellon (esim. joukkoliikennekatu)."""
    if any(tags.get(k) in ("yes", "designated") for k in ("bus", "psv")):
        return True
    if any(tags.get(k) == "no" for k in ("bus", "psv")):
        return False
    return all(tags.get(k) not in ("no", "private") for k in ("access", "vehicle", "motor_vehicle"))


def bus_lane_offsets(tags):
    """Bussin paikka ajoradalla: siirto (m) tien keskilinjasta oikealle väylän suuntaan ja sitä vastaan
    ajettaessa (None, jos suuntaan ei saa ajaa; oneway=-1:n suunta on käännetty valmiiksi). Bussi on
    menosuunnan oikeanpuoleisimman kaistan keskellä: bussikaistat ovat oikeassa reunassa, ja kaistamäärä
    jaetaan suunnille kuten kaistaviivoissa (lane_offsets), joten bussi on piirrettyjen viivojen välissä.
    Kaksisuuntaisella tiellä se on silloin noin puolen ajoradan puolikkaan päässä keskilinjasta, ja
    yksisuuntaisella (erilliset ajoradat, rampit, kiertoliittymät) kaistamäärän mukaan lähellä keskilinjaa."""
    base = tags.get("highway", "").replace("_link", "")
    w = LANE_ROADS.get(base, BUS_MINOR_LANE)
    oneway = road_oneway(tags) or tags.get("oneway") == "-1"
    if tags.get("lanes", "").isdigit():
        lanes = int(tags["lanes"])
    else:
        # Yksisuuntainen ramppi tai pienempi katu on yleensä yksikaistainen (pääteiden erilliset ajoradat eivät).
        lanes = 1 if oneway and (tags.get("highway", "").endswith("_link") or base not in LANE_ROADS) else 2
    if oneway:
        off = (lanes - 1) * w / 2
        return off, off if "no" in (tags.get("oneway:bus"), tags.get("oneway:psv")) else None
    if lanes == 1:
        return w / 4, w / 4  # kapea kaksisuuntainen katu: lähes keskellä
    fwd = int(tags["lanes:forward"]) if tags.get("lanes:forward", "").isdigit() else (lanes + 1) // 2
    return (fwd - 0.5) * w, (max(1, lanes - fwd) - 0.5) * w


def bus_lane_ends(roads, offsets):
    """Yksisuuntaisten teiden (rampit, erilliset ajoradat) kaistan paikka alussa ja lopussa. OSM:ssä ramppi
    erkanee pääväylän keskilinjalta ja yhtyy siihen, vaikka kaista jatkuu pääväylän oikeaan reunaan,
    joten rampin päässä bussin paikka on sama kuin tiellä, jolta se tulee tai jolle se jatkaa (suunnat
    enintään BUS_JOIN_TURN asteen päässä toisistaan). Palauttaa {indeksi: (alku tai None, loppu tai None)}."""
    at = collections.defaultdict(list)
    for k, (_, _, ids) in enumerate(roads):
        for j, nid in enumerate(ids):
            at[nid].append((k, j))

    def heading(pts, i, j):
        (ax, ay), (bx, by) = pts[i], pts[j]
        return math.atan2(by - ay, bx - ax)

    def lane_at(k0, node, h, arriving):
        """Kaistan paikka tiellä, joka tulee solmuun (arriving) tai lähtee siitä suuntaan h."""
        best, best_turn = None, math.radians(BUS_JOIN_TURN)
        for k, j in at[node]:
            if k == k0:
                continue
            pts, fwd, back = roads[k][1], *offsets[k]
            for step, off in ((1, fwd), (-1, back)):
                i = j - step if arriving else j + step
                if off is None or not 0 <= i < len(pts) or pts[i] == pts[j]:
                    continue
                d = heading(pts, i, j) if arriving else heading(pts, j, i)
                turn = abs((d - h + math.pi) % (2 * math.pi) - math.pi)
                if turn < best_turn:
                    best, best_turn = off, turn
        return best

    ends = {}
    for k, (_, pts, ids) in enumerate(roads):
        if offsets[k][1] is not None or len(pts) < 2:
            continue
        start = lane_at(k, ids[0], heading(pts, 0, 1), True)
        end = lane_at(k, ids[-1], heading(pts, -2, -1), False)
        if start is not None or end is not None:
            ends[k] = (start, end)
    return ends


def build_bus_roads():
    """Ajotiet bussien kohdistukseen (OpenStreetMap). Selain siirtää bussin sijainnin lähimmälle
    menosuuntaan sopivalle tielle ja sillä menosuunnan oikeanpuoleisimmalle kaistalle (public/roads.js).
    Mukana ovat ajotiet kuten pelillisen maaston kaistaviivoissa sekä huoltotiet, joilla on bussilupa
    (terminaalit).

    Tiedosto: tiet [[eteen, taakse, alussa, lopussa, x0, y0, dx1, dy1, ...], ...]: bussin siirto
    keskilinjasta oikealle (bus_lane_offsets) desimetreinä väylän suuntaan ja sitä vastaan ajettaessa (null,
    jos suuntaan ei saa ajaa), yksisuuntaisella tiellä siirto alussa ja lopussa, jos se on eri (bus_lane_ends;
    selain muuttaa siirtoa tasaisesti tien päiden lähellä), ja pisteet paikallisina desimetreinä
    (transit.js:n koordinaatisto), ensimmäinen suoraan ja muut erotuksina edellisestä. Teiden yhteiset
    solmut säilyvät yksinkertaistuksessa, joten selain tunnistaa toisiinsa yhtyvät tiet samoista pisteistä."""
    log("ajotiet (OpenStreetMap)")
    ways, _ = landcover_osm()
    w, s, e, n = ESPOO_LONLAT
    box = f"({s},{w},{n},{e})"
    query = (f'[out:json][timeout:180];(way["highway"="service"]["bus"~"^(yes|designated)$"]{box};'
             f'way["highway"="service"]["psv"~"^(yes|designated)$"]{box};);out geom;')
    with open(overpass_post(query, os.path.join(CACHE, "ajotiet_huolto_osm.json")), encoding="utf-8") as fh:
        ways = ways + [(el.get("tags", {}), [stream_xy(g["lon"], g["lat"]) for g in el["geometry"]], el["nodes"])
                       for el in json.load(fh)["elements"] if el["type"] == "way"]
    roads = {}
    for tags, pts, ids in ways:
        hw = tags.get("highway", "")
        if hw.replace("_link", "") not in VEHICLE_ROADS and not (hw == "service" and bus_allowed(tags)):
            continue
        if tags.get("area") == "yes" or not bus_allowed(tags) or len(pts) < 2:
            continue
        if tags.get("oneway") == "-1":
            pts, ids = pts[::-1], ids[::-1]
        roads[tuple(ids)] = (tags, pts, ids)  # sama väylä voi tulla kahdesta kyselystä
    roads = list(roads.values())
    offsets = [bus_lane_offsets(tags) for tags, _, _ in roads]
    ends = bus_lane_ends(roads, offsets)
    uses = collections.Counter(nid for _, _, ids in roads for nid in ids)
    dm = lambda v: None if v is None else round(v * 10)
    tiet, points = [], 0
    for k, (tags, pts, ids) in enumerate(roads):
        keep = set(simplify_indices(pts, BUS_ROAD_TOL)) | {i for i, nid in enumerate(ids) if uses[nid] > 1}
        q = [(dm(pts[i][0]), dm(pts[i][1])) for i in sorted(keep)]
        q = [p for j, p in enumerate(q) if j == 0 or p != q[j - 1]]
        if len(q) < 2:
            continue
        fwd, back = map(dm, offsets[k])
        start, end = (None if e is None or dm(e) == fwd else dm(e) for e in ends.get(k, (None, None)))
        row = [fwd, back, start, end, *q[0]]
        for (ax, ay), (bx, by) in zip(q, q[1:]):
            row += [bx - ax, by - ay]
        tiet.append(row)
        points += len(q)
    path = os.path.join(PUBLIC_DATA, "ajotiet.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"lahde": "© OpenStreetMap-tekijät (ODbL)", "tiet": tiet}, fh, separators=(",", ":"))
    log(f"  → ajotiet.json: {len(tiet)} tietä ({len(ends)} rampin tai ajoradan päätä), {points} pistettä, "
        f"{os.path.getsize(path) / 1e3:.0f} kt")


# Mallinnettu autoliikenne pääväylillä (public/liikennemalli.js): moottori- ja kehäteiden ajoradat
# rampeineen kaistoittain, liittymien kaistakytkennät ja liikennevalot (OpenStreetMap) sekä
# Fintrafficin LAM-pisteiden paikat ajoradoilla ja tavalliset vuorokausiprofiilit, joiden varassa
# selain jakaa mitatun liikenteen koko verkolle.
TRAFFIC_MAIN = ("motorway", "trunk")
TRAFFIC_LINK = ("motorway_link", "trunk_link")
# Ajoratojen luokat (selaimen liikennemalli): 0 pääväylä, 1 pääväylän ramppi, 2 pää- tai kokoojakatu,
# 3 muu katu, 4 asuntokatu. Luokka ratkaisee myös etuajo-oikeuden tasoristeyksessä.
TRAFFIC_CLASS = {"motorway": 0, "trunk": 0, "motorway_link": 1, "trunk_link": 1, "primary": 2, "secondary": 2,
                 "primary_link": 2, "secondary_link": 2, "tertiary": 3, "tertiary_link": 3, "unclassified": 3,
                 "residential": 4, "living_street": 4}
TRAFFIC_SPEED = {"motorway": 100, "trunk": 80, "motorway_link": 60, "trunk_link": 50, "primary": 50, "secondary": 50,
                 "primary_link": 40, "secondary_link": 40, "tertiary": 40, "tertiary_link": 30, "unclassified": 40,
                 "residential": 30, "living_street": 20}  # km/h, jos maxspeed puuttuu
TRAFFIC_LINK_LANE = 3.5  # m: rampin kaistan leveys
TRAFFIC_STREET_LANE = 3.0  # m: kadun kaistan leveys, jos tien luokalla ei ole omaa (LANE_ROADS)
TRAFFIC_KAVL_REACH = 20.0  # m: Espoon liikennemäärä kytketään näin lähellä olevaan samansuuntaiseen ajorataan
TRAFFIC_TOL = 0.5  # m: ajoradan muodon yksinkertaistus
TRAFFIC_SIDE = 25.0  # m: liittymässä tien puoli katsotaan näin kaukaa solmusta
TRAFFIC_STOP = 3.0  # m: pysäytysviiva näin paljon ennen liikennevalojen solmua
# Valojen tolpat (traffic_signal_poles): tolppa TRAFFIC_POLE_GAP m ajoradan reunan ulkopuolella, kun reuna on
# enintään TRAFFIC_POLE_REACH m oikeanpuoleisimman kaistan keskeltä; vasen tolppa korokkeella, joka on enintään
# TRAFFIC_ISLAND_REACH m vasemmanpuoleisimman kaistan reunasta. Pysäytysviiva TRAFFIC_CROSSWALK_STOP m ennen
# suojatien keskilinjaa (suojatie on 3 m leveä).
TRAFFIC_POLE_GAP, TRAFFIC_POLE_REACH, TRAFFIC_ISLAND_REACH, TRAFFIC_CROSSWALK_STOP = 0.6, 10.0, 3.0, 3.0
TRAFFIC_BUS_STOP_REACH = 25.0  # m: bussipysäkki kytketään ajorataan, jonka oikeasta reunasta se on enintään näin kaukana
TRAFFIC_PARK_REACH = 40.0  # m: pysäköintialue kytketään kadun ajoradoille, jotka ovat näin lähellä sen reunaa
TRAFFIC_PARK_LINKS = 4  # kytkentöjä enintään pysäköintialuetta kohden (lähimmät ajoradat)
TRAFFIC_PARK_SLOTS = 16  # ruutuja enintään pysäköintialuetta kohden
PARK_AISLE = 5.0  # m: pysäköintiliikkeessä ruudun edessä oleva kohta (liikennemalli.js)
TRAFFIC_TURN_PULL = 20  # m: umpikujan U-käännöksen kohta siirtyy rakennuksen vuoksi enintään näin paljon taaksepäin
LAM_API = "https://tie.digitraffic.fi/api/tms/v1"
LAM_DAYS = 21  # päivää historiaa: kolme viikkoa, eli jokaista viikonpäivää kolme
LAM_REACH = 40.0  # m: asema kytketään enintään näin kaukana olevaan ajorataan
LAM_TURN = 45.0  # astetta: ajoradan ja aseman mittaussuunnan suurin ero
LAM_WORKERS = 4  # samanaikaiset haut Digitrafficista
# Raakadatan ajoneuvoluokat: 1 henkilö- tai pakettiauto (pituudesta), 2 kuorma-auto, 3 linja-auto,
# 4–5 puoli- tai täysperävaunullinen kuorma-auto, 6–7 henkilöauto perävaunun kanssa.
LAM_VAN_LENGTH = 5.6  # m: luokan 1 tätä pidempi on pakettiauto


def fi_holiday(day):
    """Onko päivä Suomessa pyhä tai aattopäivä, jolloin liikenne on kuin sunnuntaina."""
    y = day.year
    a, b, c = y % 19, y // 100, y % 100
    d, e = b // 4, b % 4
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 19 * l_) // 433
    easter = datetime.date(y, (h + l_ - 7 * m + 90) // 25, (h + l_ - 7 * m + 33 * ((h + l_ - 7 * m + 90) // 25) + 19) % 32)
    moving = {easter + datetime.timedelta(days=n) for n in (-2, 1, 39)}  # pitkäperjantai, 2. pääsiäispäivä, helatorstai
    fixed = {(1, 1), (6, 1), (1, 5), (6, 12), (24, 12), (25, 12), (26, 12)}
    midsummer = day.month == 6 and (day.weekday() == 4 and 19 <= day.day <= 25 or day.weekday() == 5 and 20 <= day.day <= 26)
    all_saints = (day.month, day.day) in {(10, 31), (11, 1), (11, 2), (11, 3), (11, 4), (11, 5), (11, 6)} and day.weekday() == 5
    return day in moving or (day.day, day.month) in fixed or midsummer or all_saints


def fi_daytype(day):
    """Päivätyyppi tavallisille profiileille: 0 ma–to, 1 pe, 2 la, 3 su tai pyhä (samoin selaimessa)."""
    if fi_holiday(day) or day.weekday() == 6:
        return 3
    return {4: 1, 5: 2}.get(day.weekday(), 0)


def lam_get(path, dest=None):
    """Digitrafficin LAM-rajapinnan vastaus (tavuina), välimuistiin, jos dest on annettu. None, jos
    sitä ei ole (esim. aseman päivä puuttuu); puuttuminen muistetaan tyhjänä tiedostona."""
    if dest and os.path.exists(dest):
        if not os.path.getsize(dest):
            return None
        with open(dest, "rb") as fh:
            return fh.read()
    url = LAM_API + path
    headers = {"User-Agent": UA, "Digitraffic-User": "Espoo3D", "Accept-Encoding": "gzip"}
    data = None
    for attempt in range(3):
        try:
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=180) as r:
                    data = r.read()
                    if r.headers.get("Content-Encoding") == "gzip":
                        data = gzip.decompress(data)
            except urllib.error.HTTPError as e:
                if e.code in (403, 404):  # puuttuva tiedosto (historian tallennus vastaa 403)
                    data = b""
                else:
                    raise
            except Exception as e:
                if "SSL" not in str(e) or not shutil.which("curl"):
                    raise
                # macOS:n järjestelmä-Pythonin TLS ei kelpaa kaikille palvelimille; curl kelpaa.
                res = subprocess.run(["curl", "-s", "--compressed", "-w", "%{http_code}", "-H", f"User-Agent: {UA}",
                                      "-H", "Digitraffic-User: Espoo3D", url], capture_output=True, timeout=180)
                code, body = res.stdout[-3:], res.stdout[:-3]
                if code in (b"403", b"404"):
                    body = b""
                elif code != b"200":
                    raise RuntimeError(f"HTTP {code.decode()}")
                data = body
            break
        except Exception as e:  # verkko- tai palvelinvirhe: yritä uudelleen
            log(f"  LAM-haku {path}: virhe ({attempt + 1}/3): {e}")
            time.sleep(5 * (attempt + 1))
    if data is None:
        raise RuntimeError(f"Lataus epäonnistui: {url}")
    if dest:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest + ".part", "wb") as fh:
            fh.write(data)
        os.replace(dest + ".part", dest)
    return data or None


def lam_day(tms, day):
    """Aseman yhden päivän ajoneuvot koottuna (välimuistiin): suunnittain ajoneuvot ja nopeuksien summa
    vartin jaksoissa (96) ja ajoneuvoluokat tunneittain (24 × 6: henkilöauto, pakettiauto, kuorma-auto,
    linja-auto, rekka, henkilöauto ja perävaunu). None, jos päivältä ei ole tietoja."""
    dest = os.path.join(CACHE, "lam_historia", f"{tms}_{day:%Y%m%d}.json")
    if os.path.exists(dest):
        with open(dest, encoding="utf-8") as fh:
            return json.load(fh) or None
    raw = lam_get(f"/history/raw/lamraw_{tms}_{day.year % 100}_{day.timetuple().tm_yday}.csv")
    out = None
    if raw:
        n = [[0] * 96 for _ in range(2)]
        v = [[0] * 96 for _ in range(2)]
        cls = [[0] * 144 for _ in range(2)]
        group = {1: 0, 2: 2, 3: 3, 4: 4, 5: 4, 6: 5, 7: 5}
        for line in raw.decode("ascii", "replace").splitlines():
            f = line.split(";")
            if len(f) < 13 or f[12] != "0" or f[9] not in ("1", "2"):
                continue
            try:
                hour, minute, length, c, speed = int(f[3]), int(f[4]), float(f[7]), int(f[10]), int(f[11])
            except ValueError:
                continue
            d = int(f[9]) - 1
            slot = hour * 4 + minute // 15
            if not 0 <= slot < 96:
                continue
            n[d][slot] += 1
            v[d][slot] += speed
            g = group.get(c, 0)
            if g == 0 and length >= LAM_VAN_LENGTH:
                g = 1
            cls[d][hour * 6 + g] += 1
        if sum(map(sum, n)):
            out = {"n": n, "v": v, "luokat": cls}
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with open(dest, "w", encoding="utf-8") as fh:
        json.dump(out or {}, fh, separators=(",", ":"))
    return out


def lam_profiles(tms, days):
    """Aseman tavalliset profiilit suunnittain päivätyypeittäin (fi_daytype): ajoneuvoa tunnissa
    vartin jaksoissa (päivien mediaani), keskinopeus tunneittain (km/h, ajoneuvoilla painotettu) ja
    pakettiautojen, kuorma-autojen ja rekkojen osuudet tunneittain (promillea). None, jos dataa ei ole."""
    per = collections.defaultdict(list)
    for day in days:
        data = lam_day(tms, day)
        if data:
            per[fi_daytype(day)].append(data)
    if not per:
        return None
    out = []
    for d in range(2):
        maara, nopeus, luokat = [], [], []
        for t in range(4):
            group = per.get(t) or [x for k in (0, 1, 2, 3) for x in per.get(k, [])]  # puuttuva tyyppi: kaikki päivät
            maara.append([round(sorted(x["n"][d][s] for x in group)[len(group) // 2] * 4) for s in range(96)])
            speeds, shares = [], []
            for h in range(24):
                cnt = sum(x["n"][d][s] for x in group for s in range(h * 4, h * 4 + 4))
                vs = sum(x["v"][d][s] for x in group for s in range(h * 4, h * 4 + 4))
                speeds.append(round(vs / cnt) if cnt >= 5 else 0)
                c = [sum(x["luokat"][d][h * 6 + g] for x in group) for g in range(6)]
                tot = sum(c) or 1
                shares += [round(1000 * c[1] / tot), round(1000 * c[2] / tot), round(1000 * c[4] / tot)]
            # Hiljaisten tuntien nopeus puuttuu: lähin tunti, jolta se on.
            for h in range(24):
                if not speeds[h]:
                    speeds[h] = next((speeds[(h + k) % 24] for j in range(1, 13) for k in (j, -j) if speeds[(h + k) % 24]), 0)
            nopeus.append(speeds)
            luokat.append(shares)
        if not any(map(any, maara)):
            out.append(None)
            continue
        out.append({"maara": maara, "nopeus": nopeus, "luokat": luokat})
    return out if any(out) else None


def lam_name(p, info):
    """Aseman nimi: suomenkielinen nimi, tai jos se on tunnus (esim. Turunväylän asemilla "Ramppi 21102"
    tai "LML014214"), aseman tunnisteesta johdettu (vt1_Espoo_Stensgård → Tie 1 Espoo Stensgård)."""
    fi = (info.get("names") or {}).get("fi")
    if fi and not re.match(r"^(Ramppi \d+|LML\d+)$|.*_", fi):
        return fi
    return re.sub(r"^(vt|kt|st|mt)(\d+)_", r"Tie \2 ", p["name"]).replace("_Wavetronix", "").replace("_", " ")


def traffic_point_at(pts, dist, from_end):
    """Piste dist metrin päässä murtoviivan alusta (tai lopusta) sitä pitkin."""
    seq = pts[::-1] if from_end else pts
    acc = 0.0
    for (ax, ay), (bx, by) in zip(seq, seq[1:]):
        ln = math.hypot(bx - ax, by - ay)
        if ln and acc + ln >= dist:
            t = (dist - acc) / ln
            return ax + (bx - ax) * t, ay + (by - ay) * t
        acc += ln
    return seq[-1]


def traffic_lane_maps(node, ins, outs, links):
    """Liittymän kaistakytkennät: {(tulija, lähtijä): [tulijan kaista → lähtijän kaista tai -1]}, kaistat
    oikealta (0) vasemmalle. Pääväylän kaistat jatkuvat vasemmasta reunasta kohdistettuina, joten
    oikealle lisätty kaista (kiihdytys- tai hidastuskaista) alkaa tai päättyy oikealla. Oikealle
    erkanevat rampit saavat tulijan oikeanpuoleisimmat kaistat ja oikealta liittyvät rampit lähtijän
    oikeanpuoleisimmat (vasemmalla vastaavasti); tien puoli katsotaan TRAFFIC_SIDE metrin päästä."""
    maps = {}
    x0, y0 = node

    def side(ref_dir, pts, from_end):
        px, py = traffic_point_at(pts, TRAFFIC_SIDE, from_end)
        return (px - x0) * ref_dir[1] - (py - y0) * ref_dir[0]  # > 0: oikealla

    def direction(pts, from_end):
        px, py = traffic_point_at(pts, TRAFFIC_SIDE, from_end)
        dx, dy = (x0 - px, y0 - py) if from_end else (px - x0, py - y0)
        ln = math.hypot(dx, dy) or 1.0
        return dx / ln, dy / ln

    def ordered(group, ref_dir, from_end):
        lat = {k: side(ref_dir, links[k]["pts"], from_end) for k in group}
        top = min(links[k]["luokka"] for k in group)
        mains = [k for k in group if links[k]["luokka"] == top]
        main = min(mains, key=lambda k: abs(lat[k]))
        rights = sorted((k for k in group if k != main and lat[k] > lat[main]), key=lambda k: -lat[k])
        lefts = sorted((k for k in group if k != main and lat[k] <= lat[main]), key=lambda k: lat[k])
        return main, rights, lefts

    if len(outs) == 1 and len(ins) > 1:
        out = outs[0]
        no = links[out]["kaistat"]
        main, rights, lefts = ordered(ins, direction(links[out]["pts"], False), True)
        for k in ins:
            maps[(k, out)] = [-1] * links[k]["kaistat"]
        o = 0
        for k in rights:
            for j in range(links[k]["kaistat"]):
                if o + j < no:
                    maps[(k, out)][j] = o + j
            o += links[k]["kaistat"]
        ol = 0
        for k in lefts:
            nk = links[k]["kaistat"]
            for j in range(nk):
                if no - 1 - (ol + j) >= 0:
                    maps[(k, out)][nk - 1 - j] = no - 1 - (ol + j)
            ol += nk
        # Vasemmalta liittyvät siirtävät pääsuunnan kaistoja vain, jos lähtijällä on niille tilaa:
        # pääsuunta säilyttää kaistansa, ja liittyjä jakaa vasemman kaistan (vuorottelu).
        nm = links[main]["kaistat"]
        shift = min(ol, max(0, no - nm))
        for t in range(nm):
            if no - 1 - shift - t < 0:
                break
            maps[(main, out)][nm - 1 - t] = no - 1 - shift - t
        # Liittyjä, jolle ei jäänyt kaistaa (esim. monta oikealta liittyvää), jakaa reunakaistan.
        for k in ins:
            if all(j < 0 for j in maps[(k, out)]):
                if k in lefts:
                    maps[(k, out)][-1] = no - 1
                else:
                    maps[(k, out)][0] = 0
        return maps
    for k in ins:
        cand = [o for o in outs if links[o]["pari"] != k]  # ei U-käännöstä
        if not cand:
            continue
        ni = links[k]["kaistat"]
        main, rights, lefts = ordered(cand, direction(links[k]["pts"], True), False)
        for o in cand:
            maps[(k, o)] = [-1] * ni
        i = 0
        for o in rights:
            for j in range(links[o]["kaistat"]):
                if i + j < ni:
                    maps[(k, o)][i + j] = j
            i += links[o]["kaistat"]
        il = 0
        for o in lefts:
            no = links[o]["kaistat"]
            for j in range(no):
                if ni - 1 - (il + j) >= 0:
                    maps[(k, o)][ni - 1 - (il + j)] = no - 1 - j
            il += no
        # Jos pääsuunnalla on tilaa kaikille tulijan kaistoille, vasemmalle erkaneva ramppi jakaa
        # kaistan pääsuunnan kanssa (muuten pääsuunnan kaistat siirtyisivät ja yksi jäisi pois).
        # Pääsuunta säilyttää aina kaistansa, vaikka vasemmalle erkanevalla olisi yhtä monta kaistaa
        # kuin tulijalla (erillisten ajoratojen risteyksen välikaista).
        nm = links[main]["kaistat"]
        shift = 0 if nm >= ni else min(il, ni - nm)
        for t in range(nm):
            if ni - 1 - shift - t < 0:
                break
            maps[(k, main)][ni - 1 - shift - t] = nm - 1 - t
        # Risteykseen levenevä tie (turn:lanes): tulijan kaistat jatkuvat suoraan ajavien kaistoille, ja
        # kääntymiskaistat alkavat niiden vierestä (moottoritien lisäkaista alkaa oikealta, kuten yllä).
        out_turns = links[main]["suunnat"]
        if len(cand) == 1 and nm > ni and out_turns:
            through = {j for j, allowed in enumerate(out_turns) if "through" in allowed}
            off = max(range(nm - ni, -1, -1), key=lambda o: len(through & set(range(o, o + ni))))
            if through:
                maps[(k, main)] = [off + j for j in range(ni)]
        # Kaistojen suunnat (turn:lanes): kaista kytketään vain jatkoille, joiden suuntaan siltä saa ajaa.
        # Kaista, jonka suuntaan ei ole jatkoa (esim. erillisten ajoratojen risteyksessä kääntyminen on
        # vasta seuraavassa solmussa), pysyy ennallaan.
        turns = links[k]["suunnat"]
        if turns and len(cand) > 1:
            hx, hy = direction(links[k]["pts"], True)
            mx, my = direction(links[main]["pts"], False)
            bend = math.degrees(math.atan2(hx * my - hy * mx, hx * mx + hy * my))  # > 0: vasemmalle
            role = {main: "left" if bend > 45 else "right" if bend < -45 else "through"}
            role.update({o: "right" for o in rights})
            role.update({o: "left" for o in lefts})
            for i, allowed in enumerate(turns):
                matched = [o for o in cand if role[o] in allowed]
                if not matched:
                    continue
                for o in cand:
                    m = maps[(k, o)]
                    if o not in matched:
                        m[i] = -1
                    elif m[i] < 0:
                        used = [(abs(i2 - i), j) for i2, j in enumerate(m) if j >= 0]
                        no = links[o]["kaistat"]
                        m[i] = min(used)[1] if used else 0 if role[o] == "right" else no - 1 if role[o] == "left" else min(i, no - 1)
        # Jatko, jolle ei jäänyt kaistaa (yksikaistainen katu ja monta suuntaa samalla puolella), jakaa
        # tulijan reunakaistan.
        for o in cand:
            if all(j < 0 for j in maps[(k, o)]):
                if o in lefts:
                    maps[(k, o)][-1] = links[o]["kaistat"] - 1
                else:
                    maps[(k, o)][0] = 0
    return maps


def traffic_bus_lanes(tags, forward, oneway):
    """Bussikaistat menosuunnassa (OSM): (bussikaistojen määrä ajoradan oikeassa reunassa, onko suunnalla
    bussikaistaa). Kaistakohtainen tieto (bus:lanes, psv:lanes) ratkaisee, jos se on; muuten lanes:bus,
    lanes:psv tai busway=lane. Kaksisuuntaisella tiellä suunnan kertoo :forward tai :backward (busway:right
    ja busway:left), ja kaistamäärä ilman suuntaa jaetaan tasan."""
    sfx = "" if oneway else ":forward" if forward else ":backward"
    for key in ("bus:lanes", "psv:lanes"):
        if tags.get(key + sfx):
            parts = tags[key + sfx].split("|")
            n = 0
            while n < len(parts) and parts[-1 - n] in ("designated", "only"):
                n += 1
            return n, any(p in ("designated", "only") for p in parts)
    for key in ("lanes:bus", "lanes:psv"):
        if tags.get(key + sfx, "").isdigit():
            n = int(tags[key + sfx])
            return n, n > 0
        if not oneway and tags.get(key, "").isdigit():
            n = int(tags[key]) // 2
            return n, n > 0
    side = tags.get("busway:right" if forward else "busway:left") or tags.get("busway:both") \
        or (tags.get("busway") if forward or not oneway else None)
    return (1, True) if side == "lane" else (0, False)


def traffic_turns(tags, forward, oneway, lanes, bus):
    """Kaistojen sallitut suunnat oikealta vasemmalle (OSM turn:lanes, kaksisuuntaisella tiellä
    :forward tai :backward): [{"through", "left", "right"}, ...] muun liikenteen kaistoille (oikean
    reunan bussikaistat pois) tai None, jos tietoa ei ole tai kaistamäärä ei täsmää."""
    v = tags.get("turn:lanes" if oneway else "turn:lanes:forward" if forward else "turn:lanes:backward")
    parts = v.split("|") if v else []
    if len(parts) != lanes:
        return None
    out = []
    for part in reversed(parts):
        kinds = set()
        for t in part.split(";"):
            t = t.strip()
            kinds.add("left" if t in ("left", "slight_left", "sharp_left", "reverse")
                      else "right" if t in ("right", "slight_right", "sharp_right") else "through")
        out.append(kinds)
    return out[bus:]


def traffic_network():
    """Ajotiet suunnattuina linkkeinä (OSM): pääväylät rampeineen ja kadut (TRAFFIC_CLASS). Väylät
    katkaistaan solmuihin, joissa ne yhtyvät toisiin ajoteihin, ja kaksisuuntaisesta tulee linkki
    kumpaankin suuntaan. Bussikaista (traffic_bus_lanes) jätetään muun liikenteen kaistoista pois
    (OSM:n kaistamäärässä se on mukana) ja merkitään lipulla. Palauttaa (linkit, solmujen paikat,
    solmut, joihin liittyy muita ajoteitä (huoltotiet, pihat), liikennevalojen solmut → suunta tai None)."""
    ways, _ = landcover_osm()
    picked, uses_other = [], collections.Counter()
    for tags, pts, ids in ways:
        hw = tags.get("highway", "")
        if hw in TRAFFIC_CLASS and tags.get("area") != "yes" and len(pts) >= 2 \
                and all(tags.get(k) not in ("no", "private") for k in ("access", "motor_vehicle", "vehicle")):
            picked.append((tags, pts, ids))
        elif hw.replace("_link", "") in VEHICLE_ROADS or hw == "service":
            for nid in set(ids):
                uses_other[nid] += 1
    uses = collections.Counter(nid for _, _, ids in picked for nid in ids)
    w, s, e, n = ESPOO_LONLAT
    query = f'[out:json][timeout:120];node["highway"="traffic_signals"]({s},{w},{n},{e});out;'
    # Valon suunta (forward tai backward väylän suuntaan nähden, muuten kumpikin); hätäajoneuvojen,
    # raitiovaunujen ja siltojen valot ovat yleensä pimeinä, joten niitä ei oteta mukaan.
    signals = {}
    with open(overpass_post(query, os.path.join(CACHE, "liikennevalot_osm.json")), encoding="utf-8") as fh:
        for el in json.load(fh)["elements"]:
            t = el.get("tags", {})
            if el["type"] != "node" or t.get("traffic_signals") in ("emergency", "tram_priority", "bridge", "level_crossing"):
                continue
            d = t.get("traffic_signals:direction") or t.get("direction")
            signals[el["id"]] = d if d in ("forward", "backward") else None
    links, where = [], {}
    for tags, pts, ids in picked:
        rev = tags.get("oneway") == "-1"
        if rev:
            pts, ids = pts[::-1], ids[::-1]
        cut = [0] + [i for i in range(1, len(ids) - 1) if uses[ids[i]] > 1 or uses_other[ids[i]]] + [len(ids) - 1]
        hw = tags["highway"]
        base = hw.replace("_link", "")
        oneway = road_oneway(tags) or tags.get("oneway") == "-1"
        lanes = road_lanes(tags)
        width = TRAFFIC_LINK_LANE if hw.endswith("_link") else LANE_ROADS.get(base, TRAFFIC_STREET_LANE)
        try:
            limit = int(re.match(r"\d+", tags.get("maxspeed", "")).group())
        except AttributeError:
            limit = TRAFFIC_SPEED[hw]
        flags = (1 if tags.get("bridge") not in (None, "no") else 0) | (2 if osm_covered(tags) else 0) \
            | (4 if tags.get("junction") in ("roundabout", "circular") else 0)
        name = tags.get("name:fi") or tags.get("name") or None
        if oneway:
            dirs = [(1, lanes)]
        else:
            fwd = int(tags["lanes:forward"]) if tags.get("lanes:forward", "").isdigit() else max(1, (lanes + 1) // 2)
            bwd = int(tags["lanes:backward"]) if tags.get("lanes:backward", "").isdigit() else max(1, lanes - fwd)
            dirs = [(1, fwd), (-1, bwd)]
        for a, b in zip(cut, cut[1:]):
            seg_pts, seg_ids = pts[a:b + 1], ids[a:b + 1]
            for nid, p in zip(seg_ids, seg_pts):
                where[nid] = p
            pair = []
            for sign, nl in dirs:
                p_, i_ = (seg_pts, seg_ids) if sign > 0 else (seg_pts[::-1], seg_ids[::-1])
                nl, (nb, has_bus) = max(1, nl), traffic_bus_lanes(tags, sign > 0, oneway)
                bus = min(nb, nl - 1)
                pair.append(len(links))
                links.append({
                    "pts": p_, "ids": i_, "luokka": TRAFFIC_CLASS[hw], "kaistat": nl - bus,
                    # Oikeanpuoleisimman kaistan keskikohta keskilinjasta oikealle: yksisuuntaisella ajorata on
                    # keskilinjan kohdalla, kaksisuuntaisella menosuunnan kaistat ovat keskilinjan oikealla puolella.
                    # Bussikaistat ovat oikeassa reunassa, joten muun liikenteen kaistat alkavat niiden vasemmalta.
                    "o0": ((nl - 1) / 2 if oneway else nl - 0.5) * width - bus * width,
                    "leveys": width, "rajoitus": limit, "liput": flags | (8 if has_bus else 0), "nimi": name, "pari": None,
                    "suunnat": traffic_turns(tags, sign > 0, oneway, nl, bus),
                    "myota": (sign > 0) != rev,  # kulkee OSM-väylän suuntaan
                })
            if len(pair) == 2:
                links[pair[0]]["pari"], links[pair[1]]["pari"] = pair[1], pair[0]
    return links, where, {nid for nid, c in uses_other.items() if c}, signals


def traffic_stations(links):
    """LAM-asemat, jotka ovat pääväylien ajoradoilla: [(asema, tiedot, [(linkki, s) tai None suunnille 1 ja 2])].
    Suunta 1 on tieosoitteen kasvusuunta, jonka ilmansuunta on aseman bearing. Asema kytketään lähimpään
    samansuuntaiseen ajorataan (LAM_REACH, LAM_TURN): pääteiden asemat pääväylille ja rampeille numeroitujen
    teiden (tienumero yli 1000) asemat rampeille, jos sellainen on lähempänä."""
    raw = json.loads(lam_get("/stations", os.path.join(CACHE, "lam_asemat.json")))
    grid = collections.defaultdict(list)
    for k, l in enumerate(links):
        acc = 0.0
        for (ax, ay), (bx, by) in zip(l["pts"], l["pts"][1:]):
            ln = math.hypot(bx - ax, by - ay)
            for cx in range(int((min(ax, bx) - LAM_REACH) // 50), int((max(ax, bx) + LAM_REACH) // 50) + 1):
                for cy in range(int((min(ay, by) - LAM_REACH) // 50), int((max(ay, by) + LAM_REACH) // 50) + 1):
                    grid[(cx, cy)].append((k, ax, ay, bx, by, acc))
            acc += ln
    out = []
    for f in raw["features"]:
        p = f["properties"]
        if p.get("collectionStatus") != "GATHERING" or p.get("bearing") is None:
            continue
        x, y = stream_xy(*f["geometry"]["coordinates"][:2])
        cands = grid.get((int(x // 50), int(y // 50)))
        if not cands:
            continue
        info = json.loads(lam_get(f"/stations/{p['id']}", os.path.join(CACHE, "lam_asemat", f"{p['id']}.json")))["properties"]
        ramp_road = (info.get("roadAddress") or {}).get("roadNumber", 0) > 1000
        dirs = []
        for d in (1, 2):
            h = math.radians(p["bearing"] + (0 if d == 1 else 180))
            hx, hy = math.sin(h), math.cos(h)
            best, best_score = None, LAM_REACH + 30
            for k, ax, ay, bx, by, acc in cands:
                dx, dy = bx - ax, by - ay
                ln = math.hypot(dx, dy)
                if not ln or (dx * hx + dy * hy) / ln < math.cos(math.radians(LAM_TURN)):
                    continue
                t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / ln ** 2))
                dist = math.hypot(ax + dx * t - x, ay + dy * t - y)
                if dist > LAM_REACH:
                    continue
                cls = links[k]["luokka"]
                if cls > 2:
                    continue  # LAM-pisteet ovat pääteillä, eivät kaduilla
                score = dist + (0 if (cls == 1) == ramp_road and cls < 2 else 15 if cls == 2 and not ramp_road else 30)
                if score < best_score:
                    best, best_score = (k, acc + t * ln), score
            dirs.append(best)
        if any(dirs):
            out.append((p, info, dirs))
    return out


def traffic_volumes(links):
    """Espoon liikennemäärät (arkivuorokausiliikenne, viimeisin laskentavuosi) ajoradoille: ajorata
    kytketään lähimpään samansuuntaiseen liikennemääräosuuteen (TRAFFIC_KAVL_REACH) kolmen kohdan
    enemmistöllä. Jos osuudelle kytkeytyy ajoratoja molempiin suuntiin (kaksisuuntainen katu tai
    erilliset ajoradat), kumpikin suunta saa puolet. Palauttaa [[ajorata, ajon./vrk, aamuhuippu %,
    iltahuippu %, raskas %], ...]."""
    path = os.path.join(OUT, "autoliikenne.geojson")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as fh:
        feats = json.load(fh)["features"]
    grid, info = collections.defaultdict(list), {}
    for fid, f in enumerate(feats):
        p = f["properties"]
        kavl = next((p.get(f"Liikennemäärä_KAVL_{y}") for y in (2025, 2024, 2023, 2022, 2021) if p.get(f"Liikennemäärä_KAVL_{y}")), None)
        if not kavl or f["geometry"]["type"] != "LineString":
            continue
        info[fid] = (kavl, p.get("Aamuhuipputunnin_määrä_pros") or 0, p.get("Iltahuipputunnin_määrä_pros") or 0,
                     p.get("Raskaanliikenteen_määrä_pros") or 0)
        pts = [stream_xy(*c[:2]) for c in f["geometry"]["coordinates"]]
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            for cx in range(int((min(ax, bx) - TRAFFIC_KAVL_REACH) // 50), int((max(ax, bx) + TRAFFIC_KAVL_REACH) // 50) + 1):
                for cy in range(int((min(ay, by) - TRAFFIC_KAVL_REACH) // 50), int((max(ay, by) + TRAFFIC_KAVL_REACH) // 50) + 1):
                    grid[(cx, cy)].append((fid, ax, ay, bx, by))
    hits = collections.defaultdict(list)
    for k, l in enumerate(links):
        pts, votes = l["pts"], collections.Counter()
        total = sum(math.hypot(bx - ax, by - ay) for (ax, ay), (bx, by) in zip(pts, pts[1:]))
        for frac in (0.25, 0.5, 0.75):
            x, y = traffic_point_at(pts, total * frac, False)
            hx, hy = traffic_point_at(pts, min(total, total * frac + 5), False)
            tx, ty = hx - x, hy - y
            tl = math.hypot(tx, ty) or 1.0
            best, best_d = None, TRAFFIC_KAVL_REACH
            for fid, ax, ay, bx, by in grid.get((int(x // 50), int(y // 50)), ()):
                dx, dy = bx - ax, by - ay
                ln = math.hypot(dx, dy)
                if not ln:
                    continue
                cos = (dx * tx + dy * ty) / (ln * tl)
                if abs(cos) < 0.8:
                    continue
                t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / ln ** 2))
                d = math.hypot(ax + dx * t - x, ay + dy * t - y)
                if d < best_d:
                    best, best_d = (fid, 1 if cos > 0 else -1), d
            if best:
                votes[best] += 1
        if votes:
            (fid, sign), n = votes.most_common(1)[0]
            if n >= 2 or total < 40:
                hits[fid].append((k, sign))
    out = []
    for fid, ks in hits.items():
        kavl, aamu, ilta, raskas = info[fid]
        share = 0.5 if len({sign for _, sign in ks}) > 1 else 1.0
        out += [[k, round(kavl * share), aamu, ilta, raskas] for k, _ in ks]
    return out


def lot_slots(rings, obst, limit):
    """Pysäköintialueen ruudut [(x, y, hx, hy), ...]: autot rinnakkain riveissä alueen reunojen
    pääsuuntaan (ring_dirs) poikittain, kapealla (alle 5 m) kadunvarsialueella peräkkäin sen
    suuntaisesti. Ruudun kulmat ovat alueen sisällä, eikä auto ole tiellä, rakennuksessa tai toisen
    päällä (SlotObstacles). Suunnista valitaan se, jolle mahtuu eniten autoja."""
    ring = rings[0]
    ax = sum(p[0] for p in ring[:-1]) / (len(ring) - 1)
    ay = sum(p[1] for p in ring[:-1]) / (len(ring) - 1)
    best = []
    for ux, uy in ring_dirs(ring, (ax, ay))[:2]:
        nx, ny = -uy, ux
        us = [(x - ax) * ux + (y - ay) * uy for x, y in ring]
        vs = [(x - ax) * nx + (y - ay) * ny for x, y in ring]
        if max(vs) - min(vs) < 5.0:  # kapea: peräkkäin
            hx, hy, pitch, rows = ux, uy, 6.0, [(min(vs) + max(vs)) / 2]
            cols = [min(us) + 3.0 + k * pitch for k in range(int((max(us) - min(us) - 6.0) / pitch) + 1)]
        else:  # poikittain riveissä
            hx, hy, pitch = nx, ny, SLOT_PITCH
            rows = [min(vs) + 2.5 + k * ROW_PITCH for k in range(int((max(vs) - min(vs) - 5.0) / ROW_PITCH) + 1)]
            cols = [min(us) + 1.4 + k * pitch for k in range(int((max(us) - min(us) - 2.8) / pitch) + 1)]
        out = []
        for j, v in enumerate(rows):
            sign = 1 if j % 2 else -1  # rivit vuorotellen keula eri suuntiin
            for u in cols:
                cx, cy = ax + ux * u + nx * v, ay + uy * u + ny * v
                car = (cx, cy, hx * sign, hy * sign)
                L, W = CAR_HALF
                corners = [(cx + hx * a * L + hy * b * W, cy + hy * a * L - hx * b * W) for a in (-1, 1) for b in (-1, 1)]
                if all(point_in_polygon(x, y, rings) for x, y in corners) and obst.free(car):
                    out.append(car)
        if len(out) > len(best):
            best = out
    best = best[:limit]
    for car in best:
        obst.take(car)
    return best


def traffic_parking(links, ways):
    """Pysäköintialueet (OSM amenity=parking; pysäköintilaitokset ja ajoneuvoilta kielletyt eivät)
    ruutuineen (lot_slots) ja kytkentöineen katujen ajoratoihin: alue kytketään enintään
    TRAFFIC_PARK_LINKS lähimpään kadun (luokka vähintään 2, ei silta eikä tunneli) ajorataan, joiden
    keskilinja on enintään TRAFFIC_PARK_REACH metrin päässä sen reunasta, kohtaan, jota alueen reuna on
    lähimpänä. Ruudut eivät ole teillä (myös alueen ajoväylät) eivätkä rakennuksissa, eikä kytketyltä
    ajoradalta ruutuun ajava pysäköintiliike vie autoa rakennuksen päälle (maneuver_clear). Palauttaa
    (ruudut alueittain, kytkennät [[ajorata, matka alusta (m), alue], ...])."""
    w, s, e, n = ESPOO_LONLAT
    query = (f'[out:json][timeout:300];(way["amenity"="parking"]({s},{w},{n},{e});'
             f'relation["amenity"="parking"]({s},{w},{n},{e}););out tags geom;')
    with open(overpass_post(query, os.path.join(CACHE, "pysakointialueet_osm.json")), encoding="utf-8") as fh:
        elements = json.load(fh)["elements"]
    covered = ("underground", "multi-storey", "rooftop")
    areas = []
    for el in elements:
        tags = el.get("tags", {})
        if tags.get("parking") in covered or tags.get("access") == "no":
            continue
        if el["type"] == "relation":
            outer = [[(p["lon"], p["lat"]) for p in m["geometry"]] for m in el.get("members", [])
                     if m["type"] == "way" and m.get("role") == "outer" and m.get("geometry")]
            areas += [[[local_xy(*p) for p in ring]] for ring in join_rings(outer)]
        elif len(el.get("geometry", [])) >= 4:
            pts = [local_xy(p["lon"], p["lat"]) for p in el["geometry"]]
            if pts[0] == pts[-1]:
                areas.append([pts])
    reach = TRAFFIC_PARK_REACH
    grid = collections.defaultdict(list)
    for k, l in enumerate(links):
        if l["luokka"] < 2 or l["liput"] & 3:
            continue
        acc = 0.0
        for (ax, ay), (bx, by) in zip(l["pts"], l["pts"][1:]):
            for cx in range(int((min(ax, bx) - reach) // 50), int((max(ax, bx) + reach) // 50) + 1):
                for cy in range(int((min(ay, by) - reach) // 50), int((max(ay, by) + reach) // 50) + 1):
                    grid[(cx, cy)].append((k, ax, ay, bx, by, acc))
            acc += math.hypot(bx - ax, by - ay)
    attached = []
    for rings in areas:
        ring = rings[0]
        xs, ys = [p[0] for p in ring], [p[1] for p in ring]
        near = {}
        seen = set()
        for cx in range(int((min(xs) - reach) // 50), int((max(xs) + reach) // 50) + 1):
            for cy in range(int((min(ys) - reach) // 50), int((max(ys) + reach) // 50) + 1):
                for seg in grid.get((cx, cy), ()):
                    if seg in seen:
                        continue
                    seen.add(seg)
                    k, ax, ay, bx, by, acc = seg
                    d = min(seg_seg_dist(ax, ay, bx, by, *ring[i], *ring[i + 1]) for i in range(len(ring) - 1))
                    if d > reach or d >= near.get(k, (reach + 1,))[0]:
                        continue
                    # Kohta ajoradalla: alueen lähimmän kärkipisteen projektio.
                    ln2 = (bx - ax) ** 2 + (by - ay) ** 2 or 1.0
                    px, py = min(ring, key=lambda q: seg_seg_dist(q[0], q[1], q[0], q[1], ax, ay, bx, by))
                    t = max(0.0, min(1.0, ((px - ax) * (bx - ax) + (py - ay) * (by - ay)) / ln2))
                    near[k] = (d, acc + t * math.sqrt(ln2))
        if near:
            attached.append((rings, sorted(near.items(), key=lambda kv: kv[1][0])[:TRAFFIC_PARK_LINKS]))
    obst = SlotObstacles()
    for tags, pts, _ in ways:
        half = road_half(tags)
        if half is not None and "highway" in tags:
            for (ax, ay), (bx, by) in zip(pts, pts[1:]):
                obst.add_seg(ax, ay, bx, by, half + CAR_R + 0.3)
    # Rakennukset alueiden ja niiden kytkentöjen lähellä.
    cells, m = set(), TRAFFIC_PARK_REACH + 10
    for rings, _ in attached:
        xs, ys = [p[0] for p in rings[0]], [p[1] for p in rings[0]]
        cells |= box_cells(min(xs) - m, min(ys) - m, max(xs) + m, max(ys) + m)
    add_buildings_near(obst, cells)
    lots, joins, cut = [], [], collections.Counter()
    for rings, near in attached:
        slots = lot_slots(rings, obst, TRAFFIC_PARK_SLOTS)
        if not slots:
            continue
        # Kytkentä kelpaa, jos vähintään puoleen ruuduista pääsee rakennusten läpi ajamatta; ruudut, joihin
        # pääsee kaikilta kelpaavilta kytkennöiltä.
        ok = []
        for k, (_, at) in near:
            reach = [maneuver_clear(obst, links[k], at, car) for car in slots]
            if sum(reach) * 2 >= len(slots):
                ok.append((k, at, reach))
            else:
                cut["kytkentä"] += 1
        keep = [i for i in range(len(slots)) if ok and all(r[i] for _, _, r in ok)]
        cut["ruutu"] += len(slots) - len(keep)
        if not keep:
            continue
        for k, at, _ in ok:
            joins.append([k, at, len(lots)])
        lots.append([slots[i] for i in keep])
    log(f"  pysäköintialueita {len(areas)}, kadun varrella ruutuineen {len(lots)}, ruutuja {sum(map(len, lots))} "
        f"(rakennuksen läpi kulkevan pysäköintiliikkeen vuoksi pois {cut['kytkentä']} kytkentää ja {cut['ruutu']} ruutua)")
    return lots, sorted(joins)


def maneuver_clear(obst, l, at, car):
    """Kulkeeko pysäköintiliike ajoradalta l (kohta at, oikeanpuoleisin kaista) ruutuun car ja takaisin
    rakennusten ulkopuolella koko auton pohjalla (CAR_HALF; liikennemalli.js:n startPark ja startUnpark:
    kaari ajoradalta ruudun eteen PARK_AISLE m ja siitä suoraan ruutuun; pysäköivä kääntyy noin 3 m ennen
    kytkentäkohtaa, ja lähtijä peruuttaa ruudun eteen kääntyen kohti ajorataa)."""
    sx, sy, hx, hy = car
    qx, qy = sx - hx * PARK_AISLE, sy - hy * PARK_AISLE
    length = sum(math.hypot(bx - ax, by - ay) for (ax, ay), (bx, by) in zip(l["pts"], l["pts"][1:]))
    # Asennot (keskipiste ja suunta): ruutuun suoraan eteenpäin, ja kaaret ajoradalta ja ajoradalle.
    poses = [(qx + (sx - qx) * u / 10, qy + (sy - qy) * u / 10, hx, hy) for u in range(11)]
    for s_r, leave in ((at - 3.3, False), (min(max(at, min(2.3, length / 2)), max(length - 2.4, length / 2)), True)):
        x, y, tx, ty = polyline_frame(l["pts"], s_r)
        rx, ry = x + ty * l["o0"], y - tx * l["o0"]
        d = math.hypot(qx - rx, qy - ry) or 1.0
        k = d / 3
        if leave:
            ux, uy = (rx - qx) / d, (ry - qy) / d
            a0 = math.atan2(hx, hy)
            da = (math.atan2(ux, uy) - a0 + math.pi) % (2 * math.pi) - math.pi
            poses += [(sx + (qx - sx) * u / 10, sy + (qy - sy) * u / 10, math.sin(a0 + da * u / 10), math.cos(a0 + da * u / 10))
                      for u in range(11)]
            ctrl = [(qx, qy), (qx + ux * k, qy + uy * k), (rx - tx * k, ry - ty * k), (rx, ry)]
        else:
            ctrl = [(rx, ry), (rx + tx * k, ry + ty * k), (qx - hx * k, qy - hy * k), (qx, qy)]
        (x0, y0), (x1, y1), (x2, y2), (x3, y3) = ctrl
        n = int(d) + 4
        for i in range(n + 1):
            u = i / n
            v = 1 - u
            dx = 3 * v * v * (x1 - x0) + 6 * v * u * (x2 - x1) + 3 * u * u * (x3 - x2)
            dy = 3 * v * v * (y1 - y0) + 6 * v * u * (y2 - y1) + 3 * u * u * (y3 - y2)
            ln = math.hypot(dx, dy) or 1.0
            poses.append((v ** 3 * x0 + 3 * v * v * u * x1 + 3 * v * u * u * x2 + u ** 3 * x3,
                          v ** 3 * y0 + 3 * v * v * u * y1 + 3 * v * u * u * y2 + u ** 3 * y3, dx / ln, dy / ln))
    return not any(obst.car_in_building(*p, *CAR_HALF) for p in poses)


def box_cells(x0, y0, x1, y1):
    """Suorakulmion 100 m:n ruudut."""
    return {(gx, gy) for gx in range(int(x0 // 100), int(x1 // 100) + 1) for gy in range(int(y0 // 100), int(y1 // 100) + 1)}


def add_buildings_near(obst, cells, added=None):
    """Rakennukset (rakennukset.geojson) esteiksi, jos niiden rajaava suorakulmio osuu 100 m:n ruutuihin
    cells (ison rakennuksen ensimmäinen kärkipiste voi olla kaukana). added: jo lisätyt (kohde, osa), joita
    ei lisätä uudelleen (täydennetään)."""
    with open(os.path.join(OUT, "rakennukset.geojson"), encoding="utf-8") as fh:
        for i, f in enumerate(json.load(fh)["features"]):
            for j, poly in enumerate(geom_polygons(f["geometry"])):
                if added is not None and (i, j) in added:
                    continue
                rings = [[local_xy(*p) for p in ring] for ring in poly]
                xs, ys = [p[0] for p in rings[0]], [p[1] for p in rings[0]]
                if not cells.isdisjoint(box_cells(min(xs), min(ys), max(xs), max(ys))):
                    obst.add_building(rings)
                    if added is not None:
                        added.add((i, j))


def traffic_dead_ends(links):
    """Umpikujan pää (solmu, johon tulee vain ajorata ja josta lähtee vain sen pari) siirretään taaksepäin
    lähimpään kohtaan, jossa liikennemalli.js:n U-käännös (startTurn: kaari oikeanpuoleisimmalta kaistalta
    vastakkaisen ajoradan oikeanpuoleisimmalle kaistalle) mahtuu rakennusten ohi henkilö- ja pakettiautolla:
    ajorata lyhenee lopusta ja pari alusta, enintään TRAFFIC_TURN_PULL m ja niin, että ajoradasta jää
    vähintään 6 m. Lyhyt (alle 10 m) umpikujan pätkä, jossa käännös ei mahdu (esim. kadun pää pihatien
    liittymän jälkeen), poistetaan, jolloin edellisestä ajoradasta tulee umpikuja."""
    obst, added = SlotObstacles(), set()

    def clear(L, P, length, pull):
        for car_len in (4.2, 4.9, 5.3):
            ax, ay, tax, tay = polyline_frame(L["pts"], max(0.0, length - car_len / 2 - pull))
            bx, by, nx, ny = polyline_frame(P["pts"], car_len / 2 + 1 + pull)
            _, _, tbx, tby = polyline_frame(P["pts"], pull)
            ax, ay, bx, by = ax + tay * L["o0"], ay - tax * L["o0"], bx + ny * P["o0"], by - nx * P["o0"]
            k = max(2.0, 0.6 * math.hypot(bx - ax, by - ay))
            x0, y0, x1, y1, x2, y2, x3, y3 = ax, ay, ax + tax * k, ay + tay * k, bx - tbx * k, by - tby * k, bx, by
            for i in range(41):
                u = i / 40
                v = 1 - u
                dx = 3 * v * v * (x1 - x0) + 6 * v * u * (x2 - x1) + 3 * u * u * (x3 - x2)
                dy = 3 * v * v * (y1 - y0) + 6 * v * u * (y2 - y1) + 3 * u * u * (y3 - y2)
                ln = math.hypot(dx, dy) or 1.0
                if obst.car_in_building(v ** 3 * x0 + 3 * v * v * u * x1 + 3 * v * u * u * x2 + u ** 3 * x3,
                                        v ** 3 * y0 + 3 * v * v * u * y1 + 3 * v * u * u * y2 + u ** 3 * y3,
                                        dx / ln, dy / ln, car_len / 2, CAR_HALF[1]):
                    return False
        return True

    moved, dropped = [], 0
    for _ in range(3):
        ins, outs = collections.defaultdict(list), collections.defaultdict(list)
        for k, l in enumerate(links):
            outs[l["ids"][0]].append(k)
            ins[l["ids"][-1]].append(k)
        dead = [(k, l["pari"]) for k, l in enumerate(links)
                if l["pari"] is not None and ins[l["ids"][-1]] == [k] and outs[l["ids"][-1]] == [l["pari"]]]
        ends = [links[k]["pts"][-1] for k, _ in dead]
        add_buildings_near(obst, set().union(*(box_cells(x - 40, y - 40, x + 40, y + 40) for x, y in ends)), added)
        stuck, drop = 0, set()
        for k, p in dead:
            L, P = links[k], links[p]
            length = sum(math.hypot(bx - ax, by - ay) for (ax, ay), (bx, by) in zip(L["pts"], L["pts"][1:]))
            pull = next((d for d in range(TRAFFIC_TURN_PULL + 1) if d <= length - 6 and clear(L, P, length, d)), None)
            if pull is None and length < 10:
                drop |= {k, p}
            elif pull is None:
                stuck += 1
            elif pull:
                # Loppu (ja parin alku) katkaistaan; solmun tunnus säilyy, joten kytkennät pysyvät.
                L["pts"], L["ids"] = polyline_cut(L["pts"], L["ids"], length - pull, True)
                P["pts"], P["ids"] = polyline_cut(P["pts"], P["ids"], pull, False)
                moved.append(pull)
        if not drop:
            break
        dropped += len(drop) // 2
        keep = [k for k in range(len(links)) if k not in drop]
        index = {k: i for i, k in enumerate(keep)}
        links[:] = [links[k] for k in keep]
        for l in links:
            if l["pari"] is not None:
                l["pari"] = index[l["pari"]]
    log(f"  umpikujia {len(dead)}: U-käännöksen kohta siirretty rakennuksen vuoksi {len(moved)} "
        f"(keskimäärin {sum(moved) / max(1, len(moved)):.0f} m), lyhyitä pätkiä pois {dropped}, ei mahdu {stuck}")


def polyline_cut(pts, ids, s, keep_start):
    """Murtoviiva (pisteet ja solmujen tunnukset) katkaistuna matkan s kohdalta: alku (keep_start) tai
    loppu. Katkaisukohta saa poistettavan pään solmun tunnuksen."""
    acc, j = 0.0, len(pts) - 1
    for i, ((ax, ay), (bx, by)) in enumerate(zip(pts, pts[1:])):
        acc += math.hypot(bx - ax, by - ay)
        if acc > s + 1e-6:
            j = i + 1  # pisteitä ennen katkaisukohtaa
            break
    cut = polyline_frame(pts, s)[:2]
    if keep_start:
        if j > 1 and math.hypot(cut[0] - pts[j - 1][0], cut[1] - pts[j - 1][1]) < 0.05:
            j -= 1
        return pts[:j] + [cut], ids[:j] + [ids[-1]]
    if j < len(pts) - 1 and math.hypot(cut[0] - pts[j][0], cut[1] - pts[j][1]) < 0.05:
        j += 1
    return [cut] + pts[j:], [ids[0]] + ids[j:]


def polyline_frame(pts, s):
    """Kohta murtoviivalla matkan s päässä (rajattuna) ja sen suunta: (x, y, tx, ty)."""
    acc = 0.0
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        ln = math.hypot(bx - ax, by - ay)
        if ln and (s <= acc + ln or (bx, by) == pts[-1]):
            t = max(0.0, min(1.0, (s - acc) / ln))
            return ax + (bx - ax) * t, ay + (by - ay) * t, (bx - ax) / ln, (by - ay) / ln
        acc += ln
    (ax, ay), (bx, by) = pts[-2], pts[-1]
    ln = math.hypot(bx - ax, by - ay) or 1.0
    return bx, by, (bx - ax) / ln, (by - ay) / ln


def traffic_bus_stops(links):
    """Bussipysäkit (OSM highway=bus_stop) ajoradoille: pysäkki kuuluu ajoradalle, jonka oikealla
    puolella se on lähimpänä oikeanpuoleisimman kaistan reunaa (enintään TRAFFIC_BUS_STOP_REACH metriä).
    Kaksisuuntaisen kadun pysäkki kuuluu siis vain sen suunnan ajoradalle, jonka puolella se on.
    Palauttaa [[ajorata, matka ajoradan alusta (m)], ...]."""
    w, s, e, n = ESPOO_LONLAT
    query = (f'[out:json][timeout:120];(node["highway"="bus_stop"]({s},{w},{n},{e});'
             f'node["public_transport"="platform"]["bus"="yes"]({s},{w},{n},{e}););out;')
    with open(overpass_post(query, os.path.join(CACHE, "bussipysakit_osm.json")), encoding="utf-8") as fh:
        stops = {el["id"]: stream_xy(el["lon"], el["lat"]) for el in json.load(fh)["elements"] if el["type"] == "node"}
    reach = TRAFFIC_BUS_STOP_REACH + 15
    grid = collections.defaultdict(list)
    for k, l in enumerate(links):
        acc = 0.0
        for (ax, ay), (bx, by) in zip(l["pts"], l["pts"][1:]):
            for cx in range(int((min(ax, bx) - reach) // 50), int((max(ax, bx) + reach) // 50) + 1):
                for cy in range(int((min(ay, by) - reach) // 50), int((max(ay, by) + reach) // 50) + 1):
                    grid[(cx, cy)].append((k, ax, ay, bx, by, acc))
            acc += math.hypot(bx - ax, by - ay)
    out = []
    for x, y in stops.values():
        best, best_d = None, TRAFFIC_BUS_STOP_REACH
        for k, ax, ay, bx, by, acc in grid.get((int(x // 50), int(y // 50)), ()):
            dx, dy = bx - ax, by - ay
            ln = math.hypot(dx, dy)
            if not ln:
                continue
            t = ((x - ax) * dx + (y - ay) * dy) / ln ** 2
            if not -0.05 <= t <= 1.05:
                continue
            l = links[k]
            lat = ((x - ax) * dy - (y - ay) * dx) / ln  # oikealle menosuuntaan nähden
            if lat < l["o0"] - 1.0:
                continue  # vasemmalla: vastakkaisen suunnan pysäkki
            d = abs(lat - l["o0"] - l["leveys"] / 2)
            if d < best_d:
                best, best_d = (k, acc + max(0.0, min(1.0, t)) * ln), d
        if best:
            out.append([best[0], best[1]])
    return sorted(out)


class LandcoverAt:
    """Maanpeiteluokka (luokka + 1, 0 = ei tietoa) paikallisessa pisteessä (x, y) tarkoista luokkaruuduista
    (build_landcover); ruudut luetaan tarvittaessa."""

    def __init__(self):
        with open(os.path.join(PUBLIC_DATA, "maanpeite.json"), encoding="utf-8") as fh:
            flat = json.load(fh)["tasaiset"].get(str(LANDCOVER_ZOOM), [])
        self.flat = {(flat[i], flat[i + 1]): flat[i + 2] for i in range(0, len(flat), 3)}
        self.tiles = {}

    def __call__(self, x, y):
        import numpy as np
        from PIL import Image
        n = 2 ** LANDCOVER_ZOOM
        X, Y = merc_unit(24.7 + x / 55462.0, 60.2 + y / 111415.0)
        tx, ty = int(X * n), int(Y * n)
        t = self.tiles.get((tx, ty))
        if t is None:
            path = os.path.join(TILES, "maanpeite", str(LANDCOVER_ZOOM), str(tx), f"{ty}.webp")
            t = np.asarray(Image.open(path).convert("RGB"))[..., 0].copy() if os.path.exists(path) else self.flat.get((tx, ty), 0)
            self.tiles[(tx, ty)] = t
        if isinstance(t, int):
            return t
        px = t.shape[0]
        return int(t[min(px - 1, int((Y * n - ty) * px)), min(px - 1, int((X * n - tx) * px))])


def traffic_signal_poles(links, where, signals):
    """Liikennevalojen pysäytysviivat ja opastinten tolpat piirretyn ajoradan ulkopuolelle (signals:
    [(ajorata, pysäytysviiva m, valosolmu)]). OSM:ssä valosolmu on usein risteyksen keskellä tai
    tulosuunnan pysäytysviivalla ilman suuntaa, jolloin se koskee myös risteyksestä poistuvia.
    - Poistumissuunnan valo jätetään pois: sama solmu on vastakkaisen ajoradan valo, ja ajorata alkaa
      enintään 25 m ennen sitä risteyksestä, johon tulee valo-ohjattu ajorata myös muulta suunnalta.
    - Suojatien jälkeen oleva pysäytysviiva siirretään TRAFFIC_CROSSWALK_STOP m ennen suojatietä
      (kantakartan aineiston suojatiet, build_landcover_lines), jos suojatie on enintään 10 m viivan takana
      (risteyksen lähellä 16 m). Risteyksen keskellä oleva viiva, jonka kohdalla ajoradan reuna on levennyt
      yli 3 m (risteävä tie tai kulman kaari), siirretään kohtaan, jossa reuna on vielä tavallinen.
    - Oikea tolppa on TRAFFIC_POLE_GAP m ajoradan reunan ulkopuolella: reuna on ensimmäinen kantakartan
      ajoradan reunaviiva tai maanpeitteen (build_landcover) tien raja oikeanpuoleisimman kaistan reunasta
      ulospäin. Vasen tolppa (risteysalueen läpi vasemmalle kääntyvien nuoliopastin) on korokkeella, jos
      vasemmanpuoleisimman kaistan vieressä on muuta kuin tietä.
    Palauttaa [[ajorata, pysäytysviiva (dm), valosolmu, oikea tolppa, vasen tolppa tai None], ...]; tolpat
    desimetreinä keskilinjasta oikealle (None, jos reunaa ei löytynyt)."""
    import bisect
    land = LandcoverAt() if os.path.exists(os.path.join(PUBLIC_DATA, "maanpeite.json")) else None
    road = (LANDCOVER_CLASSES.index("paallystamaton_tie") + 1, LANDCOVER_CLASSES.index("paallystetty_tie") + 1)
    lines = {"ajorata": [], "suojatie": []}
    path = os.path.join(OUT, "pelimaasto_kanta.geojson")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            for row in fh:  # kohde riviä kohden
                if '"k":"ajorata"' in row or '"k":"suojatie"' in row:
                    f = json.loads(row)
                    lines[f["properties"]["k"]].append([local_xy(*p) for p in f["geometry"]["coordinates"]])
    else:
        log("  data/pelimaasto_kanta.geojson puuttuu (pelimaasto): valojen tolpat vain maanpeitteen mukaan")
    curbs, walks = segment_grid(lines["ajorata"]), segment_grid(lines["suojatie"])
    arms = collections.defaultdict(set)
    for l in links:
        arms[l["ids"][0]].add(l["ids"][-1])
        arms[l["ids"][-1]].add(l["ids"][0])
    cum = {}

    def along(k):
        if k not in cum:
            acc = [0.0]
            for (ax, ay), (bx, by) in zip(links[k]["pts"], links[k]["pts"][1:]):
                acc.append(acc[-1] + math.hypot(bx - ax, by - ay))
            cum[k] = acc
        return cum[k]

    def frame(k, s):
        """Kohta matkalla s ja normaali oikealle."""
        acc, pts = along(k), links[k]["pts"]
        j = max(0, min(len(acc) - 2, bisect.bisect_right(acc, s) - 1))
        (ax, ay), (bx, by) = pts[j], pts[j + 1]
        ln = acc[j + 1] - acc[j] or 1.0
        t = (s - acc[j]) / ln
        return ax + (bx - ax) * t, ay + (by - ay) * t, (by - ay) / ln, -(bx - ax) / ln

    def edge(k, s, lat0, side, start, reach):
        """Ajoradan reuna kohdasta lat0 sivulle side (1 oikealle, -1 vasemmalle) välillä start–reach:
        ensimmäinen reunaviiva tai vähintään 0,5 m muuta kuin tietä. Etäisyys lat0:sta tai None."""
        x, y, nx, ny = frame(k, s)
        x, y, nx, ny = x + nx * lat0, y + ny * lat0, nx * side, ny * side
        best, mid = reach, (start + reach) / 2
        for (ax, ay), (bx, by) in curbs(x + nx * mid, y + ny * mid, reach - mid + 1):
            ex, ey = bx - ax, by - ay
            den = nx * ey - ny * ex
            if den:
                t = ((ax - x) * ey - (ay - y) * ex) / den
                u = ((ax - x) * ny - (ay - y) * nx) / den
                if start <= t < best and 0 <= u <= 1:
                    best = t
        if land:
            d, off = start, 0
            while d < best:
                off = 0 if land(x + nx * d, y + ny * d) in road else off + 1
                if off == 2:
                    best = d - 0.25
                    break
                d += 0.25
        return best if best < reach else None

    def crosswalks(k):
        out, acc = [], 0.0
        for (ax, ay), (bx, by) in zip(links[k]["pts"], links[k]["pts"][1:]):
            dx, dy = bx - ax, by - ay
            ln = math.hypot(dx, dy)
            for (cx, cy), (ex, ey) in walks((ax + bx) / 2, (ay + by) / 2, ln / 2 + 1):
                fx, fy = ex - cx, ey - cy
                den = dx * fy - dy * fx
                if den:
                    t = ((cx - ax) * fy - (cy - ay) * fx) / den
                    u = ((cx - ax) * dy - (cy - ay) * dx) / den
                    if 0 <= t <= 1 and 0 <= u <= 1:
                        out.append(acc + t * ln)
            acc += ln
        return out

    def widened(k, s0, lat0, side):
        """Pysäytysviiva kohtaan, jossa ajoradan reuna sivulla side on vielä tavallinen (enintään 0,8 m
        lähimmän 30 m:n kapeinta kohtaa leveämpi), jos se on viivan kohdalla yli 3 m levennyt; muuten None."""
        prof = []
        for s in (s0 - i for i in range(31)):
            if s < 0:
                break
            e = edge(k, s, lat0, side, 0.0, 25.0)
            prof.append((s, 25.0 if e is None else e))
        base = min(e for _, e in prof)
        if prof[0][1] <= base + 3:
            return None
        return next((s - 1.0 for s, e in prof if e <= base + 0.8), None)

    have = {(k, nid) for k, _, nid in signals}

    def approaches(k2, nid2, j):
        """Valo nid2 ajoradalla k2 on enintään 40 m solmusta j, ja ajorata jatkuu kohti sitä."""
        (jx, jy), (x, y), (ex, ey) = where[j], where[nid2], links[k2]["pts"][-1]
        d = math.hypot(x - jx, y - jy)
        return d <= 40 and math.hypot(ex - jx, ey - jy) < d

    out, count = [], collections.Counter()
    for k, s0, nid in signals:
        l = links[k]
        p = l["pari"]
        if s0 < 25 and p is not None and (p, nid) in have and any(
                n2 != nid and k2 not in (k, p) and approaches(k2, n2, l["ids"][0]) for k2, _, n2 in signals):
            count["poistuva"] += 1
            continue
        w, o0, length = l["leveys"], l["o0"], along(k)[-1]
        s, to_end = s0, length - s0
        back = 16.0 if to_end < 15 else 10.0
        behind = [c for c in crosswalks(k) if s0 - back <= c <= s0 + 1.5]
        if behind:
            s = max(min(1.0, s0), min(behind) - TRAFFIC_CROSSWALK_STOP)
            count["suojatie"] += 1
        elif to_end < 15 and len(arms[l["ids"][-1]]) >= 3:
            moved = [widened(k, s0, o0, 1)] + ([widened(k, s0, o0 - (l["kaistat"] - 1) * w, -1)] if to_end < 6 else [])
            moved = [v for v in moved if v is not None]
            if moved:
                s = max(min(1.0, s0), length - 35.0, min(moved))  # risteysalue alkaa enintään 40 m ennen loppua
                count["risteys"] += 1
        e = edge(k, s, o0, 1, w / 2 - 0.3, TRAFFIC_POLE_REACH)
        right = None if e is None else o0 + max(w / 2 + 0.4, e + TRAFFIC_POLE_GAP)
        lo = o0 - (l["kaistat"] - 1) * w
        e = edge(k, s, lo, -1, w / 2 - 0.3, w / 2 + TRAFFIC_ISLAND_REACH)
        left = None
        if e is not None and land:
            d = max(w / 2 + 0.4, e + TRAFFIC_POLE_GAP)
            x, y, nx, ny = frame(k, s)
            if land(x + nx * (lo - d), y + ny * (lo - d)) not in road:
                left = lo - d
        count["reuna"] += right is not None
        count["koroke"] += left is not None
        out.append([k, round(s * 10), nid, None if right is None else round(right * 10), None if left is None else round(left * 10)])
    log(f"  valot: {count['poistuva']} poistumissuunnan valoa pois, pysäytysviiva ennen suojatietä {count['suojatie']} "
        f"ja risteyksen reunasta {count['risteys']}, tolppa ajoradan reunan mukaan {count['reuna']}/{len(out)}, "
        f"vasen tolppa korokkeella {count['koroke']}")
    return out


def build_traffic_model():
    """Liikennemallin aineisto (public/data/liikennemalli.json, public/liikennemalli.js).

    tiet: [[luokka (TRAFFIC_CLASS), kaistat (ilman bussikaistoja), oikeanpuoleisimman kaistan siirto
    keskilinjasta oikealle (dm), kaistan leveys (dm), nopeusrajoitus (km/h), liput (1 silta, 2 tunneli,
    4 liikenneympyrä, 8 bussikaista), nimen indeksi tai -1, alkusolmu, loppusolmu, x0, y0, dx1, dy1, ...]],
    pisteet paikallisina desimetreinä (transit.js:n koordinaatisto), ensimmäinen suoraan ja muut
    erotuksina edellisestä.
    jatkot: tie → [[seuraava tie, [kaista → seuraavan kaista tai -1]], ...] (traffic_lane_maps).
    solmut: 1, jos solmuun liittyy muita ajoteitä (liikenne voi tulla tai lähteä), muuten 0.
    valot: [[tie, pysäytysviivan matka tien alusta (dm), solmun tunnus, oikean tolpan ja vasemman tolpan
    (korokkeella) siirto keskilinjasta oikealle (dm) tai null]] (traffic_signal_poles).
    asemat: [{id, nimi, suunnat: [{tie, s (dm), kunta, vapaa (km/h), maara: [4 × 96], nopeus: [4 × 24],
    luokat: [4 × 72]} tai null]}]: tavalliset profiilit päivätyypeittäin (fi_daytype).
    maarat: [[tie, ajon./vrk suuntaan, aamuhuippu %, iltahuippu %, raskas %]] (traffic_volumes).
    pysakit: [[tie, matka tien alusta (dm)]]: bussipysäkit (traffic_bus_stops).
    pysakointi: {alueet: [[dx, dy (dm), suunta (astetta pohjoisesta myötäpäivään), ...] alueittain
    (ensimmäinen ruutu paikallisina desimetreinä, muut erotuksina edellisestä)], kytkennat: [[tie, matka
    tien alusta (dm), alue]]}: pysäköintialueiden ruudut ja kytkennät katujen ajoratoihin (traffic_parking)."""
    log("liikennemalli (OpenStreetMap, LAM-pisteet, Espoon liikennemäärät)")
    links, where, junctions, signals = traffic_network()
    traffic_dead_ends(links)
    node_index = {}
    ins, outs = collections.defaultdict(list), collections.defaultdict(list)
    for k, l in enumerate(links):
        outs[l["ids"][0]].append(k)
        ins[l["ids"][-1]].append(k)
    nexts = [[] for _ in links]
    for nid in set(ins) | set(outs):
        maps = traffic_lane_maps(where[nid], ins.get(nid, []), outs.get(nid, []), links)
        for (a, b), m in sorted(maps.items()):
            nexts[a].append([b, m])
    names, tiet = [], []
    dm = lambda v: round(v * 10)
    for l in links:
        keep = sorted(set(simplify_indices(l["pts"], TRAFFIC_TOL)))
        q = [(dm(l["pts"][i][0]), dm(l["pts"][i][1])) for i in keep]
        q = [p for j, p in enumerate(q) if j == 0 or p != q[j - 1]]
        if len(q) < 2:
            q = [(dm(l["pts"][0][0]), dm(l["pts"][0][1])), (dm(l["pts"][-1][0]), dm(l["pts"][-1][1]))]
        if l["nimi"] and l["nimi"] not in names:
            names.append(l["nimi"])
        a, b = (node_index.setdefault(l["ids"][i], len(node_index)) for i in (0, -1))
        row = [l["luokka"], l["kaistat"], dm(l["o0"]), dm(l["leveys"]), l["rajoitus"], l["liput"],
               names.index(l["nimi"]) if l["nimi"] else -1, a, b, *q[0]]
        for (ax, ay), (bx, by) in zip(q, q[1:]):
            row += [bx - ax, by - ay]
        tiet.append(row)
    solmut = [0] * len(node_index)
    for nid, i in node_index.items():
        solmut[i] = 1 if nid in junctions or not ins.get(nid) or not outs.get(nid) else 0
    valot = []
    for k, l in enumerate(links):
        acc = 0.0
        for j, ((ax, ay), (bx, by)) in enumerate(zip(l["pts"], l["pts"][1:])):
            acc += math.hypot(bx - ax, by - ay)
            nid = l["ids"][j + 1]
            if nid in signals and acc > TRAFFIC_STOP + 1 and signals[nid] != ("backward" if l["myota"] else "forward"):
                valot.append((k, acc - TRAFFIC_STOP, nid))
    valot = traffic_signal_poles(links, where, valot)
    today = datetime.date.today()
    days = [d for d in (today - datetime.timedelta(days=i) for i in range(1, LAM_DAYS + 8)) if not fi_holiday(d)][:LAM_DAYS]
    stations = traffic_stations(links)
    maarat = traffic_volumes(links)
    pysakit = [[k, dm(s)] for k, s in traffic_bus_stops(links)]
    lots, joins = traffic_parking(links, landcover_osm()[0])
    # Ruudut alueittain desimetreinä: ensimmäinen kohta, sitten erotukset edellisestä; suunta asteina.
    alueet = []
    for slots in lots:
        row, px, py = [], 0, 0
        for x, y, hx, hy in slots:
            qx, qy = dm(x), dm(y)
            row += [qx - px, qy - py, round(math.degrees(math.atan2(hx, hy))) % 360]
            px, py = qx, qy
        alueet.append(row)
    pysakointi = {"alueet": alueet, "kytkennat": [[k, dm(at), a] for k, at, a in joins]}
    log(f"  {len(links)} ajorataa ({sum(1 for l in links if l['liput'] & 8)} bussikaistallista), {len(valot)} "
        f"liikennevaloa, {len(pysakit)} bussipysäkkiä, {len(stations)} LAM-asemaa, {len(maarat)} ajoradalla "
        f"Espoon liikennemäärä; historia {days[-1]}–{days[0]}")
    with cf.ThreadPoolExecutor(LAM_WORKERS) as pool:
        jobs = [pool.submit(lam_day, p["tmsNumber"], d) for p, _, _ in stations for d in days]
        for k, job in enumerate(cf.as_completed(jobs)):
            job.result()
            if (k + 1) % 100 == 0:
                log(f"  LAM-historiaa {k + 1}/{len(jobs)} päivää")
    asemat = []
    for p, info, dirs in stations:
        prof = lam_profiles(p["tmsNumber"], days)
        suunnat = []
        for d, at in enumerate(dirs):
            if not at or not prof or not prof[d]:
                suunnat.append(None)
                continue
            suunnat.append({"tie": at[0], "s": dm(at[1]), "kunta": info.get(f"direction{d + 1}Municipality"),
                            "vapaa": info.get(f"freeFlowSpeed{d + 1}"), **prof[d]})
        if any(suunnat):
            asemat.append({"id": p["id"], "nimi": lam_name(p, info), "suunnat": suunnat})
    path = os.path.join(PUBLIC_DATA, "liikennemalli.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"lahde": "© OpenStreetMap-tekijät (ODbL), Fintraffic / digitraffic.fi (CC BY 4.0)",
                   "paivat": [str(days[-1]), str(days[0])], "tiet": tiet, "jatkot": nexts, "solmut": solmut,
                   "nimet": names, "valot": valot, "asemat": asemat, "maarat": maarat, "pysakit": pysakit,
                   "pysakointi": pysakointi}, fh,
                  ensure_ascii=False, separators=(",", ":"))
    log(f"  → liikennemalli.json: {len(tiet)} ajorataa, {len(asemat)} asemaa, {os.path.getsize(path) / 1e3:.0f} kt")


# Pelillinen maasto (kokeilu): HSY:n maanpeiteaineiston luokat rasteriruutuina koko Espoosta.
# Selain maalaa luokista tekstuurit ja sijoittelee metsiin 3D-puut (public/pelimaasto.js).
HSY_WMS = "https://kartta.hsy.fi/geoserver/wms"
# Luokat piirtojärjestyksessä (tiet ja rakennukset päällimmäisinä); ruudun arvo on luokan indeksi + 1.
# Vesi ja merialue ovat samaa väriä HSY:n tyylissä, joten ne ovat yksi luokka.
LANDCOVER_CLASSES = ["vesi", "pellot", "muu_avoin_matala_kasvillisuus", "paljas_maa", "avokalliot", "puusto_2_10m",
                     "puusto_10_15m", "puusto_15_20m", "puusto_yli20m", "muu_vetta_lapaisematon_pinta",
                     "paallystamaton_tie", "paallystetty_tie", "rakennus"]
LANDCOVER_LAYERS = ["merialue"] + LANDCOVER_CLASSES
LANDCOVER_ZOOM, LANDCOVER_PX = 16, 1024  # tarkat luokkaruudut: 1024 px, noin 0,3 m
# Välitaso kauempana näkyville ruuduille (selaimen tasot 14–15): tarkoista koottu taso 14 (1024 px,
# noin 1,2 m), jolloin kaukaisen ruudun maalaukseen riittää yksi luokkaruutu kuudentoista sijaan.
LANDCOVER_MID = 14
# Yleiskuva loitonnettuun näkymään koko Espoosta: taso 12 haetaan HSY:ltä (1024 px, noin 4,8 m),
# taso 9 (noin 38 m) kootaan siitä yleisimmällä luokalla (HSY:n palvelin ei ehdi piirtää niin laajaa kuvaa).
LANDCOVER_OVERVIEW = (12, 9)
LANDCOVER_WORKERS = 3  # samanaikaiset haut HSY:n palvelimelta


def espoo_municipality():
    """Espoon raja Web Mercatorina HSY:n seutukartasta: [[ulkoreuna, reikä, ...], ...]. Maarajat ovat
    muutaman metrin tarkkuudella, ja vesialueet kuuluvat kuntaan; Kauniainen on reikänä, joten se jää
    pois kuten muutkin naapurikunnat. (Tilastokeskuksen 1:1 000 000 -raja, espoo_raja.geojson, seuraa
    rantaviivaa niin karkeasti, että esim. Keilaniemi ja osa Otaniemestä jäisivät sen ulkopuolelle.)"""
    with open(http_get(HSY_WFS, HSY_MUNICIPALITIES, os.path.join(CACHE, "hsy_kunnat.json")), encoding="utf-8") as fh:
        feats = [f for f in json.load(fh)["features"] if f["properties"].get("nimi") == "Espoo"]
    return [[[lonlat_to_merc(lon, lat) for lon, lat in ring] for ring in poly] for f in feats for poly in geom_polygons(f["geometry"])]


def ring_mask(polys, z, tx, ty, px):
    """Ruudun (z, tx, ty) px × px pikselistä ne, jotka ovat monikulmioiden sisällä (reiät pois)."""
    import numpy as np
    from PIL import Image, ImageDraw
    world = 2 * math.pi * R
    size = world / 2 ** z
    bx, by = -world / 2 + tx * size, world / 2 - ty * size
    img = Image.new("1", (px, px), 0)
    draw = ImageDraw.Draw(img)
    for poly in polys:
        for k, r in enumerate(poly):
            draw.polygon([((x - bx) / size * px, (by - y) / size * px) for x, y in r], fill=0 if k else 1)
    return np.asarray(img, bool)


def espoo_area(margin=60.0, res=20.0):
    """Funktio (x, y) paikallisina metreinä → onko piste Espoossa (tai enintään margin metrin päässä
    rajasta). Vesialueet kuuluvat kuntaan (espoo_municipality), joten esim. lahden ylittävä silta on mukana
    mutta naapurikunnan rannan silta ei."""
    import numpy as np
    from PIL import Image, ImageDraw
    polys = [[[stream_xy(*merc_to_lonlat(x, y)) for x, y in r] for r in poly] for poly in espoo_municipality()]
    xs, ys = [x for p in polys for x, _ in p[0]], [y for p in polys for _, y in p[0]]
    x0, y0 = min(xs) - margin, min(ys) - margin
    W, H = int((max(xs) + margin - x0) / res) + 1, int((max(ys) + margin - y0) / res) + 1
    img = Image.new("1", (W, H), 0)
    draw = ImageDraw.Draw(img)
    for poly in polys:
        for k, r in enumerate(poly):
            draw.polygon([((x - x0) / res, (y - y0) / res) for x, y in r], fill=0 if k else 1, outline=0 if k else 1)
    grid = np.asarray(img, bool).copy()
    for _ in range(int(margin / res)):
        grown = grid.copy()
        grown[1:] |= grid[:-1]
        grown[:-1] |= grid[1:]
        grown[:, 1:] |= grid[:, :-1]
        grown[:, :-1] |= grid[:, 1:]
        grid = grown

    def inside(x, y):
        i, j = int((x - x0) / res), int((y - y0) / res)
        return 0 <= i < W and 0 <= j < H and bool(grid[j, i])
    return inside


def hsy_landcover(tz, tx, ty, px, layers, dest, timeout=300, retries=3):
    """HSY:n maanpeitetasot WMS-kuvana ruudun (tz, tx, ty) alueelta välimuistiin: polku."""
    world = 2 * math.pi * R
    span = world / 2 ** tz
    bx, by = -world / 2 + tx * span, world / 2 - ty * span
    return http_get(HSY_WMS, {"SERVICE": "WMS", "VERSION": "1.1.1", "REQUEST": "GetMap", "LAYERS": layers, "STYLES": "",
                              "SRS": "EPSG:3857", "WIDTH": px, "HEIGHT": px, "FORMAT": "image/png",
                              "TRANSPARENT": "TRUE", "FORMAT_OPTIONS": "antialias:none",
                              "BBOX": f"{bx},{by - span},{bx + span},{by}"}, dest, timeout=timeout, retries=retries)


def hsy_classes(path, lut):
    """WMS-kuvan luokat (lut: tyylin täyttöväri → luokka + 1; läpinäkyvä 0)."""
    import numpy as np
    from PIL import Image
    rgba = np.asarray(Image.open(path).convert("RGBA")).astype(np.uint32)
    return np.where(rgba[..., 3] > 127, lut[(rgba[..., 0] << 16) | (rgba[..., 1] << 8) | rgba[..., 2]], 0).astype(np.uint8)


def class_mode(cls, f):
    """Luokkaruutu f kertaa karkeammaksi: pikseliin f × f -lohkon yleisin luokka (myös 0, jotta Espoon raja säilyy)."""
    import numpy as np
    n = cls.shape[0] // f
    blocks = cls.reshape(n, f, n, f)
    counts = np.stack([(blocks == k).sum((1, 3)) for k in range(len(LANDCOVER_CLASSES) + 1)], -1)
    return counts.argmax(-1).astype(np.uint8)


def save_classes(cls, dest):
    """Luokkaruutu häviöttömänä WebP:nä (arvo kaikissa kanavissa; noin 30 % pienempi kuin PNG). Palauttaa koon."""
    import numpy as np
    from PIL import Image
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    Image.fromarray(np.repeat(cls[..., None], 3, -1)).save(dest, "WEBP", lossless=True, quality=100, method=5)
    return os.path.getsize(dest)


def build_landcover():
    """Maanpeiteluokat (HSY 2024) pelillistä maastoa varten koko Espoosta harmaasävyruutuina (arvo =
    luokka + 1) kansioon public/tiles/maanpeite sekä luettelo public/data/maanpeite.json. Luokan tunnistaa
    HSY:n tyylin täyttöväristä (selite JSON-muodossa); kaikki luokat haetaan yhdellä kuvalla ruutua kohden.
    Ensin tehdään yleiskuva (build_landcover_overview), josta nähdään, mitkä tarkat ruudut tarvitaan:
    maata sisältävät haetaan, pelkkää merta olevat merkitään luetteloon, ja muut (Espoon ulkopuoli)
    jäävät yleiskuvan varaan. Rajan ulkopuolelta säilytetään vain meri kuten yleiskuvassa. Yhden luokan
    ruutuja ei tallenneta kuviksi, vaan ne ovat luettelossa (tasaiset). Tarkoista ruuduista kootaan
    yleisimmällä luokalla välitaso LANDCOVER_MID."""
    import numpy as np
    from PIL import Image
    log("maanpeite (HSY)")
    color = {}
    for k, name in enumerate(LANDCOVER_LAYERS):
        dest = os.path.join(CACHE, "maanpeite", f"selite_{name}.json")
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        params = {"SERVICE": "WMS", "VERSION": "1.1.1", "REQUEST": "GetLegendGraphic", "FORMAT": "application/json",
                  "LAYER": f"asuminen_ja_maankaytto:maanpeite_{name}_2024"}
        with open(http_get(HSY_WMS, params, dest), encoding="utf-8") as fh:
            fill = json.load(fh)["Legend"][0]["rules"][0]["symbolizers"][0]["Polygon"]["fill"]
        color[int(fill[1:], 16)] = LANDCOVER_CLASSES.index(name if name != "merialue" else "vesi") + 1
    lut = np.zeros(1 << 24, np.uint8)
    for c, k in color.items():
        lut[c] = k
    layers = ",".join(f"asuminen_ja_maankaytto:maanpeite_{c}_2024" for c in LANDCOVER_LAYERS)
    out = os.path.join(TILES, "maanpeite")
    shutil.rmtree(out, ignore_errors=True)
    polys = espoo_municipality()
    overview, grids, land = build_landcover_overview(lut, layers, polys)

    # Tarkat ruudut yleiskuvasta (reunoilla 2 pikselin eli noin 10 m:n vara).
    zo = LANDCOVER_OVERVIEW[0]
    f = 2 ** (LANDCOVER_ZOOM - zo)
    b = LANDCOVER_PX // f
    wanted, inside, sea = set(), set(), set()
    for (tx, ty), cls in grids.items():
        pc, pm = np.pad(cls, 2, mode="edge"), np.pad(land[(tx, ty)], 2, mode="edge")
        for j in range(f):
            for i in range(f):
                t, blk = (tx * f + i, ty * f + j), (slice(j * b, (j + 1) * b + 4), slice(i * b, (i + 1) * b + 4))
                if (pc[blk] > 1).any():
                    wanted.add(t)
                    if pm[blk].all():
                        inside.add(t)  # kokonaan Espoon sisällä: rajausta ei tarvita
                elif (pc[blk] == 1).all():
                    sea.add(t)
    k = 2 ** (LANDCOVER_ZOOM - LANDCOVER_MID)
    groups = sorted({(x // k, y // k) for x, y in wanted | sea})
    log(f"  tarkat ruudut: {len(wanted)} haetaan, {len(sea)} pelkkää merta, {len(groups)} välitason ruutua")

    def group(g):  # välitason ruutu ja sen tarkat ruudut
        mid, s = np.zeros((LANDCOVER_PX, LANDCOVER_PX), np.uint8), LANDCOVER_PX // k
        files, flat, size = [], [], 0
        for j in range(k):
            for i in range(k):
                t, blk = (g[0] * k + i, g[1] * k + j), (slice(j * s, (j + 1) * s), slice(i * s, (i + 1) * s))
                if t in sea:
                    mid[blk] = 1
                    flat.append((*t, 1))
                    continue
                if t not in wanted:
                    continue
                dest = os.path.join(CACHE, "maanpeite", f"{t[0]}_{t[1]}.png")
                try:
                    cls = hsy_classes(hsy_landcover(LANDCOVER_ZOOM, *t, LANDCOVER_PX, layers, dest), lut)
                except OSError:  # palvelin vastasi virheilmoituksella kuvan sijaan: uudelleen
                    os.remove(dest)
                    cls = hsy_classes(hsy_landcover(LANDCOVER_ZOOM, *t, LANDCOVER_PX, layers, dest), lut)
                if t not in inside:  # rajan ulkopuolelta vain meri (järvet ja maa pois kuten yleiskuvassa)
                    outside = ~ring_mask(polys, LANDCOVER_ZOOM, *t, LANDCOVER_PX)
                    if outside.any():
                        sea_png = hsy_landcover(LANDCOVER_ZOOM, *t, LANDCOVER_PX, "asuminen_ja_maankaytto:maanpeite_merialue_2024",
                                                os.path.join(CACHE, "maanpeite", f"meri_{t[0]}_{t[1]}.png"))
                        cls[outside & (np.asarray(Image.open(sea_png).convert("RGBA"))[..., 3] <= 127)] = 0
                mid[blk] = class_mode(cls, k)
                if cls.min() != cls.max():
                    size += save_classes(cls, os.path.join(out, str(LANDCOVER_ZOOM), str(t[0]), f"{t[1]}.webp"))
                    files.append(t)
                elif cls[0, 0]:
                    flat.append((*t, int(cls[0, 0])))
        if mid.min() != mid.max():
            size += save_classes(mid, os.path.join(out, str(LANDCOVER_MID), str(g[0]), f"{g[1]}.webp"))
            return files, flat, g, None, size
        return files, flat, None, (*g, int(mid[0, 0])) if mid[0, 0] else None, size

    index = {str(LANDCOVER_ZOOM): [], str(LANDCOVER_MID): [], **overview["tasot"]}
    flats = {str(LANDCOVER_ZOOM): [], str(LANDCOVER_MID): []}
    total, started = 0, time.time()
    with cf.ThreadPoolExecutor(max_workers=LANDCOVER_WORKERS) as ex:
        for n, (files, flat, mid, mid_flat, size) in enumerate(ex.map(group, groups), 1):
            index[str(LANDCOVER_ZOOM)] += [v for t in files for v in t]
            flats[str(LANDCOVER_ZOOM)] += [v for t in flat for v in t]
            if mid:
                index[str(LANDCOVER_MID)] += mid
            if mid_flat:
                flats[str(LANDCOVER_MID)] += mid_flat
            total += size
            if n % 25 == 0 or n == len(groups):
                log(f"  välitason ruutuja {n}/{len(groups)}, {total / 1e6:.0f} Mt, {time.time() - started:.0f} s")
    log(f"  → tiles/maanpeite: tarkkoja {len(index[str(LANDCOVER_ZOOM)]) // 2} + {len(flats[str(LANDCOVER_ZOOM)]) // 3} tasaista, "
        f"välitasolla {len(index[str(LANDCOVER_MID)]) // 2} + {len(flats[str(LANDCOVER_MID)]) // 3}, yhteensä {total / 1e6:.1f} Mt "
        f"(yleiskuvan kanssa {sum(os.path.getsize(os.path.join(d, n)) for d, _, ns in os.walk(out) for n in ns) / 1e6:.1f} Mt)")
    with open(os.path.join(PUBLIC_DATA, "maanpeite.json"), "w", encoding="utf-8") as fh:
        json.dump({"lahde": "HSY, Helsingin seudun maanpeiteaineisto 2024", "luokat": LANDCOVER_CLASSES,
                   "tarkat": [LANDCOVER_ZOOM, LANDCOVER_MID], "tasot": index, "tasaiset": flats, "alue": overview["alue"]},
                  fh, ensure_ascii=False, separators=(",", ":"))
    build_landcover_lines(wanted)


def landcover_land_tiles():
    """Tarkat maanpeiteruudut, joilla on maata (public/data/maanpeite.json)."""
    with open(os.path.join(PUBLIC_DATA, "maanpeite.json"), encoding="utf-8") as fh:
        info = json.load(fh)
    xy, flat = info["tasot"][str(LANDCOVER_ZOOM)], info["tasaiset"][str(LANDCOVER_ZOOM)]
    return ({(xy[i], xy[i + 1]) for i in range(0, len(xy), 2)}
            | {(flat[i], flat[i + 1]) for i in range(0, len(flat), 3) if flat[i + 2] > 1})


def build_landcover_overview(lut, layers, polys):
    """Pelillisen maaston yleiskuva koko Espoosta (LANDCOVER_OVERVIEW): luokkaruudut kuten
    build_landcover, Espoon rajan ulkopuolella 0 merta lukuun ottamatta. Karkeassa kuvassa HSY:n pienet kuviot jäävät
    piirtymättä, joten raon täyttää viereinen luokka. Palauttaa tasojen ruudut ja alueen
    maanpeite.json-tiedostoon sekä tarkemman tason luokat ja Espoon maskit ruuduittain."""
    import numpy as np
    from PIL import Image
    z, low = LANDCOVER_OVERVIEW
    world, size = 2 * math.pi * R, 2 * math.pi * R / 2 ** z
    xs, ys = [x for p in polys for x, _ in p[0]], [y for p in polys for _, y in p[0]]
    tx0, tx1 = int((min(xs) + world / 2) // size), int((max(xs) + world / 2) // size)
    ty0, ty1 = int((world / 2 - max(ys)) // size), int((world / 2 - min(ys)) // size)
    out, px = os.path.join(TILES, "maanpeite"), LANDCOVER_PX
    os.makedirs(os.path.join(CACHE, "maanpeite", "yleis"), exist_ok=True)

    def fetch(t, tz=z, tpx=px, lyr=layers, prefix=""):
        dest = os.path.join(CACHE, "maanpeite", "yleis", f"{prefix}{tz}_{t[0]}_{t[1]}.png")
        try:
            return hsy_landcover(tz, *t, tpx, lyr, dest, timeout=600, retries=2)
        except RuntimeError:  # tiheä ruutu ei ehdi HSY:n yhdyskäytävän aikarajaan: neljänä palana
            if tpx < 256:
                raise
            img, half = Image.new("RGBA", (tpx, tpx)), tpx // 2
            for i in range(2):
                for j in range(2):
                    sub = fetch((2 * t[0] + i, 2 * t[1] + j), tz + 1, half, lyr, prefix)
                    img.paste(Image.open(sub).convert("RGBA"), (i * half, j * half))
            img.save(dest)
            return dest

    # Meri (HSY:n merialue yksinään on nopea hakea) näytetään myös Espoon rajan ulkopuolella, jottei
    # rannikko katkea rajaan; naapurikuntien maa jää tyhjäksi.
    def sea_of(t, tz=z):
        path = fetch(t, tz, px, "asuminen_ja_maankaytto:maanpeite_merialue_2024", "meri_")
        return np.asarray(Image.open(path).convert("RGBA"))[..., 3] > 127

    land = {(tx, ty): ring_mask(polys, z, tx, ty, px) for tx in range(tx0, tx1 + 1) for ty in range(ty0, ty1 + 1)}
    full = [t for t, m in land.items() if m.any()]
    with cf.ThreadPoolExecutor(max_workers=2) as ex:
        paths = dict(zip(full, ex.map(fetch, full)))
    tiles, grids, total = [], {}, 0
    for t, mask in land.items():
        cls = np.zeros((px, px), np.uint8)
        if t in paths:
            cls = hsy_classes(paths[t], lut)
            for _ in range(8):  # raot viereisellä luokalla
                hole = (cls == 0) & mask
                if not hole.any():
                    break
                for shift in ((0, 1), (0, -1), (1, 0), (-1, 0)):
                    src = np.roll(cls, shift, (0, 1))
                    take = hole & (src > 0)
                    cls[take] = src[take]
                    hole &= ~take
            cls[~mask] = 0
        cls[(cls == 0) & sea_of(t)] = 1
        if not cls.any():
            continue
        tiles.append(t)
        grids[t] = cls
        total += save_classes(cls, os.path.join(out, str(z), str(t[0]), f"{t[1]}.webp"))
    # Alempi taso: f × f ruutua yhdeksi, pikseliin lohkon yleisin luokka (myös 0, jotta raja säilyy);
    # meri koko ruudun alueelta, sillä selain käyttää tätä tasoa myös tarkempien ulkopuolella.
    f, index = 2 ** (z - low), {str(z): [v for t in tiles for v in t], str(low): []}
    for lx in range(tx0 // f, tx1 // f + 1):
        for ly in range(ty0 // f, ty1 // f + 1):
            big = np.zeros((f * px, f * px), np.uint8)
            for (tx, ty), cls in grids.items():
                if tx // f == lx and ty // f == ly:
                    big[(ty - ly * f) * px:(ty - ly * f + 1) * px, (tx - lx * f) * px:(tx - lx * f + 1) * px] = cls
            cls = class_mode(big, f)
            cls[(cls == 0) & sea_of((lx, ly), low)] = 1
            if not cls.any():
                continue
            total += save_classes(cls, os.path.join(out, str(low), str(lx), f"{ly}.webp"))
            index[str(low)] += [lx, ly]
    lon0, lat1 = merc_to_lonlat(-world / 2 + tx0 * size, world / 2 - ty0 * size)
    lon1, lat0 = merc_to_lonlat(-world / 2 + (tx1 + 1) * size, world / 2 - (ty1 + 1) * size)
    log(f"  → yleiskuva: {len(tiles)} + {len(index[str(low)]) // 2} ruutua, {total / 1e6:.1f} Mt")
    return {"tasot": index, "alue": [lon0, lat0, lon1, lat1]}, grids, land


# Pelillisen maaston päälle kantakartan teiden reunaviivat ja kadunnimet (koko Espoo).
LANDCOVER_LINE_TYPES = {"kanta:Liikennevayla": "ajorata", "kanta:Kevyenliikenteenvayla": "kevyt", "kanta:Polku": "polku"}
LANDCOVER_CELL = 3000  # Web Mercator -yksikköä: haku ruuduittain (tiheässä ruudussa noin 4000 kohdetta)
# Vektoritiilten alin taso kohteen lajin mukaan (muut 15): raiteet näkyvät kauas, tiet 2,4 km:iin.
LANDCOVER_LINE_MINZOOM = {"rata": 12, "ratikka": 12, "ajorata": 14, "kevyt": 14, "keski": 14, "kaista": 14}
# Kaistaviivat OpenStreetMapin teistä (kaistan leveys m tien tyypin mukaan) ja raiteet.
LANE_ROADS = {"motorway": 3.75, "trunk": 3.75, "primary": 3.5, "secondary": 3.5, "tertiary": 3.25}
RAIL_KINDS = {"rail": "rata", "tram": "ratikka", "light_rail": "ratikka"}
# Ajotiet risteysten tunnistukseen (kaistaviivat katkaistaan risteyksissä) ja suojateiden leveyteen.
VEHICLE_ROADS = ("motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential", "living_street", "busway")
JUNCTION_MARGIN = 3.0  # m: kaistaviivat katkaistaan risteyksessä leveimmän tien puolikkaan ja tämän säteeltä
UNMARKED = ("unmarked", "no", "informal")  # OSM: merkitsemätön ylityskohta


def road_oneway(tags):
    base = tags.get("highway", "").replace("_link", "")
    return tags.get("oneway") in ("yes", "1", "true") or base == "motorway" or tags.get("junction") == "roundabout"


def road_lanes(tags):
    """Kaistamäärä: lanes, muuten yksi kumpaankin suuntaan (yksisuuntaisella rampilla yksi)."""
    if tags.get("lanes", "").isdigit():
        return int(tags["lanes"])
    return 1 if road_oneway(tags) and tags.get("highway", "").endswith("_link") else 2


def game_road_half(tags):
    """Ajoradan puolileveys (m) risteyksiin, suojateihin ja siltoihin: tien lajista ja kaistoista kuten
    latauspaikoilla (road_half), tai jos se ei anna leveyttä (esim. aluemainen tie), kaistamäärästä."""
    half = road_half(tags)
    if half is None:
        w = LANE_ROADS.get(tags.get("highway", "").replace("_link", ""), 3.0)
        half = max(2.5, road_lanes(tags) * w / 2)
    return half


def osm_covered(tags):
    """Kulkeeko OSM:n väylä tunnelissa tai katoksen alla (ei maaston pinnassa)?"""
    return (tags.get("tunnel") not in (None, "no") or tags.get("covered") not in (None, "no")
            or tags.get("layer", "0").startswith("-"))


def offset_line(pts, d):
    """Murtoviiva [(x, y), ...] siirrettynä d metriä oikealle (kulkusuuntaan nähden); kulmissa
    viisteen pituus rajataan."""
    normals = []
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        ln = math.hypot(bx - ax, by - ay) or 1.0
        normals.append(((by - ay) / ln, -(bx - ax) / ln))
    out = []
    for i, (x, y) in enumerate(pts):
        n1, n2 = normals[max(0, i - 1)], normals[min(len(normals) - 1, i)]
        nx, ny = n1[0] + n2[0], n1[1] + n2[1]
        ln = math.hypot(nx, ny) or 1.0
        nx, ny = nx / ln, ny / ln
        k = d / max(0.5, nx * n2[0] + ny * n2[1])
        out.append((x + nx * k, y + ny * k))
    return out


def road_junctions(roads):
    """Risteykset OSM:n ajoteistä [(tagit, [(x, y), ...], [solmu, ...])]: solmut, joihin yhtyy
    vähintään kolme tien osaa (tien jatkuminen toisena väylänä ei ole risteys). Palauttaa
    [(x, y, säde)], säde = leveimmän risteävän tien puolikas + JUNCTION_MARGIN."""
    degree, where, half = collections.Counter(), {}, collections.defaultdict(float)
    for tags, pts, ids in roads:
        for i, nid in enumerate(ids):
            degree[nid] += 1 if i in (0, len(ids) - 1) else 2
            where[nid] = pts[i]
            half[nid] = max(half[nid], game_road_half(tags))
    return [(*where[n], half[n] + JUNCTION_MARGIN) for n, d in degree.items() if d >= 3]


def clip_near(pts, circles, step=1.0):
    """Murtoviivan osat, jotka eivät ole minkään ympyrän (x, y, säde) sisällä."""
    dense = [pts[0]]
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        n = max(1, math.ceil(math.hypot(bx - ax, by - ay) / step))
        dense += [(ax + (bx - ax) * k / n, ay + (by - ay) * k / n) for k in range(1, n + 1)]
    near = [c for c in circles if min(p[0] for p in pts) - c[2] < c[0] < max(p[0] for p in pts) + c[2]
            and min(p[1] for p in pts) - c[2] < c[1] < max(p[1] for p in pts) + c[2]]
    parts, run = [], []
    for x, y in dense:
        if any((x - cx) ** 2 + (y - cy) ** 2 < r * r for cx, cy, r in near):
            if len(run) > 1:
                parts.append(run)
            run = []
        else:
            run.append((x, y))
    if len(run) > 1:
        parts.append(run)
    return parts


def lane_offsets(tags):
    """Pääteiden kaista- ja keskiviivojen sivusiirrot (m, oikealle positiivinen) kaistamäärästä:
    kaksisuuntaisella keskiviiva ja saman suunnan kaistojen välit (menosuunnan kaistat oikealla),
    yksisuuntaisella kaistojen välit. Muilla teillä ei viivoja. Palauttaa [(siirto, laji)]."""
    base = tags.get("highway", "").replace("_link", "")
    if base not in LANE_ROADS:
        return []
    w, lanes = LANE_ROADS[base], road_lanes(tags)
    if road_oneway(tags):
        return [((i - lanes / 2) * w, "kaista") for i in range(1, lanes)]
    fwd = int(tags["lanes:forward"]) if tags.get("lanes:forward", "").isdigit() else (lanes + 1) // 2
    bwd = max(1, lanes - fwd)
    return [(0.0, "keski")] + [(i * w, "kaista") for i in range(1, fwd)] + [(-i * w, "kaista") for i in range(1, bwd)]


def lane_lines(roads, junctions):
    """Kaistaviivat OSM:n pääteistä: kaksisuuntaisella tiellä keskiviiva vastakkaisten suuntien
    välissä ja kaistaviivat saman suunnan kaistojen välissä (menosuunnan kaistat ovat oikealla),
    yksisuuntaisella vain kaistaviivat. Viivat katkaistaan risteysalueilla (road_junctions).
    Palauttaa [(laji, [(x, y), ...])]."""
    out = []
    for tags, pts, _ in roads:
        if len(pts) < 2:
            continue
        for d, k in lane_offsets(tags):
            out += [(k, part) for part in clip_near(offset_line(pts, d) if d else pts, junctions)]
    return out


def carriageway_half(tags):
    """Ajoradan puolileveys (m) kaistamäärästä ja kaistan leveydestä (suojatiet ajoradan poikki)."""
    w = LANE_ROADS.get(tags.get("highway", "").replace("_link", ""), 3.0)
    return max(2.5, road_lanes(tags) * w / 2)


def polyline_part(pts, s0, s1):
    """Murtoviivan [(x, y), ...] osa matkalta s0–s1 (m alusta)."""
    out, acc = [], 0.0
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        ln = math.hypot(bx - ax, by - ay)
        if ln and acc + ln >= s0 and acc <= s1:
            t0, t1 = max(0.0, (s0 - acc) / ln), min(1.0, (s1 - acc) / ln)
            p0, p1 = (ax + (bx - ax) * t0, ay + (by - ay) * t0), (ax + (bx - ax) * t1, ay + (by - ay) * t1)
            if not out:
                out.append(p0)
            out.append(p1)
        acc += ln
    return out


def crossings(roads, ways, nodes):
    """Suojatiet ja pyörätien jatkeet OSM:stä ajoradan kohdalle. Ylitysväylät (footway/cycleway=crossing)
    rajataan ajoradan leveydelle (carriageway_half, vinossa ylityksessä pidemmälle) niistä kohdista, joissa ne
    ylittävät ajotien keskilinjan: OSM:ssä ylitysväylä jatkuu usein jalkakäytävälle asti, ja joskus koko
    pyörätie on merkitty ylitykseksi. Ylityskohdat (highway=crossing), joille ei ole väylää, piirretään
    ajoradan poikki. Merkitsemättömät jätetään pois. Palauttaa [(laji, [(x, y), ...])]."""
    out, on_way = [], set()
    near, half = segment_grid([pts for _, pts, _ in roads]), {}
    for tags, pts, _ in roads:
        for a, b in zip(pts, pts[1:]):
            half[(a, b)] = carriageway_half(tags)
    for tags, pts, ids in ways:
        kind = "suojatie" if tags.get("footway") == "crossing" else "pyorajatke" if tags.get("cycleway") == "crossing" else None
        if not kind or tags.get("crossing") in UNMARKED or len(pts) < 2:
            continue
        on_way.update(ids)
        spans, acc = [], 0.0
        for (px, py), (qx, qy) in zip(pts, pts[1:]):
            dx, dy = qx - px, qy - py
            ln = math.hypot(dx, dy)
            for a, b in near((px + qx) / 2, (py + qy) / 2, ln / 2 + 1):
                ex, ey = b[0] - a[0], b[1] - a[1]
                den = dx * ey - dy * ex
                if not den:
                    continue
                t = ((a[0] - px) * ey - (a[1] - py) * ex) / den  # ylityksellä
                u = ((a[0] - px) * dy - (a[1] - py) * dx) / den  # tiellä
                if 0 <= t <= 1 and 0 <= u <= 1:
                    sin = abs(den) / (ln * math.hypot(ex, ey))
                    reach = half[(a, b)] / max(sin, 0.35)
                    spans.append((acc + t * ln - reach, acc + t * ln + reach))
            acc += ln
        merged = []  # päällekkäiset (esim. saman tien kaksi osaa samassa kohdassa) yhdistetään
        for s0, s1 in sorted(spans):
            if merged and s0 <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], s1)
            else:
                merged.append([s0, s1])
        out += [(kind, part) for s0, s1 in merged if len(part := polyline_part(pts, s0, s1)) > 1]
    at = {}
    for tags, pts, ids in roads:
        for i, nid in enumerate(ids):
            at.setdefault(nid, (tags, pts, i))
    for node in nodes:
        tags = node.get("tags", {})
        if node["id"] in on_way or node["id"] not in at or tags.get("crossing") in UNMARKED:
            continue
        road, pts, i = at[node["id"]]
        (ax, ay), (bx, by) = pts[max(0, i - 1)], pts[min(len(pts) - 1, i + 1)]
        ln = math.hypot(bx - ax, by - ay) or 1.0
        nx, ny, h = (by - ay) / ln, -(bx - ax) / ln, carriageway_half(road)
        x, y = pts[i]
        out.append(("suojatie", [(x - nx * h, y - ny * h), (x + nx * h, y + ny * h)]))
    return out


def build_landcover_lines(tiles):
    """Kantakartan ajoratojen, kevyen liikenteen väylien ja polkujen reunaviivat sekä kadunnimet
    (Paikannimi, luokka väylännimi: kartan tekstin sijainti, suunta ja koko) koko Espoosta: haetaan
    LANDCOVER_CELL-ruuduittain niiden tarkkojen maanpeiteruutujen (tiles) kohdalta, joilla on maata.
    Viivat yksinkertaistetaan 0,15 metrin tarkkuuteen. Nimen suunta on kantakartassa suuntakulma
    pohjoisesta myötäpäivään; MapLibren kierto on myötäpäivään vaakatasosta, ja nimi käännetään aina
    luettavaksi (enintään 90°). Siltojen kannella kulkevat viivat (sillan alueella yli GAME_LINE_ABOVE
    maanpinnan yläpuolella) jätetään pois, sillä sillat ovat 3D-malleja eikä viiva kuulu maanpintaan.
    Kohteet kirjoitetaan välivaiheen tiedostoon data/pelimaasto_kanta.geojson (kohde riviä kohden), josta
    tippecanoe tekee vektoritiilet public/tiles/pelimaasto, jolloin selain lataa vain näkymän tiilet.
    Kallistetussa näkymässä MapLibre hakee kaukaiset tiilet karkeampina (taso 15 noin 1,2 km:n, 14 noin
    2,4 km:n ja 13 noin 5 km:n päähän kamerasta, kauempana lähteen alin taso), joten karkeammissa
    tiilissä on vähemmän kohteita (LANDCOVER_LINE_MINZOOM). 3D-sillat (game_bridges) tallennetaan
    LANDCOVER_MID-tason ruuduittain public/tiles/pelisillat ja ruutujen luettelo
    public/data/pelimaasto_sillat.json."""
    world = 2 * math.pi * R
    span, C = world / 2 ** LANDCOVER_ZOOM, LANDCOVER_CELL
    cells = set()
    for tx, ty in tiles:
        x0, y1 = -world / 2 + tx * span, world / 2 - ty * span
        for cx in range(int(x0 // C), int((x0 + span - 1) // C) + 1):
            for cy in range(int((y1 - span) // C), int((y1 - 1) // C) + 1):
                cells.add((cx * C, cy * C, cx * C + C, cy * C + C))
    cells = sorted(cells)
    log(f"  kantakartan viivat: {len(cells)} ruutua × {len(LANDCOVER_LINE_TYPES) + 1} aineistoa")
    ways, nodes = game_ways()
    on_bridge, road_edges = bridge_test(ways), []
    to_ll = lambda x, y: [round(v, 6) for v in merc_to_lonlat(x, y)]
    seen, count = set(), collections.Counter()
    geojson = os.path.join(OUT, "pelimaasto_kanta.geojson")
    fh = open(geojson, "w", encoding="utf-8")

    def emit(props, geometry):
        feature = {"type": "Feature", "properties": props, "geometry": geometry,
                   "tippecanoe": {"minzoom": LANDCOVER_LINE_MINZOOM.get(props.get("k", "nimi"), 15)}}
        fh.write(json.dumps(feature, ensure_ascii=False, separators=(",", ":")) + "\n")
        count[props.get("k", "nimi")] += 1

    os.makedirs(os.path.join(CACHE, "pelimaasto"), exist_ok=True)

    def fetch(type_name, c):
        # Ruuhkautunut palvelin vastaa toisinaan tyhjällä kohdejoukolla (HTTP 200), joten tyhjä vastaus
        # haetaan vielä kahdesti hetken päästä (meren tai metsän ruutu on tyhjä silloinkin). Kolmesti
        # tyhjänä saatu merkitään (.tyhja), jottei sitä tarkisteta joka ajossa uudelleen.
        dest = os.path.join(CACHE, "pelimaasto", f"{type_name.split(':')[1]}_{c[0]}_{c[1]}.xml")
        params = espoo_params(type_name, bbox_filter(*c))
        http_get(ESPOO_WFS, params, dest, timeout=600)
        if os.path.exists(dest + ".tyhja"):
            return dest
        for wait in (3, 10):
            with open(dest, encoding="utf-8") as fh:
                if "featureMember" in fh.read(4000):
                    return dest
            time.sleep(wait)
            try:  # uusi vastaus erilliseen tiedostoon, jottei epäonnistunut haku vie edellistä
                os.replace(http_get(ESPOO_WFS, params, dest + ".uusi", timeout=600), dest)
            except RuntimeError:
                pass
        with open(dest, encoding="utf-8") as fh:
            if "featureMember" not in fh.read(4000):
                open(dest + ".tyhja", "w").close()
        return dest

    for type_name in [*LANDCOVER_LINE_TYPES, "kanta:Paikannimi"]:
        started = time.time()
        with cf.ThreadPoolExecutor(max_workers=2) as ex:
            for n, path in enumerate(ex.map(lambda c: fetch(type_name, c), cells), 1):
                if n % 50 == 0 or n == len(cells):
                    log(f"  {type_name}: {n}/{len(cells)} ruutua, {time.time() - started:.0f} s")
                for _, el in ET.iterparse(path):
                    if local(el.tag) != type_name.split(":")[1]:
                        continue
                    fid = el.get(GML + "id")
                    if fid in seen:  # sama kohde voi tulla useasta ruudusta
                        el.clear()
                        continue
                    seen.add(fid)
                    if type_name == "kanta:Paikannimi":
                        if el.findtext(f"{{*}}luokka") == "väylännimi" and el.findtext("{*}nimi"):
                            label = el.find(".//{*}siirtymasijainti//" + GML + "Point")
                            if label is None:
                                label = el.find(".//{*}referenssipiste//" + GML + "Point")
                            pos = read_positions(label) if label is not None else []
                            if pos:
                                angle = math.degrees(float(el.findtext(".//{*}suunta") or 0)) - 90
                                angle = (angle + 90) % 180 - 90  # luettavaksi
                                emit({"nimi": el.findtext("{*}nimi"), "kulma": round(angle, 1), "koko": el.findtext("{*}kokoluokka") or "pieni"},
                                     {"type": "Point", "coordinates": to_ll(*pos[0])})
                    else:
                        for ls in el.iter(GML + "LineString"):
                            pts = densify_3d(read_positions_3d(ls), GAME_LINE_STEP / 0.497)  # Web Mercator -yksiköissä
                            flags = [on_bridge(*stream_xy(*merc_to_lonlat(x, y)), z) for x, y, z in pts]
                            for i0, i1, flag in runs(flags):
                                if flag is None and i1 > i0:  # maanpinnassa
                                    run = [p[:2] for p in pts[i0:i1 + 1]]
                                    keep = simplify_indices([(px * 0.497, py * 0.497) for px, py in run], 0.15)  # Web Mercator → noin m
                                    emit({"k": LANDCOVER_LINE_TYPES[type_name]}, {"type": "LineString", "coordinates": [to_ll(*run[k]) for k in keep]})
                                    if type_name == "kanta:Liikennevayla":  # ajoradan reunat siltojen päissä (game_bridges)
                                        road_edges.append([(*stream_xy(*merc_to_lonlat(x, y)), z) for x, y, z in pts[i0:i1 + 1]])
                    el.clear()
    # OpenStreetMapista kaistaviivat, suojatiet ja raiteet (junat, raitiovaunut) samalta alueelta;
    # siltojen omat viivat ja raiteet jäävät pois (sillat ovat 3D-malleja).
    ground = [w for w in ways if w[0].get("bridge") in (None, "no")]
    roads = [w for w in ways if w[0].get("highway", "").replace("_link", "") in VEHICLE_ROADS and not osm_covered(w[0])]
    surface = [w for w in roads if w[0].get("bridge") in (None, "no")]
    local_ll = lambda x, y: [round(x / 55462.0 + 24.7, 6), round(y / 111415.0 + 60.2, 6)]
    rails = [(RAIL_KINDS[t["railway"]], p) for t, p, _ in ground if t.get("railway") in RAIL_KINDS and not osm_covered(t)]
    marks = crossings(surface, ground, nodes)
    for k, pts in lane_lines(surface, road_junctions(roads)) + rails + marks:
        keep = simplify_indices(pts, 0.15)
        emit({"k": k}, {"type": "LineString", "coordinates": [local_ll(*pts[i]) for i in keep]})
    fh.close()
    log(f"  → {os.path.relpath(geojson, ROOT)}: {dict(count)}, {os.path.getsize(geojson) / 1e6:.1f} Mt")
    out = os.path.join(TILES, "pelimaasto")
    shutil.rmtree(out, ignore_errors=True)
    # Pisteitä (nimiä) ei harvenneta (-r1); tason 15 tarkkuus noin 7 cm (-d13).
    run_tippecanoe(["tippecanoe", "--output-to-directory", os.path.relpath(out, ROOT), "--force", "-l", "kanta",
                    "-Z", str(min(LANDCOVER_LINE_MINZOOM.values())), "-z", "15", "-d", "13", "-r1", "--no-feature-limit", "--no-tile-size-limit", "--quiet",
                    os.path.relpath(geojson, ROOT)])
    sizes = [os.path.getsize(os.path.join(d, n)) for d, _, ns in os.walk(out) for n in ns if n.endswith(".pbf")]
    log(f"  → tiles/pelimaasto: {len(sizes)} tiiltä, {sum(sizes) / 1e6:.1f} Mt")

    bridges = game_bridges(ways, segment_grid(road_edges))
    out = os.path.join(TILES, "pelisillat")
    shutil.rmtree(out, ignore_errors=True)
    chunks = collections.defaultdict(list)
    n = 2 ** LANDCOVER_MID
    for bridge in bridges:  # ruutuun sillan keskikohdan mukaan
        p, m = bridge["p"], len(bridge["p"]) // 6 * 3
        X, Y = merc_unit(p[m], p[m + 1])
        chunks[(int(X * n), int(Y * n))].append(bridge)
    for (x, y), lst in chunks.items():
        os.makedirs(os.path.join(out, str(LANDCOVER_MID), str(x)), exist_ok=True)
        with open(os.path.join(out, str(LANDCOVER_MID), str(x), f"{y}.json"), "w", encoding="utf-8") as fh:
            json.dump({"sillat": lst}, fh, ensure_ascii=False, separators=(",", ":"))
    with open(os.path.join(PUBLIC_DATA, "pelimaasto_sillat.json"), "w", encoding="utf-8") as fh:
        json.dump({"lahde": "Sillat © OpenStreetMap-tekijät (ODbL), korkeus Espoon kantakartasta", "taso": LANDCOVER_MID,
                   "ruudut": [v for key in sorted(chunks) for v in key]}, fh, ensure_ascii=False, separators=(",", ":"))
    log(f"  → tiles/pelisillat: {len(bridges)} siltaa {len(chunks)} ruudussa")
    old = os.path.join(PUBLIC_DATA, "pelimaasto_kanta.geojson")  # ennen vektoritiiliä
    if os.path.exists(old):
        os.remove(old)


GAME_LINE_ABOVE = 2.0  # m: sillan alueella näin korkealla maanpinnasta kulkeva viiva on kannella
EDGE_DZ = 1.5  # m: sillan kannelle jatkuvan reunaviivan korkeus enintään näin kaukana kannen pään korkeudesta
GAME_LINE_STEP = 2.0  # m: viivat tihennetään ennen siltatestiä (sillan yli voi kulkea yksi pitkä jana)


def densify_3d(pts, step):
    """Murtoviiva [(x, y, z), ...], jonka pitkille janoille lisätään väliin pisteitä enintään step välein
    (korkeus lineaarisesti); alkuperäiset pisteet säilyvät."""
    out = list(pts[:1])
    for a, b in zip(pts, pts[1:]):
        n = int(math.hypot(b[0] - a[0], b[1] - a[1]) // step)
        out += [tuple(a[j] + (b[j] - a[j]) * k / (n + 1) for j in range(3)) for k in range(1, n + 1)]
        out.append(b)
    return out


def dem_sampler(limit=300):
    """Korkeusmallin korkeus (m) paikallisten metrien pisteessä z15-tiilistä: nostettu (siltojen kohdalla
    public/tiles/korkeus), alkuperäinen (lifted=False) tai pelillisen maaston (lifted="peli"; kuten
    selaimessa, bridges.js: pelillinen tiili, jos siinä on avattuja siltoja, muuten nostettu). Tiiliä
    pidetään muistissa enintään limit (koko Espoossa niitä on noin tuhat)."""
    import numpy as np
    xy = []
    if os.path.exists(os.path.join(PUBLIC_DATA, "sillat.json")):  # ensimmäisessä ajossa vain alkuperäinen
        with open(os.path.join(PUBLIC_DATA, "sillat.json"), encoding="utf-8") as fh:
            xy = json.load(fh).get("korkeus_peli_alkup", {}).get("15", [])
    orig = {(xy[i], xy[i + 1]) for i in range(0, len(xy), 2)}
    paths, tiles = {}, collections.OrderedDict()

    def resolve(tx, ty, lifted):
        sub = []
        if lifted == "peli":
            sub.append(["peli", "15"])
            lifted = (tx, ty) not in orig
        if lifted:
            sub.append(["15"])
        found = (os.path.join(TILES, "korkeus", *s, str(tx), f"{ty}.webp") for s in sub)
        return next((p for p in found if os.path.exists(p)), None) or dem_tile(15, tx, ty)

    def dem(x, y, lifted=True):
        X, Y = merc_unit(x / 55462.0 + 24.7, y / 111415.0 + 60.2)
        X, Y = X * 2 ** 15, Y * 2 ** 15
        key = (int(X), int(Y), lifted)
        if key not in paths:
            paths[key] = resolve(*key)
        path = paths[key]
        a = tiles.get(path)
        if a is None:
            a = tiles[path] = dem_read(path)[1].astype(np.float32)
            if len(tiles) > limit:
                tiles.popitem(last=False)
        else:
            tiles.move_to_end(path)
        return float(a[int((Y - key[1]) * a.shape[0]), int((X - key[0]) * a.shape[1])])
    return dem


def segment_grid(lines, cell=25.0):
    """Murtoviivojen [(x, y), ...] janat ruudukkoon: funktio (x, y, säde) → janat [(a, b), ...] lähellä."""
    grid = collections.defaultdict(list)
    for line in lines:
        for a, b in zip(line, line[1:]):
            for cx in range(int(min(a[0], b[0]) // cell), int(max(a[0], b[0]) // cell) + 1):
                for cy in range(int(min(a[1], b[1]) // cell), int(max(a[1], b[1]) // cell) + 1):
                    grid[(cx, cy)].append((a, b))

    def near(x, y, r):
        found = {}
        for cx in range(int((x - r) // cell), int((x + r) // cell) + 1):
            for cy in range(int((y - r) // cell), int((y + r) // cell) + 1):
                for seg in grid.get((cx, cy), ()):
                    found[id(seg)] = seg  # jana voi olla useassa ruudussa
        return found.values()
    return near


def runs(flags):
    """Peräkkäiset samat arvot: [(alku, loppu, arvo)] (indeksit mukaan lukien)."""
    out, i0 = [], 0
    for i in range(1, len(flags) + 1):
        if i == len(flags) or flags[i] != flags[i0]:
            out.append((i0, i - 1, flags[i0]))
            i0 = i
    return out


def bridge_test(ways):
    """Funktio (x, y, z) → jätetäänkö viivan piste pois maanpinnasta: sillan kannella (OSM:n sillan
    alueella, kansi + 2 m, ja vähintään GAME_LINE_ABOVE alkuperäisen korkeusmallin yläpuolella, josta
    sillat on poistettu; palauttaa sillan indeksin väylissä) tai sillan penkereen sisällä (vähintään
    GAME_LINE_ABOVE pelillisen maaston pinnan alapuolella, esim. alikulku, jonka kohdalta penger on
    täytetty; palauttaa "alla"). Muuten None."""
    dem, polys, cell = dem_sampler(), collections.defaultdict(list), 100.0  # sillat 100 m:n ruutuihin
    for wi, (tags, pts, _) in enumerate(ways):
        kind = bridge_kind(tags)
        if kind and len(pts) > 1:
            ring = offset_line(pts, kind[1] + 2) + offset_line(pts, -kind[1] - 2)[::-1]
            xs, ys = [p[0] for p in ring], [p[1] for p in ring]
            poly = (min(xs), min(ys), max(xs), max(ys), [ring + [ring[0]]], wi)
            for cx in range(int(poly[0] // cell), int(poly[2] // cell) + 1):
                for cy in range(int(poly[1] // cell), int(poly[3] // cell) + 1):
                    polys[(cx, cy)].append(poly)

    def test(x, y, z):
        if z < dem(x, y, "peli") - GAME_LINE_ABOVE:
            return "alla"
        if z - dem(x, y, False) <= GAME_LINE_ABOVE:
            return None
        near = polys.get((int(x // cell), int(y // cell)), ())
        return next((wi for a, b, c, d, poly, wi in near if a <= x <= c and b <= y <= d and point_in_polygon(x, y, poly)), None)
    return test


_landcover_osm = None
OSM_PARTS = (3, 4)  # Overpass-kysely paloina (itä–länsi, etelä–pohjoinen)


def landcover_osm():
    """OpenStreetMapin ajotiet, raiteet, ylitykset ja sillat koko Espoosta: väylät [(tagit, [(x, y), ...]
    paikallisina metreinä, solmut)] ja ylityskohtien solmut. Espoon ulkopuoliset (rajasta yli 60 m)
    jätetään pois, sillä naapurikuntien maastoa ei piirretä."""
    global _landcover_osm
    if _landcover_osm:
        return _landcover_osm
    # Koko Espoo yhtenä kyselynä ei ehdi palvelinten aikarajaan, joten haetaan paloina; rajalla olevat
    # väylät tulevat useasta palasta.
    w, s, e, n = ESPOO_LONLAT
    os.makedirs(os.path.join(CACHE, "pelimaasto"), exist_ok=True)
    elements, seen = [], set()
    for i in range(OSM_PARTS[0]):
        for j in range(OSM_PARTS[1]):
            box = (f"({s + (n - s) * j / OSM_PARTS[1]:.5f},{w + (e - w) * i / OSM_PARTS[0]:.5f},"
                   f"{s + (n - s) * (j + 1) / OSM_PARTS[1]:.5f},{w + (e - w) * (i + 1) / OSM_PARTS[0]:.5f})")
            query = (f'[out:json][timeout:300];(way["highway"~"^({"|".join(VEHICLE_ROADS)})(_link)?$"]{box};'
                     f'way["railway"~"^(rail|tram|light_rail)$"]{box};way["footway"="crossing"]{box};'
                     f'way["cycleway"="crossing"]{box};node["highway"="crossing"]{box};way["bridge"]["bridge"!="no"]{box};);out geom;')
            with open(overpass_post(query, os.path.join(CACHE, "pelimaasto", f"osm_espoo_{i}_{j}.json")), encoding="utf-8") as fh:
                for el in json.load(fh)["elements"]:
                    if (el["type"], el["id"]) not in seen:
                        seen.add((el["type"], el["id"]))
                        elements.append(el)
    inside = espoo_area()
    ways = [(el.get("tags", {}), [stream_xy(g["lon"], g["lat"]) for g in el["geometry"]], el["nodes"])
            for el in elements if el["type"] == "way"]
    ways = [w for w in ways if any(inside(x, y) for x, y in w[1])]
    nodes = [el for el in elements if el["type"] == "node" and inside(*stream_xy(el["lon"], el["lat"]))]
    _landcover_osm = ways, nodes
    log(f"  OpenStreetMap: {len(ways)} väylää, {len(nodes)} ylityskohtaa")
    return _landcover_osm


def bridge_kind(tags):
    """OSM:n siltaosuuden laji ja kannen puolileveys (m), tai None."""
    hw, rw = tags.get("highway", ""), tags.get("railway")
    if tags.get("bridge") in (None, "no") or tags.get("layer", "0").startswith("-"):
        return None
    if rw in RAIL_KINDS:
        return "raide", 2.2
    if hw.replace("_link", "") in VEHICLE_ROADS:
        return "tie", game_road_half(tags) + 1.0
    if hw in ("footway", "cycleway", "path", "pedestrian", "steps", "bridleway"):
        try:
            return "kevyt", max(1.5, float(tags.get("width", "0")) / 2)
        except ValueError:
            return "kevyt", 1.5
    return None


def bridge_footprints(ways):
    """Pelillisen maaston siltojen (OSM:n väylät, ks. landcover_osm) alueet (kansi + 1,5 m kummallakin
    puolella) kannet kuten bridge_decks: niiden ja niiden kohdalla olevien kansien (mark_bridge_pieces)
    kohdalta korkeusmallin jänteet avataan (build_dem)."""
    to_ll = lambda x, y: [round(x / 55462.0 + 24.7, 7), round(y / 111415.0 + 60.2, 7), 0]
    out = []
    for tags, pts, _ in ways:
        kind = bridge_kind(tags)
        if kind and len(pts) > 1:
            d = kind[1] + 1.5
            out.append([[v for p in offset_line(pts, d) for v in to_ll(*p)], [v for p in offset_line(pts, -d) for v in to_ll(*p)]])
    return out


def road_footprints(ways, decks=(), edges=()):
    """Kannella kulkevien muiden ajoteiden ja raiteiden alueet (ajorata + 0,5 m) kannet kuten bridge_decks:
    niiden kohdalla sillan kohdalla olevaa kantta (mark_bridge_pieces) ei avata (dem_patch), jottei tie
    katkea aukkoon, jos OSM:n silta ei jatku sen kohdalle (esim. sivusta sillalle liittyvä tie, tai tie
    kannella, jota OSM:ssä ei ole merkitty sillaksi). Tie on kannella siltä matkalta (2 m välein, + 2 m),
    jolla sen kohdalla on kannen korkeudella (BRIDGE_EXT_DZ) kantakartan ajoradan reunaviiva (edges).
    Sillan ali kulkevien teiden, myös sillan päästä alas laskeutuvien ramppien, reunaviivat ovat alempana."""
    to_ll = lambda x, y: [round(x / 55462.0 + 24.7, 7), round(y / 111415.0 + 60.2, 7), 0]
    decks_at, near_edges, dem = bridge_deck_index(decks), segment_grid(edges), dem_sampler()

    def on_deck(x, y, half):
        zs = [z for z in decks_at(x, y) if z - dem(x, y, False) >= OPEN_MIN]
        for a, b in near_edges(x, y, half + 1.5) if zs else ():
            dx, dy = b[0] - a[0], b[1] - a[1]
            t = max(0.0, min(1.0, ((x - a[0]) * dx + (y - a[1]) * dy) / ((dx * dx + dy * dy) or 1.0)))
            ze = a[2] + (b[2] - a[2]) * t
            if a[2] and b[2] and math.hypot(a[0] + dx * t - x, a[1] + dy * t - y) <= half + 1.5 \
                    and any(abs(ze - z) <= BRIDGE_EXT_DZ for z in zs):
                return True
        return False

    out = []
    for tags, pts, _ in ways:
        if bridge_kind(tags) or osm_covered(tags) or len(pts) < 2:
            continue
        if tags.get("highway", "").replace("_link", "") in VEHICLE_ROADS:
            half = game_road_half(tags) + 0.5
        elif tags.get("railway") in RAIL_KINDS:
            half = 2.2
        else:
            continue
        line = [(x, y) for x, y, _ in resample_line([(x, y, 0.0) for x, y in pts], 2.0)]
        flags = [on_deck(x, y, half) for x, y in line]
        for i0, i1, flag in runs(flags):
            if flag:
                part = line[max(0, i0 - 1):i1 + 2]  # + yksi näyte (2 m) kummassakin päässä
                if len(part) > 1:
                    out.append([[v for p in offset_line(part, half) for v in to_ll(*p)], [v for p in offset_line(part, -half) for v in to_ll(*p)]])
    return out


BRIDGE_CELL_MERC = 2e-5  # Web Mercator -yksikköä (noin 400 m): kansien palojen hakuruudukko


def deck_cells(bbox):
    x0, y0, x1, y1 = bbox
    return [(i, j) for i in range(int(x0 // BRIDGE_CELL_MERC), int(x1 // BRIDGE_CELL_MERC) + 1)
            for j in range(int(y0 // BRIDGE_CELL_MERC), int(y1 // BRIDGE_CELL_MERC) + 1)]


def deck_ring(d):
    if "_ring" not in d:
        d["_ring"] = [tuple(p) for p in d["ring"]] + [tuple(d["ring"][0])]
    return d["_ring"]


def mark_bridge_pieces(decks):
    """Merkitsee kannet, kaistaleet ja raiteet, jotka ovat OSM:n sillan alueella (siltaala), sillan
    kohdalla oleviksi (d["silta"]). Pelillisessä maastossa ne avataan siellä, missä ne ovat vähintään
    OPEN_MIN maanpinnan yläpuolella (build_dem), koska avaamatta jäänyt kansi näkyisi 3D-sillan
    jatkona maaston kohoumana, jonka kyljet ovat pystysuoria seiniä. Pala on sillan kohdalla, jos sen
    tai alueen keskiviivan piste on toisen sisällä."""
    areas = collections.defaultdict(list)
    for a in decks:
        if a["kind"] == "siltaala":
            for key in deck_cells(a["bbox"]):
                areas[key].append(a)
    mids = lambda d: (d["A"][:, :2] + d["B"][:, :2]) / 2
    inside = lambda P, d: any(point_in_polygon(x, y, [deck_ring(d)]) for x, y in P)
    for d in decks:
        if d["kind"] not in ("kansi", "kaista", "raide"):
            continue
        near = {id(a): a for key in deck_cells(d["bbox"]) for a in areas.get(key, ())}.values()
        d["silta"] = any(d["bbox"][0] <= a["bbox"][2] and a["bbox"][0] <= d["bbox"][2] and d["bbox"][1] <= a["bbox"][3]
                         and a["bbox"][1] <= d["bbox"][3] and (inside(mids(d), a) or inside(mids(a), d)) for a in near)


def deck_height(d, X, Y):
    """Kannen palan korkeus pisteessä (Web Mercator) reunojen välissä kuten dem_patch."""
    def near(P):
        best = (math.inf, 0.0)
        for (ax, ay, az), (bx, by, bz) in zip(P, P[1:]):
            dx, dy = bx - ax, by - ay
            l2 = dx * dx + dy * dy
            t = max(0.0, min(1.0, ((X - ax) * dx + (Y - ay) * dy) / l2)) if l2 else 0.0
            d2 = math.hypot(ax + t * dx - X, ay + t * dy - Y)
            if d2 < best[0]:
                best = (d2, az + (bz - az) * t)
        return best
    (da, za), (db, zb) = near(d["A"]), near(d["B"])
    return (za * db + zb * da) / (da + db) if da + db > 0 else za


def bridge_deck_index(decks):
    """Funktio (x, y) paikallisina metreinä → sillan kohdalla olevien kansien (mark_bridge_pieces)
    korkeudet pisteessä."""
    grid = collections.defaultdict(list)
    for d in decks:
        if d.get("silta"):
            for key in deck_cells(d["bbox"]):
                grid[key].append(d)

    def decks_at(x, y):
        X, Y = merc_unit(x / 55462.0 + 24.7, y / 111415.0 + 60.2)
        key = (int(X // BRIDGE_CELL_MERC), int(Y // BRIDGE_CELL_MERC))
        return [deck_height(d, X, Y) for d in grid.get(key, ()) if d["bbox"][0] <= X <= d["bbox"][2]
                and d["bbox"][1] <= Y <= d["bbox"][3] and point_in_polygon(X, Y, [deck_ring(d)])]
    return decks_at


def bridge_extensions(decks, ways):
    """OSM:n siltojen jatkeet kantakartan kansien mukaan (OPEN_MIN). Sillan vapaasta päästä (solmu ei
    ole toisen siltaosuuden) kuljetaan jokaista siitä lähtevää samanlajista väylää pitkin (esim. jatkava
    tie ja sillan päästä kääntyvä tie) BRIDGE_EXT_STEP välein, niin kauan kuin kohdalla on sillan
    kohdalla oleva kansi (mark_bridge_pieces) vähintään OPEN_MIN maanpinnan yläpuolella ja enintään
    BRIDGE_EXT_DZ edellisestä kohdasta.
    Palauttaa [[sillan pään solmu, jatkavan väylän toisen pään solmu, jatkeen pituus m], ...]."""
    dem, decks_at = dem_sampler(), bridge_deck_index(decks)
    bridge_nodes, ends = collections.Counter(), collections.defaultdict(list)
    for k, (tags, pts, nodes) in enumerate(ways):
        if bridge_kind(tags):
            bridge_nodes.update(set(nodes))
        elif len(pts) > 1:
            ends[nodes[0]].append((k, True))
            ends[nodes[-1]].append((k, False))
    out = []
    for tags, pts, nodes in ways:
        if not (kind := bridge_kind(tags)) or len(pts) < 2:
            continue
        for node, p in ((nodes[0], pts[0]), (nodes[-1], pts[-1])):
            zs = decks_at(*p)
            if bridge_nodes[node] > 1 or not zs:
                continue  # jatkuu toisena siltaosuutena tai ei kantta
            for k, at_start in ends[node]:
                out += walk_extension(ways, ends, kind[0], k, at_start, node, max(zs), decks_at, dem)
    log(f"  siltojen jatkeet kantakartan kansien mukaan: {len(out)}, yhteensä {sum(e[2] for e in out):.0f} m")
    return out


def walk_extension(ways, ends, kind, k, at_start, node, zstart, decks_at, dem, budget=BRIDGE_EXT_MAX, depth=0):
    """Sillan jatke väylää k pitkin solmusta node, josta kannen korkeus on zstart (bridge_extensions).
    Jos kansi jatkuu väylän päähän asti (esim. liittymä sillan vieressä), jatketaan siitä lähteviä
    samanlajisia väyliä pitkin (ends: solmu → [(väylä, alkaako se solmusta)]), enintään kolme väylää ja
    yhteensä budget metriä. Palauttaa [[solmu, toisen pään solmu, pituus m], ...]."""
    if (bridge_kind({**ways[k][0], "bridge": "yes"}) or ("",))[0] != kind:
        return []
    seq = ways[k][1] if at_start else ways[k][1][::-1]
    dist = [0.0]
    for a, b in zip(seq, seq[1:]):
        dist.append(dist[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
    total = dist[-1]
    samples = [BRIDGE_EXT_STEP * j for j in range(1, int(min(budget, total) / BRIDGE_EXT_STEP) + 1)]
    if total <= budget and (not samples or total - samples[-1] > 0.5):
        samples.append(total)  # myös väylän pää
    zprev, last, failed = zstart, 0.0, False
    for s in samples:
        i = max(0, min(len(seq) - 2, next((j for j in range(len(dist) - 1) if dist[j + 1] >= s), len(seq) - 2)))
        f = (s - dist[i]) / ((dist[i + 1] - dist[i]) or 1.0)
        x, y = seq[i][0] + (seq[i + 1][0] - seq[i][0]) * f, seq[i][1] + (seq[i + 1][1] - seq[i][1]) * f
        z = min(decks_at(x, y), key=lambda v: abs(v - zprev), default=None)
        if z is None or abs(z - zprev) > BRIDGE_EXT_DZ or z - dem(x, y, False) < OPEN_MIN:
            failed = True
            break
        last, zprev = s, z
    other = ways[k][2][-1] if at_start else ways[k][2][0]
    if not failed and total <= budget and depth < 2:  # kansi jatkuu väylän päähän: koko väylä sillaksi
        out = [[node, other, round(total, 1)]]
        for k2, at_start2 in ends[other]:
            if k2 != k:
                out += walk_extension(ways, ends, kind, k2, at_start2, other, zprev, decks_at, dem, budget - total, depth + 1)
        return out
    if last < 4.0:
        return []
    return [[node, other, round(min(last + BRIDGE_EXT_STEP / 2, total - 0.5), 1)]]


def split_bridge_ways(ways, jatkeet):
    """Väylät, joissa siltojen jatkeet (bridge_extensions) on erotettu jatkavista väylistä omiksi
    siltaosuuksikseen (tagit kuten väylällä ja bridge=yes). Leikkauskohdassa jatke ja väylän loppu
    jakavat uuden solmun (negatiivinen tunnus), joten ne liittyvät toisiinsa."""
    by_ends = {}
    for k, (tags, pts, nodes) in enumerate(ways):
        if len(pts) > 1 and not bridge_kind(tags):
            by_ends.setdefault((nodes[0], nodes[-1]), k)
    cuts = collections.defaultdict(lambda: [0.0, 0.0])  # väylä → [jatke alussa, jatke lopussa] (m)
    for node, other, length in jatkeet:
        if (k := by_ends.get((node, other))) is not None:
            cuts[k][0] = length
        elif (k := by_ends.get((other, node))) is not None:
            cuts[k][1] = length
    out, new_id = [], 0
    for k, (tags, pts, nodes) in enumerate(ways):
        if k not in cuts:
            out.append((tags, pts, nodes))
            continue
        s = [0.0]
        for a, b in zip(pts, pts[1:]):
            s.append(s[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
        head, tail = cuts[k]
        bounds = [0.0, s[-1]] if head + tail >= s[-1] - 1.0 else [0.0] + [head] * bool(head) + [s[-1] - tail] * bool(tail) + [s[-1]]

        def at(c):
            i = max(0, min(len(s) - 2, next((j for j in range(len(s) - 1) if s[j + 1] >= c), len(s) - 2)))
            f = (c - s[i]) / ((s[i + 1] - s[i]) or 1.0)
            return (pts[i][0] + (pts[i + 1][0] - pts[i][0]) * f, pts[i][1] + (pts[i + 1][1] - pts[i][1]) * f)
        ids = {}
        for c in bounds[1:-1]:
            new_id -= 1
            ids[c] = new_id
        for a, b in zip(bounds, bounds[1:]):
            inner = [j for j in range(len(pts)) if a < s[j] < b]
            part = [pts[0] if a == 0 else at(a)] + [pts[j] for j in inner] + [pts[-1] if b == s[-1] else at(b)]
            part_nodes = [nodes[0] if a == 0 else ids[a]] + [nodes[j] for j in inner] + [nodes[-1] if b == s[-1] else ids[b]]
            bridge = (head and a == 0) or (tail and b == s[-1])
            out.append(({**tags, "bridge": "yes"} if bridge else tags, part, part_nodes))
    return out


def game_ways():
    """Pelillisen maaston OSM:n väylät (landcover_osm), joissa siltoja on jatkettu kantakartan kansien
    mukaan (sillat.json, jatkeet: bridge_extensions). Jatkeen kohdalla silta on 3D-mallina, eikä tie
    tai sen viivat ole maanpinnassa."""
    ways, nodes = landcover_osm()
    with open(os.path.join(PUBLIC_DATA, "sillat.json"), encoding="utf-8") as fh:
        jatkeet = json.load(fh).get("jatkeet", [])
    return split_bridge_ways(ways, jatkeet), nodes


def resample_line(pts, step):
    """Murtoviiva [(x, y, z), ...] tasavälein (noin step)."""
    s = [0.0]
    for a, b in zip(pts, pts[1:]):
        s.append(s[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
    n = max(2, int(math.ceil(s[-1] / step)) + 1)
    out, i = [], 0
    for k in range(n):
        t = s[-1] * k / (n - 1)
        while i < len(pts) - 2 and s[i + 1] < t:
            i += 1
        f = (t - s[i]) / (s[i + 1] - s[i]) if s[i + 1] > s[i] else 0.0
        out.append(tuple(pts[i][c] + (pts[i + 1][c] - pts[i][c]) * f for c in range(3)))
    return out


def bridge_edge_offsets(line, half, road_edges, z_ends, reach=8.0):
    """Ajoradan reunaviivojen sivusiirrot (m, oikealle positiivinen) sillan alussa ja lopussa: maanpinnan
    reunaviivojen (road_edges: segment_grid, pisteet (x, y, z)) lähimmät kohdat enintään reach metrin päässä
    sillan päästä ja kannen leveydellä. Mukaan otetaan vain sillan suuntaiset viivat (enintään 25°) kannen
    pään korkeudelta (z_ends, ±EDGE_DZ): muuten mukaan tulisi esim. sillan alta poikittain kulkevan tien
    reunoja. Jos viivoja on enemmän kuin kaksi, uloimmat ovat ajoradan reunat. Alun ja lopun siirrot
    paritetaan lähimmän mukaan (ero enintään 2 m); parittomat jatkuvat samana. Palauttaa [[alku, loppu], ...]."""
    def at_end(p, q, z):
        ux, uy = q[0] - p[0], q[1] - p[1]
        ln = math.hypot(ux, uy) or 1.0
        ux, uy = ux / ln, uy / ln
        found = []
        for a, b in road_edges(p[0], p[1], reach + half):
            dx, dy = b[0] - a[0], b[1] - a[1]
            l2 = dx * dx + dy * dy
            if not l2 or abs(dx * ux + dy * uy) < 0.9 * math.sqrt(l2):
                continue
            t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2))
            if a[2] and b[2] and abs(a[2] + (b[2] - a[2]) * t - z) > EDGE_DZ:  # korkeus 0 = korkeus puuttuu
                continue
            cx, cy = a[0] + t * dx - p[0], a[1] + t * dy - p[1]
            if math.hypot(cx, cy) > reach + half:
                continue
            along, side = cx * ux + cy * uy, cx * uy - cy * ux  # oikea normaali (uy, -ux)
            if abs(along) <= reach and abs(side) <= half:
                found.append(side)
        merged = []
        for v in sorted(found):
            if merged and v - merged[-1][-1] < 0.6:
                merged[-1].append(v)
            else:
                merged.append([v])
        sides = [sum(m) / len(m) for m in merged]
        return sides if len(sides) <= 2 else [sides[0], sides[-1]]

    start = at_end(line[0], line[1], z_ends[0])
    # Lopussa kulkusuunta käännetään, jolloin myös sivu kääntyy.
    end = [-v for v in at_end(line[-1], line[-2], z_ends[1])]
    pairs = []
    for v in start:
        w = min(end, key=lambda e: abs(e - v), default=None)
        pairs.append([round(v, 2), round(w if w is not None and abs(w - v) < 2 else v, 2)])
    for w in end:
        if all(abs(w - p[1]) > 0.3 for p in pairs):
            pairs.append([round(w, 2), round(w, 2)])
    return pairs


# OSM:n silta päättyy paikoin ennen avattua kantta (build_dem: siltaala ja korkeat kannet), jolloin
# 3D-sillan ja kannen tasolla jatkuvan maan väliin jää rako: kulkuneuvo putoaisi siihen ja jatkaisi
# sillan ali (transit.js). Vapaata päätä (ei jatku toisena siltaosuutena) jatketaan suoraan, kunnes
# pelillinen maasto on enintään BRIDGE_GAP_DZ kannen pään alapuolella, jos rako on avattua kantaa
# (nostettu maasto yli metrin pelillisen yläpuolella) ja umpeutuu BRIDGE_GAP_MAX matkalla.
BRIDGE_GAP_MAX, BRIDGE_GAP_DZ = 15, 0.5  # m


def bridge_gap(pts, at_end, dem):
    """Sillan pään jatke (m) avatun raon yli tai 0 (pts paikallisina metreinä, ks. BRIDGE_GAP_MAX)."""
    a, c = (pts[-1], pts[-2]) if at_end else (pts[0], pts[1])
    ln = math.hypot(a[0] - c[0], a[1] - c[1])
    if not ln:
        return 0
    ux, uy, top, gap = (a[0] - c[0]) / ln, (a[1] - c[1]) / ln, dem(a[0], a[1]), False
    for s in range(1, BRIDGE_GAP_MAX + 1):
        x, y = a[0] + ux * s, a[1] + uy * s
        game = dem(x, y, "peli")
        if game >= top - BRIDGE_GAP_DZ:
            return s if gap else 0
        if dem(x, y) < game + 1.0:
            return 0  # maa on alempana muutenkin (esim. portaat), ei avattu kansi
        gap = True
    return 0


def game_bridges(ways, road_edges=lambda x, y, r: ()):
    """Pelillisen maaston 3D-sillat OSM:n siltaosuuksista [(tagit, [(x, y), ...], solmut)]. Kannen
    korkeus näytteittäin (2 m) on siltojen kohdalla nostetusta korkeusmallista (kantakartan mitatut
    kannet, build_dem) tai, jos se on alempana, suoraan sillan päiden välillä. Pään korkeus on tien
    pinnasta 4 m sillan ulkopuolelta (silta, jolle kansia ei ole, tai kansi mitattu ajorataa alempaa),
    paitsi jos sillan pää jatkuu toisena siltaosuutena (esim. liittymä sillalla): silloin pää on
    viereisen osuuden kannen korkeudella, jottei lyhyt osuus kallistu maahan ja kansi lopu ilmaan.
    Sillat, jotka eivät ole vähintään metriä maanpinnan yläpuolella, jätetään pois.
    Palauttaa [{"p": [lon, lat, z, ...], "w": puolileveys (m), "k": tie | kevyt | raide, "v": kaistaviivojen
    siirrot oikealle (m), jos tiellä on viivoja, "r": ajoradan reunaviivat [[siirto alussa, siirto
    lopussa], ...]: maanpinnan reunaviivojen (road_edges: segment_grid, kantakartta) sivusijainnit sillan päiden
    ulkopuolelta, jolloin kannen reunaviivat jatkavat tien reunaviivoja, "ka": kaiteet janoittain, jos
    osa sivuista on toisen sillan kannella, "tu": päätuet [alussa, lopussa] (1 = tuki), "ra": "ratikka", jos
    raidesilta on raitiotien}]."""
    import numpy as np
    dem, items = dem_sampler(), []
    shared = collections.Counter(nid for tags, pts, nodes in ways if len(pts) >= 2 and bridge_kind(tags) for nid in set(nodes))
    for tags, pts, nodes in ways:
        if len(pts) < 2 or not (bk := bridge_kind(tags)):
            continue
        osm, ext = pts, [0.0, 0.0]
        for at_end in (False, True):  # vapaa pää avatun raon yli (bridge_gap)
            if shared[nodes[-1 if at_end else 0]] == 1 and (gap := bridge_gap(pts, at_end, dem)):
                a, c = (pts[-1], pts[-2]) if at_end else (pts[0], pts[1])
                ln = math.hypot(a[0] - c[0], a[1] - c[1])
                p = (a[0] + (a[0] - c[0]) / ln * gap, a[1] + (a[1] - c[1]) / ln * gap)
                pts = [*pts, p] if at_end else [p, *pts]
                ext[at_end] = gap
        line = resample_line([(x, y, 0.0) for x, y in pts], 2.0)
        s = [0.0]
        for a, b in zip(line, line[1:]):
            s.append(s[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
        so = [ext[0]]  # OSM:n pisteiden matkat alusta (jaetut solmut)
        for a, b in zip(osm, osm[1:]):
            so.append(so[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
        # Päiden korkeus tien pinnasta 4 m sillan ulkopuolelta (kantakartan kansi voi olla mitattu ajorataa
        # alempaa, esim. alikulun kohdalla).
        ends = []
        for a, c in ((line[0], line[1]), (line[-1], line[-2])):
            ln = math.hypot(a[0] - c[0], a[1] - c[1]) or 1.0
            ends.append(dem(a[0] + (a[0] - c[0]) / ln * 4, a[1] + (a[1] - c[1]) / ln * 4))
        items.append({"tags": tags, "kind": bk, "line": line, "s": np.array(s), "so": so, "nodes": nodes, "e": ends,
                      "zl": np.array([dem(x, y) for x, y, _ in line]), "zo": np.array([dem(x, y, False) for x, y, _ in line])})
    # Siltaosuuksien yhteiset solmut. Pää, joka on toisen osuuden solmu, saa korkeutensa viereisistä
    # osuuksista (korkein); korkeudet päivitetään, kunnes ne eivät enää muutu.
    where = collections.defaultdict(list)
    for it in items:
        for nid, sv in zip(it["nodes"], it["so"]):
            where[nid].append((it, sv))
    profile = lambda it: np.maximum(it["zl"], it["e"][0] + (it["e"][1] - it["e"][0]) * it["s"] / (it["s"][-1] or 1))
    for it in items:
        it["z"] = profile(it)
    for _ in range(8):
        changed = False
        for it in items:
            for k, nid in ((0, it["nodes"][0]), (1, it["nodes"][-1])):
                others = [float(np.interp(sv, o["s"], o["z"])) for o, sv in where[nid] if o is not it]
                if others and max(others) > it["e"][k] + 0.01:
                    it["e"][k] = max(others)
                    changed = True
        for it in items:
            it["z"] = profile(it)
        if not changed:
            break
    out = []
    for it in items:
        (kind, half), line, s, tags = it["kind"], it["line"], it["s"], it["tags"]
        z = list(it["z"])
        z = [sorted(z[max(0, i - 2):i + 3])[len(z[max(0, i - 2):i + 3]) // 2] for i in range(len(z))]  # mediaani
        if max(a - b for a, b in zip(z, it["zo"])) < 1.0:
            continue
        keep = sorted(set(simplify_indices([p[:2] for p in line], 0.3)) | set(simplify_indices(list(zip(s, z)), 0.05)))
        bridge = {"p": [v for i in keep for v in (round(line[i][0] / 55462.0 + 24.7, 6), round(line[i][1] / 111415.0 + 60.2, 6),
                                                round(z[i], 2))], "w": round(half, 1), "k": kind}
        if kind == "tie" and (lanes := lane_offsets(tags)):
            bridge["v"] = [round(d, 2) for d, _ in lanes]  # kaistaviivat kannelle (siirto oikealle, m)
        if kind == "tie" and (edges := bridge_edge_offsets(line, half, road_edges, (z[0], z[-1]))):
            bridge["r"] = edges
        if kind == "raide" and RAIL_KINDS.get(tags.get("railway")) == "ratikka":
            bridge["ra"] = "ratikka"  # raitiotie: kannen raiteen sepeli tummempi kuten maassa (pelimaasto.js)
        # Päätuki vapaaseen päähän (ei jatku toisena siltaosuutena), joka on yli metrin pelillisen maaston
        # yläpuolella 3 m pään ulkopuolelta, esim. portaisiin tai rakennukseen päättyvä kevyen liikenteen silta.
        supports = []
        for nid, (a, c), zend in ((it["nodes"][0], line[:2], z[0]), (it["nodes"][-1], line[-1:-3:-1], z[-1])):
            ln = math.hypot(a[0] - c[0], a[1] - c[1]) or 1.0
            free = all(o is it for o, _ in where[nid])
            supports.append(int(free and zend - dem(a[0] + (a[0] - c[0]) / ln * 3, a[1] + (a[1] - c[1]) / ln * 3, "peli") > 1.0))
        if any(supports):
            bridge["tu"] = supports
        out.append(bridge)
    # Kaiteet pois sivuilta, jotka ovat toisen sillan kannella (esim. liittymä sillalla, jossa lyhyt
    # osuus kulkee pääsillan poikki): "ka" on merkki janaa kohden, bitti 1 vasen ja 2 oikea kaide. Sivu
    # tarkistetaan 2 m välein; jos jokin kohta on toisella kannella, janan kaide jätetään pois.
    decks = [[((b["p"][i] - 24.7) * 55462.0, (b["p"][i + 1] - 60.2) * 111415.0) for i in range(0, len(b["p"]), 3)] for b in out]
    near, owner = segment_grid(decks), {}
    for k, pts in enumerate(decks):
        for a, c in zip(pts, pts[1:]):
            owner[(a, c)] = k

    def on_other(k, x, y):
        for a, c in near(x, y, 30):
            j = owner[(a, c)]
            if j == k:
                continue
            ex, ey = c[0] - a[0], c[1] - a[1]
            t = max(0.0, min(1.0, ((x - a[0]) * ex + (y - a[1]) * ey) / (ex * ex + ey * ey or 1)))
            if math.hypot(a[0] + ex * t - x, a[1] + ey * t - y) < out[j]["w"] - 0.3:
                return True
        return False
    for k, (bridge, pts) in enumerate(zip(out, decks)):
        flags = []
        for (ax, ay), (cx, cy) in zip(pts, pts[1:]):
            ln = math.hypot(cx - ax, cy - ay) or 1.0
            ux, uy, w = (cx - ax) / ln, (cy - ay) / ln, bridge["w"] - 0.2  # vasen normaali (-uy, ux)
            steps = [ln / 2] if ln < 3 else [1.0 + i * (ln - 2.0) / max(1, round((ln - 2.0) / 2)) for i in range(round((ln - 2.0) / 2) + 1)]
            flags.append(str(sum(bit for bit, side in ((1, w), (2, -w))
                                 if not any(on_other(k, ax + ux * t - uy * side, ay + uy * t + ux * side) for t in steps))))
        if any(f != "3" for f in flags):
            bridge["ka"] = "".join(flags)
    return out


def build_district_labels():
    """Kaupunginosien nimille yksi piste kunkin alueen sisältä. Rajat ulottuvat usein
    merelle, joten nimi sijoitetaan alueen rakennusten keskelle, kun rakennukset on ladattu."""
    log("kaupunginosien nimet")
    path = os.path.join(OUT, "kaupunginosat.geojson")
    with open(path, encoding="utf-8") as fh:
        src = json.load(fh)["features"]
    buildings = building_points()
    feats = []
    for f in src:
        g = f["geometry"]
        polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
        poly = max(polys, key=lambda p: abs(signed_area(p[0])))
        point = building_center(polys, buildings) or label_point(poly)
        feats.append({
            "type": "Feature",
            "properties": {"nimi": district_name(f["properties"].get("KAUPUNGINOSANNIMI_FI"))},
            "geometry": {"type": "Point", "coordinates": point},
        })
    write_geojson("kaupunginosat_nimet", feats, PUBLIC_DATA)


def district_name(s):
    # ESPOON KESKUS → Espoon keskus, POHJOIS-TAPIOLA → Pohjois-Tapiola
    return "-".join(part[:1].upper() + part[1:] for part in str(s or "").lower().split("-"))


def building_points():
    path = os.path.join(OUT, "rakennukset.geojson")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as fh:
        pts = []
        for f in json.load(fh)["features"]:
            g = f["geometry"]
            ring = (g["coordinates"] if g["type"] == "Polygon" else g["coordinates"][0])[0]
            pts.append((ring[0][0], ring[0][1]))
    return pts


def building_center(polys, pts):
    """Alueen sisällä olevista rakennuksista se, joka on lähimpänä niiden keskipistettä."""
    coarse = [[r[:: max(1, len(r) // 200)] + [r[-1]] for r in poly] for poly in polys]
    xs = [p[0] for poly in polys for p in poly[0]]
    ys = [p[1] for poly in polys for p in poly[0]]
    minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
    inside = [p for p in pts if minx <= p[0] <= maxx and miny <= p[1] <= maxy
              and any(point_in_polygon(p[0], p[1], c) for c in coarse)]
    if len(inside) < 5:
        return None
    mx = sum(p[0] for p in inside) / len(inside)
    my = sum(p[1] for p in inside) / len(inside)
    best = min(inside, key=lambda p: ((p[0] - mx) * 0.5) ** 2 + (p[1] - my) ** 2)
    return [round(best[0], 6), round(best[1], 6)]


def label_point(poly):
    """Karkea 'kauimpana reunoista' -piste: ruudukkohaku monikulmion sisältä.
    Etäisyys lasketaan harvennettuun reunaan, sillä tarkkuudeksi riittää nimen sijoitus."""
    ring = poly[0]
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    step = max(1, len(ring) // 150)
    coarse = [r[::step] + [r[-1]] for r in poly]
    best, best_d = None, -1.0
    n = 16
    for i in range(1, n):
        for j in range(1, n):
            x = min(xs) + (max(xs) - min(xs)) * i / n
            y = min(ys) + (max(ys) - min(ys)) * j / n
            if not point_in_polygon(x, y, poly):
                continue
            d = min(seg_dist(x, y, r[k], r[k + 1]) for r in coarse for k in range(len(r) - 1))
            if d > best_d:
                best, best_d = [round(x, 6), round(y, 6)], d
    return best or ring[0]


def seg_dist(x, y, a, b):
    # Leveyspiirillä 60° pituusaste on noin puolet leveysasteesta, joten x skaalataan.
    k = 0.5
    ax, ay, bx, by = a[0] * k, a[1], b[0] * k, b[1]
    px, py = x * k, y
    dx, dy = bx - ax, by - ay
    t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


def espoo_polygons():
    """Espoon kaupunginosat polygonilistana (rajaukseen); tyhjä, jos aineistoa ei vielä ole."""
    path = os.path.join(OUT, "kaupunginosat.geojson")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as fh:
        polys = []
        for f in json.load(fh)["features"]:
            g = f["geometry"]
            polys.extend([g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"])
    return polys


def point_in_polygon(x, y, poly):
    inside = False
    for ring in poly:  # reiät kääntävät tuloksen takaisin
        for i in range(len(ring) - 1):
            (x1, y1), (x2, y2) = ring[i], ring[i + 1]
            if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
                inside = not inside
    return inside


# ---------------------------------------------------------------- purot ja joet

SYKE_HY_WFS = "https://paikkatiedot.ymparisto.fi/geoserver/inspire_hy/wfs"
HYDRO_API = "https://rajapinnat.ymparisto.fi/api/Hydrologiarajapinta/1.1/odata"
# Syken jatkuvasti mittaava virtaama-asema Espoonjoessa. Muiden uomien virtaama arvioidaan sen avulla.
STREAM_STATION = {"id": 3006, "nimi": "Espoonjoki", "lon": 24.5967, "lat": 60.1856}
# Uomat ja valuma-alueet haetaan Espoota laajemmalta alueelta (lat, lon, lat, lon), jotta Espoon
# läpi virtaavien uomien yläjuoksun valuma-ala tulee mukaan.
STREAM_OSM_BBOX = (60.0, 24.30, 60.50, 25.0)
STREAM_SYKE_BBOX = (60.0, 24.25, 60.55, 25.1)
STREAM_MARGIN = 500  # m: näin kaukana Espoon rajan takana olevat uomat ovat mukana
STREAM_SIMPLIFY = 0.7  # m
# Kartan vesialueet (HSY:n maanpeiteaineisto, layers.js: wms_vesialueet) osuvat uomaan ilmakuvassa ja
# korkeusmallissa, mutta OSM:n uoma on paikoin piirretty mutkia oikaisten tai sivuun. Uoma ohjataan
# vesialueen keskelle, kun se lähtee vesialueelta ja palaa sinne (stream_fit_water).
STREAM_WATER = "asuminen_ja_maankaytto:maanpeite_vesi_2024"
STREAM_WATER_BBOX = (60.08, 24.40, 60.43, 24.96)  # lat, lon, lat, lon
STREAM_FIT_STEP = 1.5  # m: uoman näytteiden väli
STREAM_FIT_GAP = 1000  # m: pisin vesialueen ulkopuolinen pätkä, joka ohjataan vesialueelle
STREAM_FIT_DIST = 100  # m: ... kun pätkä on enintään näin kaukana vesialueesta
STREAM_FIT_MIN = 3  # m: tätä pienemmät poikkeamat eivät yksin riitä korjaukseen
STREAM_FIT_MARGIN = 25  # m: korjattu pätkä alkaa ja päättyy näin pitkältä vesialueen sisältä
STREAM_FIT_CELL = 1.0  # m: ruudukko, jossa keskilinja haetaan
STREAM_FIT_HALF = 12  # m: leveämmät vedet (järvet, lammet) jätetään ennalleen (puolileveyden mediaani)
WATER_CELL = 20  # m: vesialueiden reunat vaakakaistoittain ja ruuduittain


def stream_xy(lon, lat):
    """Paikalliset metrit kuten selaimessa (transit.js, bridges.js)."""
    return (lon - 24.7) * 55462.0, (lat - 60.2) * 111415.0


def build_streams():
    """Purot ja joet virtaussuuntineen ja yläpuolisine valuma-aloineen sekä Espoonjoen
    virtaaman kuukausitilastot. Selain arvioi muiden uomien virtaaman valuma-alan suhteessa
    Espoonjoen mittaukseen ja näyttää virtauksen lähikuvassa (streams.js).

    Uomat ovat OpenStreetMapista (waterway=river/stream/canal). Viivat on piirretty
    virtaussuuntaan (Espoossa Syken uomaverkoston kanssa päällekkäisistä uomista 99,9 %
    samaan suuntaan), ja rummut on merkitty. Vesialueen viereen piirretyt pätkät ohjataan
    HSY:n vesialueiden keskelle (stream_fit_water). Yläpuolinen valuma-ala kertyy alavirtaan Syken
    valuma-aluejaon pienimmistä alueista: kunkin alueen oma pinta-ala jaetaan sen sisällä
    kulkeville uomille pituuksien suhteessa. Järvien kohdalla OSM:n uomat katkeavat, joten
    alueiden purkupisteissä kertymä nostetaan vähintään Syken laskemaan yläpuoliseen valuma-alaan.

    Tiedosto: asema {id, nimi, lon, lat, ala, kuukaudet [[mediaani, p10, p90] × 12], jakso},
    uomat [{p: [lon, lat, ...] alavirtaan, o: [[alkupiste, valuma-ala km², rumpu, nimi], ...]}],
    jossa o:n rivi kuvaa ketjun osuutta pisteestä alkupiste seuraavan osuuden alkuun."""
    log("purot (OpenStreetMap, Syke)")
    s, w, n, e = STREAM_OSM_BBOX
    query = f'[out:json][timeout:240];way["waterway"~"^(river|stream|canal)$"]({s},{w},{n},{e});out body geom;'
    raw = http_get(OVERPASS, {"data": query}, os.path.join(CACHE, "purot_osm.json"))
    with open(raw, encoding="utf-8") as fh:
        data = json.load(fh)
    if "error" in data.get("remark", ""):  # Overpass voi keskeyttää haun ja palauttaa vain osan
        os.remove(raw)
        raise RuntimeError(f"Overpass: {data['remark']}")
    pieces = stream_pieces([el for el in data["elements"] if el["type"] == "way"])

    def syke(type_name, name):
        s, w, n, e = STREAM_SYKE_BBOX
        params = {"service": "WFS", "version": "2.0.0", "request": "GetFeature", "typeNames": "inspire_hy:" + type_name,
                  "outputFormat": "application/json", "srsName": "EPSG:4326",
                  "bbox": f"{s},{w},{n},{e},urn:ogc:def:crs:EPSG::4326"}  # WFS 2.0: leveysaste ensin
        with open(http_get(SYKE_HY_WFS, params, os.path.join(CACHE, name)), encoding="utf-8") as fh:
            return json.load(fh)["features"]

    areas = syke("HY.ValumaAluejakoTaso5", "valuma_taso5.json")
    outlets = syke("HY.ValumaAluejakoPurkupisteet", "valuma_purkupisteet.json")
    stream_local_areas(pieces, areas)
    acc = stream_accumulate(pieces, {})
    for _ in range(3):  # yhtymäkohtien parit tarkentuvat, kun yläjuoksun kertymät tarkentuvat
        acc = stream_accumulate(pieces, stream_outlet_anchors(pieces, areas, outlets, acc))

    keep = stream_region_filter(pieces)
    chains = []
    for chain in stream_chains(pieces, acc, keep):
        pts, osat = [], []
        for i in chain:
            p = pieces[i]
            start = max(len(pts) - 1, 0)  # osuus alkaa edellisen osuuden loppupisteestä
            pts += p["ll"] if not pts else p["ll"][1:]
            osat.append([start, round(acc[i], 3), int(p["culvert"]), p["name"]])
        chains.append((pts, osat))
    fitted = stream_fit_water(chains, stream_water())
    uomat = []
    for pts, osat in chains:
        verts = []
        for k, o in enumerate(osat):  # osuudet yksinkertaistetaan erikseen, jotta rajat säilyvät
            seg = pts[o[0]:(osat[k + 1][0] if k + 1 < len(osat) else len(pts) - 1) + 1]
            ll = [seg[j] for j in simplify_indices([stream_xy(*q) for q in seg], STREAM_SIMPLIFY)]
            o[0] = max(len(verts) - 1, 0)
            verts += ll if not verts else ll[1:]
        uomat.append({"p": [round(v, 6) for q in verts for v in q], "o": osat})

    station = dict(STREAM_STATION)
    sx, sy = stream_xy(station["lon"], station["lat"])
    near = [i for i in range(len(pieces)) if keep[i] and point_line_distance(sx, sy, pieces[i]["xy"]) < 150]
    station["ala"] = round(max(acc[i] for i in near), 2)
    station.update(stream_station_stats(station["id"]))
    path = os.path.join(PUBLIC_DATA, "purot.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"lahde": "Uomat © OpenStreetMap-tekijät (ODbL), valuma-alueet ja virtaama © Syke (CC BY 4.0)",
                   "asema": station, "uomat": uomat}, fh, ensure_ascii=False, separators=(",", ":"))
    kept = [p for p, k in zip(pieces, keep) if k]
    log(f"  → purot.json: {len(uomat)} ketjua, {len(kept)} osuutta, {sum(p['len'] for p in kept) / 1000:.0f} km "
        f"(rumpuja {sum(p['len'] for p in kept if p['culvert']) / 1000:.0f} km), vesialueen keskelle ohjattu "
        f"{fitted[0]} pätkää ({fitted[1] / 1000:.1f} km), Espoonjoen valuma-ala asemalla "
        f"{station['ala']} km², {os.path.getsize(path) / 1e3:.0f} kt")


def stream_pieces(ways):
    """OSM:n uomaviivat osuuksiksi risteyskohdista: alku- ja loppusolmu, pisteet, nimi ja rumpu."""
    use = collections.Counter(nd for w in ways for nd in w["nodes"])
    pieces = []
    for w in ways:
        t, nodes, geom = w["tags"], w["nodes"], w["geometry"]
        name = t.get("name") or t.get("name:fi") or t.get("name:sv") or ""
        culvert = t.get("tunnel") in ("culvert", "yes", "flooded", "pipe") or t.get("culvert") == "yes"
        start = 0
        for i in range(1, len(nodes)):
            if i == len(nodes) - 1 or use[nodes[i]] > 1:
                ll = [(geom[k]["lon"], geom[k]["lat"]) for k in range(start, i + 1)]
                xy = [stream_xy(*q) for q in ll]
                length = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(xy, xy[1:]))
                pieces.append({"a": nodes[start], "b": nodes[i], "ll": ll, "xy": xy, "len": length,
                               "name": name, "culvert": culvert, "river": t["waterway"] == "river"})
                start = i
    return pieces


def stream_main_branches(pieces):
    """Haarautumissa (esim. myllykanava tai sivu-uoma, joka on piirretty joesta poispäin) vesi jatkaa
    päähaaraan: sama nimi kuin tulevalla uomalla, joki ennen puroa, avouoma ennen rumpua, pisin."""
    outs, names = collections.defaultdict(list), collections.defaultdict(set)
    for i, p in enumerate(pieces):
        outs[p["a"]].append(i)
        if p["name"]:
            names[p["b"]].add(p["name"])
    rank = lambda node: lambda i: (pieces[i]["name"] in names[node], pieces[i]["river"], not pieces[i]["culvert"], pieces[i]["len"])
    return {node: max(idx, key=rank(node)) for node, idx in outs.items() if len(idx) > 1}


def stream_local_areas(pieces, areas):
    """Valuma-alueen oma pinta-ala (km²) jaetaan alueella kulkeville uomille pituuksien suhteessa.
    Osuus kuuluu alueeseen, jolla sen keskimmäinen piste on."""
    cells, polys = collections.defaultdict(list), []
    for f in areas:
        g = f["geometry"]
        for poly in ([g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]):
            rings = [[stream_xy(x, y) for x, y, *_ in ring] for ring in poly]
            xs, ys = [x for x, _ in rings[0]], [y for _, y in rings[0]]
            for cx in range(int(min(xs) // 2000), int(max(xs) // 2000) + 1):
                for cy in range(int(min(ys) // 2000), int(max(ys) // 2000) + 1):
                    cells[(cx, cy)].append(len(polys))
            polys.append((rings, f["properties"]))
    members = collections.defaultdict(list)
    for i, p in enumerate(pieces):
        p["local"] = 0.0
        mx, my = p["xy"][len(p["xy"]) // 2]
        for k in cells.get((int(mx // 2000), int(my // 2000)), []):
            if point_in_polygon(mx, my, polys[k][0]):
                members[polys[k][1]["objectid"]].append((i, polys[k][1]))
                break
    for group in members.values():
        total = sum(pieces[i]["len"] for i, _ in group)
        area = (group[0][1]["osavalu_pa_ha"] or 0) / 100
        for i, _ in group:
            pieces[i]["local"] = area * (pieces[i]["len"] / total if total else 1 / len(group))


def stream_accumulate(pieces, anchors):
    """Yläpuolinen valuma-ala osuuden alapäässä (km²): yläpuolisten osuuksien kertymä ja osuuden oma
    osa. anchors[i] = (ala, tarkka): tarkka ala korvaa yläpuolisten kertymän, muuten se on alaraja.
    Haarautumassa kertymä jatkuu vain päähaaraan. Silmukat (esim. virheellisesti piirretyt uomat)
    puretaan käsittelemällä jokin niiden osuuksista ensin."""
    outs, ins = collections.defaultdict(list), collections.defaultdict(list)
    for i, p in enumerate(pieces):
        outs[p["a"]].append(i)
        ins[p["b"]].append(i)
    main = stream_main_branches(pieces)
    indeg = [len(ins[p["a"]]) for p in pieces]
    queue = collections.deque(i for i, d in enumerate(indeg) if d == 0)
    acc = [None] * len(pieces)
    pending = 0
    while True:
        while queue:
            i = queue.popleft()
            if acc[i] is not None:
                continue
            p = pieces[i]
            inflow = sum(acc[j] for j in ins[p["a"]] if acc[j] is not None) if main.get(p["a"], i) == i else 0.0
            area, exact = anchors.get(i, (0, False))
            acc[i] = area + p["local"] if exact else max(inflow + p["local"], area)
            for k in outs[p["b"]]:
                indeg[k] -= 1
                if indeg[k] == 0:
                    queue.append(k)
        while pending < len(pieces) and acc[pending] is not None:
            pending += 1
        if pending == len(pieces):
            return acc
        queue.append(pending)


def stream_outlet_anchors(pieces, areas, outlets, acc):
    """Valuma-alueiden purkupisteet uomaosuuksille: purkupisteen yläpuolinen valuma-ala on Syken
    laskema. Purkupiste on alueen alapäässä, joten sen kohdalle päättyvä tai sen ohi kulkeva osuus
    saa alueen yläpuolisen valuma-alan alarajaksi. Samassa pisteessä olevat purkupisteet ovat
    yhtymäkohtaan laskevia uomia: suurin valuma-ala annetaan osuudelle, jonka kertymä on suurin,
    ja pisteestä alavirtaan lähtevän pääuoman ala on tarkalleen niiden summa. Yksittäiselle
    purkupisteelle valitaan lähellä (40 m) olevista osuuksista se, jonka kertymä on lähimpänä
    Syken arvoa."""
    upstream = {f["properties"]["taso5_id"]: f["properties"]["ylavalu_pa_km2"] for f in areas}
    grid = collections.defaultdict(set)
    for i, p in enumerate(pieces):
        for x, y in p["xy"]:
            grid[(int(x // 50), int(y // 50))].add(i)
    groups = collections.defaultdict(list)
    for o in outlets:
        area = upstream.get(o["properties"]["taso5_id"])
        g = o["geometry"]
        if area:
            x, y = stream_xy(*(g["coordinates"][0] if g["type"] == "MultiPoint" else g["coordinates"])[:2])
            groups[(round(x), round(y))].append(area)
    main = stream_main_branches(pieces)
    anchors = {}

    def raise_to(i, area):
        if not anchors.get(i, (0, False))[1]:
            anchors[i] = (max(anchors.get(i, (0, False))[0], area), False)

    for (x, y), group in groups.items():
        cands = {i for cx in range(int(x // 50) - 1, int(x // 50) + 2) for cy in range(int(y // 50) - 1, int(y // 50) + 2)
                 for i in grid.get((cx, cy), ())}
        cands = [i for i in cands if point_line_distance(x, y, pieces[i]["xy"]) < 40]
        near = lambda q: math.hypot(q[0] - x, q[1] - y) < 40
        leaving = [i for i in cands if near(pieces[i]["xy"][0]) and not near(pieces[i]["xy"][-1])]
        arriving = [i for i in cands if i not in leaving]
        if len(group) == 1:
            pool = arriving or leaving
            if pool:
                raise_to(min(pool, key=lambda i: abs(math.log((acc[i] + 0.01) / group[0]))), group[0])
            continue
        for area, i in zip(sorted(group, reverse=True), sorted(arriving, key=lambda i: -acc[i])):
            raise_to(i, area)
        if leaving:
            mains = [i for i in leaving if main.get(pieces[i]["a"], i) == i]
            anchors[max(mains or leaving, key=lambda i: (pieces[i]["river"], pieces[i]["len"]))] = (sum(group), True)
    return anchors


def stream_region_filter(pieces):
    """Osuudet Espoon (ja Kauniaisten) alueella tai enintään STREAM_MARGIN metrin päässä rajasta."""
    with open(os.path.join(PUBLIC_DATA, "espoo_raja.geojson"), encoding="utf-8") as fh:
        polys = [[[stream_xy(x, y) for x, y in ring] for ring in poly]
                 for f in json.load(fh)["features"] for poly in f["geometry"]["coordinates"]]
    edges = [(a, b) for poly in polys for ring in poly for a, b in zip(ring, ring[1:])]

    def near(x, y):
        if any(point_in_polygon(x, y, poly) for poly in polys):
            return True
        return any(point_line_distance(x, y, [a, b]) < STREAM_MARGIN for a, b in edges
                   if min(a[0], b[0]) - STREAM_MARGIN < x < max(a[0], b[0]) + STREAM_MARGIN
                   and min(a[1], b[1]) - STREAM_MARGIN < y < max(a[1], b[1]) + STREAM_MARGIN)

    return [near(*p["xy"][0]) or near(*p["xy"][-1]) for p in pieces]


def stream_chains(pieces, acc, keep):
    """Osuudet ketjuiksi lähteeltä alavirtaan. Risteyksessä ketju jatkuu suurimmasta yläpuolisesta
    uomasta; sivu-uoman ketju päättyy risteykseen. Selain kuljettaa virtaviivoja ketjua pitkin."""
    ins = collections.defaultdict(list)
    for i, p in enumerate(pieces):
        if keep[i]:
            ins[p["b"]].append(i)
    parent, nxt = {}, {}
    for i, p in enumerate(pieces):
        ups = ins.get(p["a"]) if keep[i] else None
        if ups:
            parent[i] = max(ups, key=lambda j: acc[j])
    for i, j in parent.items():
        if j not in nxt or acc[i] > acc[nxt[j]]:
            nxt[j] = i
    used, chains = set(), []
    # Ensin ketjut lähteiltä ja sivu-uomista, sitten silmukoihin jääneet osuudet.
    starts = [i for i in range(len(pieces)) if keep[i] and nxt.get(parent.get(i)) != i]
    for i in starts + [i for i in range(len(pieces)) if keep[i]]:
        if i in used:
            continue
        chain = []
        while i is not None and i not in used:
            used.add(i)
            chain.append(i)
            i = nxt.get(i)
        chains.append(chain)
    return chains


def stream_water():
    """HSY:n vesialueet paikallisissa metreissä: kunkin monikulmion reunat vaakakaistoittain
    (pisteen sisältyvyys ja rasterointi), monikulmiot 100 metrin ruuduittain ja kaikki reunat
    WATER_CELL-ruuduittain (etäisyys vesialueeseen)."""
    s, w, n, e = STREAM_WATER_BBOX
    params = {"service": "WFS", "version": "2.0.0", "request": "GetFeature", "typeNames": STREAM_WATER,
              "outputFormat": "application/json", "srsName": "EPSG:4326",
              "bbox": f"{s},{w},{n},{e},urn:ogc:def:crs:EPSG::4326"}
    with open(http_get(HSY_WFS, params, os.path.join(CACHE, "hsy_vesi.json")), encoding="utf-8") as fh:
        features = json.load(fh)["features"]
    water = {"stripes": [], "polys": collections.defaultdict(list), "edges": collections.defaultdict(list)}
    for f in features:
        for poly in geom_polygons(f["geometry"]):
            stripes, k = collections.defaultdict(list), len(water["stripes"])
            rings = [[stream_xy(x, y) for x, y, *_ in ring] for ring in poly]
            for a, b in (edge for ring in rings for edge in zip(ring, ring[1:])):
                for sy in range(int(min(a[1], b[1]) // WATER_CELL), int(max(a[1], b[1]) // WATER_CELL) + 1):
                    stripes[sy].append((a, b))
                    for sx in range(int(min(a[0], b[0]) // WATER_CELL), int(max(a[0], b[0]) // WATER_CELL) + 1):
                        water["edges"][(sx, sy)].append((a, b))
            water["stripes"].append(stripes)
            xs, ys = [x for x, _ in rings[0]], [y for _, y in rings[0]]
            for cx in range(int(min(xs) // 100), int(max(xs) // 100) + 1):
                for cy in range(int(min(ys) // 100), int(max(ys) // 100) + 1):
                    water["polys"][(cx, cy)].append(k)
    return water


def water_crossings(stripes, y):
    """Vaakasuoran y-suoran ja monikulmion reunojen leikkauskohdat (x) järjestyksessä."""
    return sorted(x1 + (y - y1) * (x2 - x1) / (y2 - y1) for (x1, y1), (x2, y2) in stripes.get(int(y // WATER_CELL), ())
                  if (y1 > y) != (y2 > y))


def water_at(water, x, y):
    for k in water["polys"].get((int(x // 100), int(y // 100)), ()):
        inside = False
        for (x1, y1), (x2, y2) in water["stripes"][k].get(int(y // WATER_CELL), ()):
            if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
                inside = not inside
        if inside:
            return True
    return False


def water_distance(water, x, y, limit):
    """Etäisyys lähimpään vesialueen reunaan; yli limit metrin etäisyys voi olla epätarkka."""
    cx, cy, best = int(x // WATER_CELL), int(y // WATER_CELL), math.inf
    for r in range(int(limit // WATER_CELL) + 2):
        if best <= (r - 1) * WATER_CELL:
            break
        for i in range(cx - r, cx + r + 1):
            for j in (range(cy - r, cy + r + 1) if abs(i - cx) == r else (cy - r, cy + r)):
                for a, b in water["edges"].get((i, j), ()):
                    best = min(best, point_line_distance(x, y, [a, b]))
    return best


def water_path(water, a, b, line, cell=STREAM_FIT_CELL):
    """Reitti vesialueita pitkin pisteestä a pisteeseen b: ruudukon lyhin reitti, jossa askel
    maksaa sitä vähemmän, mitä kauempana rannoista se on, joten reitti kulkee uoman keskellä.
    Ruudukko rajataan korvattavan pätkän (line) ympäriltä. Palauttaa reitin ja sen
    puolileveyden (etäisyys rantaan) mediaanin tai None, jos reittiä ei ole."""
    pad = 60
    x0, y0 = min(p[0] for p in line) - pad, min(p[1] for p in line) - pad
    nx = int((max(p[0] for p in line) + pad - x0) / cell) + 1
    ny = int((max(p[1] for p in line) + pad - y0) / cell) + 1
    polys = {k for cx in range(int(x0 // 100), int((x0 + nx * cell) // 100) + 1)
             for cy in range(int(y0 // 100), int((y0 + ny * cell) // 100) + 1) for k in water["polys"].get((cx, cy), ())}
    inside = set()
    for iy in range(ny):
        y = y0 + (iy + 0.5) * cell
        for k in polys:
            xs = water_crossings(water["stripes"][k], y)
            for xa, xb in zip(xs[::2], xs[1::2]):
                lo, hi = max(0, math.ceil((xa - x0) / cell - 0.5)), min(nx - 1, math.floor((xb - x0) / cell - 0.5))
                inside.update(range(iy * nx + lo, iy * nx + hi + 1))
        if len(inside) > 400_000:  # iso järvi: OSM:n viiva saa jäädä
            return None
    # Etäisyys rantaan ruutuina (leveyshaku rantaruuduista; ruudukon reuna lasketaan rannaksi).
    dist = {c: 1 for c in inside if c % nx in (0, nx - 1) or not {c - 1, c + 1, c - nx, c + nx} <= inside}
    frontier, d = list(dist), 1
    while frontier:
        d += 1
        frontier = list(dict.fromkeys(n for c in frontier for n in (c - 1, c + 1, c - nx, c + nx) if n in inside and n not in dist))
        dist.update(dict.fromkeys(frontier, d))

    def snap(p):
        ix, iy = int((p[0] - x0) / cell), int((p[1] - y0) / cell)
        near = [(abs(i) + abs(j), (iy + j) * nx + ix + i) for i in range(-3, 4) for j in range(-3, 4)
                if 0 <= ix + i < nx and (iy + j) * nx + ix + i in inside]
        return min(near)[1] if near else None

    start, goal = snap(a), snap(b)
    if start is None or goal is None:
        return None
    cost = lambda c: 1 / min(dist[c] * cell, 6.0) ** 2
    best, prev, heap = {start: 0.0}, {}, [(0.0, start)]
    while heap:
        g, c = heapq.heappop(heap)
        if c == goal:
            break
        if g > best[c]:
            continue
        ix = c % nx
        for dx, dy, step in ((1, 0, 1), (-1, 0, 1), (0, 1, 1), (0, -1, 1), (1, 1, 1.414), (-1, 1, 1.414), (1, -1, 1.414), (-1, -1, 1.414)):
            n = c + dy * nx + dx
            if not 0 <= ix + dx < nx or n not in inside:
                continue
            ng = g + step * cell * cost(n)
            if ng < best.get(n, math.inf):
                best[n], prev[n] = ng, c
                heapq.heappush(heap, (ng, n))
    if goal not in best:
        return None
    cells = [goal]
    while cells[-1] != start:
        cells.append(prev[cells[-1]])
    cells.reverse()
    half = sorted(dist[c] for c in cells)[len(cells) // 2] * cell
    pts = [(x0 + (c % nx + 0.5) * cell, y0 + (c // nx + 0.5) * cell) for c in cells]
    # Porrastus pois liukuvalla keskiarvolla; päätepisteet ovat a ja b.
    smooth = [a] + [(sum(p[0] for p in pts[max(0, i - 3):i + 4]) / len(pts[max(0, i - 3):i + 4]),
                     sum(p[1] for p in pts[max(0, i - 3):i + 4]) / len(pts[max(0, i - 3):i + 4])) for i in range(1, len(pts) - 1)] + [b]
    return smooth, half


def stream_fit_water(chains, water):
    """Ohjaa uomat vesialueiden keskelle, kun OSM:n viiva lähtee vesialueelta ja palaa sinne
    (pätkä enintään STREAM_FIT_GAP metriä ja STREAM_FIT_DIST metrin päässä vesialueesta).
    Korjattu pätkä alkaa ja päättyy vesialueen sisältä. Järvet ja rummut jätetään ennalleen, samoin
    pätkät, joiden uusi reitti olisi kaukana OSM:n viivasta tai eripituinen. Pätkän sisään jääneet
    yhtymäkohdat siirtyvät uudelle viivalle, ja niihin päättyvät sivu-uomat jatkuvat sinne.
    chains = [(pisteet [(lon, lat), ...], osat)] muutetaan paikallaan. Palauttaa (pätkiä, metriä)."""
    ends = {q for pts, _ in chains for q in (pts[0], pts[-1])}
    margin = int(STREAM_FIT_MARGIN / STREAM_FIT_STEP)
    moved, count, total = {}, 0, 0.0
    to_ll = lambda p: (p[0] / 55462.0 + 24.7, p[1] / 111415.0 + 60.2)  # stream_xy käänteisenä
    for pts, osat in chains:
        xy = [stream_xy(*q) for q in pts]
        samples = []  # (x, y, osa-viivan indeksi): näytteet viivalla STREAM_FIT_STEP metrin välein
        for j in range(len(xy) - 1):
            (ax, ay), (bx, by) = xy[j], xy[j + 1]
            n = max(1, math.ceil(math.hypot(bx - ax, by - ay) / STREAM_FIT_STEP))
            samples += [(ax + (bx - ax) * t / n, ay + (by - ay) * t / n, j) for t in range(n)]
        runs = []  # vesialueella olon jaksot [ensimmäinen, viimeinen näyte]
        for k, (x, y, _) in enumerate(samples):
            if water_at(water, x, y):
                if runs and runs[-1][1] == k - 1:
                    runs[-1][1] = k
                else:
                    runs.append([k, k])
        # Poikkeamat: vesialueelta lähtevät ja sinne palaavat pätkät marginaaleineen. Lyhyen
        # vesialueella olon erottamat peräkkäiset poikkeamat (esim. mutkat) korjataan yhdessä.
        stretches = []
        for a, b in zip(runs, runs[1:]):
            gap = samples[a[1] + 1:b[0]]
            far = (max(water_distance(water, x, y, STREAM_FIT_DIST) for x, y, _ in gap[::3])
                   if len(gap) * STREAM_FIT_STEP <= STREAM_FIT_GAP else math.inf)
            if not STREAM_FIT_MIN <= far <= STREAM_FIT_DIST:
                continue
            r0, r1 = max(a[0], a[1] - margin), min(b[1], b[0] + margin)
            if stretches and stretches[-1][1] >= r0:
                if (r1 - stretches[-1][0]) * STREAM_FIT_STEP <= 2 * STREAM_FIT_GAP:
                    stretches[-1][1] = r1
                    continue
                r0 = stretches[-1][1]  # liian pitkä: uusi pätkä alkaa edellisen lopusta
            stretches.append([r0, r1])
        reps = []
        for r0, r1 in stretches:
            j0, j1 = samples[r0][2], samples[r1][2]
            if any(o[2] and o[0] <= j1 and (k + 1 == len(osat) or osat[k + 1][0] > j0) for k, o in enumerate(osat)):
                continue
            line = [s[:2] for s in samples[r0:r1 + 1]]
            found = water_path(water, line[0], line[-1], line)
            if not found or found[1] > STREAM_FIT_HALF:
                continue
            path = found[0]
            length = lambda q: sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(q, q[1:]))
            ratio = length(path) / max(length(line), 1)
            if not 1 / 3 < ratio < 3 or max(point_line_distance(x, y, line[::3] + line[-1:]) for x, y in path[::5]) > STREAM_FIT_DIST:
                continue
            reps.append((j0, path if line[0] != xy[j0] else path[1:], j1))
            count, total = count + 1, total + length(line)
        for j0, mid, j1 in reversed(reps):  # näytteet ovat viivan väleillä, joten päätepisteet säilyvät
            def nearest(q):
                return j0 + 1 + min(range(len(mid)), key=lambda m: (mid[m][0] - q[0]) ** 2 + (mid[m][1] - q[1]) ** 2)
            mid_ll = [to_ll(p) for p in mid]
            for o in osat:
                if j0 < o[0] <= j1:
                    o[0] = nearest(xy[o[0]])
                elif o[0] > j1:
                    o[0] += len(mid) - (j1 - j0)
            for s in range(j0 + 1, j1 + 1):
                if pts[s] in ends:
                    moved[pts[s]] = mid_ll[nearest(xy[s]) - j0 - 1]
            pts[j0 + 1:j1 + 1] = mid_ll
            xy[j0 + 1:j1 + 1] = mid
        for a, b in zip(osat, osat[1:]):
            b[0] = max(b[0], a[0] + 1)
    for pts, osat in chains:  # sivu-uoma jatkuu siirtyneeseen yhtymäkohtaan
        if pts[-1] in moved:
            pts.append(moved[pts[-1]])
        if pts[0] in moved:
            pts.insert(0, moved[pts[0]])
            for o in osat[1:]:
                o[0] += 1
    return count, total


def point_line_distance(x, y, pts):
    best = math.inf
    for (ax, ay), (bx, by) in zip(pts, pts[1:]) if len(pts) > 1 else [(pts[0], pts[0])]:
        dx, dy = bx - ax, by - ay
        len2 = dx * dx + dy * dy
        t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / len2)) if len2 else 0.0
        best = min(best, math.hypot(ax + t * dx - x, ay + t * dy - y))
    return best


def simplify_indices(pts, tol):
    """Douglas–Peucker: säilytettävien pisteiden indeksit (päätepisteet aina mukana)."""
    keep, stack = {0, len(pts) - 1}, [(0, len(pts) - 1)]
    while stack:
        i, j = stack.pop()
        (ax, ay), (bx, by) = pts[i], pts[j]
        dx, dy = bx - ax, by - ay
        length = math.hypot(dx, dy)
        best, k = tol, None
        for m in range(i + 1, j):
            px, py = pts[m]
            d = abs((px - ax) * dy - (py - ay) * dx) / length if length else math.hypot(px - ax, py - ay)
            if d > best:
                best, k = d, m
        if k is not None:
            keep.add(k)
            stack += [(i, k), (k, j)]
    return sorted(keep)


def stream_station_stats(station_id):
    """Aseman päivävirtaamien kuukausittainen mediaani sekä 10 % ja 90 % fraktiilit (m³/s).
    Hydrologiarajapinta palauttaa JSONia vain Accept-otsakkeella, ja sivulla on enintään 500 riviä."""
    dest = os.path.join(CACHE, f"virtaama_{station_id}.json")
    if not os.path.exists(dest):
        rows, skip = [], 0
        while True:
            q = urllib.parse.urlencode({"$filter": f"Paikka_Id eq {station_id}", "$orderby": "Aika",
                                        "$select": "Aika,Arvo", "$top": 500, "$skip": skip})
            req = urllib.request.Request(f"{HYDRO_API}/Virtaama?{q}", headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=120) as r:
                page = json.load(r)["value"]
            rows += page
            if len(page) < 500:
                break
            skip += 500
        with open(dest, "w", encoding="utf-8") as fh:
            json.dump(rows, fh)
    with open(dest, encoding="utf-8") as fh:
        rows = [r for r in json.load(fh) if r["Arvo"] is not None]
    by_month = collections.defaultdict(list)
    for r in rows:
        by_month[int(r["Aika"][5:7])].append(float(r["Arvo"]))
    quantile = lambda v, f: v[min(len(v) - 1, int(f * len(v)))]
    months = []
    for m in range(1, 13):
        v = sorted(by_month[m])
        months.append([round(quantile(v, f), 3) for f in (0.5, 0.1, 0.9)])
    return {"kuukaudet": months, "jakso": f"{rows[0]['Aika'][:4]}–{rows[-1]['Aika'][:4]}"}


# ---------------------------------------------------------------- sähköautojen lataus

AFIR_API = "https://afir.digitraffic.fi/api/charging-network/v1"
OVERPASS_MIRRORS = [OVERPASS, "https://overpass.private.coffee/api/interpreter", "https://overpass.kumi.systems/api/interpreter",
                    "https://maps.mail.ru/osm/tools/overpass/api/interpreter"]
# Latauksessa olevat autot sijoitetaan latauspaikan ympärille rinnakkain. Teiden ja rakennusten
# suhteen henkilöauto (4,6 × 1,9 m) on kapseli: keskiakselin puolipituus ja säde. Autojen
# keskinäinen väli tarkistetaan suorakulmioina (puolikkaat mitat, pieni väli mukana).
CAR_AXIS, CAR_R, CAR_HALF = 1.35, 0.95, (2.4, 1.05)
SLOT_PITCH = 2.7  # m: rinnakkain pysäköityjen autojen väli
ROW_PITCH = 6.0  # m: rivien väli
SLOT_REACH = 90  # m: ruudut enintään näin kaukana latauspaikasta
SLOT_MAX = 40  # ruutuja enintään yhdelle latauspaikalle
SLOT_CELL = 8.0  # m: esteiden hakuruudukko
CHARGE_OSM_REACH = 250  # m: OpenStreetMap-kohteet näin kaukaa latauspaikoista
# Tien puolileveys (m) tyypin mukaan. Kevyen liikenteen väylätkin pidetään vapaina.
ROAD_HALF = {
    "motorway": 7.5, "trunk": 7.0, "primary": 5.5, "secondary": 5.0, "tertiary": 4.5,
    "motorway_link": 4.5, "trunk_link": 4.5, "primary_link": 4.0, "secondary_link": 4.0, "tertiary_link": 3.5,
    "unclassified": 3.5, "residential": 3.5, "living_street": 3.0, "busway": 3.5, "road": 3.5,
    "service": 2.8, "pedestrian": 2.5, "track": 1.8, "cycleway": 1.5, "footway": 1.3, "path": 1.2,
    "steps": 1.2, "bridleway": 1.2, "platform": 1.5,
}
PLUGS = {"IEC_62196_T2": "Type 2", "IEC_62196_T2_COMBO": "CCS", "CHADEMO": "CHAdeMO", "DOMESTIC_F": "Schuko",
         "IEC_62196_T1": "Type 1", "IEC_62196_T1_COMBO": "CCS1", "TESLA_S": "Tesla", "TESLA_R": "Tesla", "MCS": "MCS"}
# Latausmerkit nimen, operaattorin, merkin tai verkon tekstistä (AFIR ja OpenStreetMap kirjoittavat
# ne eri tavoin). Virta on monen merkin taustajärjestelmä, joten se ei yksin erota merkkejä.
CHARGE_BRANDS = [
    ("virta", "virta"), ("k auto", "k"), ("k-lataus", "k"), ("k lataus", "k"), ("kesko", "k"), ("k-market", "k"),
    ("k-supermarket", "k"), ("k-citymarket", "k"), ("k-rauta", "k"), ("plugit", "plugit"), ("aimo", "aimo"),
    ("abc", "abc"), ("s-market", "abc"), ("prisma", "abc"), ("alepa", "abc"), ("lidl", "lidl"), ("eparking", "eparking"),
    ("evenli", "evenli"), ("helen", "helen"), ("tesla", "tesla"), ("st1", "st1"), ("recharge", "recharge"),
    ("fortum", "recharge"), ("neste", "neste"), ("wattery", "wattery"), ("faast", "faast"), ("porsche", "porsche"),
    ("ionity", "ionity"), ("allego", "allego"),
]
# Nimen sanat, jotka eivät erota latauspaikkoja toisistaan.
CHARGE_STOP = {"lataus", "latausasema", "latauspiste", "charging", "charge", "station", "espoo", "finland", "oy", "ab", "oyj",
               "ltd", "the", "market", "supermarket", "citymarket", "kauppakeskus", "pysäköinti", "parkki", "parking",
               "sähköauto", "auto", "areena"}
STATION_REACH = 300  # m: OpenStreetMapin latausasema enintään näin kaukana operaattorin sijainnista


def local_xy(lon, lat):
    # Paikallinen metrikoordinaatisto kuten selaimessa (transit.js); vääristymä Espoossa alle 1 %.
    return (lon - 24.7) * 55462.0, (lat - 60.2) * 111415.0


def local_lonlat(x, y):
    return round(24.7 + x / 55462.0, 6), round(60.2 + y / 111415.0, 6)


def overpass_post(query, dest, timeout=360):
    """Pitkä Overpass-kysely POST-pyyntönä välimuistiin. Ruuhkaisen palvelimen tilalla
    kokeillaan seuraavaa. Varapalvelinten aineisto voi olla kuukausia vanha (esim. puolet
    pysäköintiruuduista puuttui), joten yli viikon vanha vastaus kelpaa vain, jos tuoreempaa ei saada."""
    if os.path.exists(dest) and os.path.getsize(dest) > 0:
        return dest
    body = urllib.parse.urlencode({"data": query}).encode()
    week_ago = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 7 * 86400))
    stale = None
    for attempt in range(3):
        for url in OVERPASS_MIRRORS:
            try:
                try:
                    req = urllib.request.Request(url, data=body, headers={"User-Agent": UA})
                    with urllib.request.urlopen(req, timeout=timeout) as r:
                        data = r.read()
                except Exception as e:
                    if "SSL" not in str(e) or not shutil.which("curl"):
                        raise
                    # macOS:n järjestelmä-Pythonin TLS ei kelpaa kaikille palvelimille; curl kelpaa.
                    data = subprocess.run(["curl", "-sf", "-A", UA, "--data-binary", "@-", url], input=body,
                                          capture_output=True, check=True, timeout=timeout).stdout
                parsed = json.loads(data)  # ruuhkainen palvelin vastaa HTML-sivulla
                if "runtime error" in parsed.get("remark", ""):
                    raise RuntimeError(parsed["remark"][:200])
                base = parsed.get("osm3s", {}).get("timestamp_osm_base", "")
                if base < week_ago:
                    log(f"  Overpass {url.split('/')[2]}: aineisto {base[:10]}, haetaan tuoreempaa")
                    if stale is None or base > stale[0]:
                        stale = (base, data)
                    continue
                stale = (base, data)
                break
            except Exception as e:
                log(f"  Overpass {url.split('/')[2]}: {str(e)[:120]}")
        else:
            time.sleep(30)
            continue
        break
    if stale is None:
        raise RuntimeError("Overpass-kysely epäonnistui")
    with open(dest + ".part", "wb") as fh:
        fh.write(stale[1])
    os.replace(dest + ".part", dest)
    return dest


def join_rings(lines):
    """Relaation ulkoreunat yhtenäisiksi renkaiksi (jäsenet voivat olla paloina)."""
    rings, rest = [], [list(l) for l in lines if len(l) >= 2]
    while rest:
        cur = rest.pop()
        joined = True
        while cur[0] != cur[-1] and joined:
            joined = False
            for i, l in enumerate(rest):
                if l[0] == cur[-1]:
                    cur += l[1:]
                elif l[-1] == cur[-1]:
                    cur += l[::-1][1:]
                elif l[-1] == cur[0]:
                    cur = l[:-1] + cur
                elif l[0] == cur[0]:
                    cur = l[::-1][:-1] + cur
                else:
                    continue
                rest.pop(i)
                joined = True
                break
        if cur[0] == cur[-1] and len(cur) >= 4:
            rings.append(cur)
    return rings


def seg_seg_dist(ax, ay, bx, by, cx, cy, dx, dy):
    """Janojen AB ja CD lyhin etäisyys (metreinä)."""
    def orient(px, py, qx, qy, rx, ry):
        return (qx - px) * (ry - py) - (qy - py) * (rx - px)

    if orient(ax, ay, bx, by, cx, cy) * orient(ax, ay, bx, by, dx, dy) < 0 \
            and orient(cx, cy, dx, dy, ax, ay) * orient(cx, cy, dx, dy, bx, by) < 0:
        return 0.0

    def pt(px, py, qx, qy, rx, ry):
        vx, vy = rx - qx, ry - qy
        l2 = vx * vx + vy * vy
        t = 0.0 if l2 == 0 else max(0.0, min(1.0, ((px - qx) * vx + (py - qy) * vy) / l2))
        return math.hypot(qx + t * vx - px, qy + t * vy - py)

    return min(pt(ax, ay, cx, cy, dx, dy), pt(bx, by, cx, cy, dx, dy), pt(cx, cy, ax, ay, bx, by), pt(dx, dy, ax, ay, bx, by))


def road_half(tags):
    """Tien puolileveys (m) tai None, jos väylä ei ole maan pinnalla autojen tiellä."""
    kind = tags.get("highway")
    if tags.get("area") == "yes" or tags.get("indoor") == "yes" or tags.get("tunnel") in ("yes", "building_passage", "culvert"):
        return None
    if tags.get("layer", "0").startswith("-"):
        return None
    half = ROAD_HALF.get(kind) or (3.5 if kind and kind.endswith("_link") else None)
    if half is None:
        return None
    if tags.get("service") == "parking_aisle":
        half = 2.6
    elif tags.get("service") == "driveway":
        half = 2.0
    try:
        half = max(half, float(tags.get("width", "0").replace(",", ".").split()[0]) / 2)
    except (ValueError, IndexError):
        pass
    if tags.get("lanes", "").isdigit():
        half = max(half, int(tags["lanes"]) * 1.6)
    return half


def slot_axis(cx, cy, hx, hy):
    return cx + hx * CAR_AXIS, cy + hy * CAR_AXIS, cx - hx * CAR_AXIS, cy - hy * CAR_AXIS


def cars_overlap(a, b):
    """Menevätkö kaksi autoa (keskipiste ja suuntavektori) päällekkäin (erottava akseli)."""
    (ax, ay, ahx, ahy), (bx, by, bhx, bhy) = a, b
    L, W = CAR_HALF
    for ux, uy in ((ahx, ahy), (-ahy, ahx), (bhx, bhy), (-bhy, bhx)):
        ra = L * abs(ahx * ux + ahy * uy) + W * abs(ahx * uy - ahy * ux)
        rb = L * abs(bhx * ux + bhy * uy) + W * abs(bhx * uy - bhy * ux)
        if abs((bx - ax) * ux + (by - ay) * uy) > ra + rb:
            return False
    return True


class SlotObstacles:
    """Tiet, rakennukset ja jo valitut ruudut ruudukossa. Tie ja seinä tallennetaan jokaiseen
    ruutuun, johon niiden vaatima vapaa tila ulottuu, joten ehdokkaan kohdalla riittää
    tarkistaa ehdokkaan omat ruudut."""

    def __init__(self):
        self.segs = collections.defaultdict(list)
        self.buildings = collections.defaultdict(list)
        self.rings = []
        self.boxes = []
        self.cars = collections.defaultdict(list)

    @staticmethod
    def cells(x0, y0, x1, y1):
        return [(gx, gy) for gx in range(math.floor(x0 / SLOT_CELL), math.floor(x1 / SLOT_CELL) + 1)
                for gy in range(math.floor(y0 / SLOT_CELL), math.floor(y1 / SLOT_CELL) + 1)]

    def add_seg(self, ax, ay, bx, by, clear):
        for c in self.cells(min(ax, bx) - clear, min(ay, by) - clear, max(ax, bx) + clear, max(ay, by) + clear):
            self.segs[c].append((ax, ay, bx, by, clear))

    def add_building(self, rings):
        xs, ys = [p[0] for p in rings[0]], [p[1] for p in rings[0]]
        for c in self.cells(min(xs), min(ys), max(xs), max(ys)):
            self.buildings[c].append(len(self.rings))
        self.rings.append(rings)
        self.boxes.append((min(xs), min(ys), max(xs), max(ys)))
        for ring in rings:
            for (ax, ay), (bx, by) in zip(ring, ring[1:]):
                self.add_seg(ax, ay, bx, by, CAR_R + 0.25)

    def in_building(self, x, y):
        return any(point_in_polygon(x, y, self.rings[i])
                   for i in self.buildings.get((math.floor(x / SLOT_CELL), math.floor(y / SLOT_CELL)), ()))

    def car_in_building(self, x, y, fx, fy, hl, hw):
        """Osuuko auton pohja (keskipiste, suunta, puolikas pituus ja leveys) rakennukseen: pohjan reunan
        tai keskilinjan kohta on rakennuksessa, tai rakennuksen kärkipiste on pohjalla."""
        r = hl + hw
        near = {i for c in self.cells(x - r, y - r, x + r, y + r) for i in self.buildings.get(c, ())}
        for i in near:
            x0, y0, x1, y1 = self.boxes[i]
            if x1 < x - r or x0 > x + r or y1 < y - r or y0 > y + r:
                continue
            rings = self.rings[i]
            if any(point_in_polygon(x + fx * f * hl + fy * w * hw, y + fy * f * hl - fx * w * hw, rings)
                   for f in (-1, -0.5, 0, 0.5, 1) for w in (-1, 0, 1)):
                return True
            if any(abs((px - x) * fx + (py - y) * fy) <= hl and abs((px - x) * fy - (py - y) * fx) <= hw
                   for ring in rings for px, py in ring):
                return True
        return False

    def free(self, car, cars=True):
        """Mahtuuko auto (keskipiste ja suunta) tiestä, rakennuksista ja (cars) muista autoista."""
        cx, cy, hx, hy = car
        px, py, qx, qy = slot_axis(cx, cy, hx, hy)
        for c in self.cells(min(px, qx) - CAR_R, min(py, qy) - CAR_R, max(px, qx) + CAR_R, max(py, qy) + CAR_R):
            for ax, ay, bx, by, clear in self.segs.get(c, ()):
                if seg_seg_dist(px, py, qx, qy, ax, ay, bx, by) < clear:
                    return False
        if cars and any(cars_overlap(car, other) for c in self.cells(cx - 2.7, cy - 2.7, cx + 2.7, cy + 2.7)
                        for other in self.cars.get(c, ())):
            return False
        return not any(self.in_building(x, y) for x, y in ((px, py), (qx, qy), (cx, cy)))

    def take(self, car):
        cx, cy = car[0], car[1]
        for c in self.cells(cx - 2.7, cy - 2.7, cx + 2.7, cy + 2.7):
            self.cars[c].append(car)


def ring_dirs(ring, anchor):
    """Pysäköintialueen rivisuunnat: reunojen kaksi pääsuuntaa ja latauspaikkaa lähimmän
    suoran reunan suunta (kaarevalla tai vinolla alueella se on paikallisesti parempi)."""
    s = c = 0.0
    near = None
    for (ax, ay), (bx, by) in zip(ring, ring[1:]):
        L = math.hypot(bx - ax, by - ay)
        a = math.atan2(by - ay, bx - ax)
        s += L * math.sin(4 * a)
        c += L * math.cos(4 * a)
        d = seg_seg_dist(anchor[0], anchor[1], anchor[0], anchor[1], ax, ay, bx, by)
        if L >= 8 and (near is None or d < near[0]):
            near = (d, (bx - ax) / L, (by - ay) / L)
    phi = math.atan2(s, c) / 4
    dirs = [(math.cos(phi), math.sin(phi)), (-math.sin(phi), math.cos(phi))]
    if near and all(abs(near[1] * ux + near[2] * uy) < 0.985 for ux, uy in dirs):  # yli 10° poikkeama
        dirs += [(near[1], near[2]), (-near[2], near[1])]
    return dirs


def grid_slots(anchor, rings, u, obst, penalty, kind):
    """Rinnakkaiset ruudut riveissä suuntaan u. Pysäköintialueella (rings) ensimmäinen rivi on
    latauspaikkaa lähimmän samansuuntaisen reunan vieressä keula reunaa kohti ja seuraavat
    sisempänä. Ilman aluetta (rings None) rivit ovat latauspaikan kohdalla molemmin puolin."""
    ax, ay = anchor
    ux, uy = u
    nx, ny = -uy, ux
    out, edges = [], []
    if rings is not None:
        best = None
        for (px, py), (qx, qy) in zip(rings[0], rings[0][1:]):
            L = math.hypot(qx - px, qy - py)
            if L < 3 or abs((qx - px) / L * ux + (qy - py) / L * uy) < 0.94:  # ei samansuuntainen (20°)
                continue
            d = seg_seg_dist(ax, ay, ax, ay, px, py, qx, qy)
            if best is None or d < best[0]:
                best = (d, px, py, qx, qy)
        if best is None:
            return out
        _, px, py, qx, qy = best
        if not point_in_polygon((px + qx) / 2 + nx * 0.5, (py + qy) / 2 + ny * 0.5, rings):
            nx, ny = -nx, -ny  # normaali alueen sisään
        t = (ax - px) * ux + (ay - py) * uy
        ox, oy = px + ux * t + nx * 2.45, py + uy * t + ny * 2.45
        edges = [(e1, e2) for ring in rings for e1, e2 in zip(ring, ring[1:])]
        rows = range(0, int(SLOT_REACH / ROW_PITCH) + 1)
    else:
        ox, oy = ax, ay
        rows = range(-int(SLOT_REACH / ROW_PITCH), int(SLOT_REACH / ROW_PITCH) + 1)
    imax = int(SLOT_REACH / SLOT_PITCH)
    for j in rows:
        for i in range(-imax, imax + 1):
            cx, cy = ox + (ux * i * SLOT_PITCH + nx * j * ROW_PITCH), oy + (uy * i * SLOT_PITCH + ny * j * ROW_PITCH)
            if math.hypot(cx - ax, cy - ay) > SLOT_REACH:
                continue
            dv = (cx - ax) * nx + (cy - ay) * ny
            hx, hy = (-nx, -ny) if rings is not None or dv > 0 else (nx, ny)  # keula reunaa tai latauspaikkaa kohti
            px, py, qx, qy = slot_axis(cx, cy, hx, hy)
            if rings is not None:
                if not all(point_in_polygon(x, y, rings) for x, y in ((cx, cy), (px, py), (qx, qy))):
                    continue
                if any(seg_seg_dist(px, py, qx, qy, e1[0], e1[1], e2[0], e2[1]) < CAR_R - 0.4 for e1, e2 in edges):
                    continue
            if not obst.free((cx, cy, hx, hy), cars=False):
                continue
            # Alueella etäisyys mitataan latauspaikasta reunan viereiseen riviin, jotta lähellä oleva
            # pysäköintialue voittaa latauspaikan ympäristön; samaa riviä suositaan.
            if rings is not None:
                score = math.hypot(ox - ax, oy - ay) + abs(i) * SLOT_PITCH + 2.2 * j * ROW_PITCH
            else:
                score = abs((cx - ax) * ux + (cy - ay) * uy) + 2.2 * abs(dv)
            out.append((score + penalty, (cx, cy, hx, hy), kind))
    return out


def pool_candidates(anchor, env, obst, own=None, area=None):
    """Latauspaikan ehdokasruudut paremmuusjärjestyksessä: latauspisteen oma sijainti,
    ruudut latausaseman alueella (area, jos asema on kartoitettu alueena), OpenStreetMapin
    pysäköintiruudut, ruudut pysäköintialueilla ja varalla rivit latauspaikan kohdalla lähimmän
    tien suuntaisesti."""
    ax, ay = anchor
    cands = [(-100, own, "oma")] if own else []
    for u in ring_dirs(area[0], anchor) if area else ():
        cands += grid_slots(anchor, area, u, obst, -40, "asema")
    for cx, cy, hx, hy, charging in env["stalls"]:
        d = math.hypot(cx - ax, cy - ay)
        if d > SLOT_REACH:
            continue
        if hx * (ax - cx) + hy * (ay - cy) < 0:  # keula latauspaikan puolelle
            hx, hy = -hx, -hy
        if obst.free((cx, cy, hx, hy), cars=False):
            cands.append((d - 4 - (15 if charging else 0), (cx, cy, hx, hy), "ruutu"))
    for rings in env["parking"]:
        xs, ys = [p[0] for p in rings[0]], [p[1] for p in rings[0]]
        if min(xs) - SLOT_REACH > ax or max(xs) + SLOT_REACH < ax or min(ys) - SLOT_REACH > ay or max(ys) + SLOT_REACH < ay:
            continue
        for u in ring_dirs(rings[0], anchor):
            cands += grid_slots(anchor, rings, u, obst, 0, "alue")
    road = min(((seg_seg_dist(ax, ay, ax, ay, *r[:4]), r) for r in env["roads"]
                if abs(r[0] - ax) < 80 and abs(r[1] - ay) < 80 and math.hypot(r[2] - r[0], r[3] - r[1]) > 1),
               default=None, key=lambda t: t[0])
    if road and road[0] < 60:
        x1, y1, x2, y2 = road[1][:4]
        L = math.hypot(x2 - x1, y2 - y1)
        u = ((x2 - x1) / L, (y2 - y1) / L)
    else:
        u = (1.0, 0.0)
    cands += grid_slots(anchor, None, u, obst, 35, "vara")
    cands.sort(key=lambda c: c[0])
    return cands


def charging_osm(points):
    """Tiet, pysäköintialueet ja -ruudut sekä pysäköintilaitosten sisäänkäynnit latauspaikkojen
    ympäriltä (OpenStreetMap)."""
    r = CHARGE_OSM_REACH
    query = "[out:json][timeout:300];(" + "".join(
        f'way(around:{r},{lat:.6f},{lon:.6f})[~"^(highway|amenity)$"~"."];'
        f'relation(around:{r},{lat:.6f},{lon:.6f})["amenity"="parking"];'
        f'node(around:{r},{lat:.6f},{lon:.6f})["amenity"="parking_entrance"];'
        for lon, lat in sorted(set(points))) + ");out tags geom;"
    # Välimuistin nimessä on kyselyn tiiviste, jotta muuttuneet latauspaikat haetaan uudelleen.
    dest = os.path.join(CACHE, f"lataus_osm_{hashlib.md5(query.encode()).hexdigest()[:10]}.json")
    with open(overpass_post(query, dest), encoding="utf-8") as fh:
        elements = json.load(fh)["elements"]
    obst = SlotObstacles()
    env = {"roads": [], "parking": [], "stalls": [], "entrances": []}
    covered = ("underground", "multi-storey", "rooftop")  # pysäköintilaitokset: autot viereen
    for el in elements:
        tags = el.get("tags", {})
        if el["type"] == "node":
            env["entrances"].append(local_xy(el["lon"], el["lat"]))
        elif el["type"] == "relation":
            if tags.get("parking") not in covered:
                outer = [[(p["lon"], p["lat"]) for p in m["geometry"]] for m in el.get("members", [])
                         if m["type"] == "way" and m.get("role") == "outer" and m.get("geometry")]
                env["parking"] += [[[local_xy(*p) for p in ring]] for ring in join_rings(outer)]
        elif len(el.get("geometry", [])) >= 2:
            pts = [local_xy(p["lon"], p["lat"]) for p in el["geometry"]]
            closed = len(pts) >= 4 and pts[0] == pts[-1]
            if "highway" in tags:
                half = road_half(tags)
                if half is None:
                    continue
                for (ax, ay), (bx, by) in zip(pts, pts[1:]):
                    env["roads"].append((ax, ay, bx, by, half))
                    obst.add_seg(ax, ay, bx, by, half + CAR_R + 0.3)
            elif tags.get("amenity") == "parking" and closed and tags.get("parking") not in covered:
                env["parking"].append([pts])
            elif tags.get("amenity") == "parking_space" and closed:
                # Ruudun pitkä sivu on auton suunta.
                (x1, y1), (x2, y2) = max(zip(pts, pts[1:]), key=lambda e: math.hypot(e[1][0] - e[0][0], e[1][1] - e[0][1]))
                L = math.hypot(x2 - x1, y2 - y1)
                if L >= 3:
                    charging = tags.get("parking_space") == "charging" or any(k.startswith(("socket", "capacity:charging")) for k in tags)
                    env["stalls"].append((sum(p[0] for p in pts[:-1]) / (len(pts) - 1), sum(p[1] for p in pts[:-1]) / (len(pts) - 1),
                                          (x2 - x1) / L, (y2 - y1) / L, charging))
    log(f"  OSM: {len(env['roads'])} tienpätkää, {len(env['parking'])} pysäköintialuetta, "
        f"{len(env['stalls'])} pysäköintiruutua, {len(env['entrances'])} sisäänkäyntiä")
    return env, obst


def charge_brands(*texts):
    t = " ".join(x.lower() for x in texts if x)
    return {b for key, b in CHARGE_BRANDS if key in t}


def charge_words(*texts):
    return {w for x in texts if x for w in re.findall(r"[0-9a-zåäö]+", x.lower()) if len(w) >= 4 and w not in CHARGE_STOP}


def charging_stations():
    """OpenStreetMapin latausasemat Espoon alueelta: sijainti, alue (jos asema on kartoitettu
    alueena) ja tägit."""
    lon0, lat0, lon1, lat1 = ESPOO_LONLAT
    box = f"{lat0},{lon0},{lat1},{lon1}"
    query = f'[out:json][timeout:180];(node["amenity"="charging_station"]({box});way["amenity"="charging_station"]({box}););out tags geom;'
    with open(overpass_post(query, os.path.join(CACHE, "latausasemat_osm.json")), encoding="utf-8") as fh:
        elements = json.load(fh)["elements"]
    stations = []
    for el in elements:
        if el["type"] == "node":
            stations.append({"lon": el["lon"], "lat": el["lat"], "ring": None, "tags": el.get("tags", {})})
        elif el.get("geometry"):
            pts = [(q["lon"], q["lat"]) for q in el["geometry"]]
            closed = len(pts) >= 4 and pts[0] == pts[-1]
            body = pts[:-1] if closed else pts
            stations.append({"lon": sum(q[0] for q in body) / len(body), "lat": sum(q[1] for q in body) / len(body),
                             "ring": pts if closed else None, "tags": el.get("tags", {})})
    return stations


def match_stations(locs, stations):
    """Latauspaikkojen vastineet OpenStreetMapin latausasemista. Operaattorin ilmoittama sijainti on
    joskus kaupan tai osoitteen kohdalla, jopa satojen metrien päässä latauspisteistä (esim.
    K-Market Maarinsolmu 125 m), kun taas OpenStreetMapissa asema on kartoitettu pisteiden kohdalle.

    Asema vastaa latauspaikkaa, kun se on enintään 300 metrin päässä ja ainakin kaksi seuraavista
    täsmää: nimi (latauspaikan nimen erottavat sanat), merkki tai operaattori, latauspisteiden
    määrä. Yksi peruste riittää 100 metriin asti. Virta on monen merkin taustajärjestelmä, joten se
    on vain puolikas peruste ja yksinään riittää 60 metriin. Eri merkki (esim. St1 ja Lidl) hylkää
    aseman, ja likimääräiseksi merkittyjä asemia ei käytetä. Kukin asema vastaa vain yhtä
    latauspaikkaa, ellei nimi täsmää kaikille. Palauttaa {latauspaikan indeksi: (aseman indeksi, etäisyys m)}."""
    pairs = []
    for i, f in enumerate(locs):
        p = f["properties"]
        name, op = p.get("name") or "", ((p.get("operator") or {}).get("details") or {}).get("name") or ""
        a_brands, a_words = charge_brands(name, op), charge_words(name or (p.get("address") or {}).get("street"))
        lx, ly = local_xy(*f["geometry"]["coordinates"][:2])
        for j, s in enumerate(stations):
            t = s["tags"]
            sx, sy = local_xy(s["lon"], s["lat"])
            d = math.hypot(sx - lx, sy - ly)
            if d > STATION_REACH or t.get("accuracy") == "approximate":
                continue
            own = charge_brands(t.get("name"), t.get("operator"), t.get("brand")) - {"virta"}
            o_brands = charge_brands(t.get("name"), t.get("operator"), t.get("brand"), t.get("network"))
            a_own = a_brands - {"virta"}
            # Eri merkki; Virran kautta ilmoitettu paikka ei ole toisen merkin asema, ellei asema ole Virran verkossa.
            if own and (not own & a_own if a_own else "virta" in a_brands and "virta" not in o_brands):
                continue
            name_hit = bool(a_words) and len(a_words & charge_words(t.get("name"), t.get("addr:street"))) >= 0.75 * len(a_words)
            brand_hit = bool((a_brands - {"virta"}) & o_brands)
            virta_hit = "virta" in a_brands & o_brands
            cap = t.get("capacity", "")
            cap_hit = cap.isdigit() and abs(int(cap) - len(p["evses"])) <= max(1, 0.3 * len(p["evses"]))
            strength = name_hit + brand_hit + cap_hit + (0.5 if virta_hit and not brand_hit else 0)
            limit = STATION_REACH if strength >= 2 else 100 if name_hit or brand_hit else 60 if virta_hit else 0
            if d <= limit:
                pairs.append((-strength, d, i, j, name_hit))
    match, named = {}, {}
    for _, d, i, j, name_hit in sorted(pairs):
        if i in match or (j in named and not (named[j] and name_hit)):
            continue
        match[i] = (j, d)
        named[j] = named.get(j, True) and name_hit
    return match


def charging_buildings(obst, points):
    """Rakennusten pohjat latauspaikkojen ympäriltä (samat kuin kartan 3D-rakennukset)."""
    near = set()
    for lon, lat in points:
        x, y = local_xy(lon, lat)
        near.update((gx, gy) for gx in range(int((x - 200) // 100), int((x + 200) // 100) + 1)
                    for gy in range(int((y - 200) // 100), int((y + 200) // 100) + 1))
    n = 0
    with open(os.path.join(OUT, "rakennukset.geojson"), encoding="utf-8") as fh:
        for f in json.load(fh)["features"]:
            for poly in geom_polygons(f["geometry"]):
                x, y = local_xy(*poly[0][0])
                if (int(x // 100), int(y // 100)) in near:
                    obst.add_building([[local_xy(*p) for p in ring] for ring in poly])
                    n += 1
    log(f"  rakennuksia latauspaikkojen ympärillä: {n}")


def build_charging():
    """Sähköautojen latauspaikat ja pysäköintiruudut latauksessa oleville autoille.

    Latauspaikat ja latauspisteet tulevat Fintrafficin AFIR-aineistosta (Digitraffic); selain
    hakee pisteiden tilan minuutin välein. Latauspaikan sijainniksi otetaan vastaava
    OpenStreetMapin latausasema, jos sellainen löytyy (match_stations). Jokaiselle latauspaikalle
    lasketaan rinnakkaiset pysäköintiruudut, jotka eivät ole tiellä eivätkä rakennuksen sisällä:
    ensisijaisesti latausaseman alueelle, OpenStreetMapin pysäköintiruutuihin tai -alueille,
    muuten latauspaikan kohdalle tien viereen.
    Pysäköintilaitoksen latauspaikan autot sijoitetaan sisäänkäynnin luo. Latauspisteet, joilla on
    oma, muista erillinen sijainti, saavat ruutunsa sen ympäriltä (pooli). Ruudut jaetaan
    paikkojen kesken vuorotellen, jotta vierekkäisillä paikoilla kummallakin on lähimmät ruutunsa.

    Tiedosto: paikat [{nimi, osoite, operaattori, ruudut: [[[lon, lat, suunta°], ...] pooleittain],
    pisteet: [[tunnus, kW, liitin, numero, pooli], ...]}]."""
    log("lataus (Fintraffic AFIR, OpenStreetMap)")
    raw = http_get(f"{AFIR_API}/locations/all", {}, os.path.join(CACHE, "afir_paikat.json"))
    with open(os.path.join(PUBLIC_DATA, "espoo_raja.geojson"), encoding="utf-8") as fh:
        region = [p for f in json.load(fh)["features"] for p in geom_polygons(f["geometry"])]
    with open(raw, encoding="utf-8") as fh:
        locs = [f for f in json.load(fh)["features"]
                if any(point_in_polygon(*f["geometry"]["coordinates"][:2], poly) for poly in region)]
    log(f"  {len(locs)} latauspaikkaa, {sum(len(f['properties']['evses']) for f in locs)} latauspistettä")
    stations = charging_stations()
    # Alle 10 metrin ero ei muuta sijoittelua, joten silloin pidetään operaattorin sijainti.
    match = {i: stations[j] for i, (j, d) in match_stations(locs, stations).items() if d > 10}
    moved = sorted(math.hypot(*(a - b for a, b in zip(local_xy(s["lon"], s["lat"]), local_xy(*locs[i]["geometry"]["coordinates"][:2]))))
                   for i, s in match.items())
    log(f"  OpenStreetMapin latausasemista korjattu {len(moved)} sijaintia (yli 50 m: {sum(d > 50 for d in moved)}, "
        f"suurin {max(moved, default=0):.0f} m)")
    # Ympäristö haetaan latauspaikkojen ympäriltä (CHARGE_OSM_REACH). Se kattaa korjatun sijainnin
    # ruudut, jos siirto on alle 150 m; kauemmas siirtyneen aseman ympäristö haetaan lisäksi.
    points = [tuple(f["geometry"]["coordinates"][:2]) for f in locs]
    points += [(s["lon"], s["lat"]) for i, s in match.items()
               if math.hypot(*(a - b for a, b in zip(local_xy(s["lon"], s["lat"]), local_xy(*points[i])))) > CHARGE_OSM_REACH - SLOT_REACH - 10]
    env, obst = charging_osm(points)
    charging_buildings(obst, points)

    pools, sites = [], []
    for i, f in enumerate(locs):
        p = f["properties"]
        lx, ly = local_xy(*f["geometry"]["coordinates"][:2])
        station, area = match.get(i), None
        if station:
            lx, ly = local_xy(station["lon"], station["lat"])
            area = [[local_xy(*q) for q in station["ring"]]] if station["ring"] else None
        anchor = (lx, ly)
        if obst.in_building(lx, ly) or p.get("parkingType") == "PARKING_GARAGE":
            ent = min(env["entrances"], key=lambda q: math.hypot(q[0] - lx, q[1] - ly), default=None)
            if ent and math.hypot(ent[0] - lx, ent[1] - ly) < 100:
                anchor = ent
        groups = {}
        for e in sorted(p["evses"], key=lambda e: (e.get("physicalReference") or "", e["id"])):
            g, key = e.get("geometry"), None
            # Korjatun latauspaikan pisteiden omat sijainnit ovat yleensä samaa virheellistä paikkaa.
            if not station and isinstance(g, dict) and g.get("coordinates"):
                qx, qy = local_xy(*g["coordinates"][:2])
                if math.hypot(qx - lx, qy - ly) > 3:
                    key = (round(qx * 2) / 2, round(qy * 2) / 2)
            groups.setdefault(key, []).append(e)
        site = []
        for key, evses in groups.items():
            pool = {"anchor": anchor if key is None else key, "need": min(len(evses), SLOT_MAX), "evses": evses, "slots": []}
            own = None
            if key is not None:
                hx, hy = 0.0, 1.0
                stall = min(env["stalls"], key=lambda s: math.hypot(s[0] - key[0], s[1] - key[1]), default=None)
                if stall and math.hypot(stall[0] - key[0], stall[1] - key[1]) < 3:
                    hx, hy = stall[2], stall[3]
                if obst.free((key[0], key[1], hx, hy), cars=False):
                    own = (key[0], key[1], hx, hy)
            pool["cands"], pool["next"] = pool_candidates(pool["anchor"], env, obst, own, area if key is None else None), 0
            site.append(pool)
            pools.append(pool)
        sites.append((f, site))

    for _ in range(SLOT_MAX):
        active = [q for q in sorted(pools, key=lambda q: q["need"]) if len(q["slots"]) < q["need"]]
        if not active:
            break
        for q in active:
            while q["next"] < len(q["cands"]):
                _, car, _ = q["cands"][q["next"]]
                q["next"] += 1
                if obst.free(car):
                    obst.take(car)
                    q["slots"].append(car)
                    break

    paikat = []
    for f, site in sites:
        p = f["properties"]
        addr = p.get("address") or {}
        street = ", ".join(s for s in (addr.get("street"), addr.get("city")) if s)
        pisteet = []
        for k, pool in enumerate(site):
            for e in pool["evses"]:
                kw = max((c.get("maxElectricPower") or 0 for c in e["connectors"]), default=0) / 1000
                plugs = " / ".join(dict.fromkeys(PLUGS.get(c.get("standard"), c.get("standard") or "?") for c in e["connectors"]))
                ref = e.get("physicalReference") or e["id"].split("*")[-1]
                pisteet.append([e["id"], round(kw) if kw else None, plugs, ref, k])
        paikat.append({
            "nimi": p.get("name") or addr.get("street") or "Latauspaikka", "osoite": street,
            "operaattori": ((p.get("operator") or {}).get("details") or {}).get("name"),
            "ruudut": [[[*local_lonlat(cx, cy), round(math.degrees(math.atan2(hx, hy))) % 360]
                        for cx, cy, hx, hy in pool["slots"]] for pool in site],
            "pisteet": pisteet,
        })
    short = sum(1 for q in pools if len(q["slots"]) < q["need"])
    path = os.path.join(PUBLIC_DATA, "lataus.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"lahde": "Fintraffic / digitraffic.fi (AFIR), pysäköintialueet © OpenStreetMap-tekijät (ODbL)",
                   "paikat": paikat}, fh, ensure_ascii=False, separators=(",", ":"))
    log(f"  → lataus.json: {len(paikat)} latauspaikkaa, {sum(len(q['slots']) for q in pools)} ruutua"
        f"{f', {short} poolista puuttuu ruutuja' if short else ''}, {os.path.getsize(path) / 1e3:.0f} kt")


def make_overlay_tiles():
    """Kaikki muut aineistot yhdeksi monitasoiseksi vektoritiilistöksi."""
    exe = shutil.which("tippecanoe")
    if not exe:
        log("tippecanoe puuttuu – aineistot luetaan suoraan GeoJSONeista")
        return
    layers = [d[0] for d in ESPOO_DATASETS] + ["vaesto"]
    args = []
    for name in layers:
        if os.path.exists(os.path.join(OUT, name + ".geojson")):
            args += ["-L", f"{name}:data/{name}.geojson"]
    shutil.rmtree(os.path.join(TILES, "kohteet"), ignore_errors=True)
    run_tippecanoe(
        [exe, "--output-to-directory", "public/tiles/kohteet", "--force", "-Z", "8", "-z", "15",
         "--no-feature-limit", "--no-tile-size-limit", "--detect-shared-borders", "--quiet", *args]
    )
    log("→ tiles/kohteet (z8–15)")


def run_tippecanoe(cmd):
    # tippecanoe ei luo tulostekansion yläkansioita eikä käsittele välilyöntejä sisältäviä
    # polkuja oikein, joten se ajetaan projektikansiossa suhteellisilla poluilla.
    os.makedirs(TILES, exist_ok=True)
    subprocess.run(cmd, check=True, cwd=ROOT)


def main():
    for folder in (CACHE, OUT, PUBLIC_DATA):
        os.makedirs(folder, exist_ok=True)
    only = set(sys.argv[1:])
    want = lambda k: not only or k in only
    manifest = []
    for ds_id, type_name, title in ESPOO_DATASETS:
        if want(ds_id):
            build_simple(ds_id, type_name)
    if want("vaesto"):
        build_population()
    if want("raja"):
        build_boundary()
    if want("raja") or want("kuntarajat"):
        build_kuntarajat()
    if want("sillat"):
        build_bridges()
    if want("raiteet"):
        build_rails()
    if want("ajotiet"):
        build_bus_roads()
    if want("liikennemalli"):
        build_traffic_model()
    if want("purot"):
        build_streams()
    if want("rakennukset"):
        build_buildings()
    if want("rakennukset") or want("katot"):
        build_roofs()  # lisää rakennuksiin räystään korkeuden ja tekee rakennustiilet uudelleen
    if want("rakennukset") or want("katot") or want("rakennusvarit"):
        build_building_colors()  # kattojen jälkeen: värit lisätään myös kattotiiliin
    if want("rakennukset") or want("katot") or want("rakennusvarit") or want("maamerkit"):
        build_landmarks()  # 3D-malli on välimuistissa kattojen jäljiltä
    if want("maanpeite"):
        build_landcover()  # myös viivat ja sillat
    elif want("pelimaasto"):
        build_landcover_lines(landcover_land_tiles())  # vain viivat ja sillat (maanpeite valmiina)
    if want("kaupunginosat"):
        build_district_labels()  # rakennusten jälkeen: nimi sijoitetaan rakennusten keskelle
    if want("lataus"):
        build_charging()  # rakennusten jälkeen: autot eivät saa osua rakennuksiin
    if want("tiilet"):
        make_overlay_tiles()
    for ds_id, type_name, title in ESPOO_DATASETS + [("vaesto", "HSY", "Väestö"), ("rakennukset", BUILDING_TYPE, "Rakennukset")]:
        path = os.path.join(OUT, ds_id + ".geojson")
        if os.path.exists(path):
            manifest.append({"id": ds_id, "lahde": type_name, "nimi": title, "koko": os.path.getsize(path)})
    # Versio lisätään tiiliosoitteisiin, jotta selain ei käytä vanhoja tiiliä välimuistista.
    with open(os.path.join(PUBLIC_DATA, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump({"versio": int(time.time()), "aineistot": manifest}, fh, ensure_ascii=False, indent=1)
    log("valmis")


if __name__ == "__main__":
    main()
