"""Schneidet Schummerung und Höhenlinien einer Region genau auf ihr Gebiet zu (Meilenstein 58).

Die Kacheln einer Region reichen über ihr Gebiet hinaus: ganze Kacheln je Zoomstufe, dazu 0,05° Rand. Dort
lagen sie über den Kacheln der Nachbarregion (doppelte Schatten) und enthielten außerhalb der Höhendaten
fehlerhaftes Gelände (Nähte an ganzen Längengraden, in die Länge gezogene Werte). Auf der Karte erschienen
dunkle senkrechte Streifen und Linien. Dieses Werkzeug macht alles außerhalb des Gebiets durchsichtig bzw.
schneidet Höhenlinien am Gebietsrand ab; Kacheln ganz im Gebiet bleiben Byte für Byte gleich.

Aufruf für eine Datei:
    python zuschneiden.py --datei mondschein-schummerung-tirol.pmtiles --gebiet 10.7,46.7,12.2,47.25 --ausgabe <ordner>
Für alle Dateien eines Ordners nach den Gebieten in daten.json (Kern: Dateien ohne Anhang):
    python zuschneiden.py --ordner <ordner> --liste daten.json --ausgabe <ordner2>
"""

from __future__ import annotations

import argparse
import gzip
import io
import json
import math
import sys
from pathlib import Path

import mapbox_vector_tile
import numpy as np
from PIL import Image
from pmtiles.reader import MmapSource, Reader, all_tiles
from pmtiles.tile import Compression, TileType, zxy_to_tileid
from pmtiles.writer import Writer
from shapely.geometry import box, shape
from shapely.geometry import mapping

EXTENT = 4096


def kachelgrenzen(z: int, x: int, y: int) -> tuple[float, float, float, float]:
    """West, Süd, Ost, Nord einer Kachel in Grad."""
    n = 2**z

    def breite(yy: float) -> float:
        return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * yy / n))))

    return x / n * 360 - 180, breite(y + 1), (x + 1) / n * 360 - 180, breite(y)


def lage(z: int, x: int, y: int, gebiet: tuple[float, float, float, float]) -> str:
    """„innen“, „aussen“ oder „rand“ einer Kachel zum Gebiet (West, Süd, Ost, Nord)."""
    w, s, o, n = kachelgrenzen(z, x, y)
    gw, gs, go, gn = gebiet
    if w >= gw and o <= go and s >= gs and n <= gn:
        return "innen"
    if o <= gw or w >= go or n <= gs or s >= gn:
        return "aussen"
    return "rand"


def maske(z: int, x: int, y: int, breite_px: int, hoehe_px: int, gebiet: tuple[float, float, float, float]) -> np.ndarray:
    """True für Pixel, deren Mitte im Gebiet liegt (Zeilen von Nord nach Süd)."""
    n = 2**z
    i = (np.arange(breite_px) + 0.5) / breite_px
    j = (np.arange(hoehe_px) + 0.5) / hoehe_px
    lon = (x + i) / n * 360 - 180
    lat = np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * (y + j) / n))))
    gw, gs, go, gn = gebiet
    return ((lat >= gs) & (lat <= gn))[:, None] & ((lon >= gw) & (lon <= go))[None, :]


def bild_zuschneiden(daten: bytes, z: int, x: int, y: int, gebiet) -> bytes | None:
    """WebP mit Alpha: außerhalb des Gebiets durchsichtig; `None`, wenn nichts übrig bleibt."""
    bild = Image.open(io.BytesIO(daten)).convert("RGBA")
    rgba = np.array(bild)
    rgba[~maske(z, x, y, bild.width, bild.height, gebiet), 3] = 0
    if not rgba[..., 3].any():
        return None
    puffer = io.BytesIO()
    # wie tools/karte/gelaende.py
    Image.fromarray(rgba, "RGBA").save(puffer, "WEBP", quality=75, alpha_quality=50, method=4)
    return puffer.getvalue()


def linien_zuschneiden(daten: bytes, z: int, x: int, y: int, gebiet, gezippt: bool) -> bytes | None:
    """Vektorkachel: Geometrien am Gebietsrand abschneiden; `None`, wenn nichts übrig bleibt."""
    roh = gzip.decompress(daten) if gezippt else daten
    w, s, o, n = kachelgrenzen(z, x, y)
    gw, gs, go, gn = gebiet

    # Gebiet in Kachelkoordinaten (y nach unten), Mercator in der Höhe
    def ky(lat: float) -> float:
        m = lambda b: math.asinh(math.tan(math.radians(b)))  # noqa: E731
        return (m(n) - m(lat)) / (m(n) - m(s)) * EXTENT

    rahmen = box((gw - w) / (o - w) * EXTENT, ky(gn), (go - w) / (o - w) * EXTENT, ky(gs))
    ebenen = mapbox_vector_tile.decode(roh, default_options={"y_coord_down": True})
    neu = []
    for name, ebene in ebenen.items():
        features = []
        for f in ebene["features"]:
            g = shape(f["geometry"]).intersection(rahmen)
            if g.is_empty:
                continue
            features.append({"geometry": g, "properties": f["properties"]})
        if features:
            neu.append({"name": name, "features": features})
    if not neu:
        return None
    mvt = mapbox_vector_tile.encode(neu, default_options={"extents": EXTENT, "y_coord_down": True})
    return gzip.compress(mvt) if gezippt else mvt


def zuschneiden(ein: Path, aus: Path, gebiet: tuple[float, float, float, float]) -> dict[str, int]:
    """Schreibt [aus] mit allen Kacheln von [ein], beschnitten auf [gebiet]; zählt innen/rand/weg."""
    zaehler = {"innen": 0, "rand": 0, "weg": 0}
    with open(ein, "rb") as f:
        r = Reader(MmapSource(f))
        kopf = r.header()
        meta = r.metadata()
        kacheln = {}
        for (z, x, y), daten in all_tiles(r.get_bytes):
            l = lage(z, x, y, gebiet)
            if l == "aussen":
                zaehler["weg"] += 1
                continue
            if l == "rand":
                if kopf["tile_type"] == TileType.MVT:
                    daten = linien_zuschneiden(daten, z, x, y, gebiet, kopf["tile_compression"] == Compression.GZIP)
                else:
                    daten = bild_zuschneiden(daten, z, x, y, gebiet)
                if daten is None:
                    zaehler["weg"] += 1
                    continue
            zaehler[l] += 1
            kacheln[zxy_to_tileid(z, x, y)] = daten
    gw, gs, go, gn = gebiet
    with open(aus, "wb") as f:
        w = Writer(f)
        for tid in sorted(kacheln):
            w.write_tile(tid, kacheln[tid])
        neu = dict(kopf)
        neu.update(
            min_lon_e7=int(gw * 1e7), min_lat_e7=int(gs * 1e7), max_lon_e7=int(go * 1e7), max_lat_e7=int(gn * 1e7),
            center_lon_e7=int((gw + go) / 2 * 1e7), center_lat_e7=int((gs + gn) / 2 * 1e7),
        )
        w.finalize(neu, meta)
    return zaehler


def gebiete_aus_liste(liste: Path) -> dict[str, tuple[float, float, float, float]]:
    d = json.loads(liste.read_text(encoding="utf-8"))
    return {
        r["id"]: (r["west"], r["sued"], r["ost"], r["nord"])
        for r in d["regionen"]
        if all(r.get(k) is not None for k in ("west", "sued", "ost", "nord"))
    }


def region_der_datei(name: str) -> str | None:
    """„mondschein-schummerung-tirol.pmtiles“ → „tirol“, ohne Anhang → „kern“; andere Dateien → None."""
    for art in ("schummerung", "hoehenlinien"):
        stamm = f"mondschein-{art}"
        if name == f"{stamm}.pmtiles":
            return "kern"
        if name.startswith(stamm + "-") and name.endswith(".pmtiles"):
            return name[len(stamm) + 1:-len(".pmtiles")]
    return None


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--datei", type=Path)
    p.add_argument("--gebiet", help="West,Süd,Ost,Nord in Grad")
    p.add_argument("--ordner", type=Path)
    p.add_argument("--liste", type=Path, help="daten.json mit den Gebieten")
    p.add_argument("--ausgabe", type=Path, required=True)
    a = p.parse_args()
    a.ausgabe.mkdir(parents=True, exist_ok=True)
    if a.datei:
        auftraege = [(a.datei, tuple(map(float, a.gebiet.split(","))))]
    else:
        gebiete = gebiete_aus_liste(a.liste)
        auftraege = []
        for datei in sorted(a.ordner.glob("mondschein-*.pmtiles")):
            r = region_der_datei(datei.name)
            if r in gebiete:
                auftraege.append((datei, gebiete[r]))
    for datei, gebiet in auftraege:
        z = zuschneiden(datei, a.ausgabe / datei.name, gebiet)
        print(f"{datei.name}: {z['innen']} unverändert, {z['rand']} beschnitten, {z['weg']} entfernt")
    return 0


if __name__ == "__main__":
    sys.exit(main())
