"""Kommandozeile des ZUGFeRD-Tools.

    zugferd build  rechnung.pdf rechnung.xml -o zugferd.pdf
    zugferd check  rechnung.xml
    zugferd inspect zugferd.pdf [--extract-xml raus.xml]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__, cii
from .cii import FLAVOURS, CiiError
from .inspect import inspect as inspect_pdf
from .pdf import BuildError, BuildOptions, build

OK = "  [ok] "
FAIL = "  [!!] "
WARN = "  [ ! ] "


def _read_xml(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError as exc:
        raise SystemExit(f"XML nicht lesbar: {exc}")


def _print_invoice(info: cii.InvoiceInfo) -> None:
    print(f"  Profil            : {info.conformance_level}  ({info.profile_urn})")
    print(f"  Format            : {info.flavour.key} -> {info.flavour.attachment_name}")
    print(f"  Rechnungsart      : {info.type_code or '-'} ({info.type_name})")
    print(f"  Rechnungsnummer   : {info.invoice_number or '-'}")
    print(f"  Rechnungsdatum    : {info.issue_date.strftime('%d.%m.%Y') if info.issue_date else '-'}")
    print(f"  Verkaeufer        : {info.seller_name or '-'}")
    print(f"  Kaeufer           : {info.buyer_name or '-'}")
    total = f"{info.grand_total} {info.currency}" if info.grand_total else "-"
    print(f"  Bruttobetrag      : {total}")


# --------------------------------------------------------------------------
# Unterbefehle
# --------------------------------------------------------------------------


def cmd_build(args: argparse.Namespace) -> int:
    xml_bytes = _read_xml(Path(args.xml))
    try:
        info = cii.parse(xml_bytes)
    except CiiError as exc:
        print(f"Fehler in der XML: {exc}", file=sys.stderr)
        return 2

    if args.profile:
        info.conformance_level = args.profile
    if args.format:
        info.flavour = FLAVOURS[args.format]

    output = Path(args.output) if args.output else Path(args.pdf).with_suffix(".zugferd.pdf")
    if output.exists() and not args.force:
        print(f"{output} existiert bereits - mit --force ueberschreiben.", file=sys.stderr)
        return 2

    options = BuildOptions(
        attachment_name=args.attachment_name,
        title=args.title,
        author=args.author,
        subject=args.subject,
        keywords=args.keywords,
        icc_path=args.icc,
        pdfa_part=None if args.no_pdfa else "3",
        pdfa_conformance=args.pdfa_conformance,
        page_mode_attachments=not args.no_page_mode,
        password=args.password or "",
    )

    try:
        result = build(args.pdf, xml_bytes, info, output, options)
    except BuildError as exc:
        print(f"Fehler: {exc}", file=sys.stderr)
        return 2

    print(f"Erzeugt: {result.output}")
    _print_invoice(info)
    print(f"  Anhang            : {result.attachment_name}")
    print(f"  ICC-Profil        : {result.icc_source}")
    print(
        "  PDF/A-Kennung     : "
        + (f"PDF/A-3{options.pdfa_conformance.lower()}" if options.pdfa_part else "keine")
    )
    for warning in result.warnings:
        print(WARN + warning)
    if options.pdfa_part:
        print(
            WARN
            + "Die PDF/A-3-Kennung wird gesetzt, das Quell-PDF aber nicht "
            "konvertiert. Fuer echte Konformitaet muss es bereits PDF/A-tauglich "
            "sein (eingebettete Schriften, keine Transparenz-Sonderfaelle) - "
            "bitte mit veraPDF pruefen."
        )
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    xml_bytes = _read_xml(Path(args.xml))
    try:
        info = cii.parse(xml_bytes)
    except CiiError as exc:
        print(FAIL + str(exc), file=sys.stderr)
        return 2
    print(f"{args.xml}: verwertbare CII-Rechnung")
    _print_invoice(info)
    for warning in info.warnings:
        print(WARN + warning)
    return 1 if info.warnings and args.strict else 0


def cmd_inspect(args: argparse.Namespace) -> int:
    result = inspect_pdf(args.pdf, password=args.password or "")
    print(f"{result.path}:")
    for check in result.checks:
        marker = OK if check.ok else FAIL
        detail = f"  ({check.detail})" if check.detail else ""
        print(f"{marker}{check.label}{detail}")
    if result.invoice is not None:
        print("\nRechnungsdaten aus der eingebetteten XML:")
        _print_invoice(result.invoice)
    if args.extract_xml and result.xml_bytes:
        Path(args.extract_xml).write_bytes(result.xml_bytes)
        print(f"\nXML geschrieben nach {args.extract_xml}")
    elif args.extract_xml:
        print("\nKeine XML zum Extrahieren gefunden.", file=sys.stderr)
        return 2
    return 0 if result.ok else 1


# --------------------------------------------------------------------------
# Parser
# --------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="zugferd",
        description=(
            "Verbindet eine PDF-Rechnung mit einer CII-XML zu einem "
            "ZUGFeRD-/Factur-X-Hybrid-PDF."
        ),
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    build_cmd = sub.add_parser("build", help="Hybrid-PDF erzeugen")
    build_cmd.add_argument("pdf", help="visuelle Rechnung (PDF)")
    build_cmd.add_argument("xml", help="Rechnungsdaten (CII-XML)")
    build_cmd.add_argument("-o", "--output", help="Zieldatei (Standard: <pdf>.zugferd.pdf)")
    build_cmd.add_argument("--force", action="store_true", help="Zieldatei ueberschreiben")
    build_cmd.add_argument(
        "--format",
        choices=sorted(FLAVOURS),
        help="Format erzwingen (Standard: aus der XML abgeleitet)",
    )
    build_cmd.add_argument(
        "--profile",
        help="ConformanceLevel im XMP erzwingen, z. B. 'EN 16931' oder 'EXTENDED'",
    )
    build_cmd.add_argument("--attachment-name", help="Dateiname des Anhangs erzwingen")
    build_cmd.add_argument("--title", help="Titel in den PDF-Metadaten")
    build_cmd.add_argument("--author", help="Autor (Standard: Verkaeufer aus der XML)")
    build_cmd.add_argument("--subject", help="Betreff in den PDF-Metadaten")
    build_cmd.add_argument("--keywords", help="Stichworte in den PDF-Metadaten")
    build_cmd.add_argument("--icc", help="eigenes ICC-Profil fuer den OutputIntent")
    build_cmd.add_argument(
        "--pdfa-conformance", default="B", choices=["A", "B", "U"], help="Standard: B"
    )
    build_cmd.add_argument(
        "--no-pdfa",
        action="store_true",
        help="keine PDF/A-Kennung und keinen OutputIntent setzen",
    )
    build_cmd.add_argument(
        "--no-page-mode",
        action="store_true",
        help="PageMode /UseAttachments nicht setzen",
    )
    build_cmd.add_argument("--password", help="Passwort des Quell-PDFs")
    build_cmd.set_defaults(func=cmd_build)

    check_cmd = sub.add_parser("check", help="XML analysieren, ohne PDF zu bauen")
    check_cmd.add_argument("xml")
    check_cmd.add_argument(
        "--strict", action="store_true", help="Hinweise als Fehler werten (Exitcode 1)"
    )
    check_cmd.set_defaults(func=cmd_check)

    inspect_cmd = sub.add_parser("inspect", help="fertiges Hybrid-PDF pruefen")
    inspect_cmd.add_argument("pdf")
    inspect_cmd.add_argument("--extract-xml", help="eingebettete XML herausschreiben")
    inspect_cmd.add_argument("--password", help="Passwort des PDFs")
    inspect_cmd.set_defaults(func=cmd_inspect)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
