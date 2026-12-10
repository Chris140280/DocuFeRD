"""Prueft den parallelen Import mehrerer Clients in denselben Archivordner.

Nur fuer Entwicklung/Verifikation - kein Teil der Anwendung.
SPDX-License-Identifier: MIT
Copyright (c) 2025 CHFDev - Christian Franke
"""

import csv
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pikepdf

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from docuferd.core import (  # noqa: E402
    INDEX_COLUMNS,
    analyze_pdf,
    archive_lock,
    import_pdf,
    read_index,
)

CII_2 = """<?xml version="1.0" encoding="UTF-8"?>
<rsm:CrossIndustryInvoice xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100"
  xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100"
  xmlns:udt="urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100">
  <rsm:ExchangedDocumentContext>
    <ram:GuidelineSpecifiedDocumentContextParameter>
      <ram:ID>urn:cen.eu:en16931:2017</ram:ID>
    </ram:GuidelineSpecifiedDocumentContextParameter>
  </rsm:ExchangedDocumentContext>
  <rsm:ExchangedDocument>
    <ram:ID>RE-PAR-0001</ram:ID>
    <ram:IssueDateTime><udt:DateTimeString format="102">20250311</udt:DateTimeString></ram:IssueDateTime>
  </rsm:ExchangedDocument>
  <rsm:SupplyChainTradeTransaction>
    <ram:ApplicableHeaderTradeAgreement>
      <ram:SellerTradeParty><ram:Name>Mueller und Partner GmbH</ram:Name></ram:SellerTradeParty>
      <ram:BuyerTradeParty><ram:Name>Klinik Leipzig AG</ram:Name></ram:BuyerTradeParty>
    </ram:ApplicableHeaderTradeAgreement>
    <ram:ApplicableHeaderTradeSettlement>
      <ram:InvoiceCurrencyCode>EUR</ram:InvoiceCurrencyCode>
      <ram:SpecifiedTradeSettlementHeaderMonetarySummation>
        <ram:GrandTotalAmount>1416.10</ram:GrandTotalAmount>
      </ram:SpecifiedTradeSettlementHeaderMonetarySummation>
    </ram:ApplicableHeaderTradeSettlement>
  </rsm:SupplyChainTradeTransaction>
</rsm:CrossIndustryInvoice>
"""

CLIENTS = 8


def make_invoice_pdf(path: Path, amount: str = "1416.10") -> None:
    xml = CII_2.replace("<ram:GrandTotalAmount>1416.10</ram:GrandTotalAmount>",
                        f"<ram:GrandTotalAmount>{amount}</ram:GrandTotalAmount>")
    with pikepdf.new() as pdf:
        pdf.add_blank_page(page_size=(595, 842))
        pdf.attachments["factur-x.xml"] = xml.encode("utf-8")
        pdf.save(str(path))


def test_mutual_exclusion(archive: Path) -> None:
    """Zweite Sperranfrage auf denselben Ordner muss blockiert werden."""
    with archive_lock(archive, timeout=5):
        try:
            with archive_lock(archive, timeout=0.5):
                raise AssertionError(
                    "Zweite Sperre wurde nicht blockiert - Lock wirkt nicht.")
        except TimeoutError:
            pass
    print("OK   Gegenseitiger Ausschluss der Sperre")


def test_parallel_import(archive: Path, pdfs: list[Path]) -> None:
    """CLIENTS Threads importieren gleichzeitig in denselben Ordner."""
    results = []
    errors: list[Exception] = []

    def worker(pdf: Path):
        try:
            return import_pdf(pdf, archive)
        except Exception as exc:  # pragma: no cover
            errors.append(exc)
            return None

    with ThreadPoolExecutor(max_workers=CLIENTS) as pool:
        results = list(pool.map(worker, pdfs))

    if errors:
        raise AssertionError(f"Threads mit Ausnahme abgebrochen: {errors}")

    failed = [r for r in results if not r.ok]
    if failed:
        raise AssertionError(
            "Importfehler: " + "; ".join(r.message for r in failed))

    # Alle archivierten PDFs muessen existieren und eindeutig benannt sein
    archived = sorted(r.archived_to for r in results)
    if len(set(archived)) != CLIENTS:
        raise AssertionError(f"Namenskollision: {archived}")
    for p in archived:
        if not p.exists() or p.stat().st_size == 0:
            raise AssertionError(f"Archivdatei fehlt/leer: {p}")

    # Index-CSV: genau eine Kopfzeile + CLIENTS Eintraege, alle vollständig
    rows = read_index(archive)
    if len(rows) != CLIENTS:
        raise AssertionError(f"Index hat {len(rows)} Zeilen, erwartet {CLIENTS}")
    with (archive / "index.csv").open("r", newline="", encoding="utf-8-sig") as fh:
        raw = list(csv.reader(fh, delimiter=";"))
    if raw[0] != list(INDEX_COLUMNS):
        raise AssertionError(f"Kopfzeile falsch/doppelt: {raw[0]}")
    if any(len(r) != len(INDEX_COLUMNS) for r in raw[1:]):
        raise AssertionError("Zeile mit falscher Spaltenzahl - CSV verschnitten")

    print(f"OK   {CLIENTS} parallele Importe: keine Kollisionen, Index intakt")


def main():
    tmp = Path(tempfile.mkdtemp(prefix="docuferd_parallel_test_"))
    sources = tmp / "eingang"
    sources.mkdir()
    archive = tmp / "archiv"

    pdfs = []
    for i in range(CLIENTS):
        p = sources / f"client{i}_rechnung.pdf"
        # Eindeutiger Betrag pro Client: gleicher Dateiname im Archiv
        # (Kollisionstest bleibt erhalten), aber keine "bereits importiert"-
        # Ueberspringung, die seit 1.3.0 gleiche Rechnungen erkennt.
        make_invoice_pdf(p, amount=f"1416.{10 + i:02d}")
        pdfs.append(p)
    assert analyze_pdf(pdfs[0]) is not None, "Test-PDF muss eine E-Rechnung sein"

    test_mutual_exclusion(archive)
    test_parallel_import(archive, pdfs)

    print("\nAlle Parallelitaets-Tests durchgelaufen. Ausgabe:", tmp)


if __name__ == "__main__":
    main()
