"""Anbindung der E-Rechnungs-Validatoren an DocuFeRD.

Zwei Validator werden genutzt:

1. KoSIT-Validator (offizielles Prüfprogramm, Regelwerk XRechnung/EN 16931).
   Deckt XRechnung (CII und UBL) sowie allgemeine EN-16931-Rechnungen ab.
2. Mustangproject-Validator (Mustang-CLI, Fallback): Deckt zusätzlich
   ZUGFeRD 1.0 und ZUGFeRD 2.x / Factur-X-Profile ab, die das
   KoSIT-Regelwerk nicht anwenden kann (z. B. EXTENDED, COMFORT).

Ablauf: zuerst KoSIT; passt dort kein Szenario (Status "nicht
anwendbar", typisch bei ZUGFeRD), wird mit Mustangproject geprüft.

Beide laufen als Java-Prozess; die JAR-Dateien und die schlanke JRE
werden vom Installationspaket mitgeliefert ("validator"-Ordner neben
der Programmdatei). Im Quellcode-Modus werden sie unter vendor/kosit
bzw. vendor/mustang gesucht.

SPDX-License-Identifier: MIT
Copyright (c) 2025 CHFDev - Christian Franke
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree as ET

VALIDATOR_JAR_NAME = "validator.jar"
RULES_DIR_NAME = "rules"
SCENARIOS_NAME = "scenarios.xml"
JRE_DIR_NAME = "jre"
MUSTANG_JAR_NAME = "mustang-cli.jar"

JAVA_TIMEOUT = 120.0  # Sekunden pro Validierung

# Statuswerte des Prüfergebnisses
VALID = "gueltig"
INVALID = "ungueltig"
NOT_APPLICABLE = "nicht anwendbar"
NOT_CHECKED = "nicht geprueft"

_REPORT_NS = "{http://www.xoev.de/de/validator/varl/1}"


@dataclass
class ValidationResult:
    """Ergebnis einer KoSIT-Validierung."""

    status: str            # VALID / INVALID / NOT_APPLICABLE / NOT_CHECKED
    message: str = ""      # Fehlermeldung(en) oder Hinweis
    scenario: str = ""     # getroffenes Szenario, z. B. "EN16931 XRechnung (CII)"

    @property
    def ok(self) -> bool:
        return self.status in (VALID, NOT_APPLICABLE)


# --------------------------------------------------------------------------
# Validator auffinden
# --------------------------------------------------------------------------

def _candidate_dirs() -> list[Path]:
    """Mögliche Ordner, die validator.jar + rules/ enthalten."""
    candidates: list[Path] = []
    override = os.environ.get("DOCUFERD_VALIDATOR_DIR")
    if override:
        candidates.append(Path(override))

    if getattr(sys, "frozen", False):
        base = Path(sys.executable).resolve().parent
        candidates += [base / "validator", base / "_internal" / "validator"]
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(Path(meipass) / "validator")
    else:
        repo = Path(__file__).resolve().parent.parent
        candidates.append(repo / "vendor" / "kosit")
        candidates.append(repo / "vendor" / "mustang")
    return candidates


def _find_java_exe(base: Path) -> Path | None:
    """Java-Ausführbare Datei: gebündelte JRE bevorzugt, sonst PATH."""
    java_exe = base / JRE_DIR_NAME / "bin" / "java.exe"
    if not java_exe.is_file():
        java_exe = base / JRE_DIR_NAME / "bin" / "java"
    if java_exe.is_file():
        return java_exe
    return None  # Java vom PATH verwenden


def find_validator(extra_dir: Path | None = None) -> dict:
    """Sucht verwendbare Validator-Installationen.

    Rückgabe: dict mit "kosit" (dict mit jar/rules/java oder None) und
    "mustang" (dict mit jar/java oder None).
    """
    dirs = ([extra_dir] if extra_dir else []) + _candidate_dirs()

    kosit = None
    for base in dirs:
        jar = base / VALIDATOR_JAR_NAME
        rules = base / RULES_DIR_NAME
        if jar.is_file() and (rules / SCENARIOS_NAME).is_file():
            kosit = {"jar": jar, "rules": rules, "java": _find_java_exe(base)}
            break

    mustang = None
    for base in dirs:
        jar = base / MUSTANG_JAR_NAME
        if jar.is_file():
            mustang = {"jar": jar, "java": _find_java_exe(base)}
            break

    return {"kosit": kosit, "mustang": mustang}


# --------------------------------------------------------------------------
# Validierung ausführen
# --------------------------------------------------------------------------

def _parse_report(report_path: Path) -> tuple[str, str, str]:
    """Wertet den VARL-Prüfbericht (XML) des Validators aus.

    Rückgabe: (status, meldung, szenario).
    """
    try:
        root = ET.parse(str(report_path)).getroot()
    except (ET.ParseError, OSError):
        return NOT_CHECKED, "Prüfbericht konnte nicht gelesen werden.", ""

    valid_attr = (root.get("valid") or "").lower()
    scenario = ""
    scenario_el = root.find(f"{_REPORT_NS}scenarioMatched/"
                            f"{{http://www.xoev.de/de/validator/framework/1/scenarios}}scenario")
    if scenario_el is not None:
        name_el = scenario_el.find(
            "{http://www.xoev.de/de/validator/framework/1/scenarios}name")
        if name_el is not None and name_el.text:
            scenario = name_el.text.strip()

    errors: list[str] = []
    for msg in root.iter(f"{_REPORT_NS}message"):
        if (msg.get("level") or "").lower() == "error":
            text = " ".join((msg.text or "").split())
            if text:
                errors.append(text)

    if scenario_el is None and not errors:
        return NOT_APPLICABLE, (
            "Kein Regelwerk-Szenario passt zu dieser XML "
            "(z. B. ZUGFeRD 1.0 oder unbekanntes Profil)."), scenario
    if valid_attr == "true" and not errors:
        return VALID, "", scenario
    if valid_attr == "false" or errors:
        preview = " | ".join(errors[:3])
        if len(errors) > 3:
            preview += f" | ... ({len(errors)} Fehler insgesamt)"
        return INVALID, preview, scenario
    return NOT_CHECKED, "Prüfergebnis unklar.", scenario


def _run_java(java_cmd: list[str], args: list[str],
              report_dir: Path) -> subprocess.CompletedProcess | None:
    """Führt einen Java-Validator aus; None bei Start-/Timeout-Fehlern."""
    env = dict(os.environ)
    env.pop("JDK_JAVA_OPTIONS", None)  # keine fremden JVM-Optionen erben
    cmd = java_cmd + ["-Xmx512m", "-Djava.awt.headless=true"] + args
    try:
        return subprocess.run(
            cmd, capture_output=True, text=True, timeout=JAVA_TIMEOUT,
            env=env, cwd=str(report_dir),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except FileNotFoundError:
        return None
    except subprocess.TimeoutExpired:
        return None
    except OSError:
        return None


def _mustang_status(stdout: str, returncode: int | None) -> tuple[str, str]:
    """Wertet die Mustang-CLI-Ausgabe aus (XML-Report im Stdout).

    Rückgabe: (status, meldung).
    """
    summaries = re.findall(r'<summary status="(\w+)"', stdout)
    errors = [
        " ".join(re.sub(r"<[^>]+>", " ", body).split())
        for body in re.findall(r"<error[^>]*>(.*?)</error>", stdout, re.DOTALL)
    ]
    if summaries:
        outer = summaries[-1]
        if outer == "valid":
            return VALID, ""
        if outer == "invalid":
            preview = " | ".join(errors[:3]) if errors else "Validierung fehlgeschlagen."
            if len(errors) > 3:
                preview += f" | ... ({len(errors)} Fehler insgesamt)"
            return INVALID, preview
    if returncode == 0:
        return VALID, ""
    if returncode is not None:
        return INVALID, "Mustang-Validierung fehlgeschlagen (Rückgabecode " \
                        f"{returncode})."
    return NOT_CHECKED, "Mustang-Validator konnte nicht gestartet werden."


def validate_invoice_xml(xml_content: bytes, validator_dir: Path | None = None,
                         work_dir: Path | None = None) -> ValidationResult:
    """Prüft E-Rechnungs-XML mit KoSIT- und Mustangproject-Validator.

    Zuerst KoSIT (XRechnung/EN 16931); passt dort kein Szenario, wird
    mit Mustangproject geprüft (ZUGFeRD 1.0/2.x, Factur-X). Rückgabe:
    ValidationResult mit status in gueltig/ungueltig/nicht anwendbar/
    nicht geprueft. Der Import bleibt von Fehlern unberührt.
    """
    found = find_validator(validator_dir)
    if found["kosit"] is None and found["mustang"] is None:
        return ValidationResult(
            NOT_CHECKED,
            "Kein Validator gefunden (Ordner 'validator' mit validator.jar/"
            "mustang-cli.jar neben der Programmdatei erwartet).")

    report_dir = Path(tempfile.mkdtemp(prefix="docuferd-report-",
                                       dir=str(work_dir) if work_dir else None))
    xml_file = report_dir / "rechnung.xml"
    xml_file.write_bytes(xml_content)

    # 1) KoSIT-Validator (offizielles Prüfprogramm)
    if found["kosit"] is not None:
        kosit = found["kosit"]
        java_cmd = [str(kosit["java"])] if kosit["java"] else ["java"]
        proc = _run_java(java_cmd, [
            "-jar", str(kosit["jar"]),
            "-r", str(kosit["rules"]),
            "-s", str(kosit["rules"] / SCENARIOS_NAME),
            "-o", str(report_dir),
            str(xml_file),
        ], report_dir)
        if proc is not None:
            report_file = report_dir / "rechnung-report.xml"
            status, message, scenario = _parse_report(report_file)
            if status == NOT_CHECKED:
                # Fallback auf den Rückgabecode
                # (0=gültig, 1=ungültig, 2=kein Szenario)
                if proc.returncode == 0:
                    status = VALID
                elif proc.returncode == 1:
                    status = INVALID
                    message = (proc.stdout or "").strip()[-400:] \
                              or "Validierung fehlgeschlagen."
                elif proc.returncode == 2:
                    status = NOT_APPLICABLE
                    message = "Kein Regelwerk-Szenario passt zu dieser XML."
            if status != NOT_APPLICABLE:
                return ValidationResult(status, message, scenario)
        # KoSIT nicht ausführbar oder kein Szenario passt -> Mustang

    # 2) Mustangproject-Validator (ZUGFeRD 1.0/2.x, Factur-X, ...)
    if found["mustang"] is None:
        if found["kosit"] is None:
            return ValidationResult(NOT_CHECKED, "Java wurde nicht gefunden - "
                                                 "Validierung übersprungen.")
        return ValidationResult(
            NOT_APPLICABLE,
            "Kein KoSIT-Regelwerk-Szenario passt zu dieser XML "
            "(z. B. ZUGFeRD 1.0 oder unbekanntes Profil).")
    mustang = found["mustang"]
    java_cmd = [str(mustang["java"])] if mustang["java"] else ["java"]
    proc = _run_java(java_cmd, [
        "-jar", str(mustang["jar"]),
        "--action", "validate",
        "--source", str(xml_file),
        "--disable-file-logging",
    ], report_dir)
    if proc is None:
        return ValidationResult(NOT_CHECKED,
                                "Mustang-Validator konnte nicht gestartet "
                                "werden (Java nicht gefunden?).")
    status, message = _mustang_status(proc.stdout or "", proc.returncode)
    try:
        xml_file.unlink(missing_ok=True)
    except OSError:
        pass
    return ValidationResult(status, message)
