#!/usr/bin/env python3
"""Erzeugt ein einfaches Rechnungs-PDF ohne Fremdbibliotheken.

Zweck: Testdaten fuer `zugferd build`, wenn kein "echtes" Rechnungs-PDF zur
Hand ist. Das Ergebnis ist ein normales PDF 1.7 mit einer Seite und der
Standardschrift Helvetica - fuer Tests ausreichend, fuer den Produktivbetrieb
nicht (PDF/A verlangt eingebettete Schriften; Helvetica ist es nicht).

    python3 samples/make_sample_pdf.py samples/rechnung.pdf
"""

from __future__ import annotations

import sys
from pathlib import Path

LINES = [
    (72, 760, 18, "Musterlieferant GmbH"),
    (72, 740, 9, "Musterstrasse 1 - 68161 Mannheim - USt-IdNr. DE123456789"),
    (72, 690, 14, "Rechnung RE-2026-0815"),
    (72, 665, 10, "Rechnungsdatum: 11.03.2026"),
    (72, 650, 10, "Leistungsdatum: 28.02.2026"),
    (72, 635, 10, "Kunde: Beispielkunde AG, Kundenweg 7, 10115 Berlin"),
    (72, 590, 10, "Pos. 1  Beratungsleistung SAP-Rechnungseingang"),
    (72, 575, 10, "        10,00 Stunden x 1.000,00 EUR = 10.000,00 EUR"),
    (72, 535, 10, "Nettobetrag                     10.000,00 EUR"),
    (72, 520, 10, "zzgl. 19 % USt                   1.900,00 EUR"),
    (72, 500, 12, "Gesamtbetrag                    11.900,00 EUR"),
    (72, 460, 9, "Zahlbar innerhalb von 30 Tagen ohne Abzug."),
]


def _escape(text: str) -> str:
    return text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


def build_content() -> bytes:
    parts = ["BT"]
    for x, y, size, text in LINES:
        parts.append(f"/F1 {size} Tf 1 0 0 1 {x} {y} Tm ({_escape(text)}) Tj")
    parts.append("ET")
    return "\n".join(parts).encode("latin-1")


def make_pdf(path: Path) -> Path:
    content = build_content()
    objects: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
        b"/Encoding /WinAnsiEncoding >>",
        b"<< /Title (Rechnung RE-2026-0815) /Author (Musterlieferant GmbH) "
        b"/Producer (make_sample_pdf.py) /CreationDate (D:20260311090000+01'00') >>",
    ]

    out = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"

    xref_offset = len(out)
    out += b"xref\n0 %d\n" % (len(objects) + 1)
    out += b"0000000000 65535 f \n"
    for offset in offsets[1:]:
        out += b"%010d 00000 n \n" % offset
    out += (
        b"trailer\n<< /Size %d /Root 1 0 R /Info 6 0 R "
        b"/ID [<0123456789abcdef0123456789abcdef> <0123456789abcdef0123456789abcdef>] >>\n"
        % (len(objects) + 1)
    )
    out += b"startxref\n%d\n%%%%EOF\n" % xref_offset

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(out))
    return path


if __name__ == "__main__":
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "rechnung.pdf")
    print(f"geschrieben: {make_pdf(target)}")
