"""The gallery that comes with the server: `python scripts/build_gallery.py` (make gallery) writes
agentcanvas/registry/gallery/, one pack (.acpack) for each starter template whose steps do real work (send, post, add
a row, call a business app) and the index.json that lists them, which the gallery shows when the server names no
public index (AGENTCANVAS_GALLERY_INDEX_URL).

The format is the public one (docs/developer/gallery-format.md) with addresses relative to the index, so the folder can
be put on a web server as it is. Run it after changing one of those templates; `--check` writes nothing and fails when
the shipped files are not what the templates give (tests/test_builtin_gallery.py checks the same). A pack whose
contents changed gets the next patch version. A pack is compared by what is in it, not by its bytes, which depend on
the zlib that packed it.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from agentcanvas.services import packs, template_kit
from agentcanvas.services.workflows import PROJECT_MODEL, TEMPLATES, block_types, template_gallery

ACTS = ("action.", "connector.")  # the block types that do something outside the run
AUTHOR = "AgentCanvas"
FIRST = "1.0.0"


def acting_templates() -> dict[str, dict[str, Any]]:
    """Template id -> document, for every template with a step that acts."""
    found = {p.name.removesuffix(".ir.json"): json.loads(p.read_text("utf-8")) for p in TEMPLATES.glob("*.ir.json")}
    return {n: d for n, d in sorted(found.items()) if any(t.startswith(ACTS) for t in block_types(d))}


def _following(doc: Any) -> Any:
    """The chat models follow the importing project's model, as they do in a workflow made from the template."""
    if isinstance(doc, list):
        return [_following(x) for x in doc]
    if not isinstance(doc, dict):
        return doc
    out = {k: _following(v) for k, v in doc.items()}
    if out.get("type") == "model.chat" and isinstance(out.get("config"), dict):
        out["config"] = {**out["config"], PROJECT_MODEL: True}
    return out


def pack_of(doc: dict[str, Any], version: str) -> bytes:
    gallery = template_gallery(doc)
    files = ((doc.get("metadata") or {}).get(template_kit.KIT) or {}).get("files") or {}
    meta = packs.PackMeta(
        version=version, author=AUTHOR, category=gallery.get("category"), tags=list(gallery.get("tags") or [])[:12]
    )
    return packs.build(meta, _following(doc), dict(files), [])


def _contents(raw: bytes) -> dict[str, Any]:
    """What is in a pack, its version aside: pack.json lists every file with its SHA-256."""
    info = packs.read(raw).info.model_dump(mode="json")
    info["files"].pop(packs.README, None)  # names the version
    return {k: v for k, v in info.items() if k != "version"}


def _next(version: str) -> str:
    head, _, patch = version.rpartition(".")
    return f"{head}.{int(patch) + 1}"


def build(shipped: Path = packs.INCLUDED_DIR) -> dict[str, bytes]:
    """File name -> bytes of the whole folder. A pack with the same contents as the shipped one is that file."""
    out: dict[str, bytes] = {}
    items: list[dict[str, Any]] = []
    for name, doc in acting_templates().items():
        eid = name.replace("_", "-")
        path = shipped / f"{eid}{packs.SUFFIX}"
        old = path.read_bytes() if path.is_file() else None
        version = packs.read(old).info.version if old else FIRST
        raw = pack_of(doc, version)
        if old is not None:
            raw = old if _contents(old) == _contents(raw) else pack_of(doc, _next(version))
        info = packs.read(raw).info
        out[path.name] = raw
        items.append({
            "id": eid, "name": info.name, "version": info.version, "description": info.description,
            "author": info.author, "category": info.category, "tags": info.tags, "pack_url": path.name,
            "sha256": hashlib.sha256(raw).hexdigest(), "size": len(raw),
            "needs": info.needs.model_dump(mode="json", exclude_defaults=True),
        })  # fmt: skip
    index = {"format": packs.INDEX_FORMAT, "items": items}
    out[packs.INCLUDED_INDEX] = (json.dumps(index, indent=2, ensure_ascii=False) + "\n").encode()
    return out


def differences(built: dict[str, bytes], shipped: Path = packs.INCLUDED_DIR) -> list[str]:
    there = {p.name: p.read_bytes() for p in shipped.iterdir() if p.is_file()} if shipped.is_dir() else {}
    return sorted(n for n in built.keys() | there.keys() if built.get(n) != there.get(n))


def main(argv: list[str]) -> int:
    built = build()
    changed = differences(built)
    if "--check" in argv:
        if changed:
            print("The gallery is not what the templates give; run `make gallery`: " + ", ".join(changed))
        return 1 if changed else 0
    packs.INCLUDED_DIR.mkdir(parents=True, exist_ok=True)
    for name in changed:
        path = packs.INCLUDED_DIR / name
        if name in built:
            path.write_bytes(built[name])
        else:
            path.unlink()
    print(f"{len(built) - 1} packs, {len(changed)} files changed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
