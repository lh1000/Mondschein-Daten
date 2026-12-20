"""Wolkendatei aus dem DWD-Modell ICON-D2 für die App (docs/konzept.md, Meilenstein 14).

Lädt einen Modelllauf von opendata.dwd.de (3D-Wolkenanteil `clc` auf Modellflächen und deren Höhen
`hhl`), bringt ihn auf das 0,02°-Gitter, schneidet das Gebiet aus und schreibt eine kompakte Datei, aus
der die App die Wolken entlang der Sichtlinie offline liest (docs/mathe.md, Abschnitt 10).

Quellen (--quelle):
    v1   (Standard) neues URL-Schema weather/nwp/v1/m/icon-d2, nur das ICON-Dreiecksgitter (542 040 Zellen).
         Jeder Knoten des 0,02°-Gitters nimmt den Wert der nächsten Dreieckszelle (Lage aus CLAT/CLON
         des Laufs); weiter als 3 km von jeder Zelle: fehlt. Seit 30.10.2026, weil der DWD das alte
         Schema nach dem 30.11.2026 abschaltet.
    alt  bisheriges Schema weather/nwp/icon-d2/grib, regelmäßiges 0,02°-Gitter (bz2).

Aufruf:
    python icon_d2.py --ziel ..\\..\\..\\Daten\\wolken\\mondschein-wolken.bin [--lauf 2026102606] [--stunden 48]

Ohne --lauf wird der neueste vollständige Lauf genommen. Braucht eccodes (pip install eccodes).
Daten: Deutscher Wetterdienst, Lizenz CC BY 4.0 (Quelle: Deutscher Wetterdienst).

Dateiformat „MSWOLKE1“ (little endian), Zeile 0 jeder Ebene im Süden:
    8 B   Kennung b"MSWOLKE1"
    i64   Start des Modelllaufs (Unix-Sekunden, UTC)
    i32   Anzahl Stunden H (Vorhersagestunde 0 … H-1, stündlich)
    i32   Anzahl Flächen L (von unten nach oben)
    i32   Anzahl Ebenen E
    je Ebene 5 × i32: i0, j0 (Index der Südwest-Zelle im globalen 0,02°-Gitter: round(Breite/0,02),
                       round(Länge/0,02)), Zeilen, Spalten, Schritt (1 = 0,02°, 2 = 0,04°)
    Inhaltsverzeichnis: je Block i64 Versatz, i32 Länge – erst E Höhenblöcke, dann H × E Wolkenblöcke
    Blöcke zlib-komprimiert:
      Höhe:  i16 [Zeile][Spalte][Fläche] Höhe der Flächenmitte in m über dem Meeresspiegel, je Zelle
             die unterste Fläche absolut, darüber der Abstand zur Fläche darunter (packt 2,5-mal besser)
      Wolken: u8 [Zeile][Spalte][Fläche] Wolkenanteil in %, auf 5 % gerundet (packt 1,5-mal besser),
             255 = fehlt

Optionale Zusatzdatei „MSDICKE1“ (--dicke, Meilenstein 78, docs/mathe.md 26.6), gleiche Kacheln, 2D-Felder:
    8 B   Kennung b"MSDICKE1"
    i64   Start des Modelllaufs, i32 Stunden H, i32 Felder F (= 4), i32 Ebenen E
    je Ebene 5 × i32 wie oben
    Inhaltsverzeichnis: H × E Blöcke (i64 Versatz, i32 Länge)
    Blöcke zlib: u8 [Zeile][Spalte][Feld], Felder CLCH, CLCM, CLCL (Bedeckung in %, 5-%-Stufen) und TQI
             (Eiswasserpfad) als q = round(10 · sqrt(g/m²)), höchstens 254; 255 = fehlt.
Die App liest sie nur, wenn sie da ist (core: Wolkendicke); sonst rechnet sie wie bisher.

Optionale Zusatzdatei „MSDICKE2“ (--dicke2, Meilenstein 144a, docs/mathe.md 26.7), Nachfolger von MSDICKE1 mit mehr
2D-Feldern; gleiche Kacheln, die Datei nennt ihre Felder selbst (fehlt ein Feld beim DWD, fehlt es in der Datei):
    8 B   Kennung b"MSDICKE2"
    i64   Start des Modelllaufs, i32 Stunden H, i32 Felder F, i32 Ebenen E
    F × 12 B  Feldnamen (ASCII, mit NUL aufgefüllt), in der Reihenfolge der Blöcke
    je Ebene 5 × i32 wie oben
    Inhaltsverzeichnis: H × E Blöcke (i64 Versatz, i32 Länge)
    Blöcke zlib: u8 [Feld][Zeile][Spalte] (Feld für Feld), 255 = fehlt; Kodierung je Feld:
             CLCH, CLCM, CLCL, CLCT_MOD   Bedeckung in %, 5-%-Stufen (CLCT_MOD als Anteil 0…1 geliefert → · 100)
             TQI, TQC                     Eis-/Flüssigwasserpfad q = round(10 · sqrt(g/m²)), höchstens 254
             HBAS_CON, HTOP_CON, HTOP_DC  Höhe über dem Meer q = round(h / 100 m), höchstens 254; 255 auch
                                          „keine Konvektion“ (Wert fehlt oder ≤ 0)
             CAPE_ML                      q = round(3 · sqrt(J/kg)), höchstens 254 (bis 7168 J/kg)
             LPI (bzw. LPI_MAX)           q = round(10 · sqrt(J/kg)), höchstens 254
             HZEROCL                      Nullgradgrenze über dem Meer q = round(h / 50 m), höchstens 254; ≤ 0: fehlt
             ASWDIR_S, ASWDIFD_S          direkte bzw. diffuse Sonnenstrahlung am Boden, Mittel der Stunde vor der
                                          Vorhersagestunde in W/m²: q = round(F / 4), höchstens 254. ICON liefert das
                                          Mittel seit Laufbeginn A_n; Stundenmittel F_n = n·A_n − (n−1)·A_(n−1),
                                          Stunde 0 fehlt.
Geht bei MSDICKE2 etwas schief, bleiben Wolkendatei, MSDICKE1 und Bodenwetter unberührt.

Optionale Zusatzdatei „MSBODEN1“ (--boden, Meilenstein 83, docs/mathe.md 31.1): Bodenwetter, nur die feinen Kacheln
(Schritt 1, 0,02°), 2D-Felder je Stunde:
    8 B   Kennung b"MSBODEN1"
    i64   Start des Modelllaufs, i32 Stunden H, i32 Felder F (= 5), i32 Ebenen E
    je Ebene 5 × i32 wie oben
    Inhaltsverzeichnis: E + H × E Blöcke (i64 Versatz, i32 Länge): zuerst je Ebene die Modellhöhe, dann je Stunde
             je Ebene die Felder
    Höhenblock zlib: i16 [Zeile][Spalte] Geländehöhe des Modells in m (HHL der untersten Halbfläche), −32768 = fehlt
    Stundenblock zlib: u8 [Feld][Zeile][Spalte] (Feld für Feld, packt glatte Felder besser), 255 = fehlt:
             T_2M        q = round(2 · (T/°C + 50))     (−50 … +77 °C, 0,5 K)
             RELHUM_2M   q = round(RH/%)                 (fehlt RELHUM_2M, aus TD_2M nach Magnus)
             U_10M       q = round(4 · u/(m/s)) + 127    (±31,75 m/s, 0,25 m/s)
             V_10M       wie U_10M
             VMAX_10M    q = round(2 · v/(m/s))          (Böen bis 127 m/s, 0,5 m/s)
Geht beim Bodenwetter etwas schief, bleiben Wolkendatei und Dicke unberührt.
"""

from __future__ import annotations

import argparse
import bz2
import datetime as dt
import hashlib
import io
import json
import math
import re
import struct
import sys
import threading
import time
import urllib.error
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

try:
    import eccodes
except ImportError:  # nur für die reinen Funktionen (Kodieren, Schreiben) ohne Download
    eccodes = None
import numpy as np

QUELLE = "https://opendata.dwd.de/weather/nwp/icon-d2/grib"
QUELLE_V1 = "https://opendata.dwd.de/weather/nwp/v1/m/icon-d2/p"

# Dreiecksgitter: weiter als so weit (km) von der nächsten Zelle gilt ein Gitterknoten als außerhalb
NAECHSTE_MAX_KM = 3.0
KENNUNG = b"MSWOLKE1"
KENNUNG_DICKE = b"MSDICKE1"
# Felder der Zusatzdatei (Reihenfolge im Block)
DICKE_FELDER = ("CLCH", "CLCM", "CLCL", "TQI")
KENNUNG_DICKE2 = b"MSDICKE2"
# Felder der Zusatzdatei MSDICKE2 (Meilenstein 144a, Reihenfolge im Block); je Feld die Namen, unter denen der DWD
# es anbieten könnte (der erste vorhandene gilt und steht in der Datei)
DICKE2_FELDER = (("CLCH",), ("CLCM",), ("CLCL",), ("TQI",), ("TQC",), ("CLCT_MOD",), ("HBAS_CON",), ("HTOP_CON",),
                 ("HTOP_DC",), ("CAPE_ML",), ("LPI", "LPI_MAX"), ("HZEROCL",), ("ASWDIR_S",), ("ASWDIFD_S",))
# Strahlung: in ICON Mittel seit Laufbeginn, in der Datei Stundenmittel
DICKE2_MITTEL = ("ASWDIR_S", "ASWDIFD_S")
KENNUNG_BODEN = b"MSBODEN1"
# Felder der Zusatzdatei Bodenwetter (Reihenfolge im Block) und ihre Höhe über Grund (für das URL-Schema v1)
BODEN_FELDER = ("T_2M", "RELHUM_2M", "U_10M", "V_10M", "VMAX_10M")
BODEN_HOEHE = {"T_2M": 2, "RELHUM_2M": 2, "TD_2M": 2, "U_10M": 10, "V_10M": 10, "VMAX_10M": 10}
HOEHE_FEHLT = -32768

# Globales 0,02°-Gitter, wie Wettergitter in core/ (Index = round(Grad / 0,02))
WEITE = 0.02

# Gebiet: fein (0,02°) um das Gesamtgebiet mit ca. 60 km Rand, grob (0,04°) bis ca. 200 km
# (Horizontpuffer, docs/konzept.md Abschnitt 7). Seit der Gebietserweiterung (Meilenstein 30) in
# Kacheln: fein 1° × 1°, grob 2° × 2° (nur außerhalb des feinen Gebiets); die App lädt per HTTP-Range
# nur die Kacheln um ihre Regionen (core: Wolkenausschnitt). Gesamtgebiete aus tools/gebiete/gebiete.json.
GEBIETE = Path(__file__).resolve().parent.parent / "gebiete" / "gebiete.json"
RAND_FEIN = 0.6  # Grad
RAND_GROB = 2.5

# Flächen bis knapp über die Wolkenobergrenze der Sichtlinie (Sichtlinie.OBERGRENZE = 12 km)
OBERGRENZE = 12_500.0

FEHLT = 255

# Wolkenanteil in 5-%-Stufen: Fehler höchstens 2,5 %, gegenüber den Schwellen 30/70 % der Anzeige unerheblich
STUFE = 5
FEHLWERT = 1e20

# eccodes ist nicht threadsicher: herunterladen parallel, entschlüsseln nacheinander
ENTSCHLUESSELN = threading.Lock()


# Wartezeiten auf fehlende DWD-Dateien und Wiederholungen nach Fehlern, für die Zusammenfassung am Ende
WARTEZEIT = {"minuten": 0, "dateien": 0, "wiederholungen": 0}
OPTIONAL_FEHLT: set[str] = set()


def laden(url: str, versuche: int = 4, warten_404: int = 10, timeout: int = 60) -> bytes:
    """Lädt eine Datei. Fehlt sie (404), wartet es bis zu warten_404 Minuten: Der DWD lädt die Dateien
    eines Laufs nicht der Reihe nach hoch, die letzte Stunde kann vor einzelnen früheren da sein."""
    n = fehlt = 0
    while True:
        try:
            with urllib.request.urlopen(url, timeout=timeout) as r:
                daten = r.read()
                erwartet = r.headers.get("Content-Length")
                if erwartet is not None and len(daten) != int(erwartet):
                    raise IOError(f"abgeschnittene DWD-Datei: {len(daten)} von {erwartet} Bytes")
                if not daten:
                    raise IOError("leere DWD-Datei")
                return daten
        except urllib.error.HTTPError as fehler:
            if fehler.code != 404 or fehlt >= warten_404:
                if fehler.code == 404 or n >= versuche - 1:
                    raise
                n += 1
                time.sleep(2 * n)
                continue
            fehlt += 1
            WARTEZEIT["minuten"] += 1
            if fehlt == 1:
                WARTEZEIT["dateien"] += 1
                print(f"    wartet auf DWD-Datei (noch nicht da): {url.split('/data/')[-1]}", file=sys.stderr, flush=True)
            time.sleep(60)
        except Exception as fehler:
            if n >= versuche - 1:
                raise
            n += 1
            WARTEZEIT["wiederholungen"] += 1
            print(f"    neuer Versuch {n}/{versuche - 1} nach Fehler ({type(fehler).__name__}): "
                  f"{url.split('/data/')[-1]}", file=sys.stderr, flush=True)
            time.sleep(2 * n)


def sha256_datei(datei: Path) -> str:
    """Hash einer großen Datenanlage in kleinen Blöcken berechnen."""
    digest = hashlib.sha256()
    with datei.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def manifest_eintrag(datei: Path, lauf: str, stunden: int, metadaten: dict | None = None) -> dict:
    """Ein versioniertes Manifestobjekt; auch optionale Dateien tragen dieselbe Lauf- und Gültigkeitskennung."""
    start = dt.datetime.strptime(lauf, "%Y%m%d%H").replace(tzinfo=dt.timezone.utc)
    ende = start + dt.timedelta(hours=stunden - 1)
    return {
        **(metadaten or {}), "datei": datei.name, "groesse": datei.stat().st_size,
        "sha256": sha256_datei(datei), "lauf": lauf,
        "lauf_utc": start.isoformat(), "stunden": stunden,
        "gueltig_von_utc": start.isoformat(), "gueltig_bis_utc": ende.isoformat(),
    }


def grib_feld(daten: bytes, lauf: str | None = None, stunde: int | None = None) -> tuple[np.ndarray, float, float]:
    """Entpackt eine GRIB2-Datei (bz2): Werte als Feld [Zeile von Süd][Spalte von West], Südwest-Ecke."""
    nachricht = bz2.decompress(daten)
    with ENTSCHLUESSELN:
        return _entschluesseln(nachricht, lauf, stunde)


def _pruefe_grib_zeit(g, lauf: str, stunde: int) -> None:
    """Prüft Referenzzeit und Gültigkeitszeit; bei statistischen Feldern ist forecastTime der Intervallstart."""
    datum = int(eccodes.codes_get(g, "dataDate"))
    uhr = int(eccodes.codes_get(g, "dataTime"))  # HHMM, nicht Stunde
    start = dt.datetime.strptime(lauf, "%Y%m%d%H").replace(tzinfo=dt.timezone.utc)
    if datum != int(start.strftime("%Y%m%d")) or uhr != start.hour * 100:
        raise ValueError(f"falscher GRIB-Modelllauf: erwartet {lauf}, erhalten {datum}{uhr:04d}")
    gueltig = start + dt.timedelta(hours=stunde)
    vd = int(eccodes.codes_get(g, "validityDate"))
    vu = int(eccodes.codes_get(g, "validityTime"))
    if vd != int(gueltig.strftime("%Y%m%d")) or vu != gueltig.hour * 100:
        raise ValueError(f"falsche GRIB-Gültigkeitszeit: erwartet {gueltig:%Y%m%d%H}, erhalten {vd}{vu:04d}")


def _entschluesseln(nachricht: bytes, lauf: str | None = None,
                    stunde: int | None = None) -> tuple[np.ndarray, float, float]:
    g = eccodes.codes_new_from_message(nachricht)
    try:
        if lauf is not None and stunde is not None:
            _pruefe_grib_zeit(g, lauf, stunde)
        ni = eccodes.codes_get(g, "Ni")
        nj = eccodes.codes_get(g, "Nj")
        lat0 = eccodes.codes_get(g, "latitudeOfFirstGridPointInDegrees")
        lon0 = eccodes.codes_get(g, "longitudeOfFirstGridPointInDegrees")
        nach_norden = eccodes.codes_get(g, "jScansPositively") == 1
        # Fehlende Werte kennzeichnen; der Standard 9999 wäre auch eine echte Höhe der oberen Flächen
        eccodes.codes_set(g, "missingValue", FEHLWERT)
        werte = eccodes.codes_get_values(g).reshape(nj, ni)
    finally:
        eccodes.codes_release(g)
    if lon0 > 180:
        lon0 -= 360
    if not nach_norden:
        werte = werte[::-1]
        lat0 = lat0 - (nj - 1) * WEITE
    return werte, lat0, lon0


def neuester_lauf() -> str:
    """Neuester Lauf, dessen letzte Stunde schon vollständig bereitliegt (z. B. "2026102606")."""
    kandidaten = []
    for hh in range(0, 24, 3):
        try:
            text = laden(f"{QUELLE}/{hh:02d}/clc/", warten_404=0).decode()
        except Exception:
            continue
        for lauf in set(re.findall(r"model-level_(\d{10})_048_65_clc", text)):
            kandidaten.append(lauf)
    if not kandidaten:
        sys.exit("Kein vollständiger ICON-D2-Lauf gefunden")
    return max(kandidaten)


def datei_url(lauf: str, groesse: str, stunde: int, flaeche: int) -> str:
    hh = lauf[8:10]
    art = "time-invariant" if groesse == "hhl" else "model-level"
    return f"{QUELLE}/{hh}/{groesse}/icon-d2_germany_regular-lat-lon_{art}_{lauf}_{stunde:03d}_{flaeche}_{groesse}.grib2.bz2"


def v1_lauf(lauf: str) -> str:
    """„2026103006“ → Ordnername des Laufs im neuen Schema („2026-10-30T06%3A00“)."""
    return f"{lauf[0:4]}-{lauf[4:6]}-{lauf[6:8]}T{lauf[8:10]}%3A00"


def v1_url(param: str, lauf: str, stunde: int, flaeche: int | None) -> str:
    ebene = f"/lvt1/150/lv1/{flaeche}" if flaeche is not None else ""
    return f"{QUELLE_V1}/{param}{ebene}/r/{v1_lauf(lauf)}/s/PT{stunde:03d}H00M.grib2"


def grib_werte(daten: bytes, lauf: str | None = None, stunde: int | None = None) -> np.ndarray:
    """Werte einer GRIB2-Nachricht ohne Gitterangaben (Dreiecksgitter), fehlende als FEHLWERT.

    Bei Schema v1 müssen Modelllauf und Vorhersagestunde zum angeforderten URL passen; so kann ein
    zwischengespeicherter oder falsch gerouteter GRIB-Block keinen gültigen Datei-Lauf verfälschen.
    """
    with ENTSCHLUESSELN:
        g = eccodes.codes_new_from_message(daten)
        try:
            if lauf is not None and stunde is not None:
                _pruefe_grib_zeit(g, lauf, stunde)
            eccodes.codes_set(g, "missingValue", FEHLWERT)
            return eccodes.codes_get_values(g)
        finally:
            eccodes.codes_release(g)


def v1_neuester_lauf() -> str:
    """Neuester Lauf im neuen Schema, dessen Stunde 48 der untersten Fläche schon bereitliegt."""
    text = laden(f"{QUELLE_V1}/CLC/lvt1/150/lv1/65/r/", warten_404=0).decode()
    laeufe = sorted(set(re.findall(r'href="(\d{4})-(\d{2})-(\d{2})T(\d{2})%3A00/"', text)), reverse=True)
    for j, m, t, h in laeufe:
        lauf = f"{j}{m}{t}{h}"
        try:
            liste = laden(f"{QUELLE_V1}/CLC/lvt1/150/lv1/65/r/{v1_lauf(lauf)}/s/", warten_404=0).decode()
        except Exception:
            continue
        if "PT048H00M.grib2" in liste and v1_vollstaendig(lauf):
            return lauf
    sys.exit("Kein vollständiger ICON-D2-Lauf gefunden (neues Schema)")


# Optionalprodukte werden protokolliert, aber sie dürfen den vollständigen 3D-Basislauf nicht blockieren.
# Falls vorhanden, wird später beim Schreiben der jeweiligen Zusatzdatei auf Stundenlücken geprüft.
VOLLSTAENDIG_CLC = (1, 30)
VOLLSTAENDIG_2D = ("CLCH", "TQI", "TQC", "CLCT_MOD", "ASWDIR_S", "ASWDIFD_S", "HZEROCL")


def v1_vollstaendig(lauf: str) -> bool:
    """Ob die Pflichtfelder der Basiswolkendatei komplett sind; optionale DWD-Produkte werden separat gemeldet."""
    def da(weg: str) -> bool:
        return "PT048H00M.grib2" in laden(f"{QUELLE_V1}/{weg}/r/{v1_lauf(lauf)}/s/", warten_404=0).decode()

    for k in VOLLSTAENDIG_CLC:
        try:
            if not da(f"CLC/lvt1/150/lv1/{k}"):
                print(f"Lauf {lauf}: CLC Fläche {k} Stunde 48 fehlt noch", file=sys.stderr)
                return False
        except Exception:  # noqa: BLE001
            print(f"Lauf {lauf}: CLC Fläche {k} noch nicht da", file=sys.stderr)
            return False
    for param in VOLLSTAENDIG_2D:
        try:
            weg = param + v1_pfad(param)
        except Exception as fehler:  # noqa: BLE001
            OPTIONAL_FEHLT.add(param)
            print(f"Lauf {lauf}: optionales DWD-Produkt {param} fehlt ({type(fehler).__name__})", file=sys.stderr)
            continue
        try:
            if not da(weg):
                OPTIONAL_FEHLT.add(param)
                print(f"Lauf {lauf}: optionales DWD-Produkt {param}, Stunde 48 noch nicht da", file=sys.stderr)
        except Exception as fehler:  # noqa: BLE001
            OPTIONAL_FEHLT.add(param)
            print(f"Lauf {lauf}: optionales DWD-Produkt {param} nicht vollständig prüfbar "
                  f"({type(fehler).__name__})", file=sys.stderr)
    return True


def v1_produkt_vorhanden(param: str, lauf: str, wege2d: dict[str, str]) -> bool:
    """Prüft das optionale erste 2D-Produkt und merkt fehlende Produkte für den einmaligen Nachlauf vor."""
    try:
        wege2d[param] = v1_pfad(param)
        liste = laden(f"{QUELLE_V1}/{param}{wege2d[param]}/r/{v1_lauf(lauf)}/s/", warten_404=1).decode()
        da = "PT001H00M.grib2" in liste
        if not da:
            OPTIONAL_FEHLT.add(param)
            print(f"Lauf {lauf}: optionales DWD-Produkt {param}, Stunde 1 noch nicht da", file=sys.stderr)
        return da
    except Exception:  # noqa: BLE001
        wege2d.pop(param, None)
        OPTIONAL_FEHLT.add(param)
        return False


class Dreiecksgitter:
    """Lage der ICON-D2-Zellen eines Laufs (CLAT/CLON) und je Ebene der Index der nächsten Zelle je Knoten."""

    def __init__(self, lauf: str):
        from scipy.spatial import cKDTree
        b = grib_werte(laden(v1_url("CLAT", lauf, 0, None)), lauf, 0)
        l = grib_werte(laden(v1_url("CLON", lauf, 0, None)), lauf, 0)
        # CLAT/CLON in Grad; falls in Radiant geliefert, umrechnen
        if np.nanmax(np.abs(b)) <= math.pi:
            b, l = np.degrees(b), np.degrees(l)
        self.b0 = math.radians(float(np.mean(b)))
        self.baum = cKDTree(self._xy(b, l))
        self.anzahl = len(b)

    def _xy(self, b: np.ndarray, l: np.ndarray) -> np.ndarray:
        return np.column_stack([b * 111.32, l * 111.32 * math.cos(self.b0)])

    def index(self, e: "Ebene") -> np.ndarray:
        """Index der nächsten Zelle je 0,02°-Knoten der Ebene, −1 wenn weiter als NAECHSTE_MAX_KM."""
        b, l = e.knoten()
        d, i = self.baum.query(self._xy(b.ravel(), l.ravel()))
        i = np.where(d <= NAECHSTE_MAX_KM, i, -1)
        return i.reshape(b.shape)


def auf_ebene(werte: np.ndarray, index: np.ndarray) -> np.ndarray:
    """Werte des Dreiecksgitters auf die Knoten einer Ebene (fehlende Zellen als FEHLWERT)."""
    aus = np.where(index >= 0, werte[np.clip(index, 0, None)], FEHLWERT)
    return aus


class Ebene:
    """Ausschnitt des Gitters mit Schritt 1 (0,02°) oder 2 (0,04°), ausgerichtet am globalen Gitter."""

    def __init__(self, grenzen: tuple[float, float, float, float], schritt: int):
        sued, nord, west, ost = grenzen
        self.schritt = schritt
        self.i0 = int(round(sued / WEITE)) // schritt * schritt
        self.j0 = int(round(west / WEITE)) // schritt * schritt
        self.zeilen = (int(round(nord / WEITE)) - self.i0) // schritt + 1
        self.spalten = (int(round(ost / WEITE)) - self.j0) // schritt + 1

    def knoten(self) -> tuple[np.ndarray, np.ndarray]:
        """Breite und Länge (Grad) aller 0,02°-Knoten der Ebene, [Zeile][Spalte] (bei Schritt 2 alle 2 × 2)."""
        s = self.schritt
        b = (self.i0 + np.arange(self.zeilen * s)) * WEITE
        l = (self.j0 + np.arange(self.spalten * s)) * WEITE
        return np.meshgrid(b, l, indexing="ij")

    def ausschneiden(self, feld: np.ndarray, lat0: float, lon0: float, mittel: bool) -> np.ndarray:
        """Ausschnitt aus dem DWD-Feld; bei Schritt 2 Mittel über 2 × 2 Zellen (fehlende Werte als NaN)."""
        di = self.i0 - int(round(lat0 / WEITE))
        dj = self.j0 - int(round(lon0 / WEITE))
        s = self.schritt
        teil = feld[di:di + self.zeilen * s, dj:dj + self.spalten * s].astype(np.float64)
        if teil.shape != (self.zeilen * s, self.spalten * s):
            sys.exit("Gebiet liegt nicht ganz im ICON-D2-Gitter")
        return self.zusammenfassen(teil, mittel)

    def zusammenfassen(self, teil: np.ndarray, mittel: bool) -> np.ndarray:
        """Feld auf den 0,02°-Knoten der Ebene → Zellen der Ebene (bei Schritt 2 Mittel bzw. erster Knoten)."""
        s = self.schritt
        teil = teil.astype(np.float64)
        teil[teil >= FEHLWERT] = np.nan
        if s == 1:
            return teil
        teil = teil.reshape(self.zeilen, s, self.spalten, s)
        return np.nanmean(teil, axis=(1, 3)) if mittel else teil[:, 0, :, 0]


def dicke_kodieren(clch: np.ndarray, clcm: np.ndarray, clcl: np.ndarray, tqi: np.ndarray) -> np.ndarray:
    """Felder einer Ebene (NaN = fehlt; CLC in %, TQI in kg/m²) → u8 [Zeile][Spalte][Feld]."""
    def prozent(w):
        return np.where(np.isnan(w), FEHLT, np.clip(np.round(w / STUFE) * STUFE, 0, 100))
    q = np.where(np.isnan(tqi), FEHLT, np.clip(np.round(10 * np.sqrt(np.clip(tqi, 0, None) * 1000)), 0, 254))
    return np.stack([prozent(clch), prozent(clcm), prozent(clcl), q], axis=-1).astype(np.uint8)


def dicke_schreiben(ziel: Path, lauf_zeit: dt.datetime, ebenen: list["Ebene"], bloecke: list[bytes], stunden: int) -> int:
    """Schreibt die Zusatzdatei MSDICKE1 (Blöcke je Stunde, darin je Ebene); gibt die Größe zurück."""
    kopf = io.BytesIO()
    kopf.write(KENNUNG_DICKE)
    kopf.write(struct.pack("<qiii", int(lauf_zeit.timestamp()), stunden, len(DICKE_FELDER), len(ebenen)))
    for e in ebenen:
        kopf.write(struct.pack("<iiiii", e.i0, e.j0, e.zeilen, e.spalten, e.schritt))
    versatz = kopf.tell() + len(bloecke) * 12
    for b in bloecke:
        kopf.write(struct.pack("<qi", versatz, len(b)))
        versatz += len(b)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    teil = ziel.with_suffix(".part")
    with open(teil, "wb") as f:
        f.write(kopf.getvalue())
        for b in bloecke:
            f.write(b)
    teil.replace(ziel)
    return ziel.stat().st_size


def dicke2_kodieren(name: str, w: np.ndarray) -> np.ndarray:
    """Ein Feld einer Ebene (NaN = fehlt; Einheiten wie ICON: %, kg/m², m, J/kg, W/m²) → u8 nach Kopf von MSDICKE2."""
    w = np.asarray(w, dtype=np.float64)
    with np.errstate(invalid="ignore"):
        if name in ("CLCH", "CLCM", "CLCL", "CLCT_MOD"):
            q = np.clip(np.round(w / STUFE) * STUFE, 0, 100)
        elif name in ("TQI", "TQC"):
            q = np.clip(np.round(10 * np.sqrt(np.clip(w, 0, None) * 1000)), 0, 254)
        elif name in ("HBAS_CON", "HTOP_CON", "HTOP_DC"):
            w = np.where(w > 0, w, np.nan)
            q = np.clip(np.round(w / 100), 0, 254)
        elif name == "CAPE_ML":
            q = np.clip(np.round(3 * np.sqrt(np.clip(w, 0, None))), 0, 254)
        elif name in ("LPI", "LPI_MAX"):
            q = np.clip(np.round(10 * np.sqrt(np.clip(w, 0, None))), 0, 254)
        elif name == "HZEROCL":
            w = np.where(w > 0, w, np.nan)
            q = np.clip(np.round(w / 50), 0, 254)
        elif name in DICKE2_MITTEL:
            q = np.clip(np.round(np.clip(w, 0, None) / 4), 0, 254)
        else:
            raise ValueError(f"unbekanntes Feld {name}")
        return np.where(np.isnan(w), FEHLT, q).astype(np.uint8)


def stundenmittel(jetzt: np.ndarray, vorher: np.ndarray | None, n: int) -> np.ndarray:
    """Mittel der Stunde n aus den Mitteln seit Laufbeginn A_n und A_(n−1): n·A_n − (n−1)·A_(n−1) (FEHLWERT → NaN)."""
    a = np.where(np.asarray(jetzt) >= FEHLWERT, np.nan, jetzt).astype(np.float64)
    if n <= 1:
        return a
    if vorher is None:
        return np.full_like(a, np.nan)
    b = np.where(np.asarray(vorher) >= FEHLWERT, np.nan, vorher).astype(np.float64)
    return n * a - (n - 1) * b


def dicke2_schreiben(ziel: Path, lauf_zeit: dt.datetime, ebenen: list["Ebene"], namen: list[str],
                     bloecke: list[bytes], stunden: int) -> int:
    """Schreibt die Zusatzdatei MSDICKE2 (Feldnamen im Kopf, Blöcke je Stunde und Ebene); gibt die Größe zurück."""
    kopf = io.BytesIO()
    kopf.write(KENNUNG_DICKE2)
    kopf.write(struct.pack("<qiii", int(lauf_zeit.timestamp()), stunden, len(namen), len(ebenen)))
    for n in namen:
        roh = n.encode("ascii")
        if len(roh) > 12:
            raise ValueError(f"Feldname zu lang: {n}")
        kopf.write(roh.ljust(12, b"\0"))
    for e in ebenen:
        kopf.write(struct.pack("<iiiii", e.i0, e.j0, e.zeilen, e.spalten, e.schritt))
    versatz = kopf.tell() + len(bloecke) * 12
    for b in bloecke:
        kopf.write(struct.pack("<qi", versatz, len(b)))
        versatz += len(b)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    teil = ziel.with_suffix(".part")
    with open(teil, "wb") as f:
        f.write(kopf.getvalue())
        for b in bloecke:
            f.write(b)
    teil.replace(ziel)
    return ziel.stat().st_size


def _werte(f):
    """Werte eines geladenen Felds (v1: Feld, alt: (Feld, Breite, Länge))."""
    return f[0] if isinstance(f, tuple) else f


def _mit_werten(f, w):
    return (w, f[1], f[2]) if isinstance(f, tuple) else w


def dicke_aufbereiten(ziel1: Path | None, ziel2: Path | None, lauf_zeit: dt.datetime, ebenen: list["Ebene"],
                      stunden: list[int], ausschnitt, feld2d, vorhanden, pool) -> tuple[dict | None, dict | None]:
    """Schreibt MSDICKE1 und/oder MSDICKE2 in einem Durchgang (jedes 2D-Feld wird nur einmal geladen).

    MSDICKE1 bricht wie bisher ab, wenn eines seiner vier Felder fehlt. Für MSDICKE2 prüft [vorhanden] vorab je Feld,
    ob es der DWD anbietet (Name oder None); fehlende Felder fallen weg, einzelne fehlende Stunden werden 255.
    Fehler in einer Datei lassen die andere unberührt. Gibt die Einträge für wolken.json zurück.
    """
    namen2: list[str] = []
    if ziel2:
        # Vorab je Feld nachsehen (parallel, damit ein langsames Verzeichnis nicht je Feld wartet)
        da = dict(zip([q for k in DICKE2_FELDER for q in k], pool.map(vorhanden, [q for k in DICKE2_FELDER for q in k])))
        for kandidaten in DICKE2_FELDER:
            name = next((q for q in kandidaten if da[q]), None)
            if name:
                namen2.append(name)
            else:
                print(f"Dicke2: Feld {'/'.join(kandidaten)} beim DWD nicht gefunden, weggelassen", flush=True)
        if not namen2:
            print("Dicke2: keine Felder gefunden, übersprungen", flush=True)
    ok1, ok2 = ziel1 is not None, bool(namen2)
    liste = list(dict.fromkeys((list(DICKE_FELDER) if ok1 else []) + namen2))
    b1: list[bytes] = []
    b2: list[bytes] = []
    vorher: dict[str, object] = {}
    fehlend: dict[str, int] = {}
    pruefung: dict[str, list[str]] = {q: [] for q in DICKE2_MITTEL}

    def lade(q: str, t: int):
        if q in DICKE2_MITTEL and t == 0:
            return None  # Mittel seit Laufbeginn zur Stunde 0: keine Stunde davor
        try:
            # Fehlende Datei abwarten (der DWD lädt nicht der Reihe nach hoch): die vier Felder von MSDICKE1 wie bisher
            # bis 10 min, die neuen bis 3 min; ein Feld, das schon einmal fehlte, kaum noch
            return feld2d(q, t, 1 if fehlend.get(q) else (10 if q in DICKE_FELDER else 3))
        except Exception:  # noqa: BLE001
            fehlend[q] = fehlend.get(q, 0) + 1
            return None

    # Vorauslesen: Die nächsten Stunden laden schon, während die aktuelle verarbeitet wird (die Stunden bleiben der
    # Reihe nach, weil die Strahlung als Differenz zur Vorstunde gerechnet wird). VORLAUF begrenzt den Speicher.
    vorlauf = 4
    unterwegs: dict[int, dict] = {}

    def anstossen(t: int):
        unterwegs[t] = {q: pool.submit(lade, q, t) for q in liste}

    for t in stunden[:vorlauf]:
        anstossen(t)
    for i, t in enumerate(stunden):
        if i + vorlauf < len(stunden):
            anstossen(stunden[i + vorlauf])
        roh = {q: f.result() for q, f in unterwegs.pop(t).items()}
        if ok1:
            try:
                if any(roh[q] is None for q in DICKE_FELDER):
                    raise ValueError(f"Feld fehlt zur Stunde {t}: {[q for q in DICKE_FELDER if roh[q] is None]}")
                for n, e in enumerate(ebenen):
                    w = [ausschnitt(roh[q], n, e, True) for q in DICKE_FELDER]
                    b1.append(zlib.compress(dicke_kodieren(*w).tobytes(), 9))
            except Exception as fehler:  # noqa: BLE001
                print(f"Zusatzdatei Dicke übersprungen: {fehler}", flush=True)
                ok1, b1 = False, []
        if ok2:
            try:
                felder = {}
                for q in namen2:
                    f = roh.get(q)
                    if q in DICKE2_MITTEL:
                        neu = None
                        if f is not None:
                            m = stundenmittel(_werte(f), None if vorher.get(q) is None else _werte(vorher[q]), t)
                            neu = _mit_werten(f, m)
                            pruefung[q].append(f"{t}:{np.nanmax(m):.0f}/{np.nanmin(m):.0f}" if np.isfinite(m).any() else f"{t}:-")
                        vorher[q] = f
                        f = neu
                    elif q == "CLCT_MOD" and f is not None:
                        w = np.where(np.asarray(_werte(f)) >= FEHLWERT, np.nan, _werte(f))
                        if np.isfinite(w).any() and np.nanmax(w) <= 1.0 + 1e-6:
                            f = _mit_werten(f, w * 100)  # als Anteil geliefert
                    felder[q] = f
                for n, e in enumerate(ebenen):
                    teile = [dicke2_kodieren(q, np.full((e.zeilen, e.spalten), np.nan) if felder[q] is None
                                             else ausschnitt(felder[q], n, e, True)) for q in namen2]
                    b2.append(zlib.compress(np.stack(teile, axis=0).tobytes(), 9))
            except Exception as fehler:  # noqa: BLE001
                print(f"Zusatzdatei Dicke2 übersprungen: {fehler}", flush=True)
                ok2, b2 = False, []
        if not ok1 and not ok2:
            break

    if fehlend:
        print(f"Dicke: fehlende Felder (Stunden) {fehlend}", flush=True)
    for q, z in pruefung.items():
        if z:
            # Prüfung der Rückrechnung (Recherche A70): Stundenmittel max/min je Stunde in W/m²; deutlich negative
            # Werte oder Nachtstunden über 0 hießen, dass ICON kein Mittel seit Laufbeginn liefert
            print(f"Dicke2: {q} Stundenmittel max/min W/m² je Stunde: {' '.join(z)}", flush=True)
    eintrag1 = eintrag2 = None
    if ok1:
        g = dicke_schreiben(ziel1, lauf_zeit, ebenen, b1, len(stunden))
        eintrag1 = {"datei": ziel1.name, "groesse": g, "sha256": sha256_datei(ziel1)}
        print(f"{ziel1}: {g / 1e6:.2f} MB", flush=True)
    if ok2:
        try:
            g = dicke2_schreiben(ziel2, lauf_zeit, ebenen, namen2, b2, len(stunden))
            eintrag2 = {"datei": ziel2.name, "groesse": g, "sha256": sha256_datei(ziel2),
                        "felder": namen2, "fehlende_stunden": fehlend.copy()}
            print(f"{ziel2}: {g / 1e6:.2f} MB, Felder {', '.join(namen2)}", flush=True)
        except Exception as fehler:  # noqa: BLE001
            print(f"Zusatzdatei Dicke2 übersprungen: {fehler}", flush=True)
    return eintrag1, eintrag2


def v1_pfad(param: str) -> str:
    """Ebenenpfad eines 2D-Felds im Schema v1, aus dem Verzeichnis gelesen: "" (ohne Ebene, wie CLCH) oder z. B.
    "/lvt1/1/lv1/0". Fehlt das Feld, Ausnahme."""
    pfad = ""
    for _ in range(6):
        text = laden(f"{QUELLE_V1}/{param}{pfad}/", warten_404=0).decode()
        namen = [n for n in re.findall(r'href="([^"/?]+)/"', text) if n not in (".", "..")]
        if "r" in namen:
            return pfad
        if not namen:
            break
        pfad += "/" + namen[0]
    raise ValueError(f"{param}: kein Lauf-Verzeichnis gefunden")


def magnus_feuchte(t_k: np.ndarray, td_k: np.ndarray) -> np.ndarray:
    """Relative Feuchte in % aus Temperatur und Taupunkt (K), Magnus über Wasser (a = 17,62, b = 243,12 °C)."""
    t, td = t_k - 273.15, td_k - 273.15
    return 100 * np.exp(17.62 * td / (243.12 + td) - 17.62 * t / (243.12 + t))


def boden_kodieren(t_k: np.ndarray, rh: np.ndarray, u: np.ndarray, v: np.ndarray, vmax: np.ndarray) -> np.ndarray:
    """Felder einer Ebene (NaN = fehlt; T in K, RH in %, Wind in m/s) → u8 [Feld][Zeile][Spalte]."""
    def code(w, q):
        return np.where(np.isnan(w), FEHLT, np.clip(np.round(q), 0, 254))
    with np.errstate(invalid="ignore"):
        felder = [
            code(t_k, 2 * (t_k - 273.15 + 50)),
            code(rh, np.clip(rh, 0, 100)),
            code(u, 4 * u + 127),
            code(v, 4 * v + 127),
            code(vmax, 2 * np.clip(vmax, 0, None)),
        ]
    return np.stack(felder, axis=0).astype(np.uint8)


def boden_hoehe_kodieren(h: np.ndarray) -> bytes:
    """Geländehöhe des Modells (m, NaN = fehlt) → i16 little endian [Zeile][Spalte]."""
    return np.where(np.isnan(h), HOEHE_FEHLT, np.clip(np.round(h), -1000, 9000)).astype("<i2").tobytes()


def boden_schreiben(ziel: Path, lauf_zeit: dt.datetime, ebenen: list["Ebene"], hoehen: list[bytes],
                    bloecke: list[bytes], stunden: int) -> int:
    """Schreibt die Zusatzdatei MSBODEN1 (Höhenblöcke je Ebene, dann Blöcke je Stunde und Ebene); gibt die Größe zurück."""
    kopf = io.BytesIO()
    kopf.write(KENNUNG_BODEN)
    kopf.write(struct.pack("<qiii", int(lauf_zeit.timestamp()), stunden, len(BODEN_FELDER), len(ebenen)))
    for e in ebenen:
        kopf.write(struct.pack("<iiiii", e.i0, e.j0, e.zeilen, e.spalten, e.schritt))
    alle = hoehen + bloecke
    versatz = kopf.tell() + len(alle) * 12
    for b in alle:
        kopf.write(struct.pack("<qi", versatz, len(b)))
        versatz += len(b)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    teil = ziel.with_suffix(".part")
    with open(teil, "wb") as f:
        f.write(kopf.getvalue())
        for b in alle:
            f.write(b)
    teil.replace(ziel)
    return ziel.stat().st_size


def kacheln() -> list["Ebene"]:
    """Feine Kacheln um jedes Gesamtgebiet, dann grobe Kacheln bis 200 km, soweit nicht ganz fein."""
    gesamt = json.loads(GEBIETE.read_text(encoding="utf-8"))["gesamt"]
    gesamt = gesamt if isinstance(gesamt, list) else [gesamt]

    def rechtecke(rand: float, kante: int) -> set[tuple[int, int]]:
        r = set()
        for g in gesamt:
            for b in range(math.floor((g["sued"] - rand) / kante) * kante, math.ceil(g["nord"] + rand), kante):
                for l in range(math.floor((g["west"] - rand) / kante) * kante, math.ceil(g["ost"] + rand), kante):
                    r.add((b, l))
        return r

    fein = sorted(rechtecke(RAND_FEIN, 1))
    grob = sorted(k for k in rechtecke(RAND_GROB, 2)
                  if not all((k[0] + db, k[1] + dl) in fein for db in (0, 1) for dl in (0, 1)))
    # Grenzen so, dass benachbarte Kacheln lückenlos und ohne Überlappung aneinanderstoßen
    return ([Ebene((b, b + 1 - WEITE, l, l + 1 - WEITE), 1) for b, l in fein]
            + [Ebene((b, b + 2 - 2 * WEITE, l, l + 2 - 2 * WEITE), 2) for b, l in grob])


def boden_aufbereiten(ziel: Path, lauf_zeit: dt.datetime, ebenen: list["Ebene"], stunden: list[int], hhl: dict,
                      ausschnitt, boden_feld, pool) -> dict:
    """Schreibt MSBODEN1 für die feinen Kacheln; gibt den Eintrag für wolken.json zurück.

    Ein einzelnes fehlendes Feld (z. B. VMAX_10M zur Stunde 0) wird als „fehlt“ gespeichert; fehlt RELHUM_2M,
    kommt die Feuchte aus TD_2M. Fehlt T_2M in mehr als der Hälfte der Stunden, bricht die Zusatzdatei ab.
    """
    fein = [(n, e) for n, e in enumerate(ebenen) if e.schritt == 1]
    if not fein:
        raise ValueError("keine feinen Kacheln")
    hoehen = [zlib.compress(boden_hoehe_kodieren(ausschnitt(hhl[66], n, e, True)), 9) for n, e in fein]
    ohne_t = 0
    fehlend: dict[str, int] = {}

    geschafft: set[str] = set()

    def holen(param: str, t: int):
        # Ein Feld, das dreimal und nie zuvor fehlte, gibt es auf dem Server nicht: nicht weiter warten
        if param not in geschafft and fehlend.get(param, 0) >= 3:
            fehlend[param] += 1
            return None
        try:
            w = boden_feld(param, t)
            geschafft.add(param)
            return w
        except Exception:  # noqa: BLE001
            fehlend[param] = fehlend.get(param, 0) + 1
            return None

    bloecke = []
    for t in stunden:
        felder = dict(zip(BODEN_FELDER, pool.map(lambda q: holen(q, t), BODEN_FELDER)))
        if felder["RELHUM_2M"] is None and felder["T_2M"] is not None:
            felder["TD_2M"] = holen("TD_2M", t)
        if felder["T_2M"] is None:
            ohne_t += 1
            if ohne_t > len(stunden) // 2:
                raise ValueError(f"T_2M fehlt in {ohne_t} Stunden")
        for n, e in fein:
            def teil(q):
                f = felder.get(q)
                return np.full((e.zeilen, e.spalten), np.nan) if f is None else ausschnitt(f, n, e, True)
            rh = teil("RELHUM_2M")
            if felder["RELHUM_2M"] is None and felder.get("TD_2M") is not None:
                rh = magnus_feuchte(teil("T_2M"), teil("TD_2M"))
            bloecke.append(zlib.compress(boden_kodieren(teil("T_2M"), rh, teil("U_10M"), teil("V_10M"), teil("VMAX_10M")).tobytes(), 9))
    groesse = boden_schreiben(ziel, lauf_zeit, [e for _, e in fein], hoehen, bloecke, len(stunden))
    if fehlend:
        print(f"Bodenwetter: fehlende Felder (Stunden) {fehlend}", flush=True)
    print(f"{ziel}: {groesse / 1e6:.2f} MB, {len(fein)} Kacheln", flush=True)
    return {"datei": ziel.name, "groesse": groesse, "sha256": sha256_datei(ziel),
            "fehlende_stunden": fehlend.copy()}


def felder_pruefen(lauf: str) -> None:
    """Listet für den Workflow, welche Felder von MSDICKE2 der DWD im Schema v1 anbietet (Weg, Stunde 1 und 48 da?),
    und alle Parameter des Verzeichnisses, deren Name nach Wolken, Strahlung oder Konvektion klingt."""
    try:
        text = laden(f"{QUELLE_V1}/", warten_404=0).decode()
        alle = sorted(set(n for n in re.findall(r'href="([^"/?]+)/"', text) if n not in (".", "..")))
        muster = re.compile(r"^(CL|TQ|H(BAS|TOP|ZERO)|CAPE|CIN|LPI|ASW|ASOB|SOB|DURSUN|SYN|WW|TOT_PREC|SNOW|RAIN)")
        print(f"DWD v1: {len(alle)} Parameter; davon passend: {' '.join(n for n in alle if muster.match(n))}", flush=True)
    except Exception as fehler:  # noqa: BLE001
        print(f"DWD v1: Verzeichnis nicht lesbar: {fehler}", flush=True)
    for kandidaten in DICKE2_FELDER:
        for q in kandidaten:
            try:
                weg = v1_pfad(q)
                liste = laden(f"{QUELLE_V1}/{q}{weg}/r/{v1_lauf(lauf)}/s/", warten_404=0).decode()
                stunden = sorted(set(int(h) for h in re.findall(r"PT(\d{3})H00M\.grib2", liste)))
                print(f"  {q:10s} Weg '{weg}', {len(stunden)} Stunden"
                      f"{f' ({stunden[0]}…{stunden[-1]})' if stunden else ''}", flush=True)
            except Exception as fehler:  # noqa: BLE001
                print(f"  {q:10s} fehlt ({fehler})", flush=True)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--ziel", type=Path)
    p.add_argument("--nur-lauf", action="store_true", help="nur den neuesten vollständigen Lauf ausgeben")
    p.add_argument("--json", type=Path, help="zusätzlich eine Beschreibung (Lauf, Größe, SHA-256) schreiben")
    p.add_argument("--lauf", help="z. B. 2026102606; ohne Angabe der neueste vollständige Lauf")
    p.add_argument("--stunden", type=int, default=48, help="letzte Vorhersagestunde (ICON-D2: bis 48)")
    p.add_argument("--parallel", type=int, default=16)
    p.add_argument("--quelle", choices=("v1", "alt"), default="v1", help="URL-Schema des DWD (alt endet nach dem 30.11.2026)")
    p.add_argument("--dicke", type=Path, help="zusätzlich die Datei MSDICKE1 (CLCH, CLCM, CLCL, TQI) schreiben")
    p.add_argument("--dicke2", type=Path, help="zusätzlich die Datei MSDICKE2 (Meilenstein 144a, Felder im Kopf) schreiben")
    p.add_argument("--felder-pruefen", action="store_true",
                   help="nur nachsehen, welche 2D-Felder der Datei MSDICKE2 der DWD für den Lauf anbietet (Schema v1)")
    p.add_argument("--boden", type=Path, help="zusätzlich die Datei MSBODEN1 (T_2M, RELHUM_2M, U/V_10M, VMAX_10M) schreiben")
    a = p.parse_args()

    beginn = time.monotonic()
    v1 = a.quelle == "v1"
    lauf = a.lauf or (v1_neuester_lauf() if v1 else neuester_lauf())
    if a.nur_lauf:
        print(lauf)
        return
    if a.felder_pruefen:
        felder_pruefen(lauf)
        return
    if a.ziel is None:
        p.error("--ziel fehlt")
    print(f"Lauf {lauf} (Quelle {a.quelle})", flush=True)
    ebenen = kacheln()
    print(f"{len(ebenen)} Kacheln", flush=True)
    pool = ThreadPoolExecutor(a.parallel)

    wege2d: dict[str, str] = {}
    if v1:
        gitter = Dreiecksgitter(lauf)
        indizes = [gitter.index(e) for e in ebenen]
        fehlend = sum(int((i < 0).sum()) for i in indizes)
        print(f"Dreiecksgitter: {gitter.anzahl} Zellen, {fehlend} Knoten außerhalb", flush=True)

        def feld(param: str, t: int, k: int):
            return grib_werte(laden(v1_url(param, lauf, t, k)), lauf, t)

        def ausschnitt(f, n: int, e: Ebene, mittel: bool) -> np.ndarray:
            return e.zusammenfassen(auf_ebene(f, indizes[n]), mittel)

        def feld2d(param: str, t: int, warten: int = 10):
            # 2D-Felder im neuen Schema ohne Ebenenangabe (wie CLAT/CLON, für CLCH … TQI bewährt); für die Felder von
            # MSDICKE2 gilt der Weg aus dem Verzeichnis (v1_pfad), falls dort einer gefunden wurde
            weg = wege2d.get(param, "")
            return grib_werte(laden(f"{QUELLE_V1}/{param}{weg}/r/{v1_lauf(lauf)}/s/PT{t:03d}H00M.grib2",
                                    warten_404=warten), lauf, t)

        def vorhanden(param: str) -> bool:
            return v1_produkt_vorhanden(param, lauf, wege2d)
    else:
        def feld(param: str, t: int, k: int):
            return grib_feld(laden(datei_url(lauf, param.lower(), t, k)), lauf, t)

        def ausschnitt(f, n: int, e: Ebene, mittel: bool) -> np.ndarray:
            return e.ausschneiden(f[0], f[1], f[2], mittel)

        def feld2d(param: str, t: int, warten: int = 10):
            p2 = param.lower()
            return grib_feld(laden(f"{QUELLE}/{lauf[8:10]}/{p2}/icon-d2_germany_regular-lat-lon_single-level_"
                                   f"{lauf}_{t:03d}_2d_{p2}.grib2.bz2", warten_404=warten), lauf, t)

        def vorhanden(param: str) -> bool:
            try:
                feld2d(param, 1, 0)
                return True
            except Exception:  # noqa: BLE001
                return False

    # Bodenwetter (Meilenstein 83): 2D-Felder in fester Höhe über Grund. Im Schema v1 ist der Pfad nicht gegen den
    # Server geprüft; versucht wird ohne Ebene (wie CLAT, CLON, CLCH) und mit „Höhe über Grund“ (lvt1 103).
    boden_weg: dict[str, int] = {}

    def boden_feld(param: str, t: int):
        if not v1:
            return feld2d(param, t)
        wege = [None, f"/lvt1/103/lv1/{BODEN_HOEHE[param]}"]
        if param in boden_weg:
            wege.insert(0, wege.pop(boden_weg[param]))
        fehler = None
        for ebene in wege:
            url = (v1_url(param, lauf, t, None) if ebene is None
                   else f"{QUELLE_V1}/{param}{ebene}/r/{v1_lauf(lauf)}/s/PT{t:03d}H00M.grib2")
            try:
                w = grib_werte(laden(url, warten_404=1), lauf, t)
                boden_weg.setdefault(param, 0 if ebene is None else 1)
                return w
            except Exception as f:  # noqa: BLE001
                fehler = f
        raise fehler

    # Höhen der 66 Halbflächen (feste Modellgeometrie); Flächenmitte = Mittel zweier Halbflächen
    hhl = dict(zip(range(1, 67), pool.map(lambda k: feld("HHL", 0, k), range(1, 67))))
    alle_flaechen = []
    for k in range(65, 0, -1):  # von unten nach oben
        mitte = [(ausschnitt(hhl[k], n, e, True) + ausschnitt(hhl[k + 1], n, e, True)) / 2 for n, e in enumerate(ebenen)]
        # Fehlen die Höhen (oberste Flächen) oder liegt die Fläche überall über der Wolkenobergrenze: fertig
        if any(np.isnan(m).all() for m in mitte) or min(np.nanmin(m) for m in mitte) > OBERGRENZE:
            break
        alle_flaechen.append((k, mitte))
    flaechen = [k for k, _ in alle_flaechen]
    print(f"{len(flaechen)} Flächen (Modellfläche {flaechen[0]} … {flaechen[-1]})")
    hoehenbloecke = []
    for n, e in enumerate(ebenen):
        h = np.stack([m[n] for _, m in alle_flaechen], axis=-1)  # [Zeile][Spalte][Fläche]
        h = np.nan_to_num(h, nan=-1).round().astype(np.int32)
        abstaende = np.diff(h, axis=2, prepend=0).astype("<i2")
        hoehenbloecke.append(zlib.compress(abstaende.tobytes(), 9))

    stunden = list(range(0, a.stunden + 1))

    def stunde_laden(t: int) -> list[bytes]:
        felder = list(pool_innen.map(lambda k: feld("CLC", t, k), flaechen))
        bloecke = []
        for n, e in enumerate(ebenen):
            w = np.stack([ausschnitt(f, n, e, True) for f in felder], axis=-1)
            u8 = np.where(np.isnan(w), FEHLT, np.clip(np.round(w / STUFE) * STUFE, 0, 100)).astype(np.uint8)
            bloecke.append(zlib.compress(u8.tobytes(), 9))
        print(f"  Lauf {lauf} · Feld CLC · Vorhersagestunde {t:02d} · {len(felder)} Flächen · "
              f"Dauer {time.monotonic() - stundenbeginn:.1f} s", flush=True)
        return bloecke

    pool_innen = pool
    wolkenbloecke = []
    for t in stunden:
        stundenbeginn = time.monotonic()
        wolkenbloecke.extend(stunde_laden(t))

    # Datei schreiben: Kopf, Inhaltsverzeichnis, Blöcke
    lauf_zeit = dt.datetime.strptime(lauf, "%Y%m%d%H").replace(tzinfo=dt.timezone.utc)
    kopf = io.BytesIO()
    kopf.write(KENNUNG)
    kopf.write(struct.pack("<qiii", int(lauf_zeit.timestamp()), len(stunden), len(flaechen), len(ebenen)))
    for e in ebenen:
        kopf.write(struct.pack("<iiiii", e.i0, e.j0, e.zeilen, e.spalten, e.schritt))
    bloecke = hoehenbloecke + wolkenbloecke
    versatz = kopf.tell() + len(bloecke) * 12
    for b in bloecke:
        kopf.write(struct.pack("<qi", versatz, len(b)))
        versatz += len(b)
    a.ziel.parent.mkdir(parents=True, exist_ok=True)
    teil = a.ziel.with_suffix(".part")
    with open(teil, "wb") as f:
        f.write(kopf.getvalue())
        for b in bloecke:
            f.write(b)
    teil.replace(a.ziel)
    groesse = a.ziel.stat().st_size

    # Zusatzdateien Dicke (MSDICKE1) und Dicke2 (MSDICKE2, Meilenstein 144a): Fehler dort lassen die Wolkendatei unberührt
    # (die App fällt ohne sie zurück)
    dicke = dicke2 = None
    if a.dicke or a.dicke2:
        try:
            dicke, dicke2 = dicke_aufbereiten(a.dicke, a.dicke2, lauf_zeit, ebenen, stunden, ausschnitt, feld2d,
                                              vorhanden, pool)
        except Exception as fehler:  # noqa: BLE001
            print(f"Zusatzdateien Dicke übersprungen: {fehler}", flush=True)

    # Zusatzdatei Bodenwetter (Meilenstein 83): eigener try-Block, Fehler lassen Wolken und Dicke unberührt
    boden = None
    if a.boden:
        try:
            boden = boden_aufbereiten(a.boden, lauf_zeit, ebenen, stunden, hhl, ausschnitt, boden_feld, pool)
        except Exception as fehler:  # noqa: BLE001
            print(f"Zusatzdatei Bodenwetter übersprungen: {fehler}", flush=True)

    if a.json:
        beschreibung = {
            "schema": 1,
            "vollstaendig": True,
            # Eine einzelne Nachprüfung nach einem 404 kann eine später eingetroffene Ergänzung aufnehmen;
            # der Workflow setzt dafür beim Folgeaufruf ein Flag, das jede weitere Wiederholung verhindert.
            "nachpruefen": WARTEZEIT["dateien"] > 0 or bool(OPTIONAL_FEHLT),
            "fehlende_optionale_produkte": sorted(OPTIONAL_FEHLT),
            **manifest_eintrag(a.ziel, lauf, len(stunden)),
        }
        if dicke:
            beschreibung["dicke"] = manifest_eintrag(a.dicke, lauf, len(stunden), dicke)
        if dicke2:
            beschreibung["dicke2"] = manifest_eintrag(a.dicke2, lauf, len(stunden), dicke2)
        if boden:
            beschreibung["boden"] = manifest_eintrag(a.boden, lauf, len(stunden), boden)
        a.json.parent.mkdir(parents=True, exist_ok=True)
        json_teil = a.json.with_suffix(a.json.suffix + ".part")
        json_teil.write_text(json.dumps(beschreibung, indent=2), encoding="utf-8")
        json_teil.replace(a.json)
    je_stunde = sum(len(b) for b in wolkenbloecke) / len(stunden)
    print(f"{a.ziel}: {groesse / 1e6:.1f} MB, je Stunde {je_stunde / 1e3:.0f} kB, Höhen "
          f"{sum(len(b) for b in hoehenbloecke) / 1e6:.1f} MB, {time.monotonic() - beginn:.0f} s")
    print(f"Wartezeit auf fehlende DWD-Dateien: {WARTEZEIT['minuten']} min bei {WARTEZEIT['dateien']} Dateien, "
          f"{WARTEZEIT['wiederholungen']} Wiederholungen nach Fehlern", flush=True)


if __name__ == "__main__":
    main()
