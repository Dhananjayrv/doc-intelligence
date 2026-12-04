"""Data loading utilities for ingestion."""

from __future__ import annotations

import codecs
import csv
from typing import BinaryIO


def _detect_encoding(raw: bytes) -> str:
    """Detect text encoding from raw bytes using BOM and heuristics."""
    # Check for BOM
    if raw.startswith(codecs.BOM_UTF8):
        return "utf-8-sig"
    if raw.startswith(codecs.BOM_UTF16_LE):
        return "utf-16-le"
    if raw.startswith(codecs.BOM_UTF16_BE):
        return "utf-16-be"
    if raw.startswith(codecs.BOM_UTF32_LE):
        return "utf-32-le"
    if raw.startswith(codecs.BOM_UTF32_BE):
        return "utf-32-be"

    # Try to decode as UTF-8
    try:
        raw.decode("utf-8")
        return "utf-8"
    except UnicodeDecodeError:
        pass

    # Try common encodings
    for encoding in ("latin-1", "cp1252", "cp1250", "iso-8859-1", "iso-8859-2"):
        try:
            raw.decode(encoding)
            return encoding
        except UnicodeDecodeError:
            continue

    # Fallback
    return "latin-1"


def _detect_delimiter(sample: str) -> str:
    """Detect CSV delimiter from a sample line."""
    sniffer = csv.Sniffer()
    try:
        dialect = sniffer.sniff(sample, delimiters=",;\t|")
        return dialect.delimiter
    except csv.Error:
        return ","