"""Kernlogik von DocuFeRD: XML-Extraktion, Metadaten-Parsing, Archivierung.

Unterstützte Standards:
  - ZUGFeRD 1.0 (CII, urn:ferd:CrossIndustryDocument:invoice:1p0)
  - ZUGFeRD 2.x / Factur-X (CII, urn:un:unece:uncefact:data:standard:...)
  - XRechnung / UBL (urn:oasis:names:specification:ubl:schema:xsd:Invoice-2)

SPDX-License-Identifier: MIT
Copyright (c) 2025 CHFDev - Christian Franke
"""

from __future__ import annotations

import csv
import os
import re
import shutil
import time
import unicodedata
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Iterable
from xml.etree import ElementTree as ET

import pikepdf

from docuferd import integrity
from docuferd import validation as kosit

try:  # Windows: Byte-Bereichssperren (funktioniert auch auf SMB-Freigaben)
    import msvcrt
except ImportError:  # POSIX
    msvcrt = None

try:
    import fcntl
except ImportError:
    fcntl = None

# Bekannte Dateinamen eingebetteter E-Rechnungs-XMLs (nach Priorität)
KNOWN_XML_NAMES = (
    "factur-x.xml",
    "facturx.xml",
    "zugferd-invoice.xml",
    "zugferd_invoice.xml",
    "ZUGFeRD-invoice.xml",
    "ZUGFeRD1-EP.xml",
    "xrechnung.xml",
    "XRechnung.xml",
    "einvoice.xml",
    "einvoicing.xml",
    "factur-p.xml",
    "order-x.xml",
)

CII_NS = "urn:un:unece:uncefact:data:standard:"
FERD_NS = "urn:ferd:CrossIndustryDocument:invoice:1p0:"
UBL_NS = "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"

INDEX_FILENAME = "index.csv"
LOCK_FILENAME = ".docuferd.lock"
LOCK_TIMEOUT = 120.0  # Sekunden, wie lange auf die Sperre gewartet wird
INDEX_COLUMNS = (
    "Importzeitpunkt",
    "Datum",
    "Rechnungssteller",
    "Rechnungsnummer",
    "Betrag",
    "Waehrung",
    "Profil",
    "XML-Datei",
    "Originaldatei",
    "Archivdatei",
    "Kaufmann",
    "Leistungszeitraum",
    "Validierung",
)


@dataclass
class InvoiceMeta:
    """Extrahierte Metadaten einer E-Rechnung."""

    source_pdf: Path
    xml_name: str = ""
    profile: str = ""
    number: str = ""
    issue_date: str = ""          # ISO YYYY-MM-DD
    seller: str = ""
    buyer: str = ""
    total: str = ""
    currency: str = ""
    kaufmann: str = ""            # zusätzlicher Sortierschlüssel (Anfangsbuchstabe)
    period: str = ""              # Leistungszeitraum
    xml_content: bytes | None = field(default=None, repr=False)

    @property
    def date_key(self) -> str:
        return self.issue_date or "0000-00-00"


@dataclass
class ImportResult:
    """Ergebnis eines PDF-Imports."""

    pdf: Path
    ok: bool
    meta: InvoiceMeta | None = None
    archived_to: Path | None = None
    xml_saved_to: Path | None = None
    message: str = ""
    skipped: bool = False   # True: bereits importiert, wurde übersprungen
    validation_status: str = ""   # siehe docuferd.validation ("" = ungeprüft)
    validation_message: str = ""
    sha256_pdf: str = ""          # Hash der archivierten PDF
    sha256_xml: str = ""          # Hash der archivierten XML
    sha256_original: str = ""     # Hash der Originaldatei (falls vorhanden)


# --------------------------------------------------------------------------
# XML-Extraktion aus PDF
# --------------------------------------------------------------------------

def _iter_embedded_files(pdf: pikepdf.Pdf) -> Iterable[tuple[str, bytes]]:
    """Liefert alle eingebetteten Dateien des PDFs als (Name, Bytes)."""
    seen: set[int] = set()
    try:
        attachments = pdf.attachments
    except Exception:
        attachments = ()
    for att in attachments:
        try:
            name = att.filename or ""
            for payload in att.get_data():
                if id(payload) not in seen:
                    seen.add(id(payload))
                    yield name, payload
        except Exception:
            continue

    # Fallback über den Names/EmbeddedFiles-Baum (deckt alte ZUGFeRD 1.0 ab)
    try:
        names = pdf.Root.Names
        ef = names.EmbeddedFiles
        tree_names = ef.Names
    except Exception:
        return
    if tree_names is None:
        return
    items = list(tree_names)
    for i in range(0, len(items) - 1, 2):
        label = str(items[i])
        try:
            filespec = items[i + 1]
            stream = filespec.EF.F
            data = bytes(stream.read_bytes())
        except Exception:
            continue
        if id(data) not in seen:
            seen.add(id(data))
            yield label, data


def _looks_like_invoice_xml(name: str, data: bytes) -> bool:
    if name and name.lower().endswith(".xml"):
        return True
    head = data[:2048].lstrip()
    return head.startswith(b"<?xml") or head.startswith(b"<")


def extract_invoice_xml(pdf_path: Path) -> tuple[bytes, str] | None:
    """Extrahiert die E-Rechnungs-XML aus einer PDF-Datei.

    Rückgabe: (xml_bytes, name_des_anhangs) oder None, wenn nichts gefunden.
    """
    with pikepdf.open(str(pdf_path)) as pdf:
        candidates: list[tuple[str, bytes]] = []
        for name, data in _iter_embedded_files(pdf):
            if data and _looks_like_invoice_xml(name, data):
                candidates.append((name or "unbekannt.xml", data))

    if not candidates:
        return None

    # 1) Bekannte ZUGFeRD/Factur-X-Dateinamen bevorzugen
    lower_map = {name.lower(): (name, data) for name, data in candidates}
    for known in KNOWN_XML_NAMES:
        if known.lower() in lower_map:
            name, data = lower_map[known.lower()]
            return data, name

    # 2) Sonst: erstes XML, das wie eine Rechnung aussieht
    for name, data in candidates:
        try:
            root_tag = ET.fromstring(data).tag
        except ET.ParseError:
            continue
        if isinstance(root_tag, str) and (
            "Invoice" in root_tag
            or "CrossIndustryInvoice" in root_tag
            or root_tag.startswith("{%s" % FERD_NS)
        ):
            return data, name

    # 3) Notfalls das erste gefundene XML
    return candidates[0]


# --------------------------------------------------------------------------
# Metadaten-Parsing (CII und UBL)
# --------------------------------------------------------------------------

def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _findtext_by_local(root: ET.Element, path: tuple[str, ...]) -> str:
    """Sucht Elemente anhand ihrer lokalen Namen (namespace-unabhängig)."""
    current = [root]
    for step in path:
        nxt = []
        for el in current:
            for child in el:
                if _local(child.tag) == step:
                    nxt.append(child)
        current = nxt
        if not current:
            return ""
    for el in current:
        text = (el.text or "").strip()
        if text:
            return text
    return ""


def _first_text(root: ET.Element, paths: tuple[str, ...]) -> str:
    """Sucht über mehrere Pfadvarianten (CII 2.x und ZUGFeRD 1.0)."""
    if not isinstance(paths[0], tuple):
        return _findtext_by_local(root, paths)
    for path in paths:
        text = _findtext_by_local(root, path)
        if text:
            return text
    return ""


def _parse_cii(root: ET.Element) -> dict:
    d: dict = {}
    d["number"] = _first_text(root, (
        ("ExchangedDocument", "ID"),
        ("HeaderExchangedDocument", "ID"),
    ))
    d["issue_date"] = _first_text(root, (
        ("ExchangedDocument", "IssueDateTime", "DateTimeString"),
        ("HeaderExchangedDocument", "IssueDateTime", "DateTimeString"),
    ))
    d["seller"] = _first_text(root, (
        ("SupplyChainTradeTransaction", "ApplicableHeaderTradeAgreement",
         "SellerTradeParty", "Name"),
        ("SpecifiedSupplyChainTransaction", "ApplicableSupplyChainTradeAgreement",
         "SellerTradeParty", "Name"),
    ))
    d["buyer"] = _first_text(root, (
        ("SupplyChainTradeTransaction", "ApplicableHeaderTradeAgreement",
         "BuyerTradeParty", "Name"),
        ("SpecifiedSupplyChainTransaction", "ApplicableSupplyChainTradeAgreement",
         "BuyerTradeParty", "Name"),
    ))
    d["total"] = _first_text(root, (
        ("SupplyChainTradeTransaction", "ApplicableHeaderTradeSettlement",
         "SpecifiedTradeSettlementHeaderMonetarySummation", "GrandTotalAmount"),
        ("SpecifiedSupplyChainTransaction", "ApplicableSupplyChainTradeSettlement",
         "SpecifiedTradeSettlementHeaderMonetarySummation", "GrandTotalAmount"),
    ))
    if not d["total"]:
        d["total"] = _first_text(root, (
            ("SupplyChainTradeTransaction", "ApplicableHeaderTradeSettlement",
             "SpecifiedTradeSettlementHeaderMonetarySummation", "TaxBasisTotalAmount"),
            ("SpecifiedSupplyChainTransaction", "ApplicableSupplyChainTradeSettlement",
             "SpecifiedTradeSettlementHeaderMonetarySummation", "TaxBasisTotalAmount"),
        ))
    d["currency"] = _first_text(root, (
        ("SupplyChainTradeTransaction", "ApplicableHeaderTradeSettlement",
         "InvoiceCurrencyCode"),
        ("SpecifiedSupplyChainTransaction", "ApplicableSupplyChainTradeSettlement",
         "InvoiceCurrencyCode"),
    ))
    d["period"] = _first_text(root, (
        ("SupplyChainTradeTransaction", "ApplicableHeaderTradeSettlement",
         "BillingSpecifiedPeriod", "StartDateTime", "DateTimeString"),
        ("SpecifiedSupplyChainTransaction", "ApplicableSupplyChainTradeSettlement",
         "BillingSpecifiedPeriod", "StartDateTime", "DateTimeString"),
    ))
    end = _first_text(root, (
        ("SupplyChainTradeTransaction", "ApplicableHeaderTradeSettlement",
         "BillingSpecifiedPeriod", "EndDateTime", "DateTimeString"),
        ("SpecifiedSupplyChainTransaction", "ApplicableSupplyChainTradeSettlement",
         "BillingSpecifiedPeriod", "EndDateTime", "DateTimeString"),
    ))
    if end:
        d["period"] = f"{d['period']} - {end}" if d["period"] else end

    # Profil anhand des Guideline-Dokuments bzw. Namespace erkennen
    d["profile"] = _detect_cii_profile(root)
    return d


def _detect_cii_profile(root: ET.Element) -> str:
    raw = ET.tostring(root, encoding="unicode")[:4000]
    if "ferd:CrossIndustryDocument" in raw or FERD_NS in raw:
        return "ZUGFeRD 1.0"
    for m in re.finditer(r"urn:ferd:[^\"'\s>]+", raw):
        return "ZUGFeRD 1.0"
    for m in re.finditer(r"urn:cen.eu:en16931[^\"'\s>]*", raw):
        part = m.group(0)
        for prof in ("EN16931", "COMFORT", "BASICWL", "BASIC", "MINIMUM"):
            if prof.lower() in part.lower():
                return f"Factur-X {prof}"
        return "Factur-X EN16931"
    if "factur-x" in raw.lower() or "facturx" in raw.lower():
        return "Factur-X"
    if "xr" in raw.lower() and "un:unece" in raw:
        return "XRechnung (CII)"
    return "CII"


def _parse_ubl(root: ET.Element) -> dict:
    d: dict = {}
    d["number"] = _first_text(root, ("ID",))
    d["issue_date"] = _first_text(root, ("IssueDate",))
    if not d["issue_date"]:
        d["issue_date"] = _first_text(root, ("IssueTime",))
    d["seller"] = _first_text(root, ("AccountingSupplierParty", "Party", "Name"))
    if not d["seller"]:
        d["seller"] = _first_text(root, ("AccountingSupplierParty", "Party",
                                         "PartyLegalEntity", "RegistrationName"))
    d["buyer"] = _first_text(root, ("AccountingCustomerParty", "Party", "Name"))
    if not d["buyer"]:
        d["buyer"] = _first_text(root, ("AccountingCustomerParty", "Party",
                                        "PartyLegalEntity", "RegistrationName"))
    d["total"] = _first_text(root, ("LegalMonetaryTotal", "PayableAmount"))
    if not d["total"]:
        d["total"] = _first_text(root, ("LegalMonetaryTotal", "TaxInclusiveAmount"))
    d["currency"] = _first_text(root, ("DocumentCurrencyCode",))
    start = _first_text(root, ("InvoicePeriod", "StartDate"))
    end = _first_text(root, ("InvoicePeriod", "EndDate"))
    d["period"] = f"{start} - {end}" if start and end else (start or end)

    raw = ET.tostring(root, encoding="unicode")[:2000]
    d["profile"] = "XRechnung (UBL)" if "xrechnung" in raw.lower() else "UBL Invoice"
    return d


def parse_invoice_xml(xml_content: bytes, source_pdf: Path,
                      xml_name: str = "") -> InvoiceMeta | None:
    """Parst E-Rechnungs-XML (CII oder UBL) und liefert die Metadaten."""
    try:
        root = ET.fromstring(xml_content)
    except ET.ParseError:
        return None

    root_local = _local(root.tag)
    if root_local == "Invoice" or root.tag.startswith("{%s" % UBL_NS):
        fields = _parse_ubl(root)
    elif root_local == "CrossIndustryDocument" or root_local == "CrossIndustryInvoice":
        fields = _parse_cii(root)
    else:
        return None

    issue = _normalize_date(fields.get("issue_date", ""))
    seller = _clean(fields.get("seller", ""))
    total = _clean_number(fields.get("total", ""))
    return InvoiceMeta(
        source_pdf=source_pdf,
        xml_name=xml_name,
        profile=fields.get("profile", ""),
        number=_clean(fields.get("number", "")),
        issue_date=issue,
        seller=seller,
        buyer=_clean(fields.get("buyer", "")),
        total=total,
        currency=_clean(fields.get("currency", "")),
        kaufmann=seller[0].upper() if seller and seller[0].isalpha() else "#",
        period=_clean(fields.get("period", "")),
        xml_content=xml_content,
    )


def _clean(value: str) -> str:
    return unicodedata.normalize("NFKC", value).strip()


def _clean_number(value: str) -> str:
    value = _clean(value)
    if not value:
        return ""
    try:
        return f"{float(value.replace(',', '.')):.2f}"
    except ValueError:
        return value


def _normalize_date(value: str) -> str:
    """Bringt diverse Datumsformate auf ISO YYYY-MM-DD."""
    value = _clean(value)
    if not value:
        return ""
    m = re.match(r"^(\d{4})-?(\d{2})-?(\d{2})", value)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
        except ValueError:
            return value
    for fmt in ("%d.%m.%Y", "%d/%m/%Y", "%d-%m-%Y", "%Y%m%d"):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            continue
    return value


def analyze_pdf(pdf_path: Path) -> InvoiceMeta | None:
    """Extrahiert und parst die E-Rechnung aus einer PDF-Datei."""
    found = extract_invoice_xml(pdf_path)
    if not found:
        return None
    xml_bytes, xml_name = found
    return parse_invoice_xml(xml_bytes, pdf_path, xml_name)


# --------------------------------------------------------------------------
# Archivierung
# --------------------------------------------------------------------------

@contextmanager
def archive_lock(archive_root: Path, timeout: float = LOCK_TIMEOUT):
    """Advisory Lock für parallelen Zugriff mehrerer Clients auf ein Archiv.

    Erzeugt eine Lock-Datei (<archive_root>/.docuferd.lock) und sperrt sie
    exklusiv: unter Windows per msvcrt.locking (wirkt auch über
    SMB-Netzwerkfreigaben hinweg), unter POSIX per fcntl.flock.
    Wartet bis zu `timeout` Sekunden, danach TimeoutError.
    """
    if msvcrt is None and fcntl is None:
        yield  # kein Sperrmechanismus verfügbar -> ohne Sperre weiterarbeiten
        return

    archive_root.mkdir(parents=True, exist_ok=True)
    lock_path = archive_root / LOCK_FILENAME
    fh = open(lock_path, "a+")
    deadline = time.monotonic() + timeout
    try:
        while True:
            try:
                if msvcrt is not None:
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise TimeoutError(
                        f"Archivordner '{archive_root}' ist von einem anderen "
                        f"Client belegt (Wartezeit {timeout:.0f} s überschritten)."
                    )
                time.sleep(0.1)
        try:
            yield
        finally:
            try:
                if msvcrt is not None:
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(fh, fcntl.LOCK_UN)
            except OSError:
                pass  # Sperre wird beim Schließen des Handles ohnehin freigegeben
    finally:
        fh.close()


def _safe_filename(text: str, fallback: str) -> str:
    text = _clean(text)
    text = re.sub(r"[\\/:*?\"<>|\r\n\t]+", "_", text).strip(" ._")
    return text[:80] if text else fallback


def build_archive_name(meta: InvoiceMeta) -> str:
    """Erzeugt den sortierfreundlichen Dateinamen: Datum_Steller_Nr.pdf."""
    parts = [
        meta.date_key,
        _safe_filename(meta.seller, "Unbekannter_Steller"),
        _safe_filename(meta.number, "ohne_Nummer"),
    ]
    return "_".join(parts)


def archive_invoice(meta: InvoiceMeta, archive_root: Path,
                    keep_xml: bool = True,
                    move_instead_of_copy: bool = False) -> tuple[Path, Path | None]:
    """Kopiert die PDF (und optional die XML) ins chronologische Archiv.

    Struktur: <archive_root>/<YYYY>/<YYYY-MM>/<Datum_Steller_Nr>.pdf
    """
    year = meta.issue_date[:4] if len(meta.issue_date) >= 4 and meta.issue_date[:4].isdigit() else "Ohne-Datum"
    month = meta.issue_date[:7] if len(meta.issue_date) >= 7 else "Ohne-Datum"
    dest_dir = archive_root / year / month
    dest_dir.mkdir(parents=True, exist_ok=True)

    base = build_archive_name(meta)
    dest_pdf = dest_dir / f"{base}.pdf"
    counter = 2
    while dest_pdf.exists():
        dest_pdf = dest_dir / f"{base}_{counter}.pdf"
        counter += 1

    if move_instead_of_copy:
        shutil.move(str(meta.source_pdf), str(dest_pdf))
    else:
        shutil.copy2(str(meta.source_pdf), str(dest_pdf))

    xml_path = None
    if keep_xml and meta.xml_content:
        xml_path = dest_pdf.with_suffix(".xml")
        xml_path.write_bytes(meta.xml_content)

    return dest_pdf, xml_path


def append_index(archive_root: Path, result: ImportResult) -> None:
    """Hängt einen Eintrag an die Archiv-Indexdatei (CSV) an."""
    archive_root.mkdir(parents=True, exist_ok=True)
    index_path = archive_root / INDEX_FILENAME
    is_new = not index_path.exists()
    meta = result.meta
    row = {
        "Importzeitpunkt": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "Datum": meta.issue_date if meta else "",
        "Rechnungssteller": meta.seller if meta else "",
        "Rechnungsnummer": meta.number if meta else "",
        "Betrag": meta.total if meta else "",
        "Waehrung": meta.currency if meta else "",
        "Profil": meta.profile if meta else "",
        "XML-Datei": str(result.xml_saved_to) if result.xml_saved_to else "",
        "Originaldatei": str(result.pdf),
        "Archivdatei": str(result.archived_to) if result.archived_to else "",
        "Kaufmann": meta.kaufmann if meta else "",
        "Leistungszeitraum": meta.period if meta else "",
        "Validierung": result.validation_status,
    }
    with index_path.open("a", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=INDEX_COLUMNS, delimiter=";")
        if is_new:
            writer.writeheader()
        writer.writerow(row)


def _read_index_rows(archive_root: Path) -> list[dict]:
    """Liest die Index-CSV ohne eigene Sperre.

    Der Aufrufer muss die Archivsperre halten (oder wissen, dass keine
    anderen Clients gleichzeitig schreiben).
    """
    index_path = archive_root / INDEX_FILENAME
    if not index_path.exists():
        return []
    with index_path.open("r", newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh, delimiter=";")
        return list(reader)


def read_index(archive_root: Path) -> list[dict]:
    """Liest die Archiv-Indexdatei zurück (leer, wenn nicht vorhanden).

    Nimmt kurz die Archivsperre, um keinen halben CSV-Eintrag zu lesen,
    während ein anderer Client gerade importiert.
    """
    if not (archive_root / INDEX_FILENAME).exists():
        return []
    with archive_lock(archive_root):
        return _read_index_rows(archive_root)


# --------------------------------------------------------------------------
# Duplikate und bereits importierte Rechnungen erkennen
# --------------------------------------------------------------------------

def duplicate_key_of_row(row: dict) -> tuple:
    """Schlüssel zur Duplikat-Erkennung aus einer Index-Zeile."""
    return (
        (row.get("Datum") or "").strip().lower(),
        (row.get("Rechnungssteller") or "").strip().lower(),
        (row.get("Rechnungsnummer") or "").strip().lower(),
        (row.get("Betrag") or "").strip(),
    )


def duplicate_key_of_meta(meta: InvoiceMeta) -> tuple:
    """Schlüssel zur Duplikat-Erkennung aus Metadaten einer PDF."""
    return (
        (meta.issue_date or "").strip().lower(),
        (meta.seller or "").strip().lower(),
        (meta.number or "").strip().lower(),
        (meta.total or "").strip(),
    )


def _key_is_meaningful(key: tuple) -> bool:
    """Leere Schlüssel (alles leer) gelten nicht als Duplikat."""
    return any(field for field in key)


def is_already_imported(archive_root: Path, meta: InvoiceMeta) -> bool:
    """Prüft, ob dieselbe Rechnung bereits im Index steht.

    Wichtig: Der Aufrufer muss die Archivsperre halten. Als bereits
    importiert gilt ein Eintrag, dessen archivierte PDF noch existiert
    (oder dessen Archivpfad unbekannt ist).
    """
    key = duplicate_key_of_meta(meta)
    if not _key_is_meaningful(key):
        return False
    for row in _read_index_rows(archive_root):
        if duplicate_key_of_row(row) == key:
            archived = (row.get("Archivdatei") or "").strip()
            if not archived or Path(archived).exists():
                return True
    return False


def find_duplicate_rows(rows: list[dict]) -> set[int]:
    """Liefert die Indizes aller Zeilen, die Duplikate voneinander sind.

    Duplikat = gleiche Kombination aus Datum, Rechnungssteller,
    Rechnungsnummer und Betrag. Zeilen ohne aussagekräftige Metadaten
    (alles leer) werden ignoriert.
    """
    counts: dict[tuple, int] = {}
    for row in rows:
        key = duplicate_key_of_row(row)
        if _key_is_meaningful(key):
            counts[key] = counts.get(key, 0) + 1
    return {
        i for i, row in enumerate(rows)
        if counts.get(duplicate_key_of_row(row), 0) > 1
    }


# --------------------------------------------------------------------------
# Löschen aus dem Archiv
# --------------------------------------------------------------------------

def _row_identity(row: dict) -> tuple:
    """Identifiziert eine Index-Zeile eindeutig über alle Spalten."""
    return tuple((row.get(col) or "") for col in INDEX_COLUMNS)


def delete_index_rows(archive_root: Path, rows_to_delete: list[dict],
                      delete_files: bool = True) -> tuple[int, list[str]]:
    """Entfernt Zeilen aus der Index-CSV und löscht die archivierten Dateien.

    Löscht die archivierte PDF samt zugehöriger XML; die Originaldatei am
    ursprünglichen Ort wird nie angefasst. Nimmt die Archivsperre, damit
    parallele Clients keinen halben Index lesen.
    Rückgabe: (Anzahl gelöschter Indexzeilen, Liste nicht löschbarer Dateien).
    """
    targets = {_row_identity(row) for row in rows_to_delete}
    errors: list[str] = []

    with archive_lock(archive_root):
        all_rows = _read_index_rows(archive_root)
        keep = [row for row in all_rows if _row_identity(row) not in targets]
        removed = [row for row in all_rows if _row_identity(row) in targets]

        index_path = archive_root / INDEX_FILENAME
        tmp_path = index_path.with_suffix(".csv.tmp")
        with tmp_path.open("w", newline="", encoding="utf-8-sig") as fh:
            writer = csv.DictWriter(fh, fieldnames=INDEX_COLUMNS, delimiter=";")
            writer.writeheader()
            writer.writerows(keep)
        os.replace(str(tmp_path), str(index_path))

        if delete_files:
            for row in removed:
                archived = (row.get("Archivdatei") or "").strip()
                if not archived:
                    continue
                archive_file = Path(archived)
                try:
                    if archive_file.exists():
                        archive_file.unlink()
                    xml_file = archive_file.with_suffix(".xml")
                    if xml_file.exists():
                        xml_file.unlink()
                except OSError as exc:
                    errors.append(f"{archive_file}: {exc}")

        # Löschung ins Integritätsprotokoll schreiben (Nur-Anhängen)
        try:
            integrity.log_deleted(archive_root, removed)
        except Exception:
            pass  # Protokoll ist Zusatzsicherung, Löschen bleibt gültig

    return len(removed), errors


def import_pdf(pdf_path: Path, archive_root: Path,
               keep_xml: bool = True,
               move_instead_of_copy: bool = False) -> ImportResult:
    """Gesamtablauf: analysieren, archivieren, indizieren."""
    try:
        meta = analyze_pdf(pdf_path)
    except Exception as exc:  # defekte/kodierte PDFs nicht abstürzen lassen
        return ImportResult(pdf=pdf_path, ok=False, message=f"Fehler beim Lesen: {exc}")

    if meta is None:
        return ImportResult(
            pdf=pdf_path, ok=False,
            message="Keine E-Rechnungs-XML (ZUGFeRD/Factur-X/XRechnung) gefunden.",
        )

    # KoSIT-Validierung der eingebetteten XML (außerhalb der Archivsperre,
    # da der Java-Aufruf einige Sekunden dauern kann)
    validation = kosit.validate_invoice_xml(meta.xml_content or b"")

    try:
        # Gesamte Archivierung + Indizierung unter einer Sperre, damit
        # mehrere Clients parallel in denselben Ordner importieren können
        # (verhindert Namenskollisionen und kaputte Index-CSV).
        with archive_lock(archive_root):
            # Bereits importierte Rechnungen überspringen
            if is_already_imported(archive_root, meta):
                return ImportResult(
                    pdf=pdf_path, ok=True, meta=meta, skipped=True,
                    message="Bereits importiert - übersprungen.",
                )
            # Hash der Originaldatei vor der Archivierung sichern
            # (beim Verschieben ist sie danach am Ursprungsort weg)
            try:
                sha256_original = integrity.compute_sha256(pdf_path)
            except OSError:
                sha256_original = ""
            archived_to, xml_saved_to = archive_invoice(
                meta, archive_root, keep_xml=keep_xml, move_instead_of_copy=move_instead_of_copy,
            )
            result = ImportResult(pdf=pdf_path, ok=True, meta=meta,
                                  archived_to=archived_to, xml_saved_to=xml_saved_to,
                                  message="Import erfolgreich.",
                                  validation_status=validation.status,
                                  validation_message=validation.message,
                                  sha256_original=sha256_original)
            try:
                result.sha256_pdf = integrity.compute_sha256(archived_to)
            except OSError:
                pass
            if xml_saved_to is not None:
                try:
                    result.sha256_xml = integrity.compute_sha256(xml_saved_to)
                except OSError:
                    pass
            try:
                append_index(archive_root, result)
            except Exception:
                pass  # Index ist Zusatzinformation, Import bleibt gültig
            # Integritätsprotokoll: SHA-256 + Zeitstempel + Dateinamen
            # nur-anhängend festhalten (Prüfnachweis)
            try:
                integrity.log_archived(
                    archive_root,
                    original_file=str(pdf_path),
                    archive_pdf=str(archived_to),
                    archive_xml=str(xml_saved_to) if xml_saved_to else "",
                    sha256_original=sha256_original,
                    sha256_pdf=result.sha256_pdf,
                    sha256_xml=result.sha256_xml,
                    validation=validation.status,
                )
            except Exception:
                pass  # Protokoll ist Zusatzsicherung, Import bleibt gültig
            if validation.status == kosit.INVALID:
                result.message = ("Import erfolgreich, aber KoSIT-Validierung "
                                  "fehlgeschlagen.")
    except Exception as exc:
        return ImportResult(pdf=pdf_path, ok=False, meta=meta,
                            message=f"Archivierung fehlgeschlagen: {exc}")
    return result


def import_many(paths: Iterable[Path], archive_root: Path, keep_xml: bool = True,
                move_instead_of_copy: bool = False,
                progress_callback=None):
    """Importiert mehrere PDFs und liefert die Ergebnisse als Liste."""
    results = []
    for path in paths:
        results.append(import_pdf(path, archive_root,
                                  keep_xml=keep_xml,
                                  move_instead_of_copy=move_instead_of_copy))
        if progress_callback is not None:
            progress_callback(results[-1])
    return results


def collect_pdfs(folder: Path, recursive: bool = True) -> list[Path]:
    """Sammelt alle PDF-Dateien eines Ordners ein."""
    pattern = "**/*.pdf" if recursive else "*.pdf"
    files = [p for p in folder.glob(pattern)
             if p.is_file() and not p.name.startswith("~$")]
    return sorted(files, key=lambda p: str(p).lower())
