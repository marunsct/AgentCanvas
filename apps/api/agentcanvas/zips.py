"""What reading a zip somebody sent can raise when it is damaged, encrypted or not a zip at all: every reader of one
catches these and says so. `zipfile` lets the decompressors' own errors through (`zlib.error` is no `OSError`)."""

from __future__ import annotations

import lzma
import struct
import zipfile
import zlib

UNREADABLE: tuple[type[Exception], ...] = (
    zipfile.BadZipFile, zipfile.LargeZipFile, zlib.error, lzma.LZMAError, struct.error, RuntimeError, OSError,
    EOFError, ValueError,
)  # fmt: skip
