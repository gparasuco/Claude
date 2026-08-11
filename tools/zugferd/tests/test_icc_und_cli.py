"""Tests des ICC-Generators und der Kommandozeile."""

from __future__ import annotations

import struct
from pathlib import Path

from zugferd import icc
from zugferd.cli import main


def test_icc_profil_ist_strukturell_gueltig():
    data = icc.build_srgb_profile()
    assert struct.unpack(">I", data[0:4])[0] == len(data)
    assert data[36:40] == b"acsp"  # Pflichtsignatur im Header
    assert data[12:16] == b"mntr"
    assert data[16:20] == b"RGB "
    assert data[20:24] == b"XYZ "

    count = struct.unpack(">I", data[128:132])[0]
    tags = {}
    for index in range(count):
        start = 132 + 12 * index
        signature = data[start : start + 4]
        offset, size = struct.unpack(">II", data[start + 4 : start + 12])
        assert offset + size <= len(data), f"{signature} zeigt aus dem Profil heraus"
        assert offset % 4 == 0, f"{signature} ist nicht 4-Byte-ausgerichtet"
        tags[signature] = data[offset : offset + size]

    for pflicht in (b"desc", b"wtpt", b"rXYZ", b"gXYZ", b"bXYZ", b"rTRC", b"gTRC", b"bTRC", b"cprt"):
        assert pflicht in tags
    assert tags[b"rXYZ"][:4] == b"XYZ "
    assert tags[b"rTRC"][:4] == b"curv"
    # Weisspunkt D50: X ~ 0.9642
    x = struct.unpack(">i", tags[b"wtpt"][8:12])[0] / 65536.0
    assert abs(x - 0.9642) < 0.001


def test_eigenes_icc_profil_wird_uebernommen(tmp_path: Path):
    eigen = tmp_path / "eigen.icc"
    eigen.write_bytes(icc.build_srgb_profile())
    data, quelle = icc.load_profile(eigen)
    assert data == eigen.read_bytes()
    assert quelle == str(eigen)


def test_cli_bau_und_pruefung(sample_pdf: Path, sample_xml_path: Path, tmp_path: Path, capsys):
    out = tmp_path / "cli.pdf"
    assert main(["build", str(sample_pdf), str(sample_xml_path), "-o", str(out)]) == 0
    assert out.exists()

    # Ohne --force darf nicht ueberschrieben werden
    assert main(["build", str(sample_pdf), str(sample_xml_path), "-o", str(out)]) == 2

    capsys.readouterr()
    assert main(["inspect", str(out)]) == 0
    ausgabe = capsys.readouterr().out
    assert "[!!]" not in ausgabe
    assert "RE-2026-0815" in ausgabe


def test_cli_check_meldet_ubl(tmp_path: Path):
    ubl = tmp_path / "ubl.xml"
    ubl.write_text(
        '<?xml version="1.0"?><Invoice '
        'xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"/>',
        encoding="utf-8",
    )
    assert main(["check", str(ubl)]) == 2


def test_cli_extrahiert_xml(sample_pdf: Path, sample_xml_path: Path, tmp_path: Path):
    out = tmp_path / "cli2.pdf"
    main(["build", str(sample_pdf), str(sample_xml_path), "-o", str(out)])
    ziel = tmp_path / "raus.xml"
    assert main(["inspect", str(out), "--extract-xml", str(ziel)]) == 0
    assert ziel.read_bytes() == sample_xml_path.read_bytes()


def test_cli_erzwingt_profil_und_anhangsnamen(
    sample_pdf: Path, sample_xml_path: Path, tmp_path: Path
):
    out = tmp_path / "cli3.pdf"
    assert (
        main(
            [
                "build",
                str(sample_pdf),
                str(sample_xml_path),
                "-o",
                str(out),
                "--profile",
                "EXTENDED",
                "--attachment-name",
                "xrechnung.xml",
            ]
        )
        == 0
    )
    import pikepdf

    with pikepdf.open(out) as pdf:
        xmp = bytes(pdf.Root.Metadata.read_bytes()).decode("utf-8")
        assert "<fx:ConformanceLevel>EXTENDED</fx:ConformanceLevel>" in xmp
        assert str(pdf.Root.Names.EmbeddedFiles.Names[0]) == "xrechnung.xml"


def test_cli_meldet_fehlende_dateien_ohne_traceback(
    sample_pdf: Path, sample_xml_path: Path, tmp_path: Path, capsys
):
    assert main(["build", str(tmp_path / "gibtsnicht.pdf"), str(sample_xml_path)]) == 2
    assert "nicht gefunden" in capsys.readouterr().err

    kaputt = tmp_path / "kaputt.xml"
    kaputt.write_text("kein xml", encoding="utf-8")
    assert main(["build", str(sample_pdf), str(kaputt), "-o", str(tmp_path / "x.pdf")]) == 2
