# Wolken für Mondschein

Kopie von `tools/wetter/icon_d2.py` aus dem (privaten) App-Repo. Der Workflow
`.github/workflows/wolken.yml` bereitet alle 3 Stunden den neuesten Lauf des DWD-Modells ICON-D2 auf
und legt das Ergebnis im Release **`wolken`** ab:

- `mondschein-wolken.bin` – 3D-Wolkenanteil für das Gebiet der App, 49 Vorhersagestunden (Format im Kopf
  von `icon_d2.py`), ca. 12–13 MB
- `mondschein-wolkendicke.bin` – optional (Meilenstein 78): CLCH, CLCM, CLCL, TQI je Stunde
- `mondschein-wolkendicke2.bin` – optional (Mondschein Meilenstein 144a): Nachfolger mit Feldnamen im Kopf, zusätzlich TQC,
  CLCT_MOD, HBAS_CON, HTOP_CON, HTOP_DC, CAPE_ML, LPI, HZEROCL, ASWDIR_S, ASWDIFD_S (Stundenmittel); fehlende Felder fallen weg.
  Der Schritt „DWD-Felder prüfen“ listet im Protokoll, welche Felder der DWD anbietet.
- `mondschein-boden.bin` – optional (Meilenstein 83): Bodenwetter T_2M, RELHUM_2M, U/V_10M, VMAX_10M und
  Modellhöhe, nur feine Kacheln; fehlt sie (Fehler beim DWD), bleibt alles andere wie bisher
- `wolken.json` – Lauf, Größe und SHA-256 der Datei, dazu die Einträge „dicke“, „dicke2“ (mit `felder`) und „boden“, wenn vorhanden

Feste Adressen (die App lädt dort):

- https://github.com/lh1000/Mondschein-Daten/releases/download/wolken/wolken.json
- https://github.com/lh1000/Mondschein-Daten/releases/download/wolken/mondschein-wolken.bin

Das Release `wolken` ist als Vorabversion markiert, damit „neuestes Release“ weiterhin der Datenstand
(Karte, Höhenmodell) bleibt.

Daten: Deutscher Wetterdienst, CC BY 4.0 („Quelle: Deutscher Wetterdienst“), verändert
(ausgeschnitten, gemittelt, gerundet).
