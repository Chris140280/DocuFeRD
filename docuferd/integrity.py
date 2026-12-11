"""Integritätsprotokoll für das DocuFeRD-Archiv.

Für jede archivierte Datei wird ein SHA-256-Hashwert berechnet und mit
Zeitstempel und Dateiname in eine nur-anhängbare Protokolldatei
(integritaetsprotokoll.jsonl) geschrieben. Jeder Eintrag enthält den
Hash des vorherigen Eintrags (Hash-Kette), sodass nachträgliche
Änderungen, Löschungen oder Umstellungen von Einträgen mit
verify_integrity_log() nachweisbar sind - Grundlage für Prüfungen.

Wichtig: Echtes "Unveränderbar" gibt es auf einem normalen Dateisystem
nicht. Die Kombination aus Nur-Anhängen (nie Umschreiben oder Löschen
von Einträgen), Hash-Kette und Prüffunktion macht Manipulationen aber
erkennbar. Auch Löschvorgänge werden als eigene "geloescht"-Einträge
protokolliert, nie aus dem Protokoll entfernt.

SPDX-License-Identifier: MIT
Copyright (c) 2025 CHFDev - Christian Franke
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Iterable

INTEGRITY_LOG_FILENAME = "integritaetsprotokoll.jsonl"
GENESIS_HASH = "0" * 64  # Kettenanfang, wenn das Protokoll noch leer ist

# Zeitstempel-Format: ISO mit Sekunden, lokal
_TS_FORMAT = "%Y-%m-%d %H:%M:%S"


# --------------------------------------------------------------------------
# SHA-256
# --------------------------------------------------------------------------

def compute_sha256(path: Path) -> str:
    """Berechnet den SHA-256-Hashwert (Hex) einer Datei.

    Löst OSError aus, wenn die Datei nicht gelesen werden kann;
    der Aufrufer entscheidet, ob das den Import scheitern lässt.
    """
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


# --------------------------------------------------------------------------
# Protokoll schreiben
# --------------------------------------------------------------------------

def _last_entry(archive_root: Path) -> dict | None:
    """Letzten Eintrag des Protokolls zurückgeben (None, wenn leer)."""
    log_path = archive_root / INTEGRITY_LOG_FILENAME
    if not log_path.exists():
        return None
    last_line = None
    with log_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                last_line = line
    if not last_line:
        return None
    try:
        return json.loads(last_line)
    except json.JSONDecodeError:
        return None


def _entry_payload_hash(entry: dict) -> str:
    """SHA-256 über die kanonische Form eines Eintrags ohne Prüfsumme."""
    payload = {k: v for k, v in entry.items() if k != "eintrag_hash"}
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False,
                           separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def append_integrity_entry(archive_root: Path, entry: dict) -> dict:
    """Hängt einen Eintrag an das Integritätsprotokoll an.

    Ergänzt fortlaufende Nummer, Zeitstempel, Vorgänger-Hash und den
    eigenen Eintrag-Hash und schreibt die Zeile nur-anhängend weg.
    Das Protokoll wird niemals umgeschrieben; der Aufrufer muss die
    Archivsperre halten (oder wissen, dass kein anderer schreibt).
    """
    archive_root.mkdir(parents=True, exist_ok=True)
    prev = _last_entry(archive_root)
    prev_hash = prev["eintrag_hash"] if prev else GENESIS_HASH

    full = dict(entry)
    full["seq"] = (prev["seq"] + 1) if prev else 1
    full["zeitstempel"] = datetime.now().strftime(_TS_FORMAT)
    full["vorgaenger_hash"] = prev_hash
    full["eintrag_hash"] = _entry_payload_hash(full)

    log_path = archive_root / INTEGRITY_LOG_FILENAME
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(full, ensure_ascii=False, separators=(",", ":")))
        fh.write("\n")
    return full


def log_archived(archive_root: Path, *, original_file: str,
                 archive_pdf: str, archive_xml: str,
                 sha256_original: str, sha256_pdf: str, sha256_xml: str,
                 validation: str) -> dict:
    """Protokolliert die Archivierung einer E-Rechnung (Aktion "archiviert")."""
    return append_integrity_entry(archive_root, {
        "aktion": "archiviert",
        "originaldatei": original_file,
        "archivdatei": archive_pdf,
        "archiv_xml": archive_xml,
        "sha256_original": sha256_original,
        "sha256_pdf": sha256_pdf,
        "sha256_xml": sha256_xml,
        "validierung": validation,
    })


def log_deleted(archive_root: Path, deleted_rows: Iterable[dict]) -> int:
    """Protokolliert gelöschte Archiv-Einträge (Aktion "geloescht").

    Nimmt zu jeder gelöschten Archivdatei die im Protokoll gespeicherten
    Hashwerte des zugehörigen "archiviert"-Eintrags auf, damit die Kette
    dokumentiert, welche Dateien wann verschwunden sind.
    Rückgabe: Anzahl geschriebener Einträge.
    """
    # Letzten "archiviert"-Eintrag je Archivpfad bestimmen
    archived_by_path: dict[str, dict] = {}
    for entry in read_integrity_log(archive_root):
        if entry.get("aktion") == "archiviert" and entry.get("archivdatei"):
            archived_by_path[entry["archivdatei"]] = entry

    count = 0
    for row in deleted_rows:
        archive_pdf = (row.get("Archivdatei") or "").strip()
        if not archive_pdf:
            continue
        base = archived_by_path.get(archive_pdf, {})
        append_integrity_entry(archive_root, {
            "aktion": "geloescht",
            "archivdatei": archive_pdf,
            "archiv_xml": (row.get("XML-Datei") or "").strip(),
            "sha256_original": base.get("sha256_original", ""),
            "sha256_pdf": base.get("sha256_pdf", ""),
            "sha256_xml": base.get("sha256_xml", ""),
            "bezug_eintrag_hash": base.get("eintrag_hash", ""),
        })
        count += 1
    return count


# --------------------------------------------------------------------------
# Protokoll lesen und prüfen
# --------------------------------------------------------------------------

def read_integrity_log(archive_root: Path) -> list[dict]:
    """Liest das komplette Protokoll (leere Liste, wenn nicht vorhanden)."""
    log_path = archive_root / INTEGRITY_LOG_FILENAME
    if not log_path.exists():
        return []
    entries: list[dict] = []
    with log_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                continue  # beschädigte Zeile: Prüfung schlägt unten fehl
    return entries


def verify_integrity_log(archive_root: Path) -> tuple[bool, list[str]]:
    """Prüft die Hash-Kette des Protokolls.

    Rückgabe: (intakt, probleme). Nicht intakt heißt: Zeilen fehlen,
    wurden verändert, umgestellt oder ergänzt - jede Abweichung wird
    einzeln gemeldet.
    """
    log_path = archive_root / INTEGRITY_LOG_FILENAME
    if not log_path.exists():
        return True, []

    problems: list[str] = []
    expected_prev = GENESIS_HASH
    expected_seq = 1
    lines: list[str] = []
    with log_path.open("r", encoding="utf-8") as fh:
        for lineno, line in enumerate(fh, start=1):
            if line.strip():
                lines.append((lineno, line.strip()))

    for lineno, line in lines:
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            problems.append(
                f"Zeile {lineno}: nicht lesbar (beschädigt oder vertauscht).")
            expected_prev = None
            expected_seq += 1
            continue
        if entry.get("vorgaenger_hash") != expected_prev:
            problems.append(
                f"Zeile {lineno}: Kettenverknüpfung unpassend "
                f"(erwartet Vorgänger {str(expected_prev)[:16]}..., "
                f"gefunden {str(entry.get('vorgaenger_hash'))[:16]}...).")
        if entry.get("seq") != expected_seq:
            problems.append(
                f"Zeile {lineno}: fortlaufende Nummer {entry.get('seq')} "
                f"erwartet {expected_seq} (Zeilen wurden gelöscht, "
                "eingefügt oder umgestellt).")
        if entry.get("eintrag_hash") != _entry_payload_hash(entry):
            problems.append(
                f"Zeile {lineno}: Eintrag wurde nachträglich verändert.")
        expected_prev = entry.get("eintrag_hash")
        expected_seq += 1

    return not problems, problems
