"""The packs that come with the server (registry/gallery): they are what scripts/build_gallery.py makes of the
templates, the gallery lists them out of the box, and each one imports, runs nothing and opens without errors."""

from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

import httpx
import pytest
from test_packs import INDEX, P, fake_gallery

from agentcanvas.errors import InvalidInput
from agentcanvas.services import packs

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/build_gallery.py"
spec = importlib.util.spec_from_file_location("build_gallery", SCRIPT)
assert spec is not None and spec.loader is not None
build_gallery = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build_gallery)

IDS = [n.replace("_", "-") for n in build_gallery.acting_templates()]


def test_the_shipped_packs_are_what_the_templates_give():
    changed = build_gallery.differences(build_gallery.build())
    assert not changed, f"run `make gallery` and commit registry/gallery: {changed}"
    assert len(IDS) >= 10


def test_a_changed_template_gives_a_new_version_of_its_pack(monkeypatch):
    docs = build_gallery.acting_templates()
    docs["email_reply"]["description"] = "Another description."
    monkeypatch.setattr(build_gallery, "acting_templates", lambda: docs)
    built = build_gallery.build()
    assert build_gallery.differences(built) == ["email-reply.acpack", "index.json"]
    shipped = packs.read((packs.INCLUDED_DIR / "email-reply.acpack").read_bytes()).info.version
    assert packs.read(built["email-reply.acpack"]).info.version == build_gallery._next(shipped)


def test_the_folder_can_be_put_on_a_web_server_as_it_is():
    """The same index, read as a public one: every entry passes its checks and its pack is beside it."""
    body = json.loads((packs.INCLUDED_DIR / packs.INCLUDED_INDEX).read_text())
    found = packs.parse_index(body, "https://gallery.example.com/v1/index.json", public_only=True)
    assert [e.id for e in found] == [packs.PUBLIC + i for i in IDS]
    for e in found:
        assert e.pack_url == f"https://gallery.example.com/v1/{e.id.removeprefix(packs.PUBLIC)}.acpack"
        assert e.needs.actions or e.needs.apps, e.id


async def test_the_gallery_lists_them_out_of_the_box_and_a_named_index_takes_their_place(app, api_client, monkeypatch):
    listed = (await api_client.get("/v1/gallery")).json()
    mine = [i for i in listed["items"] if i["source"] == "included"]
    assert [i["id"] for i in mine] == [packs.INCLUDED + i for i in IDS]
    assert listed["public"] is None and all(i["pack_url"] is None and i["description"] for i in mine)
    assert next(i for i in mine if i["id"] == "included:lead-scoring-pro")["code"]

    fake_gallery(monkeypatch, {INDEX: httpx.Response(200, json={"format": "agentcanvas.gallery", "items": []})})
    app.state.settings.gallery_index_url = INDEX
    assert (await api_client.get("/v1/gallery")).json()["items"] == []
    gone = await api_client.post(f"{P}/packs/inspect", json={"gallery_id": mine[0]["id"]})
    assert gone.status_code == 404


@pytest.mark.parametrize("eid", IDS)
async def test_each_one_is_reviewed_and_imported_and_opens_without_errors(api_client, eid):
    source = {"gallery_id": packs.INCLUDED + eid}
    seen = await api_client.post(f"{P}/packs/inspect", json=source)
    assert seen.status_code == 200, seen.text
    review = seen.json()
    if review["code"]:  # its code is read and accepted first, like anyone's
        assert (await api_client.post(f"{P}/packs/import", json=source)).status_code == 422
    made = await api_client.post(f"{P}/packs/import", json={**source, "accept_code": True, "sha256": review["sha256"]})
    assert made.status_code == 201, made.text
    checked = (await api_client.post(f"/v1/workflows/{made.json()['id']}/validate")).json()
    assert not [d for d in checked if d["severity"] == "error"], checked


async def test_unknown_and_changed_packs_are_refused(api_client, tmp_path, monkeypatch):
    for eid in ("included:nothere", "included:../../settings"):
        assert (await api_client.post(f"{P}/packs/inspect", json={"gallery_id": eid})).status_code == 404
    entry = packs.included()[0]
    raw = packs.included_pack(entry)
    assert hashlib.sha256(raw).hexdigest() == entry.sha256
    (tmp_path / f"{IDS[0]}.acpack").write_bytes(raw + b"x")
    monkeypatch.setattr(packs, "INCLUDED_DIR", tmp_path)
    with pytest.raises(InvalidInput, match="SHA-256"):
        packs.included_pack(entry)
