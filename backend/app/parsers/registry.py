"""Parser registry dispatching .xg, .sgf, .mat, and .bgf files."""

from __future__ import annotations

from pathlib import Path

from .base import ImportedMatch
from .bgf_parser import parse_bgf_bytes
from .mat_parser import parse_mat_bytes
from .sgf_parser import parse_sgf_bytes
from .xg_parser import parse_xg_bytes

SUPPORTED_EXTENSIONS = {".xg", ".sgf", ".mat", ".bgf"}


def parse_match_file(data: bytes, filename: str) -> ImportedMatch:
    ext = Path(filename).suffix.lower()
    if ext == ".mat":
        return parse_mat_bytes(data, filename=filename)
    if ext == ".sgf":
        return parse_sgf_bytes(data, filename=filename)
    if ext == ".xg":
        return parse_xg_bytes(data, filename=filename)
    if ext == ".bgf":
        return parse_bgf_bytes(data, filename=filename)
    raise ValueError(f"Unsupported file format '{ext}'. Supported: .xg, .sgf, .mat, .bgf")
