"""Analyse der Rechnungs-XML (UN/CEFACT CII) fuer ZUGFeRD / Factur-X.

Das Modul liest die fuer die PDF-Einbettung noetigen Angaben aus der XML:
Profil (BASIC, EN 16931, ...), ZUGFeRD-Version, Rechnungsnummer, Datum usw.
Es parst bewusst *namespace-tolerant* (nur ueber lokale Elementnamen), damit
sowohl ZUGFeRD 1.0 als auch 2.x/Factur-X und die diversen Praefix-Varianten
der ERP-Exporte verarbeitet werden koennen.
"""

from __future__ import annotations

import datetime as _dt
import re
from dataclasses import dataclass, field
from xml.etree import ElementTree as ET

# --------------------------------------------------------------------------
# Profile
# --------------------------------------------------------------------------

# Profil-URN (ram:GuidelineSpecifiedDocumentContextParameter/ram:ID)
# -> Bezeichnung fuer XMP (fx:ConformanceLevel)
_PROFILE_URNS = {
    # --- ZUGFeRD 2.1+ / Factur-X 1.0 -------------------------------------
    "urn:factur-x.eu:1p0:minimum": "MINIMUM",
    "urn:zugferd.de:2p0:minimum": "MINIMUM",
    "urn:factur-x.eu:1p0:basicwl": "BASIC WL",
    "urn:zugferd.de:2p0:basicwl": "BASIC WL",
    "urn:cen.eu:en16931:2017#compliant#urn:factur-x.eu:1p0:basic": "BASIC",
    "urn:cen.eu:en16931:2017#compliant#urn:zugferd.de:2p0:basic": "BASIC",
    "urn:cen.eu:en16931:2017": "EN 16931",
    "urn:cen.eu:en16931:2017#conformant#urn:factur-x.eu:1p0:extended": "EXTENDED",
    "urn:cen.eu:en16931:2017#conformant#urn:zugferd.de:2p0:extended": "EXTENDED",
    # --- ZUGFeRD 1.0 ------------------------------------------------------
    "urn:ferd:CrossIndustryDocument:invoice:1p0:basic": "BASIC",
    "urn:ferd:CrossIndustryDocument:invoice:1p0:comfort": "COMFORT",
    "urn:ferd:CrossIndustryDocument:invoice:1p0:extended": "EXTENDED",
}

# XRechnung wird ueber ein Praefix erkannt, weil die Kennung die
# XRechnung-Version enthaelt (…xrechnung_3.0, …xrechnung_2.3 usw.).
_XRECHNUNG_PREFIX = "urn:cen.eu:en16931:2017#compliant#urn:xoev-de:kosit:standard:xrechnung"

# Rechnungsarten nach UNTDID 1001 (BT-3), die ZUGFeRD zulaesst.
_TYPE_CODES = {
    "80": "Belastungsanzeige Warenwert",
    "84": "Korrigierte Rechnung",
    "326": "Teilrechnung",
    "380": "Rechnung",
    "381": "Gutschrift (Storno)",
    "384": "Rechnungskorrektur",
    "389": "Gutschriftsverfahren (Selbstfakturierung)",
    "261": "Gutschriftsanzeige",
    "386": "Vorauszahlungsrechnung",
    "875": "Abschlagsrechnung Bau",
    "876": "Teilschlussrechnung Bau",
    "877": "Schlussrechnung Bau",
}


@dataclass(frozen=True)
class ZugferdFlavour:
    """Format-Variante: bestimmt Dateiname und XMP-Namensraum der Einbettung."""

    key: str
    attachment_name: str
    xmp_prefix: str
    xmp_namespace: str
    xmp_version: str
    description: str

    @property
    def schema_label(self) -> str:
        return self.description


#: ZUGFeRD 2.1 und neuer sowie Factur-X 1.0 (Standardfall).
FLAVOUR_FACTURX = ZugferdFlavour(
    key="factur-x",
    attachment_name="factur-x.xml",
    xmp_prefix="fx",
    xmp_namespace="urn:factur-x:pdfa:CrossIndustryDocument:invoice:1p0#",
    xmp_version="1.0",
    description="Factur-X PDFA Extension Schema",
)

#: ZUGFeRD 2.0 (Uebergangsversion, eigener Dateiname und Namensraum).
FLAVOUR_ZF20 = ZugferdFlavour(
    key="zugferd-2.0",
    attachment_name="zugferd-invoice.xml",
    xmp_prefix="zf",
    xmp_namespace="urn:zugferd:pdfa:CrossIndustryDocument:invoice:2p0#",
    xmp_version="2p0",
    description="ZUGFeRD PDFA Extension Schema",
)

#: ZUGFeRD 1.0 (veraltet, aber im Bestand noch anzutreffen).
FLAVOUR_ZF10 = ZugferdFlavour(
    key="zugferd-1.0",
    attachment_name="ZUGFeRD-invoice.xml",
    xmp_prefix="zf",
    xmp_namespace="urn:ferd:pdfa:CrossIndustryDocument:invoice:1p0#",
    xmp_version="1.0",
    description="ZUGFeRD PDFA Extension Schema",
)

FLAVOURS = {f.key: f for f in (FLAVOUR_FACTURX, FLAVOUR_ZF20, FLAVOUR_ZF10)}


class CiiError(Exception):
    """Die XML ist keine verwertbare ZUGFeRD-/Factur-X-Rechnung."""


@dataclass
class InvoiceInfo:
    """Aus der XML gelesene Kopfdaten."""

    profile_urn: str
    conformance_level: str
    flavour: ZugferdFlavour
    invoice_number: str | None = None
    issue_date: _dt.date | None = None
    type_code: str | None = None
    seller_name: str | None = None
    buyer_name: str | None = None
    currency: str | None = None
    grand_total: str | None = None
    warnings: list[str] = field(default_factory=list)

    @property
    def type_name(self) -> str:
        return _TYPE_CODES.get(self.type_code or "", "unbekannte Rechnungsart")

    @property
    def document_title(self) -> str:
        """Titel fuer PDF-Metadaten, z. B. 'Rechnung 2026-0815'."""
        base = _TYPE_CODES.get(self.type_code or "", "Rechnung")
        if self.invoice_number:
            return f"{base} {self.invoice_number}"
        return base


# --------------------------------------------------------------------------
# XML-Hilfen (namespace-tolerant)
# --------------------------------------------------------------------------


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _find(elem: ET.Element | None, *path: str) -> ET.Element | None:
    """Folgt einem Pfad aus lokalen Elementnamen; None wenn nicht vorhanden."""
    current = elem
    for name in path:
        if current is None:
            return None
        for child in current:
            if _local(child.tag) == name:
                current = child
                break
        else:
            return None
    return current


def _text(elem: ET.Element | None, *path: str) -> str | None:
    node = _find(elem, *path) if path else elem
    if node is None or node.text is None:
        return None
    value = node.text.strip()
    return value or None


def _parse_date(value: str | None, fmt: str | None) -> _dt.date | None:
    if not value:
        return None
    value = value.strip()
    try:
        if fmt in (None, "102") and re.fullmatch(r"\d{8}", value):
            return _dt.datetime.strptime(value, "%Y%m%d").date()
        if fmt == "610" and re.fullmatch(r"\d{6}", value):
            return _dt.datetime.strptime(value + "01", "%Y%m%d").date()
        # ISO-Schreibweise kommt in der Praxis ebenfalls vor
        return _dt.date.fromisoformat(value[:10])
    except ValueError:
        return None


# --------------------------------------------------------------------------
# Profil-Erkennung
# --------------------------------------------------------------------------


def classify_profile(urn: str) -> tuple[str, list[str]]:
    """Ordnet eine Profilkennung einer Konformitaetsstufe zu."""
    warnings: list[str] = []
    urn = urn.strip()
    if urn in _PROFILE_URNS:
        return _PROFILE_URNS[urn], warnings
    if urn.startswith(_XRECHNUNG_PREFIX):
        return "XRECHNUNG", warnings
    warnings.append(
        f"Unbekannte Profilkennung {urn!r}; ConformanceLevel wird auf "
        "'EN 16931' gesetzt. Bei Bedarf mit --profile ueberschreiben."
    )
    return "EN 16931", warnings


def _flavour_for(root_local: str, root_ns: str, profile_urn: str) -> ZugferdFlavour:
    if root_local == "CrossIndustryDocument" or ":1p0" in root_ns:
        return FLAVOUR_ZF10
    if profile_urn.endswith("urn:zugferd.de:2p0:basic") or "zugferd.de:2p0" in profile_urn:
        return FLAVOUR_ZF20
    return FLAVOUR_FACTURX


# --------------------------------------------------------------------------
# Hauptfunktion
# --------------------------------------------------------------------------


def parse(xml_bytes: bytes) -> InvoiceInfo:
    """Liest die Kopfdaten aus einer CII-Rechnung.

    Raises:
        CiiError: wenn die Datei kein wohlgeformtes XML oder keine
            CII-Rechnung ist (z. B. UBL, das ZUGFeRD nicht einbettet).
    """
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise CiiError(f"XML ist nicht wohlgeformt: {exc}") from exc

    root_local = _local(root.tag)
    root_ns = root.tag[1:].split("}", 1)[0] if root.tag.startswith("{") else ""

    if root_local in ("Invoice", "CreditNote"):
        raise CiiError(
            "Die Datei ist eine UBL-Rechnung. ZUGFeRD/Factur-X bettet nur "
            "UN/CEFACT CII ein (CrossIndustryInvoice). UBL-XRechnungen muessen "
            "vorher nach CII konvertiert werden."
        )
    if root_local not in ("CrossIndustryInvoice", "CrossIndustryDocument"):
        raise CiiError(
            f"Wurzelelement {root_local!r} ist keine CII-Rechnung "
            "(erwartet: CrossIndustryInvoice)."
        )

    # ZUGFeRD 2.x: ExchangedDocumentContext, ZUGFeRD 1.0: SpecifiedExchangedDocumentContext
    context = _find(root, "ExchangedDocumentContext") or _find(
        root, "SpecifiedExchangedDocumentContext"
    )
    profile_urn = _text(context, "GuidelineSpecifiedDocumentContextParameter", "ID")
    warnings: list[str] = []
    if not profile_urn:
        raise CiiError(
            "Profilkennung fehlt (ExchangedDocumentContext/"
            "GuidelineSpecifiedDocumentContextParameter/ID). Ohne Profil kann "
            "kein gueltiges ZUGFeRD-PDF erzeugt werden."
        )
    conformance, profile_warnings = classify_profile(profile_urn)
    warnings.extend(profile_warnings)

    # Kopfdaten: ZUGFeRD 2.x nutzt ExchangedDocument, 1.0 HeaderExchangedDocument
    header = _find(root, "ExchangedDocument") or _find(root, "HeaderExchangedDocument")
    invoice_number = _text(header, "ID")
    type_code = _text(header, "TypeCode")

    date_node = _find(header, "IssueDateTime", "DateTimeString")
    issue_date = _parse_date(
        date_node.text if date_node is not None else None,
        date_node.get("format") if date_node is not None else None,
    )

    transaction = _find(root, "SupplyChainTradeTransaction")
    agreement = _find(transaction, "ApplicableHeaderTradeAgreement")
    settlement = _find(transaction, "ApplicableHeaderTradeSettlement")

    seller_name = _text(agreement, "SellerTradeParty", "Name")
    buyer_name = _text(agreement, "BuyerTradeParty", "Name")
    currency = _text(settlement, "InvoiceCurrencyCode")
    grand_total = _text(
        settlement,
        "SpecifiedTradeSettlementHeaderMonetarySummation",
        "GrandTotalAmount",
    )

    if not invoice_number:
        warnings.append("Rechnungsnummer (BT-1) fehlt in der XML.")
    if issue_date is None:
        warnings.append("Rechnungsdatum (BT-2) fehlt oder ist unlesbar.")
    if type_code and type_code not in _TYPE_CODES:
        warnings.append(
            f"Rechnungsart {type_code!r} ist keiner ueblichen UNTDID-1001-Art "
            "zugeordnet."
        )

    return InvoiceInfo(
        profile_urn=profile_urn,
        conformance_level=conformance,
        flavour=_flavour_for(root_local, root_ns, profile_urn),
        invoice_number=invoice_number,
        issue_date=issue_date,
        type_code=type_code,
        seller_name=seller_name,
        buyer_name=buyer_name,
        currency=currency,
        grand_total=grand_total,
        warnings=warnings,
    )
