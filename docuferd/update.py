"""Update-Prüfung gegen GitHub-Releases.

Fragt die neueste veröffentlichte Version des Projekts ab und vergleicht
sie mit der laufenden Programmversion. Netzwerk- und JSON-Fehler führen
dazu, dass keine Update-Information geliefert wird (None) - die Prüfung
darf den Betrieb der Anwendung niemals stören.

SPDX-License-Identifier: MIT
Copyright (c) 2025 CHFDev - Christian Franke
"""

from __future__ import annotations

import json
import re
import urllib.request
from dataclasses import dataclass

from docuferd import APP_NAME, __version__

GITHUB_REPO = "Chris140280/DocuFeRD"
RELEASES_API_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
RELEASES_PAGE_URL = f"https://github.com/{GITHUB_REPO}/releases/latest"
REQUEST_TIMEOUT = 8.0  # Sekunden


@dataclass
class UpdateInfo:
    """Ergebnis einer Update-Prüfung, wenn eine neuere Version existiert."""

    current_version: str
    latest_version: str
    download_url: str        # Browser-Link auf die Release-Seite
    release_notes: str = ""
    asset_url: str = ""      # direkter Download des Setup-Assets (falls vorhanden)


def parse_version(version: str) -> tuple[int, ...]:
    """Wandelt 'v1.2.3' / '1.2' in einen vergleichbaren Zahlen-Tupel um.

    Nicht-numerische Anteile (Suffixe wie 'beta') werden ignoriert,
    fehlende Stellen zählen als 0.
    """
    numbers = re.findall(r"\d+", version or "")
    if not numbers:
        return (0,)
    return tuple(int(n) for n in numbers[:3])


def is_newer(latest: str, current: str) -> bool:
    """True, wenn 'latest' eine höhere Versionsnummer als 'current' hat."""
    return parse_version(latest) > parse_version(current)


def check_for_update(timeout: float = REQUEST_TIMEOUT) -> UpdateInfo | None:
    """Fragt das neueste GitHub-Release ab.

    Liefert ein UpdateInfo, wenn eine neuere Version veröffentlicht ist,
    sonst None (auch bei Netzwerk-/Parsing-Fehlern).
    """
    try:
        req = urllib.request.Request(
            RELEASES_API_URL,
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": f"{APP_NAME}/{__version__}",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None

    latest = str(data.get("tag_name") or "").lstrip("vV")
    if not latest or not is_newer(latest, __version__):
        return None

    asset_url = ""
    for asset in data.get("assets") or []:
        name = str(asset.get("name") or "").lower()
        if name.endswith(".exe") and not asset.get("draft"):
            asset_url = str(asset.get("browser_download_url") or "")
            break

    body = str(data.get("body") or "").strip()
    return UpdateInfo(
        current_version=__version__,
        latest_version=latest,
        download_url=RELEASES_PAGE_URL,
        release_notes=body[:2000],
        asset_url=asset_url,
    )
