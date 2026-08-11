"""Tests der XML-Analyse."""

from __future__ import annotations

import datetime as dt

import pytest

from zugferd import cii

MINIMAL = """<?xml version="1.0" encoding="UTF-8"?>
<rsm:CrossIndustryInvoice
    xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100"
    xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100"
    xmlns:udt="urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100">
  <rsm:ExchangedDocumentContext>
    <ram:GuidelineSpecifiedDocumentContextParameter>
      <ram:ID>{profile}</ram:ID>
    </ram:GuidelineSpecifiedDocumentContextParameter>
  </rsm:ExchangedDocumentContext>
  <rsm:ExchangedDocument>
    <ram:ID>RE-1</ram:ID>
    <ram:TypeCode>380</ram:TypeCode>
    <ram:IssueDateTime>
      <udt:DateTimeString format="102">20260311</udt:DateTimeString>
    </ram:IssueDateTime>
  </rsm:ExchangedDocument>
  <rsm:SupplyChainTradeTransaction>
    <ram:ApplicableHeaderTradeAgreement>
      <ram:SellerTradeParty><ram:Name>Musterlieferant GmbH</ram:Name></ram:SellerTradeParty>
      <ram:BuyerTradeParty><ram:Name>Beispielkunde AG</ram:Name></ram:BuyerTradeParty>
    </ram:ApplicableHeaderTradeAgreement>
    <ram:ApplicableHeaderTradeSettlement>
      <ram:InvoiceCurrencyCode>EUR</ram:InvoiceCurrencyCode>
      <ram:SpecifiedTradeSettlementHeaderMonetarySummation>
        <ram:GrandTotalAmount>11900.00</ram:GrandTotalAmount>
      </ram:SpecifiedTradeSettlementHeaderMonetarySummation>
    </ram:ApplicableHeaderTradeSettlement>
  </rsm:SupplyChainTradeTransaction>
</rsm:CrossIndustryInvoice>
"""


def xml(profile: str = "urn:cen.eu:en16931:2017") -> bytes:
    return MINIMAL.format(profile=profile).encode("utf-8")


def test_kopfdaten_werden_gelesen(sample_xml_bytes):
    info = cii.parse(sample_xml_bytes)
    assert info.invoice_number == "RE-2026-0815"
    assert info.issue_date == dt.date(2026, 3, 11)
    assert info.type_code == "380"
    assert info.seller_name == "Musterlieferant GmbH"
    assert info.buyer_name == "Beispielkunde AG"
    assert info.currency == "EUR"
    assert info.grand_total == "11900.00"
    assert info.document_title == "Rechnung RE-2026-0815"
    assert info.warnings == []


@pytest.mark.parametrize(
    "profile, level, flavour_key",
    [
        ("urn:cen.eu:en16931:2017", "EN 16931", "factur-x"),
        ("urn:factur-x.eu:1p0:minimum", "MINIMUM", "factur-x"),
        ("urn:factur-x.eu:1p0:basicwl", "BASIC WL", "factur-x"),
        (
            "urn:cen.eu:en16931:2017#compliant#urn:factur-x.eu:1p0:basic",
            "BASIC",
            "factur-x",
        ),
        (
            "urn:cen.eu:en16931:2017#conformant#urn:factur-x.eu:1p0:extended",
            "EXTENDED",
            "factur-x",
        ),
        (
            "urn:cen.eu:en16931:2017#compliant#urn:xoev-de:kosit:standard:xrechnung_3.0",
            "XRECHNUNG",
            "factur-x",
        ),
        ("urn:zugferd.de:2p0:basicwl", "BASIC WL", "zugferd-2.0"),
    ],
)
def test_profilerkennung(profile, level, flavour_key):
    info = cii.parse(xml(profile))
    assert info.conformance_level == level
    assert info.flavour.key == flavour_key


def test_zugferd_1_0_wird_erkannt():
    data = """<?xml version="1.0" encoding="UTF-8"?>
    <rsm:CrossIndustryDocument
        xmlns:rsm="urn:ferd:CrossIndustryDocument:invoice:1p0"
        xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:12"
        xmlns:udt="urn:un:unece:uncefact:data:standard:UnqualifiedDataType:15">
      <rsm:SpecifiedExchangedDocumentContext>
        <ram:GuidelineSpecifiedDocumentContextParameter>
          <ram:ID>urn:ferd:CrossIndustryDocument:invoice:1p0:comfort</ram:ID>
        </ram:GuidelineSpecifiedDocumentContextParameter>
      </rsm:SpecifiedExchangedDocumentContext>
      <rsm:HeaderExchangedDocument>
        <ram:ID>RE-ALT-1</ram:ID>
        <ram:TypeCode>380</ram:TypeCode>
        <ram:IssueDateTime>
          <udt:DateTimeString format="102">20260311</udt:DateTimeString>
        </ram:IssueDateTime>
      </rsm:HeaderExchangedDocument>
    </rsm:CrossIndustryDocument>
    """.encode("utf-8")
    info = cii.parse(data)
    assert info.conformance_level == "COMFORT"
    assert info.flavour is cii.FLAVOUR_ZF10
    assert info.flavour.attachment_name == "ZUGFeRD-invoice.xml"
    assert info.invoice_number == "RE-ALT-1"


def test_unbekanntes_profil_gibt_hinweis():
    info = cii.parse(xml("urn:beispiel:eigenes:profil"))
    assert info.conformance_level == "EN 16931"
    assert any("Unbekannte Profilkennung" in w for w in info.warnings)


def test_ubl_wird_abgelehnt():
    data = b"""<?xml version="1.0"?>
    <Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"/>"""
    with pytest.raises(cii.CiiError, match="UBL"):
        cii.parse(data)


def test_fehlendes_profil_wird_abgelehnt():
    data = b"""<?xml version="1.0"?>
    <rsm:CrossIndustryInvoice
        xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100"/>"""
    with pytest.raises(cii.CiiError, match="Profilkennung"):
        cii.parse(data)


def test_kaputtes_xml_wird_abgelehnt():
    with pytest.raises(cii.CiiError, match="wohlgeformt"):
        cii.parse(b"<rsm:CrossIndustryInvoice>")


def test_fehlende_kopfdaten_erzeugen_hinweise():
    data = """<?xml version="1.0"?>
    <rsm:CrossIndustryInvoice
        xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100"
        xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100">
      <rsm:ExchangedDocumentContext>
        <ram:GuidelineSpecifiedDocumentContextParameter>
          <ram:ID>urn:cen.eu:en16931:2017</ram:ID>
        </ram:GuidelineSpecifiedDocumentContextParameter>
      </rsm:ExchangedDocumentContext>
      <rsm:ExchangedDocument><ram:TypeCode>999</ram:TypeCode></rsm:ExchangedDocument>
    </rsm:CrossIndustryInvoice>
    """.encode("utf-8")
    info = cii.parse(data)
    assert any("Rechnungsnummer" in w for w in info.warnings)
    assert any("Rechnungsdatum" in w for w in info.warnings)
    assert any("999" in w for w in info.warnings)
