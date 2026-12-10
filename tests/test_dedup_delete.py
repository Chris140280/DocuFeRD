"""Prueft Duplikat-Erkennung, Ueberspringen bereits importierter Rechnungen
und das Loeschen von Indexeintraegen.

Nur fuer Entwicklung/Verifikation - kein Teil der Anwendung.
SPDX-License-Identifier: MIT
Copyright (c) 2025 CHFDev - Christian Franke
"""

import sys
import tempfile
from pathlib import Path

import pikepdf

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from docuferd.core import (  # noqa: E402
    delete_index_rows,
    find_duplicate_rows,
    import_pdf,
    read_index,
)

CII = """<?xml version="1.0" encoding="UTF-8"?>
<rsm:CrossIndustryInvoice xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100"
  xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100"
  xmlns:udt="urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100">
  <rsm:ExchangedDocument>
    <ram:ID>{number}</ram:ID>
    <ram:IssueDateTime><udt:DateTimeString format="102">20250311</udt:DateTimeString></ram:IssueDateTime>
  </rsm:ExchangedDocument>
  <rsm:SupplyChainTradeTransaction>
    <ram:ApplicableHeaderTradeAgreement>
      <ram:SellerTradeParty><ram:Name>Mueller und Partner GmbH</ram:Name></ram:SellerTradeParty>
    </ram:ApplicableHeaderTradeAgreement>
    <ram:ApplicableHeaderTradeSettlement>
      <ram:InvoiceCurrencyCode>EUR</ram:InvoiceCurrencyCode>
      <ram:SpecifiedTradeSettlementHeaderMonetarySummation>
        <ram:GrandTotalAmount>{amount}</ram:GrandTotalAmount>
      </ram:SpecifiedTradeSettlementHeaderMonetarySummation>
    </ram:ApplicableHeaderTradeSettlement>
  </rsm:SupplyChainTradeTransaction>
</rsm:CrossIndustryInvoice>
"""


def make_invoice_pdf(path: Path, number: str, amount: str) -> None:
    xml = CII.format(number=number, amount=amount)
    with pikepdf.new() as pdf:
        pdf.add_blank_page(page_size=(595, 842))
        pdf.attachments["factur-x.xml"] = xml.encode("utf-8")
        pdf.save(str(path))


def test_skip_already_imported(archive: Path, sources: Path) -> None:
    """Zweiter Import derselben Rechnung wird uebersprungen."""
    pdf = sources / "re-001.pdf"
    make_invoice_pdf(pdf, "RE-001", "100.00")

    first = import_pdf(pdf, archive)
    assert first.ok and not first.skipped, first.message

    second = import_pdf(pdf, archive)
    assert second.ok, second.message
    assert second.skipped, "Zweiter Import wurde nicht uebersprungen"
    assert second.archived_to is None

    rows = read_index(archive)
    assert len(rows) == 1, f"Index soll 1 Zeile haben, hat {len(rows)}"
    print("OK   Bereits importierte Rechnung wird beim Import uebersprungen")


def test_different_invoice_not_skipped(archive: Path, sources: Path) -> None:
    """Eine andere Rechnung (andere Nummer) wird normal importiert."""
    pdf = sources / "re-002.pdf"
    make_invoice_pdf(pdf, "RE-002", "200.00")
    result = import_pdf(pdf, archive)
    assert result.ok and not result.skipped, result.message
    assert len(read_index(archive)) == 2
    print("OK   Abweichende Rechnung wird nicht uebersprungen")


def test_find_duplicates(archive: Path, sources: Path) -> None:
    """find_duplicate_rows markiert beide Zeilen eines Doppelntrags."""
    # Zweite Indexzeile derselben Rechnung eintragen (Altbestand vor der
    # Skip-Funktion, z. B. frueher doppelt importiert)
    index = archive / "index.csv"
    text = index.read_text(encoding="utf-8-sig")
    lines = text.splitlines()
    dup_line = next(l for l in lines if "RE-001" in l)
    with index.open("a", newline="", encoding="utf-8-sig") as fh:
        fh.write(dup_line + "\r\n")

    rows = read_index(archive)
    dups = find_duplicate_rows(rows)
    assert len(dups) == 2, f"Erwartet 2 Duplikatzeilen, gefunden {dups}"
    print("OK   Duplikate in der Uebersicht werden erkannt")


def test_delete_rows(archive: Path, sources: Path) -> None:
    """Loeschen entfernt Indexzeilen und die archivierten Dateien."""
    rows = read_index(archive)
    # Beide Duplikatzeilen von RE-001 loeschen
    to_delete = [row for row in rows if row["Rechnungsnummer"] == "RE-001"]
    before = {row["Archivdatei"] for row in to_delete}
    assert all(Path(p).exists() for p in before)
    deleted, errors = delete_index_rows(archive, to_delete)
    assert deleted == 2, f"Erwartet 2 geloeschte Zeilen, waren {deleted}"
    assert not errors, errors

    remaining = read_index(archive)
    assert len(remaining) == 1
    assert remaining[0]["Rechnungsnummer"] == "RE-002"

    for p in before:
        assert not Path(p).exists(), f"Archivdatei noch vorhanden: {p}"
        assert not Path(p).with_suffix(".xml").exists(), \
            f"Archiv-XML noch vorhanden: {p}"

    # Geloeschte Rechnung kann erneut importiert werden
    pdf = sources / "re-001.pdf"
    again = import_pdf(pdf, archive)
    assert again.ok and not again.skipped, again.message
    assert len(read_index(archive)) == 2
    print("OK   Loeschen entfernt Indexzeilen + Archivdateien; "
              "Reimport ist danach moeglich")


def main():
    tmp = Path(tempfile.mkdtemp(prefix="docuferd_dedup_test_"))
    sources = tmp / "eingang"
    sources.mkdir()
    archive = tmp / "archiv"

    test_skip_already_imported(archive, sources)
    test_different_invoice_not_skipped(archive, sources)
    test_find_duplicates(archive, sources)
    test_delete_rows(archive, sources)

    print("\nAlle Dedup-/Loesch-Tests durchgelaufen. Ausgabe:", tmp)


if __name__ == "__main__":
    main()
