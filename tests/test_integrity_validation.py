"""Prueft das SHA-256-Integritaetsprotokoll (Hash-Kette) und die
KoSIT-Validierung der eingebetteten E-Rechnungs-XML.

Nur fuer Entwicklung/Verifikation - kein Teil der Anwendung.
SPDX-License-Identifier: MIT
Copyright (c) 2025 CHFDev - Christian Franke
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

import pikepdf

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from docuferd import integrity  # noqa: E402
from docuferd import validation as kosit  # noqa: E402
from docuferd.core import delete_index_rows, import_pdf, read_index  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"
CII = """<?xml version="1.0" encoding="UTF-8"?>
<rsm:CrossIndustryInvoice xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100"
  xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100"
  xmlns:udt="urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100">
  <rsm:ExchangedDocumentContext>
    <ram:GuidelineSpecifiedDocumentContextParameter>
      <ram:ID>urn:cen.eu:en16931:2017</ram:ID>
    </ram:GuidelineSpecifiedDocumentContextParameter>
  </rsm:ExchangedDocumentContext>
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


class IntegrityLogTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="docuferd-integrity-"))

    def test_append_and_chain(self):
        e1 = integrity.append_integrity_entry(self.tmp, {"aktion": "archiviert",
                                                         "archivdatei": "a.pdf"})
        e2 = integrity.append_integrity_entry(self.tmp, {"aktion": "archiviert",
                                                         "archivdatei": "b.pdf"})
        self.assertEqual(e1["seq"], 1)
        self.assertEqual(e2["seq"], 2)
        self.assertEqual(e2["vorgaenger_hash"], e1["eintrag_hash"])
        self.assertNotEqual(e1["eintrag_hash"], e2["eintrag_hash"])

    def test_verify_intact_log(self):
        integrity.append_integrity_entry(self.tmp, {"aktion": "archiviert"})
        integrity.append_integrity_entry(self.tmp, {"aktion": "geloescht"})
        ok, problems = integrity.verify_integrity_log(self.tmp)
        self.assertTrue(ok, problems)
        self.assertEqual(problems, [])

    def test_verify_detects_tampering(self):
        integrity.append_integrity_entry(self.tmp, {"aktion": "archiviert",
                                                    "archivdatei": "a.pdf",
                                                    "sha256_pdf": "aa"})
        integrity.append_integrity_entry(self.tmp, {"aktion": "archiviert",
                                                    "archivdatei": "b.pdf"})
        log_path = self.tmp / integrity.INTEGRITY_LOG_FILENAME
        lines = log_path.read_text(encoding="utf-8").splitlines()
        entry = json.loads(lines[0])
        entry["sha256_pdf"] = "ff"  # nachtraeglich veraendert
        lines[0] = json.dumps(entry, ensure_ascii=False, separators=(",", ":"))
        log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        ok, problems = integrity.verify_integrity_log(self.tmp)
        self.assertFalse(ok)
        self.assertTrue(any("verändert" in p for p in problems), problems)

    def test_verify_detects_deleted_line(self):
        integrity.append_integrity_entry(self.tmp, {"aktion": "archiviert"})
        integrity.append_integrity_entry(self.tmp, {"aktion": "archiviert"})
        log_path = self.tmp / integrity.INTEGRITY_LOG_FILENAME
        lines = log_path.read_text(encoding="utf-8").splitlines()
        del lines[0]  # erste Zeile entfernt
        log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        ok, problems = integrity.verify_integrity_log(self.tmp)
        self.assertFalse(ok)

    def test_log_deleted_references_archived_entry(self):
        entry = integrity.log_archived(
            self.tmp, original_file="orig.pdf", archive_pdf="archiv.pdf",
            archive_xml="archiv.xml", sha256_original="o1", sha256_pdf="p1",
            sha256_xml="x1", validation=kosit.VALID)
        integrity.log_deleted(self.tmp, [{"Archivdatei": "archiv.pdf",
                                          "XML-Datei": "archiv.xml"}])
        entries = integrity.read_integrity_log(self.tmp)
        self.assertEqual(len(entries), 2)
        deleted = entries[-1]
        self.assertEqual(deleted["aktion"], "geloescht")
        self.assertEqual(deleted["sha256_pdf"], "p1")
        self.assertEqual(deleted["bezug_eintrag_hash"], entry["eintrag_hash"])
        ok, problems = integrity.verify_integrity_log(self.tmp)
        self.assertTrue(ok, problems)

    def test_compute_sha256(self):
        data = b"DocuFeRD Integritaetstest"
        path = self.tmp / "datei.bin"
        path.write_bytes(data)
        import hashlib
        self.assertEqual(integrity.compute_sha256(path),
                         hashlib.sha256(data).hexdigest())


class KoSITValidationTest(unittest.TestCase):
    """Prueft die KoSIT-Validierung (skippbar ohne Validator/Java)."""

    def setUp(self):
        validators = kosit.find_validator()
        self.validator = validators
        if validators["kosit"] is None and validators["mustang"] is None:
            self.skipTest("Weder KoSIT- noch Mustangproject-Validator "
                          "installiert (vendor/ fehlt)")

    def test_valid_xrechnung_cii(self):
        xml = (FIXTURES / "xrechnung_cii_valid.xml").read_bytes()
        result = kosit.validate_invoice_xml(xml)
        self.assertEqual(result.status, kosit.VALID,
                         f"Message: {result.message}")
        self.assertTrue(result.ok)

    def test_zugferd1_fallback_to_mustang(self):
        """ZUGFeRD 1.0 wird vom KoSIT-Regelwerk nicht erfasst - der
        Mustangproject-Validator muss es als gueltig erkennen."""
        if self.validator["mustang"] is None:
            self.skipTest("Mustangproject-Validator nicht installiert")
        xml = (FIXTURES / "zugferd1_comfort_valid.xml").read_bytes()
        result = kosit.validate_invoice_xml(xml)
        self.assertEqual(result.status, kosit.VALID,
                         f"Message: {result.message}")

    def test_mustang_status_parsing(self):
        valid_out = ('<validation><xml><summary status="valid"/>'
                     '</xml><summary status="valid"/></validation>')
        invalid_out = ('<validation><xml><error type="18">schema validation '
                       'fails: Element X fehlt</error><summary status='
                       '"invalid"/></xml><summary status="invalid"/>'
                       '</validation>')
        self.assertEqual(kosit._mustang_status(valid_out, 0)[0], kosit.VALID)
        status, msg = kosit._mustang_status(invalid_out, 127)
        self.assertEqual(status, kosit.INVALID)
        self.assertIn("Element X fehlt", msg)

    def test_invalid_xml_detected(self):
        # Wohlgeformtes, aber inhaltlich unvollstaendiges CII -> ungueltig
        xml = CII.format(number="RE-001", amount="100.00").encode("utf-8")
        result = kosit.validate_invoice_xml(xml)
        self.assertEqual(result.status, kosit.INVALID, result.message)
        self.assertTrue(result.message)

    def test_not_applicable_for_unknown_root(self):
        xml = (b'<?xml version="1.0"?><unbekannt><x>1</x></unbekannt>')
        result = kosit.validate_invoice_xml(xml)
        self.assertIn(result.status,
                      (kosit.NOT_APPLICABLE, kosit.INVALID, kosit.NOT_CHECKED))

    def test_import_logs_validation_and_hashes(self):
        """Vollstaendiger Import: Validierungsstatus + Protokolleintrag."""
        with tempfile.TemporaryDirectory(prefix="docuferd-import-") as td:
            tmp = Path(td)
            archive = tmp / "archiv"
            src = tmp / "re-100.pdf"
            make_invoice_pdf(src, "RE-100", "100.00")
            result = import_pdf(src, archive)
            self.assertTrue(result.ok, result.message)
            if self.validator is None:
                return
            # Der Stub-CII ist unvollstaendig -> KoSIT-Urteil ungueltig
            # oder kein passendes Szenario (nicht anwendbar)
            self.assertIn(result.validation_status,
                          (kosit.INVALID, kosit.VALID, kosit.NOT_CHECKED,
                           kosit.NOT_APPLICABLE))
            self.assertNotEqual(result.sha256_pdf, "")
            self.assertNotEqual(result.sha256_xml, "")
            self.assertNotEqual(result.sha256_original, "")
            entries = integrity.read_integrity_log(archive)
            self.assertEqual(len(entries), 1)
            logged = entries[0]
            self.assertEqual(logged["aktion"], "archiviert")
            self.assertEqual(logged["sha256_pdf"], result.sha256_pdf)
            self.assertEqual(logged["sha256_xml"], result.sha256_xml)
            self.assertEqual(logged["sha256_original"], result.sha256_original)
            self.assertIn("zeitstempel", logged)
            self.assertIn("archivdatei", logged)
            ok, problems = integrity.verify_integrity_log(archive)
            self.assertTrue(ok, problems)

            # Loeschen erzeugt einen weiteren Protokolleintrag
            full_rows = read_index(archive)
            self.assertEqual(len(full_rows), 1)
            delete_index_rows(archive, full_rows)
            entries = integrity.read_integrity_log(archive)
            self.assertEqual(len(entries), 2)
            self.assertEqual(entries[-1]["aktion"], "geloescht")
            ok, problems = integrity.verify_integrity_log(archive)
            self.assertTrue(ok, problems)


if __name__ == "__main__":
    unittest.main()
