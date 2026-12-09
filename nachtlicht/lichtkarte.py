"""Lichtkarte aus NASA Black Marble (VNP46A4, Jahreskomposit) für Mondschein (Meilenstein 83, docs/mathe.md 31.4).

Die App schätzt daraus die künstliche Aufhellung des Nachthimmels am Ort (Bortle-Stufe). Die Datei enthält nur die
Abstrahlung nach oben (Radianz) je Zelle; die Rechnung „Himmelshelligkeit“ macht core (licht/Lichtkarte.kt).

Quelle: VNP46A4 (VIIRS/NPP Lunar BRDF-Adjusted Nighttime Lights Yearly L3 Global 15 arc second Linear Lat Lon Grid),
Kacheln 10° × 10° (h18v03, h19v03, h18v04, h19v04 decken die Gebiete ab), HDF5. NASA-Daten sind frei
(„openly shared, without restriction“, EOSDIS Data Use Policy); Zitat: Román, M. O. et al. (2018), NASA's Black
Marble nighttime lights product suite, Remote Sensing of Environment 210, 113–143; doi:10.5067/VIIRS/VNP46A4.002.

Herunterladen braucht ein LAADS-Download-Token (Earthdata-Konto, kostenlos), als Umgebungsvariable LAADS_TOKEN.
Ohne Token: Dateien von Hand (Browser, eingeloggt) laden und mit --kacheln angeben, bzw. im Daten-Repo im Release
„quellen“ ablegen (Workflow „Lichtkarte“ nimmt sie von dort).

Dateiformat „MSLICHT1“ (little endian):
    8 B   Kennung b"MSLICHT1"
    i32   Jahr der Daten, i32 Ebenen E
    je Ebene: f64 Süd, f64 West (Grad, Südwestecke der Zelle 0/0), f64 Schritt (Grad), i32 Zeilen, i32 Spalten,
              i64 Versatz, i32 Länge des Blocks
    Block zlib: u8 [Zeile von Süd][Spalte von West], q = round(25 · log2(1 + L)), L Radianz in nW/(cm²·sr),
              höchstens 254 (L ≈ 1140); 255 = fehlt
Ebene je Gesamtgebiet (gebiete.json) mit 1,5° Rand, Zellen 45″ (Mittel aus 3 × 3 VNP46A4-Zellen).

Aufruf:
    python lichtkarte.py --ziel mondschein-licht.bin --json licht.json [--jahr 2024] [--kacheln a.h5 b.h5 …]
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import os
import re
import struct
import sys
import urllib.request
import zlib
from pathlib import Path

import numpy as np

KENNUNG = b"MSLICHT1"
GEBIETE = Path(__file__).resolve().parent.parent / "gebiete" / "gebiete.json"
LAADS = "https://ladsweb.modaps.eosdis.nasa.gov/archive/allData/5200/VNP46A4"
RAND = 1.5          # Grad um jedes Gesamtgebiet (Lichtglocken bis ca. 100 km)
NATIV = 15 / 3600   # Grad je VNP46A4-Zelle
ZUSAMMEN = 3        # 3 × 3 Zellen → 45″
FEHLT = 255
# Datensätze in der HDF5-Datei, der erste vorhandene gilt (schneefrei, alle Blickwinkel bzw. nadirnah)
DATENSAETZE = ("AllAngle_Composite_Snow_Free", "NearNadir_Composite_Snow_Free")


def kodieren(radianz: np.ndarray) -> np.ndarray:
    """Radianz (nW/(cm²·sr), NaN = fehlt) → u8."""
    with np.errstate(invalid="ignore"):
        q = np.round(25 * np.log2(1 + np.clip(radianz, 0, None)))
    return np.where(np.isnan(radianz), FEHLT, np.clip(q, 0, 254)).astype(np.uint8)


def dekodieren(q: np.ndarray) -> np.ndarray:
    return np.where(q == FEHLT, np.nan, np.exp2(q / 25.0) - 1)


def kachelname(h: int, v: int) -> str:
    return f"h{h:02d}v{v:02d}"


def kacheln_fuer(grenzen: list[tuple[float, float, float, float]]) -> list[str]:
    """Namen der 10°-Kacheln (h = (Länge + 180)/10, v = (90 − Breite)/10), die die Rechtecke berühren."""
    namen = set()
    for sued, nord, west, ost in grenzen:
        for v in range(int((90 - nord) // 10), int((90 - sued - 1e-9) // 10) + 1):
            for h in range(int((west + 180) // 10), int((ost + 180 - 1e-9) // 10) + 1):
                namen.add(kachelname(h, v))
    return sorted(namen)


def gebiete() -> list[tuple[float, float, float, float]]:
    """Gesamtgebiete mit Rand, Grenzen auf 45″ gerundet (Süd, Nord, West, Ost)."""
    g = json.loads(GEBIETE.read_text(encoding="utf-8"))["gesamt"]
    g = g if isinstance(g, list) else [g]
    s = NATIV * ZUSAMMEN
    return [(math.floor((x["sued"] - RAND) / s) * s, math.ceil((x["nord"] + RAND) / s) * s,
             math.floor((x["west"] - RAND) / s) * s, math.ceil((x["ost"] + RAND) / s) * s) for x in g]


def laden(url: str, token: str | None) -> bytes:
    anfrage = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"} if token else {})
    with urllib.request.urlopen(anfrage, timeout=300) as r:
        daten = r.read()
    if daten[:1] == b"<" or b"<html" in daten[:512].lower():
        raise RuntimeError(f"{url}: HTML statt Daten (Token fehlt oder ungültig)")
    return daten


def herunterladen(jahr: int, namen: list[str], ordner: Path, token: str) -> list[Path]:
    """Lädt die Kacheln des Jahres (Tag 001) von LAADS; Liste über das JSON-Verzeichnis, sonst HTML."""
    ordner.mkdir(parents=True, exist_ok=True)
    basis = f"{LAADS}/{jahr}/001"
    try:
        liste = json.loads(laden(f"{basis}.json", token))
        dateien = [d["name"] for d in (liste["content"] if isinstance(liste, dict) else liste)]
    except Exception:  # noqa: BLE001
        dateien = re.findall(r"VNP46A4\.A\d{7}\.h\d\dv\d\d\.\d{3}\.\d+\.h5", laden(f"{basis}/", token).decode(errors="ignore"))
    pfade = []
    for name in namen:
        treffer = sorted({d for d in dateien if f".{name}." in d})
        if not treffer:
            raise RuntimeError(f"Kachel {name} für {jahr} nicht gefunden")
        ziel = ordner / treffer[-1]
        if not ziel.exists():
            ziel.write_bytes(laden(f"{basis}/{treffer[-1]}", token))
            print(f"  {ziel.name}: {ziel.stat().st_size / 1e6:.1f} MB", flush=True)
        pfade.append(ziel)
    return pfade


def kachel_lesen(pfad: Path) -> tuple[str, np.ndarray]:
    """Radianz einer VNP46A4-Kachel (2400 × 2400, Zeile 0 im Norden), NaN = fehlt."""
    import h5py
    m = re.search(r"h\d\dv\d\d", pfad.name)
    if not m:
        raise ValueError(f"{pfad.name}: Kachelname fehlt")
    with h5py.File(pfad, "r") as f:
        gefunden = {}

        def merken(n, o):  # visititems bricht ab, sobald der Rückruf etwas anderes als None liefert
            if isinstance(o, h5py.Dataset):
                gefunden.setdefault(n.rsplit("/", 1)[-1], o)

        f.visititems(merken)
        ds = next((gefunden[n] for n in DATENSAETZE if n in gefunden), None)
        if ds is None:
            raise ValueError(f"{pfad.name}: kein Datensatz {DATENSAETZE}")
        roh = ds[()].astype(np.float64)
        attr = {k: (v[0] if hasattr(v, "__len__") and not isinstance(v, (str, bytes)) else v) for k, v in ds.attrs.items()}
    fuell = float(attr.get("_FillValue", 65535))
    faktor = float(attr.get("scale_factor", 0.1))
    versatz = float(attr.get("add_offset", 0.0))
    werte = np.where(roh == fuell, np.nan, roh * faktor + versatz)
    return m.group(0), werte


def ebene_bauen(grenzen: tuple[float, float, float, float], kacheln: dict[str, np.ndarray]) -> tuple[np.ndarray, int, int]:
    """Radianz der Ebene in 45″-Zellen [Zeile von Süd][Spalte von West], Mittel aus 3 × 3 (fehlende ausgelassen)."""
    sued, nord, west, ost = grenzen
    n_b = int(round((nord - sued) / NATIV))
    n_l = int(round((ost - west) / NATIV))
    fein = np.full((n_b, n_l), np.nan)
    # Globale Indizes der nativen Zellen: Zeile ab Nord (90°), Spalte ab West (−180°)
    z0 = int(round((90 - nord) / NATIV))
    s0 = int(round((west + 180) / NATIV))
    for name, w in kacheln.items():
        h, v = int(name[1:3]), int(name[4:6])
        kz, ks = v * 2400, h * 2400
        a_z, b_z = max(z0, kz), min(z0 + n_b, kz + 2400)
        a_s, b_s = max(s0, ks), min(s0 + n_l, ks + 2400)
        if a_z < b_z and a_s < b_s:
            fein[a_z - z0:b_z - z0, a_s - s0:b_s - s0] = w[a_z - kz:b_z - kz, a_s - ks:b_s - ks]
    fein = fein[::-1]  # Zeile 0 im Süden
    k = ZUSAMMEN
    teil = fein[: n_b // k * k, : n_l // k * k].reshape(n_b // k, k, n_l // k, k)
    with np.errstate(invalid="ignore"), __import__("warnings").catch_warnings():
        __import__("warnings").simplefilter("ignore", RuntimeWarning)
        mittel = np.nanmean(teil, axis=(1, 3))
    return mittel, n_b // k, n_l // k


def schreiben(ziel: Path, jahr: int, ebenen: list[tuple[tuple[float, float, float, float], np.ndarray]]) -> int:
    bloecke = [zlib.compress(kodieren(w).tobytes(), 9) for _, w in ebenen]
    kopf = io.BytesIO()
    kopf.write(KENNUNG)
    kopf.write(struct.pack("<ii", jahr, len(ebenen)))
    versatz = 16 + len(ebenen) * (3 * 8 + 2 * 4 + 8 + 4)
    for ((sued, _, west, _), w), b in zip(ebenen, bloecke):
        kopf.write(struct.pack("<dddiiqi", sued, west, NATIV * ZUSAMMEN, w.shape[0], w.shape[1], versatz, len(b)))
        versatz += len(b)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    teil = ziel.with_suffix(".part")
    with open(teil, "wb") as f:
        f.write(kopf.getvalue())
        for b in bloecke:
            f.write(b)
    teil.replace(ziel)
    return ziel.stat().st_size


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--ziel", type=Path, required=True)
    p.add_argument("--json", type=Path, help="Beschreibung (Jahr, Größe, SHA-256) für die App")
    p.add_argument("--jahr", type=int, default=2024, help="Jahr des Komposits (VNP46A4, Tag 001)")
    p.add_argument("--kacheln", type=Path, nargs="*", help="vorhandene VNP46A4-HDF5-Dateien statt Download")
    p.add_argument("--zwischenspeicher", type=Path, default=Path("vnp46a4"))
    a = p.parse_args()

    grenzen = gebiete()
    namen = kacheln_fuer(grenzen)
    print(f"Gebiete {grenzen}, Kacheln {namen}", flush=True)
    pfade = list(a.kacheln or [])
    vorhanden = {re.search(r"h\d\dv\d\d", x.name).group(0) for x in pfade if re.search(r"h\d\dv\d\d", x.name)}
    fehlen = [n for n in namen if n not in vorhanden]
    if fehlen:
        token = os.environ.get("LAADS_TOKEN")
        if not token:
            sys.exit(f"Kacheln {fehlen} fehlen und LAADS_TOKEN ist nicht gesetzt (siehe README)")
        # Das Jahreskomposit erscheint erst Monate nach Jahresende: sonst die Jahre davor
        for jahr in (a.jahr, a.jahr - 1, a.jahr - 2):
            try:
                pfade += herunterladen(jahr, fehlen, a.zwischenspeicher, token)
                a.jahr = jahr
                break
            except Exception as fehler:  # noqa: BLE001
                print(f"Jahr {jahr}: {fehler}", flush=True)
        else:
            sys.exit("Keine VNP46A4-Kacheln gefunden")
    kacheln = dict(kachel_lesen(x) for x in pfade)
    ebenen = []
    for g in grenzen:
        w, zeilen, spalten = ebene_bauen(g, kacheln)
        hell = np.nanpercentile(w, [50, 99, 100])
        print(f"Ebene {g}: {zeilen} × {spalten}, Radianz Median/99 %/max {hell[0]:.2f}/{hell[1]:.1f}/{hell[2]:.0f}", flush=True)
        ebenen.append((g, w))
    groesse = schreiben(a.ziel, a.jahr, ebenen)
    print(f"{a.ziel}: {groesse / 1e3:.0f} kB", flush=True)
    if a.json:
        a.json.write_text(json.dumps({
            "jahr": a.jahr,
            "datei": a.ziel.name,
            "groesse": groesse,
            "sha256": hashlib.sha256(a.ziel.read_bytes()).hexdigest(),
            "quelle": "NASA Black Marble VNP46A4 (doi:10.5067/VIIRS/VNP46A4.002)",
        }, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
