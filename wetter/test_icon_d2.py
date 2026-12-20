"""Tests für die Zusatzdatei MSDICKE2 (Meilenstein 144a, mathe.md 26.7, Testfall 194).

Aufruf: python -m pytest tools/wetter/test_icon_d2.py  (oder python tools/wetter/test_icon_d2.py; braucht nur numpy)
"""

import datetime as dt
import io
import struct
import subprocess
import sys
import tempfile
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
import urllib.error
from contextlib import redirect_stdout

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import icon_d2 as m  # noqa: E402
import slotten  # noqa: E402


def test_stundenmittel():
    # Echte Stundenmittel 400, 600, 0 W/m² → Mittel seit Laufbeginn 400, 500, 333,3
    a = {1: 400.0, 2: 500.0, 3: 1000.0 / 3}
    assert m.stundenmittel(np.array([a[1]]), None, 1)[0] == 400
    assert abs(m.stundenmittel(np.array([a[2]]), np.array([a[1]]), 2)[0] - 600) < 1e-9
    assert abs(m.stundenmittel(np.array([a[3]]), np.array([a[2]]), 3)[0]) < 1e-9
    assert np.isnan(m.stundenmittel(np.array([a[2]]), None, 2)[0])  # Stunde davor fehlt
    assert np.isnan(m.stundenmittel(np.array([m.FEHLWERT]), np.array([a[1]]), 2)[0])


def test_kodieren():
    k = lambda name, w: int(m.dicke2_kodieren(name, np.array([w]))[0])  # noqa: E731
    assert k("CLCT_MOD", 80.0) == 80
    assert k("TQC", 0.05041) == 71
    assert k("HBAS_CON", 1234.0) == 12
    assert k("HBAS_CON", 0.0) == 255  # keine Konvektion
    assert k("CAPE_ML", 500.0) == 67
    assert k("LPI_MAX", 4.0) == 20
    assert k("HZEROCL", 2210.0) == 44
    assert k("ASWDIR_S", 400.0) == 100
    assert k("ASWDIR_S", 5000.0) == 254
    assert k("TQC", float("nan")) == 255


def test_datei():
    e = m.Ebene((47.70, 47.72, 12.00, 12.04), 1)
    stundenwerte = {1: 400.0, 2: 600.0, 3: 0.0}

    def feld2d(q, t, warten=10):
        if q in m.DICKE2_MITTEL:
            return np.full(6, sum(stundenwerte[k] for k in range(1, t + 1)) / t)
        if q == "TQC" and t == 2:
            raise IOError("404")
        return np.full(6, {"CLCH": 62.0, "CLCM": 10.0, "CLCL": 0.0, "TQI": 0.02, "TQC": 0.05, "CLCT_MOD": 0.8,
                           "HBAS_CON": 1234.0, "HTOP_CON": -1.0, "CAPE_ML": 500.0, "LPI_MAX": 4.0,
                           "HZEROCL": 2210.0}[q])

    with tempfile.TemporaryDirectory() as ordner:
        d1, d2 = m.dicke_aufbereiten(Path(ordner) / "d1.bin", Path(ordner) / "d2.bin",
                                     dt.datetime(2026, 12, 9, 12, tzinfo=dt.timezone.utc), [e], [0, 1, 2, 3],
                                     lambda f, n, e, mittel: np.asarray(f, float).reshape(2, 3), feld2d,
                                     lambda q: q not in ("LPI", "HTOP_DC"), ThreadPoolExecutor(4))
        assert d1 and d2
        assert "HTOP_DC" not in d2["felder"] and "LPI_MAX" in d2["felder"]
        assert d2["fehlende_stunden"] == {"TQC": 1}
        b = (Path(ordner) / "d2.bin").read_bytes()
    assert b[:8] == b"MSDICKE2"
    f = struct.unpack_from("<i", b, 20)[0]
    namen = [b[28 + 12 * i:40 + 12 * i].rstrip(b"\0").decode() for i in range(f)]
    assert namen == d2["felder"]
    o = 28 + 12 * f + 20
    werte = []
    for t in range(4):
        v, n = struct.unpack_from("<qi", b, o + 12 * t)
        u = np.frombuffer(zlib.decompress(b[v:v + n]), np.uint8).reshape(f, 2, 3)
        werte.append(dict(zip(namen, u[:, 0, 0].tolist())))
    assert [w["ASWDIR_S"] for w in werte] == [255, 100, 150, 0]
    assert [w["ASWDIFD_S"] for w in werte] == [255, 100, 150, 0]
    assert werte[2]["TQC"] == 255 and werte[1]["TQC"] == 71
    assert werte[0]["CLCT_MOD"] == 80 and werte[0]["HTOP_CON"] == 255


def test_vollstaendig():
    # Lauf ist erst vollständig, wenn Stunde 48 in allen geprüften Verzeichnissen liegt; fehlende Felder zählen nicht
    alt_laden, alt_pfad = m.laden, m.v1_pfad
    fehlt = set()

    def laden(url, versuche=4, warten_404=10):
        for weg in fehlt:
            if f"/{weg}/r/" in url:
                return b'<a href="PT047H00M.grib2">'
        return b'<a href="PT048H00M.grib2">'

    def v1_pfad(param):
        if param == "HZEROCL":
            raise ValueError("fehlt")
        return ""

    m.laden, m.v1_pfad = laden, v1_pfad
    m.OPTIONAL_FEHLT.clear()
    try:
        assert m.v1_vollstaendig("2026121909")
        assert "HZEROCL" in m.OPTIONAL_FEHLT  # fehlendes Produkt wird protokolliert, stoppt Basis aber nicht
        fehlt.add("ASWDIR_S")
        assert m.v1_vollstaendig("2026121909")  # spätes optionales Feld hält den Basislauf nicht auf
        fehlt.clear()
        fehlt.add("CLC/lvt1/150/lv1/1")
        assert not m.v1_vollstaendig("2026121909")
    finally:
        m.laden, m.v1_pfad = alt_laden, alt_pfad


def test_fehlendes_optionalprodukt_bei_stunde_1_markiert_nachpruefung():
    alt_laden, alt_pfad = m.laden, m.v1_pfad
    m.laden = lambda *args, **kwargs: b'<a href="PT002H00M.grib2">'
    m.v1_pfad = lambda _param: ""
    m.OPTIONAL_FEHLT.clear()
    try:
        assert not m.v1_produkt_vorhanden("ASWDIR_S", "2026122000", {})
        assert "ASWDIR_S" in m.OPTIONAL_FEHLT
    finally:
        m.laden, m.v1_pfad = alt_laden, alt_pfad


def test_laden_timeout_begrenzt_und_abgeschnittene_datei_wird_wiederholt():
    class Antwort:
        headers = {"Content-Length": "4"}
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def read(self): return b"good"

    rufe = []
    def urlopen(url, timeout):
        rufe.append(timeout)
        if len(rufe) == 1:
            return type("Abgeschnitten", (), {"headers": {"Content-Length": "5"}, "__enter__": lambda s: s,
                         "__exit__": lambda s, *a: False, "read": lambda s: b"bad"})()
        return Antwort()

    output = io.StringIO()
    with patch.object(m.urllib.request, "urlopen", side_effect=urlopen), patch.object(m.time, "sleep"), \
            redirect_stdout(output):
        assert m.laden("https://dwd.invalid/CLC/PT048H00M.grib2", versuche=2, warten_404=0, timeout=7) == b"good"
    assert rufe == [7, 7]
    assert output.getvalue() == ""  # stdout von --nur-lauf bleibt eine einzige Laufkennung

    with patch.object(m.urllib.request, "urlopen", side_effect=TimeoutError("timeout")) as request, \
            patch.object(m.time, "sleep"):
        try:
            m.laden("https://dwd.invalid/TQI/PT048H00M.grib2", versuche=3, warten_404=0, timeout=9)
            assert False, "Timeout muss nach begrenzten Versuchen fehlschlagen"
        except TimeoutError:
            pass
    assert request.call_count == 3

    fehler404 = urllib.error.HTTPError("https://dwd.invalid/HZEROCL", 404, "Not Found", {}, None)
    with patch.object(m.urllib.request, "urlopen", side_effect=fehler404) as request, \
            patch.object(m.time, "sleep") as sleep:
        try:
            m.laden("https://dwd.invalid/HZEROCL", versuche=4, warten_404=0)
            assert False, "Fehlendes Produkt muss nach 404 separat fehlschlagen"
        except urllib.error.HTTPError as e:
            assert e.code == 404
    assert request.call_count == 1 and sleep.call_count == 0


def test_manifest_lauf_gueltigkeit_und_optionale_felder():
    with tempfile.TemporaryDirectory() as ordner:
        p = Path(ordner) / "dicke2.bin"
        p.write_bytes(b"same-run")
        e = m.manifest_eintrag(p, "2026121921", 49, {"felder": ["CLCH", "TQC"]})
    assert e["lauf"] == "2026121921"
    assert e["lauf_utc"] == "2026-12-19T21:00:00+00:00"
    assert e["gueltig_von_utc"] == e["lauf_utc"]
    assert e["gueltig_bis_utc"] == "2026-12-21T21:00:00+00:00"
    assert e["stunden"] == 49 and e["felder"] == ["CLCH", "TQC"]


def test_grib_lauf_und_stunde_muessen_zur_angeforderten_datei_passen():
    class Codes:
        # Lauf 21 UTC, Statistik mit Ende Stunde 6 über Mitternacht (valid_time 03 UTC)
        werte = {"dataDate": 20261219, "dataTime": 2100, "validityDate": 20261220, "validityTime": 300}
        @staticmethod
        def codes_new_from_message(_): return object()
        @staticmethod
        def codes_get(_, key): return Codes.werte[key]
        @staticmethod
        def codes_set(*_): pass
        @staticmethod
        def codes_get_values(_): return np.array([1.0])
        @staticmethod
        def codes_release(_): pass

    alt = m.eccodes
    m.eccodes = Codes
    try:
        assert m.grib_werte(b"grib", "2026121921", 6)[0] == 1.0
        try:
            m.grib_werte(b"grib", "2026121909", 6)
            assert False, "Falscher Modelllauf muss fehlschlagen"
        except ValueError as e:
            assert "Modelllauf" in str(e)
        try:
            m.grib_werte(b"grib", "2026121921", 5)
            assert False, "Falsche Vorhersagestunde muss fehlschlagen"
        except ValueError as e:
            assert "Gültigkeitszeit" in str(e)
    finally:
        m.eccodes = alt


def test_slot_pruefung_validiert_kompletten_synthetischen_dateisatz():
    run = "2026121921"
    epoch = int(dt.datetime(2026, 12, 19, 21, tzinfo=dt.timezone.utc).timestamp())
    # Zwei Stunden und unterschiedlich große Kacheln prüfen die Serienindizes und Bytegrößen.
    raw_blocks = [struct.pack("<H", 10), struct.pack("<HH", 20, 30),
                  b"\x01", b"\x02\x03", b"\x04", b"\x05\x06"]
    blocks = [zlib.compress(raw) for raw in raw_blocks]
    header = (b"MSWOLKE1" + struct.pack("<qiii", epoch, 2, 1, 2)
              + struct.pack("<iiiii", 0, 0, 1, 1, 1) + struct.pack("<iiiii", 0, 0, 1, 2, 2))
    offset = len(header) + 12 * len(blocks)
    table = b""
    for block in blocks:
        table += struct.pack("<qi", offset, len(block))
        offset += len(block)
    with tempfile.TemporaryDirectory() as ordner:
        path = Path(ordner) / "mondschein-wolken-a.bin"
        path.write_bytes(header + table + b"".join(blocks))
        manifest = {"lauf": run, "lauf_utc": "2026-12-19T21:00:00+00:00",
                    "gueltig_von_utc": "2026-12-19T21:00:00+00:00",
                    "gueltig_bis_utc": "2026-12-19T22:00:00+00:00"}
        entry = m.manifest_eintrag(path, run, 2)
        slotten.pruefen(path, entry, manifest)
        bad = dict(entry, groesse=entry["groesse"] + 1)
        try:
            slotten.pruefen(path, bad, manifest)
            assert False, "Falsche Dateigröße muss Veröffentlichung verhindern"
        except ValueError:
            pass

        # Eine syntaktisch lesbare, aber mit falscher Rohgröße komprimierte Wolkenfläche muss scheitern.
        broken = Path(ordner) / "falsche-rohgroesse.bin"
        bad_blocks = [zlib.compress(b"x"), *blocks[1:]]
        bad_table = b""
        bad_offset = len(header) + 12 * len(bad_blocks)
        for block in bad_blocks:
            bad_table += struct.pack("<qi", bad_offset, len(block))
            bad_offset += len(block)
        broken.write_bytes(header + bad_table + b"".join(bad_blocks))
        bad_entry = m.manifest_eintrag(broken, run, 2)
        try:
            slotten.pruefen(broken, bad_entry, manifest)
            assert False, "Falsche Rohblocklänge muss Veröffentlichung verhindern"
        except ValueError as e:
            assert "entpackte Blockgröße" in str(e)


def test_slot_nachlauf_erhaelt_bessere_zusatzdatei_und_prueft_rohblockgroesse():
    run = "2026121921"
    epoch = int(dt.datetime(2026, 12, 19, 21, tzinfo=dt.timezone.utc).timestamp())
    start = "2026-12-19T21:00:00+00:00"

    def bin_datei(path, magic, fields=1):
        if magic == b"MSWOLKE1":
            raw = [struct.pack("<H", 10), b"\x01"]
        elif magic == b"MSDICKE1":
            raw = [b"\x01\x02\x03\x04"]
        else:
            raise AssertionError(magic)
        blocks = [zlib.compress(item) for item in raw]
        header = magic + struct.pack("<qiii", epoch, 1, fields, 1) + struct.pack("<iiiii", 0, 0, 1, 1, 1)
        offset = len(header) + 12 * len(blocks)
        table = b""
        for block in blocks:
            table += struct.pack("<qi", offset, len(block))
            offset += len(block)
        path.write_bytes(header + table + b"".join(blocks))

    with tempfile.TemporaryDirectory() as ordner:
        root = Path(ordner)
        prior_dir = root / "previous"
        prior_dir.mkdir()
        basis = root / "mondschein-wolken.bin"
        bin_datei(basis, b"MSWOLKE1")
        old_extra = prior_dir / "mondschein-wolkendicke-a.bin"
        bin_datei(old_extra, b"MSDICKE1", 4)
        common = {"schema": 1, "vollstaendig": True, "lauf": run, "lauf_utc": start,
                  "stunden": 1, "gueltig_von_utc": start, "gueltig_bis_utc": start}
        previous = {**common, **m.manifest_eintrag(basis, run, 1),
                    "dicke": {**m.manifest_eintrag(old_extra, run, 1), "fehlende_stunden": {}}}
        current = {**common, **m.manifest_eintrag(basis, run, 1),
                   "dicke": {"datei": "mondschein-wolkendicke.bin", "groesse": 1,
                             "sha256": "0" * 64, "lauf": run, "lauf_utc": start, "stunden": 1,
                             "gueltig_von_utc": start, "gueltig_bis_utc": start,
                             "fehlende_stunden": {"TQC": 1}}}
        (root / "wolken-vorher.json").write_text(__import__("json").dumps(previous))
        (root / "wolken.json").write_text(__import__("json").dumps(current))
        result = subprocess.run([sys.executable, str(Path(slotten.__file__)), "--slot", "b", "--vorher",
                                 "wolken-vorher.json", "--vorher-dir", "previous"], cwd=root,
                                capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
        updated = __import__("json").loads((root / "wolken.json").read_text())
        assert updated["dicke"]["datei"] == "mondschein-wolkendicke-b.bin"
        assert not updated["dicke"]["fehlende_stunden"]


if __name__ == "__main__":
    test_stundenmittel()
    test_kodieren()
    test_datei()
    test_vollstaendig()
    test_fehlendes_optionalprodukt_bei_stunde_1_markiert_nachpruefung()
    test_laden_timeout_begrenzt_und_abgeschnittene_datei_wird_wiederholt()
    test_manifest_lauf_gueltigkeit_und_optionale_felder()
    test_grib_lauf_und_stunde_muessen_zur_angeforderten_datei_passen()
    test_slot_pruefung_validiert_kompletten_synthetischen_dateisatz()
    test_slot_nachlauf_erhaelt_bessere_zusatzdatei_und_prueft_rohblockgroesse()
    print("ok")
