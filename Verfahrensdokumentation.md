# Verfahrensdokumentation

**Verfahren:** DocuFeRD - Extraktion und revisionssichere Archivierung von
E-Rechnungen (ZUGFeRD 1.0, ZUGFeRD 2.x / Factur-X, XRechnung)

**Dokumentversion:** 1.1  **Verfahrensversion:** DocuFeRD 1.6.0
**Erstellt:** 11.12.2026  **Erstellt von:** CHFDev - Christian Franke
**Prüffrequenz der Dokumentation:** jährlich und bei jeder Änderung des Verfahrens

Dieses Dokument beschreibt den Ablauf der E-Rechnungs-Archivierung mit
DocuFeRD gemäß den Anforderungen der GoBD zum Nachweis der
ordnungsgemäßen IT-gestützten Buchführung (Beschreibung der
Informationsverarbeitung inkl. Verfahrensdokumentation, Prüfungen und
Integritätssicherung).

---

## 1. Zweck und Geltungsbereich

DocuFeRD dient der Entgegennahme, Prüfung und archivgerechten Ablage von
elektronischen Rechnungen im Format ZUGFeRD 1.0, ZUGFeRD 2.x / Factur-X
und XRechnung (UBL bzw. CII), die als PDF mit eingebetteter
Rechnungs-XML (E-Rechnungs-PDF) vorliegen.

Das Verfahren umfasst:

1. Import und Prüfung der eingereichten PDF-Dateien
2. Extraktion und Validierung der eingebetteten E-Rechnungs-XML
3. Chronologische Archivierung von PDF und XML
4. SHA-256-Integritätssicherung aller archivierten Dateien
5. Führung eines unveränderlichen (nur-anhängbaren, hash-verketteten)
   Integritätsprotokolls
6. Pflege (Übersicht, Duplikatprüfung, dokumentiertes Löschen)
7. Anzeige archivierter Belege in der integrierten Rechnungsansicht
   (PDF- und XML-Viewer im Programm; rein lesend, ohne Änderung der
   Archivdaten)

Nicht Gegenstand dieses Verfahrens ist die Buchführung selbst; DocuFeRD
archiviert die Ursprungs-Belege maschinenlesbar und in unveränderter
optischer Form.

## 2. Verantwortlichkeiten

| Rolle | Aufgabe |
|---|---|
| Beleg-Einreicher (Rechnungseingang) | Ablage der E-Rechnungs-PDFs im Eingangsordner bzw. manuelle Auswahl |
| Verfahrensverantwortlicher | Pflege der Verfahrensdokumentation, Freigabe der Programmversionen, regelmäßige Integritätsprüfung |
| Backup-Verantwortlicher | Durchführung und Prüfung der Datensicherung des Archivordners |

*Hinweis: Die konkrete Zuordnung zu Personen/Pflichten ist vom
Anwenderunternehmen zu ergänzen und dem Verfahren anzuhängen.*

## 3. Beschreibung des Verfahrens

### 3.1 Aufbau und Umgebung

- Windows-Desktop-Programm (Python 3.11+ bzw. mitgebündelte Laufzeit).
- Archivordner: standardmäßig `%APPDATA%\DocuFeRD\Archiv`, frei wählbar
  (auch Netzwerkfreigabe). Einstellungen in `einstellungen.txt`
  (Zielordner, Design).
- Paralleler Zugriff mehrerer Arbeitsplätze über Dateisperren
  (`.docuferd.lock`, Bytebereichssperre, SMB-tauglich).

### 3.2 Ablauf beim Import (je Datei)

1. **Erfassung:** PDF-Dateien werden einzeln oder als Ordner (inkl.
   Unterordner) importiert. Die Originaldatei bleibt bis zum Abschluss
   unverändert.
2. **Extraktion:** Das Programm extrahiert die eingebettete
   Rechnungs-XML (bekannte Anhangnamen wie `factur-x.xml`,
   `zugferd-invoice.xml`, `xrechnung.xml`, Fallback über den
   EmbeddedFiles-Baum).
3. **Metadatenerfassung:** Datum, Rechnungssteller, Rechnungsnummer,
   Gesamtbetrag, Währung, Profil und Leistungszeitraum werden aus der
   XML gelesen.
4. **Validierung:** Die eingebettete XML wird mit amtlichen Validatoren
   geprüft:
   - KoSIT-Validator (offizielles Prüfprogramm) mit Regelwerk
     "Validator Configuration XRechnung" (EN 16931, CII und UBL);
   - falls kein KoSIT-Szenario anwendbar ist (typisch ZUGFeRD 1.0,
     COMFORT, EXTENDED), zusätzlich der Mustangproject-Validator
     (ZUGFeRD 1.0/2.x, Factur-X).
   - Ergebnisse: *gültig*, *ungültig*, *nicht anwendbar*,
     *nicht geprüft* (Validator nicht verfügbar).
   Ungültig validierte Rechnungen werden **archiviert und orange
   markiert**; sie werden nicht automatisch abgewiesen.
5. **Duplikatprüfung:** Bereits importierte Rechnungen (gleiche
   Kombination aus Datum, Steller, Nummer, Betrag) werden übersprungen.
6. **Archivierung:** Kopie (oder Verschieben, einstellbar) der PDF in
   `<Archivordner>/<Jahr>/<Jahr-Monat>/<Datum>_<Steller>_<Nr>.pdf`;
   die XML wird daneben mit gleicher Basisbezeichnung gespeichert
   (`.xml`). Bei Namenskollision wird fortlaufend nummeriert.
7. **Integritätssicherung:** unmittelbar nach der Ablage werden
   SHA-256-Hashwerte berechnet (siehe Abschnitt 4) und mit Zeitstempel
   und Dateinamen im Integritätsprotokoll festgehalten.
8. **Indexierung:** Metadaten und Hashwerte werden in die Archiv-Indexdatei
   geschrieben (Abschnitt 5.2).

### 3.3 Ablauf beim Löschen

Löschungen erfolgen ausschließlich über die Archivübersicht
("Auswahl löschen") und betreffen nur den Indexeintrag sowie die
archivierten PDF-/XML-Dateien; die Originaldatei am Ursprungsort wird
nie verändert. Jede Löschung wird als eigener "geloescht"-Eintrag im
Integritätsprotokoll festgehalten (Abschnitt 4.3). Löschungen sind
damit lückenlos dokumentiert und im Rahmen der gesetzlichen
Aufbewahrungsfristen zu prüfen; außerhalb zulässiger Löschungen sind
sie als Verstoß erkennbar.

## 4. Integritätssicherung (Prüfnachweis)

### 4.1 Verfahren

Für jede archivierte Datei werden SHA-256-Hashwerte berechnet und
unveränderlich protokolliert:

- `sha256_original` - Originaldatei am Ursprungsort (vor der Archivierung;
  bei Verschieben ist dies die einzige Referenz auf den Ursprungszustand)
- `sha256_pdf` - archivierte PDF
- `sha256_xml` - archivierte XML

Gespeichert werden Hashwert, Zeitstempel (lokal, Format
`YYYY-MM-DD HH:MM:SS`), Dateiname/Pfad und Aktion.

### 4.2 Protokolldatei

- Datei: `integritaetsprotokoll.jsonl` im Archivordner
- Format: JSON Lines (eine JSON-Zeile je Eintrag), UTF-8
- Wird **nur angehängt** (append-only); bestehende Zeilen werden von
  DocuFeRD niemals umgeschrieben, gekürzt oder sortiert.
- Jeder Eintrag enthält:
  - `seq` - fortlaufende Nummer (lückenlos, beginnt bei 1)
  - `zeitstempel` - Zeitstempel der Aktion
  - `aktion` - `archiviert` oder `geloescht`
  - Pfade und Hashwerte der betroffenen Dateien
  - `vorgaenger_hash` - SHA-256-Hash des vorherigen Eintrags
    (`0...0` beim ersten Eintrag)
  - `eintrag_hash` - SHA-256 über den gesamten Eintrag (ohne sich
    selbst), kanonische JSON-Serialisierung

Dadurch ist die Datei **hash-verkettet**: Jede nachträgliche Änderung,
Löschung, Einfügung oder Umstellung von Einträgen verändert
mindestens einen `eintrag_hash` und/oder `vorgaenger_hash` und wird
von der Prüffunktion erkannt.

Beispiel (formatiert, echte Datei: eine Zeile je Eintrag):

```json
{"aktion":"archiviert","originaldatei":"C:/Eingang/rechnung.pdf",
 "archivdatei":"C:/Archiv/2025/2025-03/2025-03-11_Firma_RE-42.pdf",
 "archiv_xml":"C:/Archiv/2025/2025-03/2025-03-11_Firma_RE-42.xml",
 "sha256_original":"d3cd...","sha256_pdf":"d3cd...","sha256_xml":"1bae...",
 "validierung":"gueltig","seq":1,"zeitstempel":"2025-03-11 10:12:33",
 "vorgaenger_hash":"000...0","eintrag_hash":"3675..."}
```

### 4.3 Lösch-Einträge

Löschungen erzeugen einen Eintrag `aktion:"geloescht"` mit den
Dateipfaden, den seinerzeit protokollierten Hashwerten und dem
Bezug (`bezug_eintrag_hash`) auf den ursprünglichen
"archiviert"-Eintrag. Der Inhalt des Protokolls wird nie entfernt.

### 4.4 Prüfung

- **Manuell/inhaltlich:** Programm "Übersicht" → "Integrität prüfen".
  Die Prüffunktion verifiziert lückenlose Nummerierung, Hash-Kette
  und Eintrag-Hashes und meldet jede Abweichung (veränderte, fehlende
  oder vertauschte Zeilen).
- **Externe Prüfung:** Die Protokolldatei kann mit jedem Werkzeug
  ausgewertet werden (JSON-Zeilen; Hash-Verkettung wie oben
  beschrieben). Zur Unterstützung liegt die Prüffunktion im Quellcode
  offen (`docuferd/integrity.py`).
- **Empfohlener Prüfrhythmus:** stichprobenartig monatlich,
  vollständig zum Jahresabschluss und bei jedem Export an Dritte
  (Prüfer). Prüfprotokoll-Ausdrucke/Ausgaben sind zum Beleg abzulegen.

### 4.5 Nachweisführung bei einer Prüfung

Für den Nachweis gegenüber einem Prüfer genügt die Herausgabe von:

1. `integritaetsprotokoll.jsonl`
2. den archivierten Dateien (PDF/XML)
3. dieser Verfahrensdokumentation (Beschreibung des
   Hash-Verfahrens) und ggf. der Programmversion (GitHub-Release,
   versionsfest)

Der Prüfer kann rechnerisch nachvollziehen, dass die protokollierten
Hashwerte zu den herausgegebenen Dateien passen und dass das
Protokoll seit Aufzeichnung nicht verändert wurde.

### 4.6 Grenzen des Verfahrens

Echtes "Unveränderbar" auf Dateisystemebene gibt es nicht: Wer
Schreibrechte auf den Archivordner hat, kann das Protokoll technisch
verändern. Die Hash-Kette macht jede solche Manipulation aber
erkennbar. Zusätzlich empfohlen:

- Archivordner mit eingeschränkten NTFS-Rechten (Schreiben ohne
  Vollkontrolle, Löschrecht nur für berechtigte Rollen)
- Versionierte Sicherung (siehe Abschnitt 7), sodass ältere
  Protokollstände vergleichbar bleiben
- Ggf. periodische Übermittlung des Protokoll-Hashwerts an eine
  externe Instanz (z. B. Steuerberater) als Zusatznachweis

## 5. Datenspeicher und Formate

### 5.1 Archivstruktur

```
<Archivordner>/
  <YYYY>/<YYYY-MM>/<Datum>_<Steller>_<Nr>.pdf   (archivierte PDF)
  <YYYY>/<YYYY-MM>/<Datum>_<Steller>_<Nr>.xml   (extrahierte XML)
  index.csv                                     (Archivindex)
  integritaetsprotokoll.jsonl                    (Integritätsprotokoll)
  .docuferd.lock                                 (Sperrdatei)
  einstellungen.txt                              (nur Standardort)
```

Dateinamen werden aus ISO-Datum, Rechnungssteller und
Rechnungsnummer gebildet; Sonderzeichen werden ersetzt, Länge
begrenzt (max. 80 Zeichen je Anteil).

### 5.2 Indexdatei (index.csv)

Semikolon-getrennt, UTF-8 mit BOM, Kopfzeile. Spalten (Version 1.4.0):

`Importzeitpunkt;Datum;Rechnungssteller;Rechnungsnummer;Betrag;Waehrung;Profil;XML-Datei;Originaldatei;Archivdatei;Kaufmann;Leistungszeitraum;Validierung`

Altere Indexdateien ohne Spalte `Validierung` werden weitergelesen;
die Spalte wird beim nächsten Schreiben ergänzt.

### 5.3 Integritätsprotokoll (integritaetsprotokoll.jsonl)

Siehe Abschnitt 4.2. Ein Zeilendurchbruch (beschädigte Zeile) wird
von der Prüfung als Verstoß gemeldet.

## 6. Beschreibbarkeit und Maschinenlesbarkeit

- Alle Belege werden im Ursprungsformat (PDF/A-konforme
  E-Rechnungs-PDFs) und zusätzlich die strukturierte Rechnungs-XML
  maschinenlesbar abgelegt (GoBD-Anforderung: unveränderte Wiedergabe
  des Bildes und Auswertbarkeit der Strukturdaten).
- Metadaten stehen in `index.csv` (direkt auswertbar, z. B. Excel),
  die XML als Originaldatenstruktur.
- Die verwendeten Standards (ZUGFeRD 1.0, ZUGFeRD 2.x/Factur-X,
  XRechnung UBL/CII) sind öffentlich dokumentiert; die Validierung
  erfolgt mit den offiziellen Prüftools (KoSIT-Validator,
  Mustangproject).

## 7. Aufbewahrung und Sicherung

- Der gesamte Archivordner ist die aufbewahrungspflichtige
  Datenhaltung; Aufbewahrungsfrist gemäß AO/HGB (in der Regel 8 bzw.
  10 Jahre).
- Empfehlung: tägliche Sicherung des Archivordners auf ein getrenntes
  Medium; mindestens eine unbeschreibbare (oder versionierte) Kopie,
  um auch Manipulationen an der Protokolldatei über Stände hinweg
  nachweisen zu können.
- Löschungen im laufenden Aufbewahrungszeitraum sind über das
  Integritätsprotokoll nachvollziehbar und zu begründen.

## 8. Zugriffsregelung und Änderungsschutz

- Programmzugriff: Anwender erhalten Schreibzugriff auf das Archiv;
  dadurch besteht technisch die Möglichkeit zur Löschung. Deren
  Nachvollziehbarkeit stellt das Integritätsprotokoll sicher.
- Die integrierte Rechnungsansicht (PDF-/XML-Viewer, ab Version 1.6.0)
  arbeitet ausschließlich lesend auf den archivierten Dateien; sie nimmt
  keine Änderungen an Archivdaten, Index oder Protokoll vor. Über
  "Extern öffnen" werden Dateien ausschließlich im Lesemodus an das
  jeweilige Standardprogramm übergeben.
- Es wird empfohlen, dem Buchhaltungspersonal Vollzugriff und allen
  anderen nur Leserechte auf das Archiv zu erteilen.
- Programmänderungen erfolgen ausschließlich über signierte/geprüfte
  Releases (GitHub-Releases mit Update-Prüfung durch das Programm).

## 9. Zuordnung der GoBD-Formalia

| GoBD-Anforderung | Umsetzung in DocuFeRD 1.6.0 |
|---|---|
| Unveränderbare Wiedergabe des Belegbildes | 1:1-Kopie der E-Rechnungs-PDF (SHA-256-gesichert) |
| Maschinenlesbarkeit der Datenstruktur | Mitarchivierte Original-XML, Metadaten in `index.csv` |
| Vollständigkeit | Protokollierung jedes Imports (Original, PDF, XML) und jeder Löschung |
| Richtigkeit / Sachlichkeit | amtliche Validatoren (KoSIT, Mustangproject), Profile und Prüfergebnis im Index |
| Zeitbezogene Kanzleihaltung | Importzeitpunkt in Index; Zeitstempel je Protokolleintrag |
| Verfügbarkeit während Aufbewahrungsfrist | chronologische Ablage, CSV-Index, Suchfunktion, Netzwerktauglichkeit |
| Schutz vor Veränderung/Löschung | hash-verkettetes Nur-Anhang-Protokoll, Prüffunktion, dokumentierte Löschungen, Zugriffs-/Sicherungsempfehlungen |
| Beschreibung des Verfahrens | diese Dokumentation |
| Zutrittsschutz | Betriebsspezifisch (Windows-Anmeldung); Ergänzung durch Anwenderunternehmen |

## 10. Versionierung des Verfahrens

| Programmversion | Verfahrensänderung |
|---|---|
| 1.0.0 - 1.2.2 | Extraktion und Archivierung, Update-Prüfung, Archivübersicht |
| 1.3.0 | Duplikatprüfung, dokumentiertes Löschen aus der Übersicht |
| 1.4.0 | KoSIT-/Mustangproject-Validierung der XML; SHA-256-Integritätsprotokoll (hash-verkettet, nur-anhängend); Prüffunktion in der Übersicht |
| 1.5.0 | Keine Änderung am Archivverfahren; Bedienoberfläche erweitert (Übersichtsfenster: Maximieren/Wiederherstellen, automatische Fensteranordnung) |
| 1.6.0 | Keine Änderung am Archivverfahren; integrierte Rechnungsansicht (PDF-Viewer über pypdfium2, XML-Viewer mit Suche) zum Anzeigen archivierter Belege ohne externes Programm; rein lesend |

Die für ein Archiv gültige Verfahrensversion ergibt sich aus der
Programmversion, mit der die Einträge erzeugt wurden; ältere
Protokolleinträge bleiben auch nach Programmupdates vollständig
prüfbar, da sich weder Protokollformat noch Prüfverfahren seit
Einführung (1.4.0) geändert haben.
