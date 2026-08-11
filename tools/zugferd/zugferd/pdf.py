"""Baut aus PDF + CII-XML ein ZUGFeRD-/Factur-X-konformes Hybrid-PDF."""

from __future__ import annotations

import datetime as _dt
import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

import pikepdf
from pikepdf import Array, Dictionary, Name, Pdf, Stream, String

from . import icc
from .cii import InvoiceInfo, ZugferdFlavour
from .xmp import XmpData, build_xmp

PRODUCER = "ZUGFeRD-Tool (pikepdf)"

#: /Subtype des eingebetteten Anhangs (MIME-Typ als PDF-Name). Der
#: Schraegstrich wird beim Schreiben automatisch als #2f maskiert - die
#: Maskierung darf hier also *nicht* schon im Quelltext stehen, sonst
#: landet ein doppelt maskiertes /text#232Fxml im PDF.
MIME_XML = Name("/text/xml")


class BuildError(Exception):
    """Das Hybrid-PDF konnte nicht erzeugt werden."""


@dataclass
class BuildOptions:
    """Stellschrauben fuer den Bau des Hybrid-PDFs."""

    attachment_name: str | None = None
    attachment_description: str | None = None
    title: str | None = None
    author: str | None = None
    subject: str | None = None
    keywords: str | None = None
    creator_tool: str = PRODUCER
    producer: str = PRODUCER
    icc_path: str | Path | None = None
    pdfa_part: str | None = "3"
    pdfa_conformance: str = "B"
    page_mode_attachments: bool = True
    replace_existing: bool = True
    password: str = ""
    now: _dt.datetime | None = None


@dataclass
class BuildResult:
    """Ergebnisbericht eines Laufs."""

    output: Path
    attachment_name: str
    conformance_level: str
    flavour: ZugferdFlavour
    icc_source: str
    replaced_attachments: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------
# Hilfen: PDF-Namensbaum der eingebetteten Dateien
# --------------------------------------------------------------------------


def walk_name_tree(node, out: list[tuple[str, object]], depth: int = 0) -> None:
    """Sammelt alle (Name, Filespec)-Paare eines PDF-Namensbaums ein."""
    if node is None or depth > 32:
        return
    names = node.get(Name.Names)
    if names is not None:
        for index in range(0, len(names) - 1, 2):
            out.append((str(names[index]), names[index + 1]))
    kids = node.get(Name.Kids)
    if kids is not None:
        for kid in kids:
            walk_name_tree(kid, out, depth + 1)


def _pdf_date(value: _dt.datetime) -> String:
    """Datum im PDF-Format D:YYYYMMDDHHmmSS+HH'mm'."""
    if value.tzinfo is None:
        value = value.astimezone()
    offset = value.utcoffset() or _dt.timedelta(0)
    total_minutes = int(offset.total_seconds() // 60)
    sign = "+" if total_minutes >= 0 else "-"
    total_minutes = abs(total_minutes)
    stamp = value.strftime("%Y%m%d%H%M%S")
    return String(f"D:{stamp}{sign}{total_minutes // 60:02d}'{total_minutes % 60:02d}'")


# --------------------------------------------------------------------------
# Einzelschritte
# --------------------------------------------------------------------------


def _attach_xml(
    pdf: Pdf,
    xml_bytes: bytes,
    name: str,
    description: str,
    now: _dt.datetime,
    replace_existing: bool,
) -> tuple[object, list[str]]:
    """Bettet die XML als Anhang ein und verdrahtet Namensbaum und /AF."""
    stream = Stream(pdf, xml_bytes)
    stream.Type = Name.EmbeddedFile
    stream.Subtype = MIME_XML
    stream.Params = pdf.make_indirect(
        Dictionary(
            ModDate=_pdf_date(now),
            Size=len(xml_bytes),
            CheckSum=String(hashlib.md5(xml_bytes).digest()),
        )
    )

    filespec = pdf.make_indirect(
        Dictionary(
            Type=Name.Filespec,
            F=String(name),
            UF=String(name),
            Desc=String(description),
            AFRelationship=Name.Alternative,
            EF=Dictionary(F=stream, UF=stream),
        )
    )

    # --- Namensbaum: bestehende Anhaenge uebernehmen, gleichnamige ersetzen
    entries: list[tuple[str, object]] = []
    root_names = pdf.Root.get(Name.Names)
    if root_names is not None:
        walk_name_tree(root_names.get(Name.EmbeddedFiles), entries)

    replaced = [key for key, _ in entries if key == name]
    if replaced and not replace_existing:
        raise BuildError(
            f"Das PDF enthaelt bereits einen Anhang {name!r}, und "
            "BuildOptions.replace_existing ist ausgeschaltet."
        )
    entries = [(key, value) for key, value in entries if key != name]
    entries.append((name, filespec))
    entries.sort(key=lambda item: item[0])

    flat = Array()
    for key, value in entries:
        flat.append(String(key))
        flat.append(value)

    if root_names is None:
        pdf.Root.Names = pdf.make_indirect(Dictionary())
    pdf.Root.Names.EmbeddedFiles = pdf.make_indirect(Dictionary(Names=flat))

    # --- /AF (Associated Files) auf Dokumentebene
    af_entries = []
    existing_af = pdf.Root.get(Name.AF)
    if existing_af is not None:
        for item in existing_af:
            try:
                item_name = str(item.get(Name.UF) or item.get(Name.F) or "")
            except Exception:  # defekter Eintrag - lieber verwerfen
                continue
            if item_name != name:
                af_entries.append(item)
    af_entries.append(filespec)
    pdf.Root.AF = pdf.make_indirect(Array(af_entries))

    return filespec, replaced


def _set_output_intent(pdf: Pdf, icc_path: str | Path | None) -> tuple[str, list[str]]:
    """Sorgt fuer einen PDF/A-tauglichen OutputIntent (sRGB)."""
    warnings: list[str] = []
    existing = pdf.Root.get(Name.OutputIntents)
    if existing is not None and len(existing) > 0:
        for intent in existing:
            if intent.get(Name.DestOutputProfile) is not None:
                return "bereits im PDF vorhanden", warnings
        warnings.append(
            "Vorhandener OutputIntent ohne eingebettetes ICC-Profil wurde ersetzt."
        )

    profile_bytes, source = icc.load_profile(icc_path)
    profile_stream = pdf.make_indirect(Stream(pdf, profile_bytes))
    profile_stream.N = 3  # Anzahl der Farbkanaele (RGB)
    profile_stream.Alternate = Name.DeviceRGB

    pdf.Root.OutputIntents = pdf.make_indirect(
        Array(
            [
                pdf.make_indirect(
                    Dictionary(
                        Type=Name.OutputIntent,
                        S=Name.GTS_PDFA1,
                        OutputConditionIdentifier=String(icc.OUTPUT_CONDITION_IDENTIFIER),
                        OutputCondition=String(icc.PROFILE_DESCRIPTION),
                        Info=String(icc.PROFILE_DESCRIPTION),
                        RegistryName=String("http://www.color.org"),
                        DestOutputProfile=profile_stream,
                    )
                )
            ]
        )
    )
    return source, warnings


def _set_docinfo(pdf: Pdf, xmp_data: XmpData) -> None:
    """Setzt die klassischen Info-Felder passend zum XMP (PDF/A verlangt Gleichlauf)."""
    info = pdf.trailer.get(Name.Info)
    if info is None:
        info = pdf.make_indirect(Dictionary())
        pdf.trailer.Info = info

    info[Name.Title] = String(xmp_data.title)
    info[Name.Author] = String(xmp_data.author)
    info[Name.Subject] = String(xmp_data.subject)
    info[Name.Producer] = String(xmp_data.producer)
    info[Name.Creator] = String(xmp_data.creator_tool)
    info[Name.CreationDate] = _pdf_date(xmp_data.create_date)
    info[Name.ModDate] = _pdf_date(xmp_data.modify_date)
    if xmp_data.keywords:
        info[Name.Keywords] = String(xmp_data.keywords)
    elif Name.Keywords in info:
        del info[Name.Keywords]


def _existing_pdfa_part(pdf: Pdf) -> str | None:
    """Liest eine bereits vorhandene PDF/A-Kennung aus dem XMP des Quell-PDFs."""
    metadata = pdf.Root.get(Name.Metadata)
    if metadata is None:
        return None
    try:
        text = bytes(metadata.read_bytes()).decode("utf-8", "replace")
    except Exception:
        return None
    match = re.search(r"<pdfaid:part>\s*(\d+)\s*</pdfaid:part>", text)
    if match:
        return match.group(1)
    match = re.search(r'pdfaid:part\s*=\s*"(\d+)"', text)
    return match.group(1) if match else None


def _existing_create_date(pdf: Pdf, fallback: _dt.datetime) -> _dt.datetime:
    """Uebernimmt das urspruengliche Erstellungsdatum, wenn es lesbar ist."""
    info = pdf.trailer.get(Name.Info)
    if info is None:
        return fallback
    raw = info.get(Name.CreationDate)
    if raw is None:
        return fallback
    text = str(raw)
    if text.startswith("D:"):
        text = text[2:]
    try:
        stamp = _dt.datetime.strptime(text[:14], "%Y%m%d%H%M%S")
    except ValueError:
        return fallback
    return stamp.replace(tzinfo=fallback.tzinfo)


# --------------------------------------------------------------------------
# Hauptfunktion
# --------------------------------------------------------------------------


def build(
    pdf_path: str | Path,
    xml_bytes: bytes,
    info: InvoiceInfo,
    output_path: str | Path,
    options: BuildOptions | None = None,
) -> BuildResult:
    """Erzeugt das Hybrid-PDF.

    Args:
        pdf_path: visuelle Rechnung (moeglichst bereits PDF/A).
        xml_bytes: Inhalt der CII-XML, so wie er eingebettet werden soll.
        info: Ergebnis von :func:`zugferd.cii.parse`.
        output_path: Zieldatei.
        options: optionale Feineinstellungen.
    """
    options = options or BuildOptions()
    now = options.now or _dt.datetime.now().astimezone()
    flavour = info.flavour
    attachment_name = options.attachment_name or flavour.attachment_name
    warnings: list[str] = []

    source = Path(pdf_path)
    target = Path(output_path)
    if source.resolve() == target.resolve():
        raise BuildError("Quell- und Zieldatei sind identisch - bitte anderen Zielnamen waehlen.")

    if not source.is_file():
        raise BuildError(f"PDF nicht gefunden: {source}")

    try:
        pdf = pikepdf.open(source, password=options.password, allow_overwriting_input=False)
    except pikepdf.PasswordError as exc:
        raise BuildError(
            f"{source} ist passwortgeschuetzt. Passwort mit --password uebergeben."
        ) from exc
    except pikepdf.PdfError as exc:
        raise BuildError(f"{source} konnte nicht gelesen werden: {exc}") from exc

    with pdf:
        if pdf.is_encrypted:
            warnings.append(
                "Das Quell-PDF war verschluesselt; die Verschluesselung wurde "
                "entfernt (PDF/A erlaubt keine Verschluesselung)."
            )

        previous_part = _existing_pdfa_part(pdf)
        if previous_part and options.pdfa_part and previous_part != options.pdfa_part:
            warnings.append(
                f"Das Quell-PDF war als PDF/A-{previous_part} gekennzeichnet; die "
                f"Kennung wurde auf PDF/A-{options.pdfa_part}"
                f"{options.pdfa_conformance.lower()} geaendert. PDF/A-1 und -2 "
                "erlauben keine eingebetteten Rechnungsdaten."
            )

        _, replaced = _attach_xml(
            pdf,
            xml_bytes,
            attachment_name,
            options.attachment_description
            or f"{info.document_title} ({flavour.key}, {info.conformance_level})",
            now,
            options.replace_existing,
        )
        if replaced:
            warnings.append(
                f"Vorhandener Anhang {attachment_name!r} wurde durch die neue XML ersetzt."
            )

        icc_source = "nicht gesetzt"
        if options.pdfa_part:
            icc_source, intent_warnings = _set_output_intent(pdf, options.icc_path)
            warnings.extend(intent_warnings)

        xmp_data = XmpData(
            flavour=flavour,
            conformance_level=info.conformance_level,
            title=options.title or info.document_title,
            author=options.author or info.seller_name or "",
            subject=options.subject
            or _default_subject(info),
            producer=options.producer,
            creator_tool=options.creator_tool,
            create_date=_existing_create_date(pdf, now),
            modify_date=now,
            keywords=options.keywords or "",
            pdfa_part=options.pdfa_part,
            pdfa_conformance=options.pdfa_conformance,
        )

        metadata = Stream(pdf, build_xmp(xmp_data))
        metadata.Type = Name.Metadata
        metadata.Subtype = Name.XML
        pdf.Root.Metadata = pdf.make_indirect(metadata)

        _set_docinfo(pdf, xmp_data)

        if options.page_mode_attachments:
            pdf.Root.PageMode = Name.UseAttachments

        target.parent.mkdir(parents=True, exist_ok=True)
        # compress_streams=False laesst bereits komprimierte Streams unangetastet,
        # verhindert aber, dass der XMP-Stream komprimiert wird - PDF/A verlangt
        # unkomprimierte Metadaten.
        pdf.save(
            target,
            min_version="1.7",
            compress_streams=False,
            object_stream_mode=pikepdf.ObjectStreamMode.preserve,
            fix_metadata_version=False,
        )

    return BuildResult(
        output=target,
        attachment_name=attachment_name,
        conformance_level=info.conformance_level,
        flavour=flavour,
        icc_source=icc_source,
        replaced_attachments=replaced,
        warnings=warnings + info.warnings,
    )


def _default_subject(info: InvoiceInfo) -> str:
    parts = [info.type_name]
    if info.invoice_number:
        parts.append(f"Nr. {info.invoice_number}")
    if info.issue_date:
        parts.append(f"vom {info.issue_date.strftime('%d.%m.%Y')}")
    if info.grand_total and info.currency:
        parts.append(f"ueber {info.grand_total} {info.currency}")
    return " ".join(parts)
