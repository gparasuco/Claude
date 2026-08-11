"""Erzeugt das XMP-Metadatenpaket fuer ein ZUGFeRD-/Factur-X-PDF.

Das XMP muss drei Dinge leisten:

1. PDF/A-Kennzeichnung (``pdfaid:part`` / ``pdfaid:conformance``),
2. die ZUGFeRD-Kennung (Dateiname, Profil, Version) im herstellerspezifischen
   Namensraum - erst dadurch erkennen Rechnungseingangssysteme die Rechnung,
3. eine ``pdfaExtension``-Beschreibung dieses Namensraums, weil PDF/A nur
   Metadaten mit dokumentiertem Schema erlaubt.
"""

from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass
from xml.sax.saxutils import escape

from .cii import ZugferdFlavour


@dataclass
class XmpData:
    """Alle in das XMP zu schreibenden Werte."""

    flavour: ZugferdFlavour
    conformance_level: str
    title: str
    author: str
    subject: str
    producer: str
    creator_tool: str
    create_date: _dt.datetime
    modify_date: _dt.datetime
    keywords: str = ""
    pdfa_part: str | None = "3"
    pdfa_conformance: str = "B"


def _iso(value: _dt.datetime) -> str:
    if value.tzinfo is None:
        value = value.astimezone()
    return value.isoformat(timespec="seconds")


def _e(value: str) -> str:
    return escape(value or "")


def _extension_schema(flavour: ZugferdFlavour) -> str:
    """pdfaExtension-Block, der den ZUGFeRD-Namensraum beschreibt."""
    properties = [
        ("DocumentFileName", "Text", "external", "Name der eingebetteten XML-Datei"),
        ("DocumentType", "Text", "external", "INVOICE"),
        ("Version", "Text", "external", "Version des ZUGFeRD-/Factur-X-Standards"),
        (
            "ConformanceLevel",
            "Text",
            "external",
            "Profil der Rechnung (z. B. EN 16931)",
        ),
    ]
    property_items = "\n".join(
        f"""              <rdf:li rdf:parseType="Resource">
                <pdfaProperty:name>{name}</pdfaProperty:name>
                <pdfaProperty:valueType>{value_type}</pdfaProperty:valueType>
                <pdfaProperty:category>{category}</pdfaProperty:category>
                <pdfaProperty:description>{_e(description)}</pdfaProperty:description>
              </rdf:li>"""
        for name, value_type, category, description in properties
    )
    return f"""      <pdfaExtension:schemas>
        <rdf:Bag>
          <rdf:li rdf:parseType="Resource">
            <pdfaSchema:schema>{_e(flavour.schema_label)}</pdfaSchema:schema>
            <pdfaSchema:namespaceURI>{_e(flavour.xmp_namespace)}</pdfaSchema:namespaceURI>
            <pdfaSchema:prefix>{flavour.xmp_prefix}</pdfaSchema:prefix>
            <pdfaSchema:property>
              <rdf:Seq>
{property_items}
              </rdf:Seq>
            </pdfaSchema:property>
          </rdf:li>
        </rdf:Bag>
      </pdfaExtension:schemas>"""


def build_xmp(data: XmpData) -> bytes:
    """Baut das vollstaendige XMP-Paket als Bytes (UTF-8, unkomprimiert)."""
    flavour = data.flavour
    prefix = flavour.xmp_prefix

    pdfaid_block = ""
    if data.pdfa_part:
        pdfaid_block = f"""    <rdf:Description rdf:about=""
        xmlns:pdfaid="http://www.aiim.org/pdfa/ns/id/">
      <pdfaid:part>{_e(data.pdfa_part)}</pdfaid:part>
      <pdfaid:conformance>{_e(data.pdfa_conformance)}</pdfaid:conformance>
    </rdf:Description>
"""

    keywords_line = (
        f"      <pdf:Keywords>{_e(data.keywords)}</pdf:Keywords>\n" if data.keywords else ""
    )

    return f"""<?xpacket begin="﻿" id="W5M0MpCehiHzreSzNTczkc9d"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/">
  <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
{pdfaid_block}    <rdf:Description rdf:about=""
        xmlns:dc="http://purl.org/dc/elements/1.1/">
      <dc:title>
        <rdf:Alt>
          <rdf:li xml:lang="x-default">{_e(data.title)}</rdf:li>
        </rdf:Alt>
      </dc:title>
      <dc:creator>
        <rdf:Seq>
          <rdf:li>{_e(data.author)}</rdf:li>
        </rdf:Seq>
      </dc:creator>
      <dc:description>
        <rdf:Alt>
          <rdf:li xml:lang="x-default">{_e(data.subject)}</rdf:li>
        </rdf:Alt>
      </dc:description>
    </rdf:Description>
    <rdf:Description rdf:about=""
        xmlns:xmp="http://ns.adobe.com/xap/1.0/">
      <xmp:CreatorTool>{_e(data.creator_tool)}</xmp:CreatorTool>
      <xmp:CreateDate>{_iso(data.create_date)}</xmp:CreateDate>
      <xmp:ModifyDate>{_iso(data.modify_date)}</xmp:ModifyDate>
      <xmp:MetadataDate>{_iso(data.modify_date)}</xmp:MetadataDate>
    </rdf:Description>
    <rdf:Description rdf:about=""
        xmlns:pdf="http://ns.adobe.com/pdf/1.3/">
      <pdf:Producer>{_e(data.producer)}</pdf:Producer>
{keywords_line}    </rdf:Description>
    <rdf:Description rdf:about=""
        xmlns:pdfaExtension="http://www.aiim.org/pdfa/ns/extension/"
        xmlns:pdfaSchema="http://www.aiim.org/pdfa/ns/schema#"
        xmlns:pdfaProperty="http://www.aiim.org/pdfa/ns/property#">
{_extension_schema(flavour)}
    </rdf:Description>
    <rdf:Description rdf:about=""
        xmlns:{prefix}="{_e(flavour.xmp_namespace)}">
      <{prefix}:DocumentType>INVOICE</{prefix}:DocumentType>
      <{prefix}:DocumentFileName>{_e(flavour.attachment_name)}</{prefix}:DocumentFileName>
      <{prefix}:Version>{_e(flavour.xmp_version)}</{prefix}:Version>
      <{prefix}:ConformanceLevel>{_e(data.conformance_level)}</{prefix}:ConformanceLevel>
    </rdf:Description>
  </rdf:RDF>
</x:xmpmeta>
{" " * 100}
<?xpacket end="w"?>
""".encode("utf-8")
