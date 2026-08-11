from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "samples"))

from make_sample_pdf import make_pdf  # noqa: E402


@pytest.fixture(scope="session")
def sample_xml_path() -> Path:
    return ROOT / "samples" / "rechnung.xml"


@pytest.fixture(scope="session")
def sample_xml_bytes(sample_xml_path: Path) -> bytes:
    return sample_xml_path.read_bytes()


@pytest.fixture
def sample_pdf(tmp_path: Path) -> Path:
    return make_pdf(tmp_path / "rechnung.pdf")
