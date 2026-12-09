# Lichtkarte `mondschein-licht.bin` (Meilenstein 83)

`lichtkarte.py` macht aus NASA Black Marble **VNP46A4** (Jahreskomposit der Nachtlichter, VIIRS, 15″) eine kleine
Rasterdatei (45″, ca. 0,2–0,4 MB) für die Gesamtgebiete aus `tools/gebiete/gebiete.json` mit 1,5° Rand. Die App schätzt
daraus die Aufhellung des Nachthimmels am Punkt (Bortle-Stufe, docs/mathe.md 31.4). Format im Kopf des Skripts.

## Aufbereiten

Im Daten-Repo: Workflow **„Lichtkarte“** (`.github/workflows/licht.yml`), Start von Hand, etwa einmal im Jahr.
Er veröffentlicht `mondschein-licht.bin` und `licht.json` im Release **`licht`**; die App lädt sie im WLAN.

Die vier Kacheln h18v03, h19v03, h18v04, h19v04 (je ca. 30–100 MB, HDF5) kommen

1. aus dem Release **`quellen`**, wenn dort `VNP46A4*.h5` liegen (von Hand geladen: ladsweb.modaps.eosdis.nasa.gov,
   Archiv → allData → 5200 → VNP46A4 → Jahr → 001, im Browser mit Earthdata-Konto), sonst
2. per Download mit dem Secret **`LAADS_TOKEN`** (LAADS-Download-Token: Earthdata-Konto anlegen, auf ladsweb
   anmelden, Profil → „Generate Token“). Das Secret setzt der Nutzer selbst.

Am PC: `python lichtkarte.py --ziel mondschein-licht.bin --json licht.json --kacheln *.h5` (braucht numpy, h5py).

## Lizenz

NASA-Daten sind frei („openly shared, without restriction“, EOSDIS Data Use Policy). Zitat: Román, M. O. et al. (2018),
NASA's Black Marble nighttime lights product suite, Remote Sensing of Environment 210, 113–143;
doi:10.5067/VIIRS/VNP46A4.002.
