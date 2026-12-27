"""A damaged zip is the sender's mistake (422 with a sentence), wherever the damage is: `zlib.error` came out of two
readers as a server error."""

from __future__ import annotations

import base64
import io
import zipfile
from collections.abc import Callable

import pytest
from test_packs import _zip

from agentcanvas.errors import InvalidInput
from agentcanvas.services import files, manifest, packs, workbooks

ENTRIES = {
    "pack.json": b'{"name": "x"}' * 40,
    "agentcanvas.yaml": b"project: x\nworkflows: []\n" * 40,
    "word/document.xml": b"<w:t>hello</w:t>" * 40,
    "[Content_Types].xml": b"<Types></Types>" * 40,
}


def _damaged(raw: bytes) -> list[bytes]:
    """The zip with one byte changed (each in turn) or cut short."""
    flipped = [raw[:i] + bytes([raw[i] ^ 0xFF]) + raw[i + 1 :] for i in range(0, len(raw), 3)]
    return [*flipped, *(raw[:n] for n in range(4, len(raw), 50))]


@pytest.mark.parametrize("reader", [
    packs.read, manifest._unzip, lambda raw: files.sniff("a.docx", raw), lambda raw: workbooks.read(raw, None, 10),
])  # fmt: skip
def test_a_damaged_zip_is_refused_wherever_the_damage_is(reader: Callable[[bytes], object]):
    for raw in _damaged(_zip(ENTRIES)):
        try:
            reader(raw)
        except InvalidInput:
            pass  # said in words; some damage is harmless (a date), and then it is read


async def test_a_damaged_project_file_and_pack_answer_422(api_client):
    raw = bytearray(_zip(ENTRIES))
    with zipfile.ZipFile(io.BytesIO(bytes(raw))) as zf:
        at = zf.infolist()[0].header_offset + 30 + len("pack.json")
    raw[at] ^= 0xFF  # the first byte of the compressed data
    archive = base64.b64encode(bytes(raw)).decode()
    r = await api_client.post("/v1/projects/prj_default/manifest/plan", json={"archive": archive})
    assert r.status_code == 422 and "cannot be read from the zip" in r.json()["detail"], r.text
