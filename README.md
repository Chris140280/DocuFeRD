# DocuFeRD

**ZUGFeRD / Factur-X / XRechnung E-Rechnungen aus PDF extrahieren, chronologisch archivieren.**

Copyright (c) 2025 CHFDev - Christian Franke

## Funktionen

- Extrahiert die eingebettete E-Rechnungs-XML aus PDF-Dateien:
  - ZUGFeRD 1.0 (CII)
  - ZUGFeRD 2.x / Factur-X (CII)
  - XRechnung (UBL Invoice)
- Liest automatisch: Datum, Rechnungssteller, Rechnungsnummer, Gesamtbetrag,
  Währung, Profil und Leistungszeitraum.
- Archiviert chronologisch: `<Zielordner>/<Jahr>/<Jahr-Monat>/<Datum>_<Steller>_<Nr>.pdf`
- Die importierte Original-PDF wird mitgespeichert (Kopie oder Verschieben, wählbar),
  die XML liegt zusätzlich neben der PDF im Archiv.
- CSV-Index (`index.csv`) im Archiv mit allen Metadaten.
- Bereits importierte Rechnungen (gleiche Kombination aus Datum, Steller,
  Nummer und Betrag) werden beim Import automatisch uebersprungen.
- Paralleler Zugriff: Mehrere Arbeitsplätze können denselben Archivordner
  (auch als Netzwerkfreigabe) gleichzeitig verwenden - Dateisperren schützen
  Index-CSV und Dateinamenvergabe.
- Automatische Update-Prüfung gegen GitHub-Releases (Beim Start und über
  **Über → Nach Updates suchen**); gefundene Versionen werden im Hauptfenster
  angezeigt und verlinken auf die Downloadseite.
- Moderne dunkle Oberfläche mit sortierbarer Tabelle (Klick auf Spaltenkopf:
  Datum, Rechnungssteller, Betrag, etc.), Statistikkacheln und Fortschrittsanzeige.
- Doppelklick auf eine Tabellenzeile öffnet die archivierte PDF.
- **Übersicht** zeigt alle importierten E-Rechnungen aus der Archiv-Indexdatei
  (sortierbar, mit Textfilter); Doppelklick öffnet die archivierte PDF, bei
  Fehlen die Originaldatei. Mehrere Zeilen lassen sich markieren (Strg/
  Umschalt) und inklusive archivierter PDF/XML löschen; die Duplikatsuche
  markiert doppelte Einträge und kann nur diese anzeigen.

## Starten

Fertige Windows-Exe: `dist/DocuFeRD.exe` (kein Python nötig).

Alternativ aus dem Quellcode:

```bat
run.bat
```

oder

```bat
python main.py
```

Benötigt: Python 3.11+ mit `pip install pikepdf pillow`
(tkinter ist bei der Windows-Installation von Python dabei).

## Verwendung

1. **Ordner importieren** oder **PDF-Dateien ...** wählen.
2. Dateien ohne eingebettete E-Rechnung werden übersprungen und in der
   Tabelle als Fehler markiert.
3. Über **Zielordner ...** kann der Archivpfad geändert werden
   (Standard: `%APPDATA%\DocuFeRD\Archiv`).
4. **Archiv öffnen** zeigt den Archivordner im Explorer.
5. **Hilfe** zeigt eine Bedienungsanleitung, **Über** zeigt
   Programmversion, Entwickler und Lizenz.

## Installation (Setup)

Das Installationspaket liegt unter `installer\DocuFeRD-Setup-1.2.2.exe`.
Es bietet: Sprachwahl (Deutsch/Englisch), Lizenzanzeige (MIT),
Startmenü-Verknüpfung, optionalen Desktop-Icon, Deinstallation über die
Systemsteuerung. Archivierte Rechnungen unter `%APPDATA%\DocuFeRD`
bleiben bei einer Deinstallation erhalten.

## Neubau der exe und des Setups

```bat
build_exe.bat
```

baut die exe (PyInstaller) und, falls Inno Setup 6 installiert ist,
das Installationspaket (`setup.iss` → `installer\`).

## Tests

```bat
python tests\make_test_pdfs.py
```

Erzeugt Beispiel-PDFs (ZUGFeRD 1.0, ZUGFeRD 2.x, XRechnung, ohne XML) und
prüft Extraktion, Archivierung und Index.

## Lizenz

DocuFeRD steht unter der **MIT-Lizenz** (siehe `LICENSE`).

```
Copyright (c) 2025 CHFDev - Christian Franke
```

Der Quellcode darf frei verwendet, verändert und weitergegeben werden -
auch in kommerziellen Produkten - solange der Urheberrechts- und
Lizenzhinweis erhalten bleibt. Die Software wird ohne Gewährleistung
bereitgestellt ("AS IS").

## Dritt-Komponenten

Die exe-Builds (PyInstaller) enthalten folgende Open-Source-Bibliotheken
mit ihren jeweiligen Lizenzen:

| Komponente | Lizenz | Verwendung |
|---|---|---|
| pikepdf | MPL-2.0 | PDF-Verarbeitung, Embedded Files |
| Pillow | MIT-CMU (HPND) | Icon-Erzeugung |
| PyInstaller | GPL mit Bootloader-Ausnahme | exe-Verpackung (nur Build-Werkzeug) |
| Python / tkinter | PSF-Lizenz | Laufzeitumgebung |

`docuferd` selbst enthält keine Kopien fremden Codes; die genannten
Bibliotheken werden zur Laufzeit bzw. beim Build als separate Werke
eingebunden und verändern die Lizenz des DocuFeRD-Quellcodes (MIT) nicht.

## Projektstruktur

```
docuferd/core.py      Extraktion, Parsing, Archivierung, Index
docuferd/gui.py       Oberfläche (tkinter, dunkles Design)
docuferd/icon_gen.py  Icon-Generator (Pillow)
assets/               docuferd.ico (16-256 px), PNG 512/1024 px
tests/                Test-PDF-Generator und Verifikation
main.py               Startpunkt
```
