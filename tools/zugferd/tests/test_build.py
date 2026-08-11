"""Tests des Hybrid-PDF-Baus und der Pruefung."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pikepdf
import pytest
from pikepdf import Name

from zugferd import cii
from zugferd.inspect import inspect
from zugferd.pdf import BuildError, BuildOptions, build


@pytest.fixture
def hybrid(sample_pdf: Path, sample_xml_bytes: bytes, tmp_path: Path) -> Path:
    info = cii.parse(sample_xml_bytes)
    build(sample_pdf, sample_xml_bytes, info, tmp_path / "hybrid.pdf")
    return tmp_path / "hybrid.pdf"


def test_alle_strukturpruefungen_bestehen(hybrid: Path):
    result = inspect(hybrid)
    failed = [check.label for check in result.checks if not check.ok]
    assert failed == []
    assert result.ok


def test_xml_wird_unveraendert_eingebettet(hybrid: Path, sample_xml_bytes: bytes):
    result = inspect(hybrid)
    assert result.xml_bytes == sample_xml_bytes


def test_anhang_traegt_pflichtangaben(hybrid: Path, sample_xml_bytes: bytes):
    with pikepdf.open(hybrid) as pdf:
        names = pdf.Root.Names.EmbeddedFiles.Names
        assert str(names[0]) == "factur-x.xml"
        filespec = names[1]
        assert str(filespec.AFRelationship) == "/Alternative"
        assert str(filespec.F) == "factur-x.xml"
        assert str(filespec.UF) == "factur-x.xml"
        stream = filespec.EF.F
        # MIME-Typ muss als /text/xml ankommen, nicht doppelt maskiert
        assert str(stream.Subtype) == "/text/xml"
        assert int(stream.Params.Size) == len(sample_xml_bytes)
        assert bytes(stream.Params.CheckSum) == hashlib.md5(sample_xml_bytes).digest()


def test_xmp_enthaelt_zugferd_kennung(hybrid: Path):
    with pikepdf.open(hybrid) as pdf:
        xmp = bytes(pdf.Root.Metadata.read_bytes()).decode("utf-8")
    assert "urn:factur-x:pdfa:CrossIndustryDocument:invoice:1p0#" in xmp
    assert "<fx:DocumentFileName>factur-x.xml</fx:DocumentFileName>" in xmp
    assert "<fx:ConformanceLevel>EN 16931</fx:ConformanceLevel>" in xmp
    assert "<fx:DocumentType>INVOICE</fx:DocumentType>" in xmp
    assert "<pdfaid:part>3</pdfaid:part>" in xmp
    # Der eigene Namensraum muss per Extension-Schema beschrieben sein
    assert "pdfaExtension:schemas" in xmp
    assert "<pdfaSchema:prefix>fx</pdfaSchema:prefix>" in xmp


def test_docinfo_und_xmp_sind_konsistent(hybrid: Path):
    with pikepdf.open(hybrid) as pdf:
        info = pdf.trailer.Info
        xmp = bytes(pdf.Root.Metadata.read_bytes()).decode("utf-8")
    assert str(info.Title) == "Rechnung RE-2026-0815"
    assert str(info.Author) == "Musterlieferant GmbH"
    assert f"<rdf:li xml:lang=\"x-default\">{info.Title}</rdf:li>" in xmp
    assert f"<rdf:li>{info.Author}</rdf:li>" in xmp


def test_metadaten_bleiben_unkomprimiert(hybrid: Path):
    with pikepdf.open(hybrid) as pdf:
        assert Name.Filter not in pdf.Root.Metadata


def test_outputintent_und_version(hybrid: Path):
    with pikepdf.open(hybrid) as pdf:
        assert pdf.pdf_version >= "1.7"
        intent = pdf.Root.OutputIntents[0]
        assert str(intent.S) == "/GTS_PDFA1"
        profile = intent.DestOutputProfile
        assert int(profile.N) == 3
        assert bytes(profile.read_bytes())[36:40] == b"acsp"  # ICC-Signatur
        assert str(pdf.Root.PageMode) == "/UseAttachments"


def test_seiteninhalt_bleibt_erhalten(sample_pdf: Path, hybrid: Path):
    with pikepdf.open(sample_pdf) as original, pikepdf.open(hybrid) as result:
        assert len(original.pages) == len(result.pages)
        assert b"RE-2026-0815" in result.pages[0].Contents.read_bytes()


def test_ohne_pdfa_kennung(sample_pdf: Path, sample_xml_bytes: bytes, tmp_path: Path):
    info = cii.parse(sample_xml_bytes)
    out = tmp_path / "ohne-pdfa.pdf"
    build(sample_pdf, sample_xml_bytes, info, out, BuildOptions(pdfa_part=None))
    with pikepdf.open(out) as pdf:
        xmp = bytes(pdf.Root.Metadata.read_bytes()).decode("utf-8")
        assert "pdfaid" not in xmp
        assert Name.OutputIntents not in pdf.Root
        # Die ZUGFeRD-Kennung selbst bleibt erhalten
        assert "<fx:DocumentType>INVOICE</fx:DocumentType>" in xmp


def test_zweiter_lauf_ersetzt_den_anhang(hybrid: Path, sample_xml_bytes: bytes, tmp_path: Path):
    geaendert = sample_xml_bytes.replace(b"RE-2026-0815", b"RE-2026-0816")
    info = cii.parse(geaendert)
    out = tmp_path / "zweiter-lauf.pdf"
    result = build(hybrid, geaendert, info, out)
    assert result.replaced_attachments == ["factur-x.xml"]

    with pikepdf.open(out) as pdf:
        names = pdf.Root.Names.EmbeddedFiles.Names
        assert [str(names[i]) for i in range(0, len(names), 2)] == ["factur-x.xml"]
        assert len(pdf.Root.AF) == 1
    assert inspect(out).xml_bytes == geaendert


def test_fremde_anhaenge_bleiben_erhalten(sample_pdf: Path, sample_xml_bytes: bytes, tmp_path: Path):
    mit_anhang = tmp_path / "mit-anhang.pdf"
    with pikepdf.open(sample_pdf) as pdf:
        pdf.attachments["anlage.txt"] = b"Stundennachweis"
        pdf.save(mit_anhang)

    info = cii.parse(sample_xml_bytes)
    out = tmp_path / "hybrid-mit-anlage.pdf"
    build(mit_anhang, sample_xml_bytes, info, out)

    with pikepdf.open(out) as pdf:
        names = pdf.Root.Names.EmbeddedFiles.Names
        vorhanden = [str(names[i]) for i in range(0, len(names), 2)]
        assert vorhanden == ["anlage.txt", "factur-x.xml"]  # Namensbaum ist sortiert
        assert bytes(pdf.attachments["anlage.txt"].get_file().read_bytes()) == b"Stundennachweis"


def test_zugferd_1_0_nutzt_alten_dateinamen(sample_pdf: Path, tmp_path: Path):
    xml = b"""<?xml version="1.0" encoding="UTF-8"?>
    <rsm:CrossIndustryDocument
        xmlns:rsm="urn:ferd:CrossIndustryDocument:invoice:1p0"
        xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:12">
      <rsm:SpecifiedExchangedDocumentContext>
        <ram:GuidelineSpecifiedDocumentContextParameter>
          <ram:ID>urn:ferd:CrossIndustryDocument:invoice:1p0:comfort</ram:ID>
        </ram:GuidelineSpecifiedDocumentContextParameter>
      </rsm:SpecifiedExchangedDocumentContext>
      <rsm:HeaderExchangedDocument><ram:ID>RE-ALT</ram:ID></rsm:HeaderExchangedDocument>
    </rsm:CrossIndustryDocument>"""
    info = cii.parse(xml)
    out = tmp_path / "zf10.pdf"
    result = build(sample_pdf, xml, info, out)
    assert result.attachment_name == "ZUGFeRD-invoice.xml"
    with pikepdf.open(out) as pdf:
        xmp = bytes(pdf.Root.Metadata.read_bytes()).decode("utf-8")
    assert "urn:ferd:pdfa:CrossIndustryDocument:invoice:1p0#" in xmp
    assert "<zf:ConformanceLevel>COMFORT</zf:ConformanceLevel>" in xmp


def test_gleiche_quell_und_zieldatei_wird_abgelehnt(sample_pdf: Path, sample_xml_bytes: bytes):
    info = cii.parse(sample_xml_bytes)
    with pytest.raises(BuildError, match="identisch"):
        build(sample_pdf, sample_xml_bytes, info, sample_pdf)


def test_eigene_metadaten_werden_uebernommen(
    sample_pdf: Path, sample_xml_bytes: bytes, tmp_path: Path
):
    info = cii.parse(sample_xml_bytes)
    out = tmp_path / "eigene-metadaten.pdf"
    build(
        sample_pdf,
        sample_xml_bytes,
        info,
        out,
        BuildOptions(title="Eigener Titel", author="Eigener Autor", keywords="Rechnung;ZUGFeRD"),
    )
    with pikepdf.open(out) as pdf:
        assert str(pdf.trailer.Info.Title) == "Eigener Titel"
        assert str(pdf.trailer.Info.Keywords) == "Rechnung;ZUGFeRD"
        xmp = bytes(pdf.Root.Metadata.read_bytes()).decode("utf-8")
    assert "Eigener Autor" in xmp


def test_inspect_meldet_fehlende_bestandteile(sample_pdf: Path):
    result = inspect(sample_pdf)
    assert not result.ok
    labels = {check.label: check.ok for check in result.checks}
    assert labels["Eingebettete Rechnungs-XML vorhanden"] is False
    assert labels["OutputIntent mit ICC-Profil"] is False


def test_xmp_ist_wohlgeformtes_xml(hybrid: Path):
    from xml.etree import ElementTree as ET

    with pikepdf.open(hybrid) as pdf:
        xmp = bytes(pdf.Root.Metadata.read_bytes())
    root = ET.fromstring(xmp)  # wirft bei Fehlern
    assert root.tag.endswith("xmpmeta")
    assert xmp.startswith(b"<?xpacket begin=")
    assert xmp.rstrip().endswith(b'<?xpacket end="w"?>')


def test_vorhandene_pdfa1_kennung_wird_gemeldet(
    sample_pdf: Path, sample_xml_bytes: bytes, tmp_path: Path
):
    quelle = tmp_path / "pdfa1.pdf"
    with pikepdf.open(sample_pdf) as pdf:
        stream = pikepdf.Stream(
            pdf,
            b'<?xpacket begin="" id="W5M0MpCehiHzreSzNTczkc9d"?><x:xmpmeta xmlns:x="adobe:ns:meta/">'
            b'<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
            b'<rdf:Description rdf:about="" xmlns:pdfaid="http://www.aiim.org/pdfa/ns/id/">'
            b"<pdfaid:part>1</pdfaid:part><pdfaid:conformance>B</pdfaid:conformance>"
            b"</rdf:Description></rdf:RDF></x:xmpmeta><?xpacket end=\"w\"?>",
        )
        pdf.Root.Metadata = pdf.make_indirect(stream)
        pdf.save(quelle)

    info = cii.parse(sample_xml_bytes)
    result = build(quelle, sample_xml_bytes, info, tmp_path / "aus-pdfa1.pdf")
    assert any("PDF/A-1" in w for w in result.warnings)
