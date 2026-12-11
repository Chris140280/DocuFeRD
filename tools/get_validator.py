"""Lädt den KoSIT-Validator und das XRechnung-Regelwerk herunter und
baut eine schlanke JRE (jlink) unter vendor/kosit.

Wird vor dem EXE-Build (build_exe.bat) benötigt, wenn der Ordner
vendor/kosit noch nicht existiert. Internetzugang und ein installiertes
JDK (jlink) sind erforderlich.

Aufruf:  python tools/get_validator.py

SPDX-License-Identifier: MIT
Copyright (c) 2025 CHFDev - Christian Franke
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
TARGET = REPO_ROOT / "vendor" / "kosit"

VALIDATOR_URL = ("https://github.com/itplr-kosit/validator/releases/download/"
                 "v1.6.3/validator-1.6.3-standalone.jar")
RULES_URL = ("https://github.com/itplr-kosit/validator-configuration-xrechnung/"
             "releases/download/v2026-08-31/"
             "xrechnung-3.0.2-validator-configuration-2026-08-31.zip")
# Mustangproject-CLI: Zweitvalidator fuer ZUGFeRD 1.0/2.x und Factur-X
MUSTANG_URL = ("https://github.com/ZUGFeRD/mustangproject/releases/download/"
               "core-2.27.0/Mustang-CLI-2.27.0.jar")

# Für die schlanke JRE benötigte Module (via jdeps ermittelt + Reserve)
JLINK_MODULES = ("java.base,java.compiler,java.desktop,java.logging,"
                 "java.xml,java.naming,jdk.httpserver")


def download(url: str, dest: Path) -> None:
    print(f"Lade {url} ...")
    urllib.request.urlretrieve(url, dest)


def main() -> int:
    TARGET.mkdir(parents=True, exist_ok=True)
    jar = TARGET / "validator.jar"
    if not jar.exists():
        download(VALIDATOR_URL, jar)

    rules = TARGET / "rules"
    if not (rules / "scenarios.xml").exists():
        zip_path = TARGET / "xrechnung-validation.zip"
        if not zip_path.exists():
            download(RULES_URL, zip_path)
        with zipfile.ZipFile(zip_path) as zf:
            zf.extractall(rules)
        zip_path.unlink(missing_ok=True)

    jre = TARGET / "jre"
    if not (jre / "bin" / "java.exe").exists():
        jdk_home = shutil.which("java")
        if not jdk_home:
            print("FEHLER: Kein Java gefunden - JRE kann nicht gebaut werden.")
            return 1
        jdk = Path(jdk_home).resolve().parent.parent  # ...\jdk-<version>\bin
        jlink = jdk / "bin" / "jlink.exe"
        if not jlink.exists():
            jlink = Path(shutil.which("jlink") or "")
        if not jlink.exists():
            print("FEHLER: jlink nicht gefunden (JDK benötigt, nicht nur JRE).")
            return 1
        print("Baue schlanke JRE mit jlink ...")
        if jre.exists():
            shutil.rmtree(jre)
        subprocess.run([
            str(jlink),
            f"--add-modules={JLINK_MODULES}",
            "--strip-debug", "--no-man-pages", "--no-header-files",
            "--compress=zip-6",
            f"--output={jre}",
        ], check=True)

    mustang_dir = REPO_ROOT / "vendor" / "mustang"
    mustang_dir.mkdir(parents=True, exist_ok=True)
    mustang_jar = mustang_dir / "mustang-cli.jar"
    if not mustang_jar.exists():
        download(MUSTANG_URL, mustang_jar)

    print(f"Fertig: {TARGET} und {mustang_dir}")
    print("  - validator.jar")
    print("  - rules/ (KoSIT-Regelwerk XRechnung)")
    print("  - jre/ (schlanke Java-Laufzeit)")
    print("  - mustang-cli.jar (Mustangproject, ZUGFeRD 1.0/2.x, Factur-X)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
