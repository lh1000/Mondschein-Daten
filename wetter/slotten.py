"""Schreibt und prüft den neuen Wolkensatz im nicht aktiven, festen Release-Slot A/B."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import shutil
import struct
import zlib
from pathlib import Path


DATEIEN = ("mondschein-wolken.bin", "mondschein-wolkendicke.bin",
           "mondschein-wolkendicke2.bin", "mondschein-boden.bin")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def pruefen(path: Path, entry: dict, manifest: dict) -> None:
    size = path.stat().st_size
    if size != entry["groesse"] or sha256(path) != entry["sha256"]:
        raise ValueError(f"Größe oder SHA-256 stimmt nicht: {path}")
    with path.open("rb") as f:
        magic = f.read(8)
        if magic == b"MSWOLKE1":
            run, hours, _layers, levels = struct.unpack("<qiii", f.read(20))
            table = 28 + 20 * levels
            blocks = levels + hours * levels
            block_fields = _layers
            tile_offset = 28
        elif magic in (b"MSDICKE1", b"MSBODEN1"):
            run, hours, _fields, levels = struct.unpack("<qiii", f.read(20))
            table = 28 + 20 * levels
            blocks = hours * levels + (levels if magic == b"MSBODEN1" else 0)
            block_fields = 4 if magic == b"MSDICKE1" else _fields
            tile_offset = 28
        elif magic == b"MSDICKE2":
            run, hours, fields, levels = struct.unpack("<qiii", f.read(20))
            table = 28 + 12 * fields + 20 * levels
            blocks = hours * levels
            block_fields = fields
            tile_offset = 28 + 12 * fields
        else:
            raise ValueError(f"Unbekannter Binärkopf: {path} {magic!r}")
        if hours != entry["stunden"] or not 1 <= hours <= 49 or levels < 1 or block_fields < 1:
            raise ValueError(f"Unplausible Laufdimensionen: {path}")
        f.seek(tile_offset)
        tiles = [struct.unpack("<iiiii", f.read(20)) for _ in range(levels)]

    erwartet = int(dt.datetime.strptime(manifest["lauf"], "%Y%m%d%H").replace(tzinfo=dt.timezone.utc).timestamp())
    if run != erwartet or hours != entry["stunden"] or run != int(dt.datetime.fromisoformat(entry["lauf_utc"]).timestamp()):
        raise ValueError(f"Lauf oder Stunden im Binärkopf passen nicht: {path}")
    if entry["lauf"] != manifest["lauf"] or entry["gueltig_von_utc"] != manifest["gueltig_von_utc"] \
            or entry["gueltig_bis_utc"] != manifest["gueltig_bis_utc"]:
        raise ValueError(f"Laufgültigkeit passt nicht: {path}")
    if table + 12 * blocks > size:
        raise ValueError(f"Abgeschnittenes Inhaltsverzeichnis: {path}")
    with path.open("rb") as f:
        f.seek(table)
        for index in range(blocks):
            offset, length = struct.unpack("<qi", f.read(12))
            if offset < table + 12 * blocks or length <= 0 or offset + length > size:
                raise ValueError(f"Ungültiger Block {index}: {path}")
            f.seek(offset)
            compressed = f.read(length)
            if len(compressed) != length:
                raise ValueError(f"Unvollständiger Block {index}: {path}")
            raw = zlib.decompress(compressed)
            # Jede Stunde bildet eine weitere Serie über denselben Kachelindex.
            # MSWOLKE1 beginnt zusätzlich mit der Höhenserie; deren Ebenen folgen ebenfalls modulo levels.
            tile = index % levels
            _, _, rows, columns, _ = tiles[tile]
            cells = rows * columns
            if magic == b"MSWOLKE1":
                erwartete_bytes = cells * block_fields * (2 if index < levels else 1)
            elif magic == b"MSBODEN1" and index < levels:
                erwartete_bytes = cells * 2
            else:
                erwartete_bytes = cells * block_fields
            if rows < 1 or columns < 1 or len(raw) != erwartete_bytes:
                raise ValueError(f"Falsche entpackte Blockgröße {index}: {path} ({len(raw)} statt {erwartete_bytes})")
            f.seek(table + 12 * (index + 1))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--slot", choices=("a", "b"), required=True)
    parser.add_argument("--vorher", type=Path, help="voriger geprüfter wolken.json-Satz für Lauf-Nachholung")
    parser.add_argument("--vorher-dir", type=Path, default=Path("."), help="Ablage der vorherigen optionalen Dateien")
    args = parser.parse_args()
    root = Path.cwd()
    manifest_path = root / "wolken.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("schema") != 1 or manifest.get("vollstaendig") is not True:
        raise ValueError("Manifest nicht vollständig oder nicht Schema 1")

    vorher = json.loads(args.vorher.read_text(encoding="utf-8")) if args.vorher and args.vorher.exists() else {}
    uebernommen: set[str] = set()
    if vorher.get("lauf") == manifest.get("lauf"):
        for key in ("dicke", "dicke2", "boden"):
            old = vorher.get(key)
            new = manifest.get(key)
            if not old:
                continue
            old_path = root / args.vorher_dir / old["datei"]
            try:
                pruefen(old_path, old, vorher)
            except (KeyError, OSError, ValueError, zlib.error):
                continue
            old_fields = set(old.get("felder", []))
            new_fields = set(new.get("felder", [])) if new else set()
            old_missing = sum(old.get("fehlende_stunden", {}).values())
            new_missing = sum(new.get("fehlende_stunden", {}).values()) if new else 1 << 60
            if not new or (key == "dicke2" and not old_fields.issubset(new_fields)) or old_missing < new_missing:
                manifest[key] = old
                uebernommen.add(key)

    entries = [(None, manifest)] + [(key, manifest[key]) for key in ("dicke", "dicke2", "boden") if key in manifest]
    for key, entry in entries:
        original = entry["datei"]
        base = DATEIEN[0] if key is None else DATEIEN[("dicke", "dicke2", "boden").index(key) + 1]
        possible = {base, f"{Path(base).stem}-a{Path(base).suffix}", f"{Path(base).stem}-b{Path(base).suffix}"}
        if original not in possible:
            raise ValueError(f"Nicht erwarteter Datendateiname: {original}")
        source = root / args.vorher_dir / original if key in uebernommen else root / original
        slot_name = f"{Path(base).stem}-{args.slot}{Path(base).suffix}"
        target = root / slot_name
        shutil.copyfile(source, target)
        entry["datei"] = slot_name
        pruefen(target, entry, manifest)

    manifest["slot"] = args.slot
    temporary = manifest_path.with_suffix(".json.part")
    temporary.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    temporary.replace(manifest_path)
    print("\n".join(entry["datei"] for _, entry in entries))


if __name__ == "__main__":
    main()
