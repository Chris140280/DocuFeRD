"""Erzeugt Test-PDFs mit eingebetteten E-Rechnungs-XMLs und prueft den Import.

Nur fuer Entwicklung/Verifikation - kein Teil der Anwendung.
SPDX-License-Identifier: MIT
Copyright (c) 2025 CHFDev - Christian Franke
"""

import sys
import tempfile
from pathlib import Path

import pikepdf

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from docuferd.core import analyze_pdf, import_many, read_index  # noqa: E402

CII_2 = """<?xml version="1.0" encoding="UTF-8"?>
<rsm:CrossIndustryInvoice xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100"
  xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100"
  xmlns:udt="urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100"
  xmlns:qdt="urn:un:unece:uncefact:data:standard:QualifiedDataType:100">
  <rsm:ExchangedDocumentContext>
    <ram:GuidelineSpecifiedDocumentContextParameter>
      <ram:ID>urn:cen.eu:en16931:2017</ram:ID>
    </ram:GuidelineSpecifiedDocumentContextParameter>
  </rsm:ExchangedDocumentContext>
  <rsm:ExchangedDocument>
    <ram:ID>RE-2025-0042</ram:ID>
    <ram:IssueDateTime><udt:DateTimeString format="102">20250311</udt:DateTimeString></ram:IssueDateTime>
  </rsm:ExchangedDocument>
  <rsm:SupplyChainTradeTransaction>
    <ram:ApplicableHeaderTradeAgreement>
      <ram:SellerTradeParty><ram:Name>Mueller und Partner GmbH</ram:Name></ram:SellerTradeParty>
      <ram:BuyerTradeParty><ram:Name>Klinik Leipzig AG</ram:Name></ram:BuyerTradeParty>
    </ram:ApplicableHeaderTradeAgreement>
    <ram:ApplicableHeaderTradeSettlement>
      <ram:InvoiceCurrencyCode>EUR</ram:InvoiceCurrencyCode>
      <ram:BillingSpecifiedPeriod>
        <ram:StartDateTime><udt:DateTimeString format="102">20250201</udt:DateTimeString></ram:StartDateTime>
        <ram:EndDateTime><udt:DateTimeString format="102">20250228</udt:DateTimeString></ram:EndDateTime>
      </ram:BillingSpecifiedPeriod>
      <ram:SpecifiedTradeSettlementHeaderMonetarySummation>
        <ram:TaxBasisTotalAmount>1190.00</ram:TaxBasisTotalAmount>
        <ram:GrandTotalAmount>1416.10</ram:GrandTotalAmount>
      </ram:SpecifiedTradeSettlementHeaderMonetarySummation>
    </ram:ApplicableHeaderTradeSettlement>
  </rsm:SupplyChainTradeTransaction>
</rsm:CrossIndustryInvoice>
"""

CII_1 = """<?xml version="1.0" encoding="UTF-8"?>
<CrossIndustryDocument xmlns="urn:ferd:CrossIndustryDocument:invoice:1p0"
  xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100"
  xmlns:udt="urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100">
  <SpecifiedExchangedDocumentContext>
    <GuidelineSpecifiedDocumentContextParameter>
      <ID>urn:ferd:CrossIndustryDocument:invoice:1p0:comfort</ID>
    </GuidelineSpecifiedDocumentContextParameter>
  </SpecifiedExchangedDocumentContext>
  <HeaderExchangedDocument>
    <ID>R2024-112</ID>
    <IssueDateTime><udt:DateTimeString format="102">20241203</udt:DateTimeString></IssueDateTime>
  </HeaderExchangedDocument>
  <SpecifiedSupplyChainTransaction>
    <ApplicableSupplyChainTradeAgreement>
      <SellerTradeParty><ram:Name>Schmidt Elektrotechnik KG</ram:Name></SellerTradeParty>
    </ApplicableSupplyChainTradeAgreement>
    <ApplicableSupplyChainTradeSettlement>
      <InvoiceCurrencyCode>EUR</InvoiceCurrencyCode>
      <SpecifiedTradeSettlementHeaderMonetarySummation>
        <ram:GrandTotalAmount>845.90</ram:GrandTotalAmount>
      </SpecifiedTradeSettlementHeaderMonetarySummation>
    </ApplicableSupplyChainTradeSettlement>
  </SpecifiedSupplyChainTransaction>
</CrossIndustryDocument>
"""

UBL = """<?xml version="1.0" encoding="UTF-8"?>
<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
  xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
  xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
  <cbc:CustomizationID>urn:cen.eu:en16931:2017#compliant#urn:xoev-de:kosit:standard:xrechnung_3.0</cbc:CustomizationID>
  <cbc:ID>XRE-2025-77</cbc:ID>
  <cbc:IssueDate>2025-03-01</cbc:IssueDate>
  <cbc:DocumentCurrencyCode>EUR</cbc:DocumentCurrencyCode>
  <cac:AccountingSupplierParty>
    <cac:Party><cbc:Name>IT-Service Braun e.K.</cbc:Name></cac:Party>
  </cac:AccountingSupplierParty>
  <cac:AccountingCustomerParty>
    <cac:Party><cbc:Name>Praxis Dr. Weber</cbc:Name></cac:Party>
  </cac:AccountingCustomerParty>
  <cac:LegalMonetaryTotal>
    <cbc:PayableAmount>320.50</cbc:PayableAmount>
  </cac:LegalMonetaryTotal>
</Invoice>
"""


def make_pdf(path: Path, xml: str, xml_name: str, afrelationship: str = "Data"):
    with pikepdf.new() as pdf:
        pdf.add_blank_page(page_size=(595, 842))
        pdf.attachments[xml_name] = xml.encode("utf-8")
        pdf.save(str(path))


def main():
    tmp = Path(tempfile.mkdtemp(prefix="docuferd_test_"))
    sources = tmp / "eingang"
    sources.mkdir()

    cases = [
        ("rechnung_mueller.pdf", CII_2, "factur-x.xml"),
        ("rechnung_schmidt.pdf", CII_1, "ZUGFeRD-invoice.xml"),
        ("rechnung_braun.pdf", UBL, "xrechnung.xml"),
        ("normales_dokument.pdf", None, None),
    ]
    pdfs = []
    for name, xml, xml_name in cases:
        p = sources / name
        if xml:
            make_pdf(p, xml, xml_name)
        else:
            with pikepdf.new() as pdf:
                pdf.add_blank_page(page_size=(595, 842))
                pdf.save(str(p))
        pdfs.append(p)

    print("== analyze_pdf ==")
    for p in pdfs:
        meta = analyze_pdf(p)
        if meta:
            print(f"OK   {p.name}: {meta.issue_date} | {meta.seller} | "
                  f"{meta.number} | {meta.total} {meta.currency} | {meta.profile}")
        else:
            print(f"LEER {p.name}: keine E-Rechnung gefunden")

    archive = tmp / "archiv"
    print("\n== import_many ==")
    results = import_many(pdfs, archive)
    for r in results:
        print(f"ok={r.ok} {r.pdf.name} -> {r.archived_to}")

    print("\n== Archivstruktur ==")
    for p in sorted(archive.rglob("*")):
        if p.is_file():
            print("  ", p.relative_to(archive))

    print("\n== Sortierreihenfolge (Datum, Steller) ==")
    sorted_rows = sorted(
        [r.meta for r in results if r.ok],
        key=lambda m: (m.date_key, m.kaufmann, m.seller))
    for m in sorted_rows:
        print(f"  {m.date_key} | {m.kaufmann} | {m.seller}")

    print("\n== Index ==")
    for row in read_index(archive):
        print(f"  {row['Datum']} {row['Rechnungssteller']} {row['Betrag']}")

    print("\nTests durchgelaufen, Ausgabe:", tmp)


if __name__ == "__main__":
    main()
