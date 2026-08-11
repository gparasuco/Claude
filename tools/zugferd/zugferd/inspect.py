"""Prueft ein vorhandenes PDF auf die ZUGFeRD-typischen Strukturmerkmale.

Das ersetzt keinen vollstaendigen Validator (dafuer: veraPDF fuer PDF/A und
der KoSIT-Validator bzw. Mustang fuer die XML-Inhalte), findet aber genau die
Fehler, an denen Rechnungseingangssysteme in der Praxis scheitern: fehlender
oder falsch benannter Anhang, fehlende /AF-Verknuepfung, fehlendes XMP.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree as ET

import pikepdf
from pikepdf import Name

from . import cii
from .pdf import walk_name_tree

_XMP_KEYS = ("DocumentType", "DocumentFileName", "Version", "ConformanceLevel")

_KNOWN_ATTACHMENT_NAMES = {
    "factur-x.xml",
    "zugferd-invoice.xml",
    "ZUGFeRD-invoice.xml",
    "xrechnung.xml",
    "order-x.xml",
}


@dataclass
class Check:
    ok: bool
    label: str
    detail: str = ""


@dataclass
class InspectResult:
    path: Path
    checks: list[Check] = field(default_factory=list)
    xml_bytes: bytes | None = None
    attachment_name: str | None = None
    xmp_values: dict[str, str] = field(default_factory=dict)
    invoice: cii.InvoiceInfo | None = None

    @property
    def ok(self) -> bool:
        return all(check.ok for check in self.checks)

    def add(self, ok: bool, label: str, detail: str = "") -> None:
        self.checks.append(Check(ok, label, detail))


def _xmp_zugferd_values(xmp_bytes: bytes) -> dict[str, str]:
    """Liest die fx:/zf:-Felder aus dem XMP, unabhaengig vom Praefix."""
    values: dict[str, str] = {}
    try:
        root = ET.fromstring(xmp_bytes)
    except ET.ParseError:
        return values
    for element in root.iter():
        tag = element.tag
        if not tag.startswith("{"):
            continue
        namespace, local = tag[1:].split("}", 1)
        if "CrossIndustryDocument" in namespace and local in _XMP_KEYS:
            values[local] = (element.text or "").strip()
        elif namespace == "http://www.aiim.org/pdfa/ns/id/":
            values["pdfaid:" + local] = (element.text or "").strip()
    return values


def inspect(pdf_path: str | Path, password: str = "") -> InspectResult:
    """Untersucht ein PDF und liefert einen Pruefbericht."""
    path = Path(pdf_path)
    result = InspectResult(path=path)

    with pikepdf.open(path, password=password) as pdf:
        # --- Anhaenge -----------------------------------------------------
        entries: list[tuple[str, object]] = []
        names = pdf.Root.get(Name.Names)
        if names is not None:
            walk_name_tree(names.get(Name.EmbeddedFiles), entries)

        candidates = [key for key, _ in entries if key in _KNOWN_ATTACHMENT_NAMES]
        result.add(
            bool(candidates),
            "Eingebettete Rechnungs-XML vorhanden",
            ", ".join(key for key, _ in entries) or "keine Anhaenge im PDF",
        )

        filespec = None
        if candidates:
            name = candidates[0]
            result.attachment_name = name
            filespec = dict(entries)[name]
            embedded = filespec.get(Name.EF, {}).get(Name.F)
            if embedded is not None:
                result.xml_bytes = bytes(embedded.read_bytes())

            relationship = filespec.get(Name.AFRelationship)
            result.add(
                str(relationship) == "/Alternative",
                "AFRelationship = /Alternative",
                str(relationship) if relationship is not None else "fehlt",
            )
            subtype = filespec.get(Name.EF, {}).get(Name.F, {}).get(Name.Subtype)
            result.add(
                subtype is not None and str(subtype) == "/text/xml",
                "MIME-Typ des Anhangs ist text/xml",
                str(subtype) if subtype is not None else "fehlt",
            )

        # --- /AF-Verknuepfung --------------------------------------------
        af = pdf.Root.get(Name.AF)
        af_names = []
        if af is not None:
            for item in af:
                af_names.append(str(item.get(Name.UF) or item.get(Name.F) or "?"))
        result.add(
            result.attachment_name is not None and result.attachment_name in af_names,
            "Anhang ueber /AF im Katalog verknuepft",
            ", ".join(af_names) or "kein /AF-Eintrag",
        )

        # --- XMP ----------------------------------------------------------
        metadata = pdf.Root.get(Name.Metadata)
        if metadata is None:
            result.add(False, "XMP-Metadaten vorhanden", "kein /Metadata im Katalog")
        else:
            xmp_bytes = bytes(metadata.read_bytes())
            result.xmp_values = _xmp_zugferd_values(xmp_bytes)
            filters = metadata.get(Name.Filter)
            result.add(True, "XMP-Metadaten vorhanden", f"{len(xmp_bytes)} Byte")
            result.add(
                filters is None,
                "XMP-Stream unkomprimiert (PDF/A-Vorgabe)",
                str(filters) if filters is not None else "ohne Filter",
            )
            missing = [key for key in _XMP_KEYS if key not in result.xmp_values]
            result.add(
                not missing,
                "ZUGFeRD-Kennung im XMP",
                "fehlend: " + ", ".join(missing)
                if missing
                else ", ".join(f"{k}={result.xmp_values[k]}" for k in _XMP_KEYS),
            )
            part = result.xmp_values.get("pdfaid:part")
            result.add(
                part in ("3", "4"),
                "PDF/A-Kennzeichnung im XMP",
                f"part={part}, conformance={result.xmp_values.get('pdfaid:conformance')}"
                if part
                else "keine pdfaid-Angaben",
            )
            if result.attachment_name and result.xmp_values.get("DocumentFileName"):
                result.add(
                    result.xmp_values["DocumentFileName"] == result.attachment_name,
                    "Dateiname in XMP und Anhang stimmen ueberein",
                    f"XMP: {result.xmp_values['DocumentFileName']} / "
                    f"Anhang: {result.attachment_name}",
                )

        # --- OutputIntent -------------------------------------------------
        intents = pdf.Root.get(Name.OutputIntents)
        has_profile = bool(
            intents is not None
            and len(intents) > 0
            and any(item.get(Name.DestOutputProfile) is not None for item in intents)
        )
        result.add(has_profile, "OutputIntent mit ICC-Profil", "" if has_profile else "fehlt")

        result.add(
            pdf.pdf_version >= "1.7",
            "PDF-Version >= 1.7",
            f"Version {pdf.pdf_version}",
        )

    # --- XML inhaltlich einordnen ----------------------------------------
    if result.xml_bytes:
        try:
            result.invoice = cii.parse(result.xml_bytes)
            result.add(
                True,
                "Eingebettete XML ist eine lesbare CII-Rechnung",
                f"{result.invoice.conformance_level} / {result.invoice.profile_urn}",
            )
        except cii.CiiError as exc:
            result.add(False, "Eingebettete XML ist eine lesbare CII-Rechnung", str(exc))

    return result
