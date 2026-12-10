"""PyMuPDF import shim: the module is `pymupdf` in recent releases and `fitz` in older ones."""
from __future__ import annotations

from typing import Any


def pdf_lib() -> Any:
    try:
        import pymupdf as lib
    except ImportError:  # PyMuPDF < 1.24.3
        import fitz as lib  # type: ignore[no-redef]
    return lib
