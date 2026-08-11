"""Erzeugt ein minimales sRGB-ICC-Profil fuer den PDF/A-OutputIntent.

PDF/A verlangt einen OutputIntent mit eingebettetem ICC-Profil, sobald das
Dokument geraeteabhaengige Farben (DeviceRGB/DeviceGray) verwendet - also
praktisch immer. Damit das Tool ohne Binaerdatei im Repository auskommt,
wird hier ein gueltiges ICC-v2-Matrix/TRC-Profil mit den sRGB-Primaerfarben
(auf D50 adaptiert) und Gamma 2.2 erzeugt.

Liegt auf dem System ein "echtes" sRGB-Profil (z. B. aus icc-profiles-free),
wird dieses bevorzugt - siehe `find_system_srgb`.
"""

from __future__ import annotations

import datetime as _dt
import struct
from pathlib import Path

# Uebliche Ablageorte eines sRGB-Profils unter Linux/macOS.
_SYSTEM_PROFILES = (
    "/usr/share/color/icc/sRGB.icc",
    "/usr/share/color/icc/colord/sRGB.icc",
    "/usr/share/color/icc/ghostscript/srgb.icc",
    "/usr/share/ghostscript/iccprofiles/srgb.icc",
    "/System/Library/ColorSync/Profiles/sRGB Profile.icc",
)

# sRGB-Primaerfarben, chromatisch auf den PCS-Weisspunkt D50 adaptiert
# (Werte wie im offiziellen sRGB-IEC61966-2.1-Profil).
_RED = (0.4360, 0.2225, 0.0139)
_GREEN = (0.3851, 0.7169, 0.0971)
_BLUE = (0.1431, 0.0606, 0.7141)
_D50 = (0.9642, 1.0000, 0.8249)

PROFILE_DESCRIPTION = "sRGB IEC61966-2.1"
OUTPUT_CONDITION_IDENTIFIER = "sRGB IEC61966-2.1"


def find_system_srgb() -> Path | None:
    """Liefert ein auf dem System vorhandenes sRGB-Profil oder None."""
    for candidate in _SYSTEM_PROFILES:
        path = Path(candidate)
        if path.is_file() and path.stat().st_size > 128:
            return path
    return None


def _s15fixed16(value: float) -> bytes:
    return struct.pack(">i", int(round(value * 65536.0)))


def _xyz_type(xyz: tuple[float, float, float]) -> bytes:
    return b"XYZ " + b"\x00" * 4 + b"".join(_s15fixed16(v) for v in xyz)


def _curve_type(gamma: float) -> bytes:
    # count == 1 -> ein u8Fixed8-Wert, der als Gamma interpretiert wird
    return b"curv" + b"\x00" * 4 + struct.pack(">I", 1) + struct.pack(">H", int(round(gamma * 256)))


def _desc_type(text: str) -> bytes:
    ascii_bytes = text.encode("ascii", "replace") + b"\x00"
    return (
        b"desc"
        + b"\x00" * 4
        + struct.pack(">I", len(ascii_bytes))
        + ascii_bytes
        + struct.pack(">I", 0)  # Unicode language code
        + struct.pack(">I", 0)  # Unicode count
        + struct.pack(">H", 0)  # ScriptCode code
        + struct.pack(">B", 0)  # ScriptCode count
        + b"\x00" * 67  # ScriptCode-Puffer (feste Laenge)
    )


def _text_type(text: str) -> bytes:
    return b"text" + b"\x00" * 4 + text.encode("ascii", "replace") + b"\x00"


def _pad4(data: bytes) -> bytes:
    return data + b"\x00" * (-len(data) % 4)


def build_srgb_profile(created: _dt.datetime | None = None) -> bytes:
    """Baut ein vollstaendiges, gueltiges ICC-v2.1-Display-Profil (sRGB)."""
    created = created or _dt.datetime(2024, 1, 1, 0, 0, 0)

    tags: list[tuple[bytes, bytes]] = [
        (b"desc", _desc_type(PROFILE_DESCRIPTION)),
        (b"wtpt", _xyz_type(_D50)),
        (b"rXYZ", _xyz_type(_RED)),
        (b"gXYZ", _xyz_type(_GREEN)),
        (b"bXYZ", _xyz_type(_BLUE)),
        (b"rTRC", _curve_type(2.2)),
        (b"gTRC", _curve_type(2.2)),
        (b"bTRC", _curve_type(2.2)),
        (b"cprt", _text_type("Public Domain - generiert vom ZUGFeRD-Tool")),
    ]

    header_size = 128
    table_size = 4 + 12 * len(tags)
    offset = header_size + table_size
    # Tabellenstart auf 4 Byte ausrichten (bei 12-Byte-Eintraegen ohnehin gegeben)
    offset += -offset % 4

    table = bytearray(struct.pack(">I", len(tags)))
    body = bytearray()
    # Identische Kurven duerfen sich denselben Speicher teilen; das erwarten
    # manche Validatoren fuer rTRC/gTRC/bTRC sogar.
    seen: dict[bytes, tuple[int, int]] = {}
    for signature, data in tags:
        if data in seen:
            tag_offset, tag_size = seen[data]
        else:
            tag_offset = offset + len(body)
            tag_size = len(data)
            body += _pad4(data)
            seen[data] = (tag_offset, tag_size)
        table += signature + struct.pack(">II", tag_offset, tag_size)

    total_size = offset + len(body)

    header = bytearray(128)
    struct.pack_into(">I", header, 0, total_size)
    header[4:8] = b"\x00" * 4  # bevorzugte CMM: keine
    struct.pack_into(">I", header, 8, 0x02100000)  # Version 2.1.0
    header[12:16] = b"mntr"  # Geraeteklasse: Display
    header[16:20] = b"RGB "
    header[20:24] = b"XYZ "  # PCS
    struct.pack_into(
        ">6H",
        header,
        24,
        created.year,
        created.month,
        created.day,
        created.hour,
        created.minute,
        created.second,
    )
    header[36:40] = b"acsp"
    header[40:44] = b"\x00" * 4  # Plattform
    struct.pack_into(">I", header, 44, 0)  # Flags: nicht eingebettet, unabhaengig
    header[48:52] = b"\x00" * 4  # Hersteller
    header[52:56] = b"\x00" * 4  # Modell
    header[56:64] = b"\x00" * 8  # Geraeteattribute
    struct.pack_into(">I", header, 64, 0)  # Rendering Intent: perceptual
    header[68:80] = _xyz_type(_D50)[8:]  # PCS-Illuminant D50 (nur die 3 Zahlen)
    header[80:84] = b"\x00" * 4  # Ersteller
    header[84:100] = b"\x00" * 16  # Profil-ID (optional, hier leer)

    return bytes(header) + bytes(table) + b"\x00" * (offset - header_size - len(table)) + bytes(body)


def load_profile(path: str | Path | None) -> tuple[bytes, str]:
    """Laedt ein ICC-Profil bzw. faellt auf das erzeugte sRGB-Profil zurueck.

    Returns:
        (Profildaten, Quellenbeschreibung)
    """
    if path is not None:
        data = Path(path).read_bytes()
        if len(data) < 128:
            raise ValueError(f"{path} ist kein ICC-Profil (zu klein).")
        return data, str(path)

    system = find_system_srgb()
    if system is not None:
        return system.read_bytes(), str(system)
    return build_srgb_profile(), "eingebautes sRGB-Profil"
