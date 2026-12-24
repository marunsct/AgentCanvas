"""Packs and the gallery (COMP-10): a workflow with everything it brings, as one `.acpack` file to share.

A pack is a zip:

    pack.json            what it is (name, version, author, licence, description, category, tags), what it needs
                         (models, tools, connectors, connections, secrets by name), the code it brings, what the
                         export could not carry, and the SHA-256 of every other file in it
    workflow.ir.json     the workflow, as a template document: its `metadata.kit` holds the dataset, evaluators,
                         saved tests and schedules (services/template_kit.py), `metadata.gallery` its category, tags
                         and sample input
    workspace/<path>     the workspace code and data files the workflow uses (workspace/bundle.py), each one
                         imported only where the project has no file of that name yet
    README.md            what it does, in the author's words (or one written from pack.json)
    screenshot.png       optional

The workflow's own folder (`flows/<its id>/`) is written `flows/{{workflow_key}}/` in a pack, and its id
`{{workflow_id}}` in the files, so the import puts its code under the new workflow's folder. Secret values never go in
a pack: a configuration value under a key that names a secret (api_key, token, password ...) is emptied, and said so.

Every pack is hostile until read: the zip is checked for size, number of files, paths that leave the pack (zip slip),
links, encryption and repeated names; every file must be listed in pack.json with its SHA-256 and nothing else may be
in it; workspace files must be text files in the workspace's code folders. Importing executes nothing: its code is
listed for review (`code`) and the import needs `accept_code` when there is any.

The gallery is the organisation's own packs (`gallery_item`, admins add them) and the packs that come with the server
(registry/gallery, made from the templates by scripts/build_gallery.py) or, when the server names one
(`AGENTCANVAS_GALLERY_INDEX_URL`), a public index in their place: a static JSON file listing packs with their address
and SHA-256 (docs/developer/gallery-format.md). The server fetches the index and the packs, never the browser; every
entry is checked like a registry entry, and a pack whose SHA-256 is not the index's is refused.
"""

from __future__ import annotations

import functools
import hashlib
import io
import json
import re
import stat
import time
import unicodedata
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, get_args
from urllib.parse import urljoin, urlsplit

import httpx
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.errors import InvalidInput, UpstreamError
from agentcanvas.services import template_kit, template_preview
from agentcanvas.services.gitsync import safe_relative
from agentcanvas.workspace.bundle import ROOTS
from agentcanvas.workspace.store import HIDDEN, LIBRARY_DIR, MAX_FILE_BYTES, TEXT_SUFFIXES, workflow_key

FORMAT = "agentcanvas.pack"
FORMAT_VERSION = 1
SUFFIX = ".acpack"
MEDIA_TYPE = "application/zip"
PACK_JSON, WORKFLOW, README, SCREENSHOT, WORKSPACE = (
    "pack.json", "workflow.ir.json", "README.md", "screenshot.png", "workspace/",
)  # fmt: skip
MAX_PACK_BYTES = 5 * 1024 * 1024  # the zip itself
MAX_UNPACKED_BYTES = 20 * 1024 * 1024  # its files together, as they unpack
MAX_ENTRIES = 300
MAX_JSON_BYTES = 4 * 1024 * 1024  # pack.json, workflow.ir.json
MAX_README_BYTES = 200_000
MAX_SCREENSHOT_BYTES = 1024 * 1024
MAX_EXAMPLES = 1000  # of the dataset a pack carries
PNG = b"\x89PNG\r\n\x1a\n"
KEY = "{{workflow_key}}"
VERSION = r"^[0-9A-Za-z][0-9A-Za-z.+-]{0,39}$"
SHA256 = re.compile(r"^[0-9a-f]{64}$")
RISKY = ("api_key", "apikey", "token", "password", "secret", "authorization")  # keys whose literal value is a secret
# workspace folders a pack may bring files into: not `org/`, the organisation library's copy, which only a pin writes
CODE_ROOTS = tuple(r for r in ROOTS if r != LIBRARY_DIR)


class PackMeta(BaseModel):
    """What the person exporting a pack says about it."""

    name: str | None = Field(default=None, min_length=1, max_length=120, description="default: the workflow's name")
    version: str = Field(default="1.0.0", pattern=VERSION, description="the pack's version, e.g. 1.0.0")
    author: str = Field(default="", max_length=120)
    licence: str = Field(default="", max_length=100, description="an SPDX identifier (MIT, Apache-2.0) or a few words")
    description: str | None = Field(default=None, max_length=2000, description="default: the workflow's description")
    category: str | None = Field(default=None, max_length=60)
    tags: list[str] = Field(default_factory=list, max_length=12)


class PackInfo(BaseModel):
    """pack.json."""

    format: Literal["agentcanvas.pack"] = FORMAT
    format_version: int = Field(default=FORMAT_VERSION, ge=1, le=FORMAT_VERSION)
    name: str = Field(min_length=1, max_length=120)
    version: str = Field(default="1.0.0", pattern=VERSION)
    author: str = Field(default="", max_length=120)
    licence: str = Field(default="", max_length=100)
    description: str = Field(default="", max_length=2000)
    category: str | None = Field(default=None, max_length=60)
    tags: list[str] = Field(default_factory=list, max_length=12)
    needs: template_preview.TemplateNeeds = Field(default_factory=template_preview.TemplateNeeds)
    code: list[str] = Field(default_factory=list, description="the code it brings, to review before importing")
    left_out: list[str] = Field(default_factory=list, description="what the export could not carry, and why")
    files: dict[str, str] = Field(default_factory=dict, description="every other file of the pack -> its SHA-256")


@dataclass
class Pack:
    info: PackInfo
    ir: dict[str, Any]  # workflow.ir.json: a template document, its kit without files
    files: dict[str, str]  # workspace path -> text
    readme: str = ""
    screenshot: bytes | None = None
    sha256: str = ""  # of the whole pack file
    size: int = 0
    kit: template_kit.Kit = field(default_factory=template_kit.Kit)

    @property
    def code(self) -> list[str]:
        """The code it brings, found in the pack itself (pack.json's own list is not trusted)."""
        return code_of(self.ir, self.files, self.kit)

    def document(self, wf_id: str) -> dict[str, Any]:
        """The workflow document for a new workflow `wf_id`: its own folder named after it, its files in its kit."""
        doc = json.loads(specialise_ir(json.dumps(self.ir), wf_id))
        meta = doc.get("metadata") if isinstance(doc.get("metadata"), dict) else {}
        kit = {**(meta.get(template_kit.KIT) or {}), "files": dict(self.files)}
        return {**doc, "metadata": {**meta, template_kit.KIT: kit}}


# ------------------------------------------------------------------------------------------- the workflow's folder ----
def generalise_ir(text: str, wf_id: str) -> str:
    """The workflow's own folder (`flows.<key>.` in import paths, `flows/<key>/` in paths) as a placeholder."""
    key = workflow_key(wf_id)
    return text.replace(f"flows.{key}.", f"flows.{KEY}.").replace(f"flows/{key}/", f"flows/{KEY}/")


def generalise_file(text: str, wf_id: str) -> str:
    return generalise_ir(text, wf_id).replace(wf_id, "{{workflow_id}}")


def specialise_ir(text: str, wf_id: str) -> str:
    key = workflow_key(wf_id)
    return text.replace(f"flows.{KEY}.", f"flows.{key}.").replace(f"flows/{KEY}/", f"flows/{key}/")


def strip_secrets(doc: Any, path: str = "") -> tuple[Any, list[str]]:
    """`doc` with every literal value under a key that names a secret emptied (a {"$secret": NAME} reference and a
    {{ template }} stay), and where they were."""
    found: list[str] = []

    def walk(value: Any, where: str) -> Any:
        if isinstance(value, dict):
            if "$secret" in value:
                return value
            out = {}
            for k, v in value.items():
                here = f"{where}.{k}" if where else str(k)
                risky = any(r in str(k).lower().replace("-", "_") for r in RISKY)
                if risky and isinstance(v, str) and v and "{{" not in v:
                    found.append(here)
                    out[k] = ""
                else:
                    out[k] = walk(v, here)
            return out
        if isinstance(value, list):
            return [walk(v, f"{where}[{i}]") for i, v in enumerate(value)]
        return value

    return walk(doc, path), found


def code_of(ir: dict[str, Any], files: dict[str, str], kit: template_kit.Kit) -> list[str]:
    """What in a pack runs code: workspace Python and JavaScript files, Python evaluators, app connectors that start
    a program on the server, and framework agents."""
    out = [f"workspace/{p}" for p in sorted(files) if p.endswith((".py", ".mjs"))]
    out += [f"evaluator '{e.name}' (Python)" for e in kit.evaluators if e.kind == "code"]
    for item in _blocks(ir):
        given = item.get("config")
        config: dict[str, Any] = given if isinstance(given, dict) else {}
        name = str(item.get("label") or item.get("name") or item.get("id") or "")[:80]
        if item.get("type") == "mcp.server" and config.get("transport") == "stdio":
            command = " ".join(str(x) for x in [config.get("command") or "", *(config.get("args") or [])]).strip()
            out.append(f"app connector '{name}' starts a program on the server: {command[:200]}")
        elif item.get("type") == "agent.framework":
            out.append(f"'{name}' runs another framework's agent code")
    return out


def _blocks(doc: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if isinstance(doc, dict):
        if isinstance(doc.get("type"), str) and "id" in doc:
            out.append(doc)
        for v in doc.values():
            out += _blocks(v)
    elif isinstance(doc, list):
        for v in doc:
            out += _blocks(v)
    return out


# ------------------------------------------------------------------------------------------------------ export ----
def workspace_files(root: Path, wf_id: str, ir_text: str) -> tuple[dict[str, str], list[str]]:
    """The workspace files the workflow uses (workspace/bundle.py: `ir_text` names its import paths, custom blocks'
    included) and the event handlers that start it, generalised, and those a pack cannot carry. Blocking: run it off
    the event loop."""
    from agentcanvas.workspace.bundle import collect
    from agentcanvas.workspace.catalog import scan

    # the event handlers that start it come along too (read, never imported)
    handlers = [h["import_path"] for h in scan(root).handlers if wf_id in (h.get("targets") or [])]
    bundle = collect(root, wf_id, ir_text, *handlers)
    files: dict[str, str] = {}
    left_out = [f"{ep}: no such file in the workspace" for ep in bundle.missing]
    if any(rel.startswith(f"{LIBRARY_DIR}/") for rel in bundle.files):  # the importing project pins its own (DEV-9b)
        from agentcanvas.workspace.library import pinned

        pin = pinned(root)
        left_out.append(
            f"the organisation library's code it uses (version {pin.tag if pin else '?'}): the project it goes into "
            "pins a version of its organisation's library that has it"
        )
    for rel in bundle.files:
        if rel.startswith(f"{LIBRARY_DIR}/"):
            continue
        path = root / rel
        if not (path.suffix in TEXT_SUFFIXES or path.name in TEXT_SUFFIXES):
            left_out.append(f"workspace/{rel}: only text files go in a pack")
            continue
        if path.stat().st_size > MAX_FILE_BYTES:
            left_out.append(f"workspace/{rel}: larger than {MAX_FILE_BYTES // 1000} kB")
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            left_out.append(f"workspace/{rel}: not UTF-8 text")
            continue
        files[generalise_file(rel, wf_id)] = generalise_file(text, wf_id)
    if bundle.requirements:
        left_out.append("Python packages from requirements.txt (" + ", ".join(bundle.requirements[:10]) + ")")
    return files, left_out


async def records(session: AsyncSession, wf_id: str) -> tuple[dict[str, Any], list[str]]:
    """The workflow's dataset, evaluators, saved tests and schedules as a template kit (without files), and what a
    kit cannot carry."""
    from agentcanvas.db.models import Evaluator, TestCase, Trigger
    from agentcanvas.evaluation import check_config
    from agentcanvas.services.datasets import DatasetService, Example
    from agentcanvas.services.triggers import CronConfig

    kit: dict[str, Any] = {}
    left_out: list[str] = []
    datasets = DatasetService(session)
    found = sorted(await datasets.list(wf_id), key=lambda p: (p[0].created_at, p[0].id))
    if found:
        ds, v = found[0]
        full = await datasets.version(ds.id, v.number)
        examples = [
            Example.model_validate(e).model_dump(mode="json", exclude={"id"}, exclude_none=True)
            for e in full.examples or []
        ]
        if len(examples) > MAX_EXAMPLES:
            left_out.append(
                f"dataset '{ds.name}': {len(examples) - MAX_EXAMPLES} examples past the first {MAX_EXAMPLES}"
            )
        if examples:
            kit["dataset"] = {"name": ds.name, "description": ds.description or "", "examples": examples[:MAX_EXAMPLES]}
        left_out += [f"dataset '{d.name}': a pack carries one dataset" for d, _ in found[1:]]
    kinds = set(get_args(template_kit.KitEvaluator.model_fields["kind"].annotation))
    evaluators = []
    q = select(Evaluator).where(Evaluator.workflow_id == wf_id).order_by(Evaluator.created_at, Evaluator.id)
    for e in (await session.scalars(q)).all():
        if e.kind not in kinds:
            left_out.append(f"evaluator '{e.name}' ({e.kind}): it needs a model; add it again after importing")
            continue
        try:
            config = check_config(e.kind, dict(e.config or {}))
            spec = template_kit.KitEvaluator.model_validate(
                {"name": e.name, "kind": e.kind, "config": config, "threshold": e.threshold}
            )
        except (InvalidInput, ValueError) as exc:
            left_out.append(f"evaluator '{e.name}': {str(exc)[:200]}")
            continue
        evaluators.append(spec.model_dump(mode="json"))
    if evaluators:
        kit["evaluators"] = evaluators
    q2 = select(TestCase).where(TestCase.workflow_id == wf_id).order_by(TestCase.created_at, TestCase.id)
    tests = []
    for t in (await session.scalars(q2)).all():
        try:
            test = template_kit.KitTest.model_validate(
                {"name": t.name, "input": t.input or {}, "expect": t.expect or {}, "mocks": t.mocks or {}}
            )
        except ValidationError:
            left_out.append(f"saved test '{t.name}': it is not valid any more")
            continue
        tests.append(test.model_dump(mode="json", exclude_defaults=True))
    if tests:
        kit["tests"] = tests
    q3 = select(Trigger).where(Trigger.workflow_id == wf_id).order_by(Trigger.created_at, Trigger.id)
    schedules = []
    for t in (await session.scalars(q3)).all():
        if t.kind != "cron":
            left_out.append(
                f"a {t.kind} trigger: make it again after importing (its address and secret are not shared)"
            )
            continue
        try:
            config = CronConfig.model_validate({k: v for k, v in (t.config or {}).items() if k != "name"})
        except ValidationError:
            left_out.append("a schedule that is not valid any more")
            continue
        schedules.append({"kind": "cron", "config": config.model_dump(mode="json")})
    if schedules:
        kit["triggers"] = schedules
    prompts, missed = await _saved_prompts(session, wf_id)
    if prompts:
        kit["prompts"] = prompts
    return kit, left_out + missed


async def _saved_prompts(session: AsyncSession, wf_id: str) -> tuple[list[dict[str, Any]], list[str]]:
    """The saved prompts (AIQ-10) the draft's blocks name, each with the text its first link's label points at and
    every label the blocks use (which point at that text in the importing project), and what a pack cannot carry."""
    from agentcanvas.db.models import Prompt, WorkflowRow
    from agentcanvas.ir.models import LATEST
    from agentcanvas.services.prompts import PromptService, links

    row = await session.get(WorkflowRow, wf_id)
    found = list(links(row.draft_ir or {})) if row is not None else []
    if row is None or not found:
        return [], []
    svc = PromptService(session)
    texts = await svc.texts(row.project_id, {(lk.name, lk.label) for lk in found})
    q = select(Prompt.name, Prompt.description).where(
        Prompt.project_id == row.project_id, Prompt.name.in_({lk.name for lk in found})
    )
    described = dict((await session.execute(q)).all())
    out: dict[str, dict[str, Any]] = {}
    versions: dict[str, set[int]] = {}
    left_out: list[str] = []
    for lk in found:
        hit = texts.get((lk.name, lk.label))
        if hit is None:
            left_out.append(f"saved prompt '{lk.name}' ({lk.label}): not found; the block's own text goes instead")
            continue
        entry = out.setdefault(lk.name, {"name": lk.name, "description": described.get(lk.name) or "",
                                         "text": hit[1], "labels": []})  # fmt: skip
        versions.setdefault(lk.name, set()).add(hit[0])
        if lk.label != LATEST and lk.label not in entry["labels"]:
            entry["labels"].append(lk.label)
    left_out += [
        f"saved prompt '{name}': its blocks use versions {', '.join(map(str, sorted(v)))}; the pack carries one text"
        for name, v in versions.items()
        if len(v) > 1
    ]
    return [out[n] for n in sorted(out)], left_out


def readme_for(info: PackInfo) -> str:
    """A README written from pack.json, for a pack whose author wrote none."""
    lines = [f"# {info.name}", ""]
    if info.description:
        lines += [info.description, ""]
    lines += [f"Version {info.version}" + (f" by {info.author}" if info.author else "") + ".", ""]
    if info.licence:
        lines += [f"Licence: {info.licence}", ""]
    needs = info.needs
    wants = [
        *(f"the model {m}" for m in needs.models), *(f"the connector {c}" for c in needs.connectors),
        *(f"the secret {s}" for s in needs.secrets), *needs.connections, *needs.knowledge,
    ]  # fmt: skip
    if wants:
        lines += ["## What it needs", "", *(f"- {w}" for w in wants), ""]
    if info.code:
        lines += ["## Code it brings", "", *(f"- {c}" for c in info.code), ""]
    lines += ["Import it in AgentCanvas: Workflows > New workflow > Gallery > Import a pack file.", ""]
    return "\n".join(lines)


def build(
    meta: PackMeta,
    doc: dict[str, Any],
    files: dict[str, str],
    left_out: list[str],
    *,
    readme: str | None = None,
    screenshot: bytes | None = None,
) -> bytes:
    """The pack file: the same bytes for the same contents (fixed times, sorted names)."""
    doc, secrets = strip_secrets(doc)
    left_out = [*left_out, *(f"the value of {p}: secret values never go in a pack" for p in secrets)]
    found = doc.get("metadata")
    meta_doc: dict[str, Any] = found if isinstance(found, dict) else {}
    kit = template_kit.Kit.model_validate({**(meta_doc.get(template_kit.KIT) or {}), "files": {}})
    gallery = dict(meta_doc.get("gallery") or {})
    if meta.category:
        gallery["category"] = meta.category
    if meta.tags:
        gallery["tags"] = meta.tags
    sample = meta_doc.get("sample_input")
    if isinstance(sample, dict) and sample and "sample_input" not in gallery:
        gallery["sample_input"] = sample  # a template's place for it: importing makes it the Run panel's again
    rest = {k: v for k, v in meta_doc.items() if k not in ("sample_input", "gallery", template_kit.KIT)}
    kit_doc = kit.model_dump(mode="json", exclude={"files"}, exclude_defaults=True)
    doc = {**doc, "metadata": {**rest, **({"gallery": gallery} if gallery else {}),
                               **({template_kit.KIT: kit_doc} if kit_doc else {})}}  # fmt: skip
    if screenshot is not None and (not screenshot.startswith(PNG) or len(screenshot) > MAX_SCREENSHOT_BYTES):
        raise InvalidInput(f"the screenshot must be a PNG image of at most {MAX_SCREENSHOT_BYTES // 1024} kB")
    entries: dict[str, bytes] = {WORKFLOW: (json.dumps(doc, indent=2, ensure_ascii=False) + "\n").encode()}
    for rel, text in sorted(files.items()):
        entries[WORKSPACE + rel] = text.encode()
    if screenshot is not None:
        entries[SCREENSHOT] = screenshot
    info = PackInfo(
        name=(meta.name or str(doc.get("name") or "Workflow"))[:120], version=meta.version, author=meta.author,
        licence=meta.licence, description=(meta.description or str(doc.get("description") or ""))[:2000],
        category=gallery.get("category"), tags=list(gallery.get("tags") or [])[:12],
        needs=template_preview.needs(doc), code=code_of(doc, files, kit), left_out=left_out,
    )  # fmt: skip
    entries[README] = (readme if readme is not None else readme_for(info)).encode()
    info.files = {name: hashlib.sha256(data).hexdigest() for name, data in sorted(entries.items())}
    entries[PACK_JSON] = (json.dumps(info.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n").encode()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in [PACK_JSON, *sorted(n for n in entries if n != PACK_JSON)]:
            zi = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, entries[name])
    raw = buf.getvalue()
    if len(raw) > MAX_PACK_BYTES:
        raise InvalidInput(f"the pack would be {len(raw) / 1e6:.1f} MB; a pack is at most {MAX_PACK_BYTES >> 20} MB")
    return raw


def file_name(info_name: str, version: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", info_name.lower()).strip("-")[:60] or "workflow"
    return f"{base}-{version}{SUFFIX}"


# -------------------------------------------------------------------------------------------------------- read ----
def _refuse(why: str) -> InvalidInput:
    return InvalidInput(f"this is not a pack AgentCanvas can open: {why}")


def _entry_name(name: str) -> str:
    """A file name inside the zip, refused when it could land outside the folder it unpacks into (zip slip)."""
    shown = name[:200]
    if not name or len(name) > 400 or "\\" in name or name.startswith("/") or re.match(r"^[A-Za-z]:", name):
        raise _refuse(f"'{shown}' is not a path inside the pack")
    if any(unicodedata.category(c) in ("Cc", "Cf") for c in name) or not safe_relative(name):
        raise _refuse(f"'{shown}' is not a path inside the pack")
    if any(part in HIDDEN for part in name.split("/")):
        raise _refuse(f"'{shown}' is not a file a pack may hold")
    return name


def _workspace_path(rel: str, data: bytes) -> str:
    parts = rel.split("/")
    if parts[0] not in CODE_ROOTS or len(parts) < 2:
        raise _refuse(f"workspace/{rel[:200]}: a pack brings files into {', '.join(CODE_ROOTS)} only")
    if parts[0] == "flows" and rel != "flows/__init__.py" and parts[1] != KEY:  # never another workflow's folder
        raise _refuse(f"workspace/{rel[:200]}: a pack brings files into its own workflow's folder, flows/{KEY}/")
    suffix = Path(rel).suffix
    if suffix not in TEXT_SUFFIXES and parts[-1] not in TEXT_SUFFIXES:
        raise _refuse(f"workspace/{rel[:200]}: only text files ({', '.join(sorted(TEXT_SUFFIXES))})")
    if len(data) > MAX_FILE_BYTES:
        raise _refuse(f"workspace/{rel[:200]} is larger than {MAX_FILE_BYTES // 1000} kB")
    return rel


def _json(data: bytes, name: str) -> Any:
    if len(data) > MAX_JSON_BYTES:
        raise _refuse(f"{name} is larger than {MAX_JSON_BYTES >> 20} MB")
    try:
        return json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise _refuse(f"{name} is not JSON") from None


def read(raw: bytes) -> Pack:
    """A pack file, checked (see the module docstring); InvalidInput saying what is wrong otherwise."""
    if len(raw) > MAX_PACK_BYTES:
        raise _refuse(f"it is larger than {MAX_PACK_BYTES >> 20} MB")
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw))
        infos = zf.infolist()
    except (zipfile.BadZipFile, zipfile.LargeZipFile, ValueError, OSError, EOFError):
        raise _refuse("it is not a zip file") from None
    if len(infos) > MAX_ENTRIES:
        raise _refuse(f"it holds more than {MAX_ENTRIES} files")
    if sum(i.file_size for i in infos) > MAX_UNPACKED_BYTES:
        raise _refuse(f"its files come to more than {MAX_UNPACKED_BYTES >> 20} MB")
    entries: dict[str, bytes] = {}
    left = MAX_UNPACKED_BYTES
    for i in infos:
        name = _entry_name(i.filename.removesuffix("/") if i.is_dir() else i.filename)
        if i.is_dir():
            continue
        if stat.S_ISLNK(i.external_attr >> 16):
            raise _refuse(f"'{name[:200]}' is a link")
        if i.flag_bits & 0x1:
            raise _refuse(f"'{name[:200]}' is encrypted")
        if name in entries:
            raise _refuse(f"'{name[:200]}' is in it twice")
        try:
            with zf.open(i) as fh:
                data = fh.read(left + 1)  # what the header says is not trusted
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError, EOFError, ValueError) as exc:
            raise _refuse(f"'{name[:200]}' cannot be read ({type(exc).__name__})") from None
        left -= len(data)
        if left < 0:
            raise _refuse(f"its files come to more than {MAX_UNPACKED_BYTES >> 20} MB")
        entries[name] = data
    if PACK_JSON not in entries:
        raise _refuse(f"it has no {PACK_JSON}")
    try:
        info = PackInfo.model_validate(_json(entries[PACK_JSON], PACK_JSON))
    except ValidationError as exc:
        raise _refuse(f"{PACK_JSON} is not valid ({str(exc).splitlines()[0]}: {_first_error(exc)})") from None
    others = set(entries) - {PACK_JSON}
    if unlisted := sorted(others - set(info.files)):
        raise _refuse(f"{', '.join(n[:200] for n in unlisted[:5])} not listed in {PACK_JSON}")
    if missing := sorted(set(info.files) - others):
        raise _refuse(f"{', '.join(n[:200] for n in missing[:5])} listed in {PACK_JSON} but not in it")
    for name, digest in info.files.items():
        if hashlib.sha256(entries[name]).hexdigest() != digest.lower():
            raise _refuse(f"{name[:200]} is not the file {PACK_JSON} lists (its SHA-256 differs)")
    if WORKFLOW not in entries:
        raise _refuse(f"it has no {WORKFLOW}")
    ir = _json(entries[WORKFLOW], WORKFLOW)
    if not isinstance(ir, dict) or not isinstance(ir.get("metadata", {}), dict):
        raise _refuse(f"{WORKFLOW} is not a workflow")
    files: dict[str, str] = {}
    readme, screenshot = "", None
    for name in sorted(others - {WORKFLOW}):
        data = entries[name]
        if name.startswith(WORKSPACE):
            rel = _workspace_path(name.removeprefix(WORKSPACE), data)
            try:
                files[rel] = data.decode("utf-8")
            except UnicodeDecodeError:
                raise _refuse(f"{name[:200]} is not UTF-8 text") from None
        elif name == README:
            if len(data) > MAX_README_BYTES:
                raise _refuse(f"{README} is larger than {MAX_README_BYTES // 1000} kB")
            readme = data.decode("utf-8", errors="replace")
        elif name == SCREENSHOT:
            if not data.startswith(PNG) or len(data) > MAX_SCREENSHOT_BYTES:
                raise _refuse(f"{SCREENSHOT} must be a PNG image of at most {MAX_SCREENSHOT_BYTES // 1024} kB")
            screenshot = data
        else:
            raise _refuse(f"'{name[:200]}' is not a file a pack holds")
    raw_kit = ir.get("metadata", {}).get(template_kit.KIT)
    if isinstance(raw_kit, dict) and raw_kit.get("files"):
        raise _refuse(f"workspace files go in the pack's {WORKSPACE} folder, not in the workflow's kit")
    try:
        kit = template_kit.Kit.model_validate({**(raw_kit if isinstance(raw_kit, dict) else {}), "files": files})
        template_kit.check(kit)
    except ValidationError as exc:
        raise _refuse(f"the workflow's kit is not valid ({_first_error(exc)})") from None
    except InvalidInput as exc:
        raise _refuse(str(exc.args[0]) if exc.args else "its kit is not valid") from None
    pack = Pack(
        info=info, ir=ir, files=files, readme=readme, screenshot=screenshot,
        sha256=hashlib.sha256(raw).hexdigest(), size=len(raw), kit=kit,
    )  # fmt: skip
    _check_workflow(pack)
    return pack


def _first_error(exc: ValidationError) -> str:
    e = exc.errors()[0] if exc.errors() else {}
    return f"{'.'.join(str(p) for p in e.get('loc', ()))}: {e.get('msg', '')}"[:300]


def _check_workflow(pack: Pack) -> None:
    from agentcanvas.ir.models import Workflow
    from agentcanvas.services.workflows import without_gallery

    try:
        Workflow.model_validate({**without_gallery(pack.document("wf_pack")), "id": "wf_pack"})
    except ValidationError as exc:
        raise _refuse(f"{WORKFLOW} is not a valid workflow ({_first_error(exc)})") from None
    except RecursionError:
        raise _refuse(f"{WORKFLOW} is nested too deeply") from None


# ---------------------------------------------------------------------------------------------- public gallery ----
INDEX_FORMAT = "agentcanvas.gallery"
INDEX_TTL_S = 600.0
MAX_INDEX_BYTES = 1_000_000
MAX_INDEX_ITEMS = 500
ENTRY_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{0,79}$")
PUBLIC = "public:"  # a public entry's id in the gallery's list, beside the organisation's gal_ ids
INCLUDED = "included:"  # the id of a pack that comes with the server
INCLUDED_DIR = Path(__file__).resolve().parent.parent / "registry" / "gallery"
INCLUDED_INDEX = "index.json"


class GalleryEntry(BaseModel):
    """One pack in the gallery: the organisation's own (source organisation), one that comes with the server, or the
    public index's."""

    id: str = Field(
        description="gal_... for the organisation's own, included:<id> for one that comes with the server, "
        "public:<id> for the public index's"
    )
    source: Literal["organisation", "included", "public"]
    name: str
    version: str
    description: str = ""
    author: str = ""
    licence: str = ""
    category: str | None = None
    tags: list[str] = Field(default_factory=list)
    needs: template_preview.TemplateNeeds = Field(default_factory=template_preview.TemplateNeeds)
    code: list[str] = Field(default_factory=list, description="the code it brings (not known of a public entry)")
    size: int = 0
    sha256: str
    homepage: str | None = None
    created_at: str | None = None
    pack_url: str | None = Field(default=None, description="a public entry's pack address (the server fetches it)")


def _default_client(public_only: bool) -> httpx.AsyncClient:
    if public_only:  # the hosted edition: the index and its packs must be on public addresses
        from agentcanvas.adapters.langchain.pinned import public_async_client

        return public_async_client(timeout=15, follow_redirects=False)
    from agentcanvas.adapters.langchain.pinned import no_metadata_async_client  # never the metadata address

    return no_metadata_async_client(timeout=15, follow_redirects=False)


# the HTTP client for the index and its packs; tests substitute one that reaches a fake gallery
client_factory: Callable[[bool], httpx.AsyncClient] = _default_client
_cache: dict[tuple[str, bool], tuple[float, list[GalleryEntry]]] = {}


def forget() -> None:
    _cache.clear()


def _text(value: Any, limit: int) -> str:
    """An index string as it may be shown: control and format characters out (no bidi tricks), cut to `limit`."""
    if not isinstance(value, str):
        return ""
    clean = "".join(" " if unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") else c for c in value)
    clean = " ".join(clean.split())
    return clean if len(clean) <= limit else clean[: limit - 1].rstrip() + "…"


def _address(value: Any, base: str, *, public_only: bool) -> str | None:
    """A pack's or a page's address: relative to the index, or absolute; https (http only for the machine itself),
    no user name or password; on the hosted edition, a public host only."""
    from agentcanvas.services import oauth
    from agentcanvas.services.mcp_registry import _private_host

    if not isinstance(value, str) or not value or len(value) > 2048:
        return None
    url = urljoin(base, value)
    try:
        oauth.secure_url(url, "a gallery address")
    except InvalidInput:
        return None
    host = urlsplit(url).hostname or ""
    if public_only and (urlsplit(url).scheme != "https" or _private_host(host)):
        return None
    return url


def parse_index(body: Any, base: str, *, public_only: bool) -> list[GalleryEntry]:
    """The usable entries of a public gallery index; anything malformed is left out (the index is anyone's)."""
    if not isinstance(body, dict) or body.get("format") != INDEX_FORMAT or not isinstance(body.get("items"), list):
        raise UpstreamError(f"the gallery index is not an {INDEX_FORMAT} file")
    out: list[GalleryEntry] = []
    seen: set[str] = set()
    for item in body["items"][:MAX_INDEX_ITEMS]:
        if not isinstance(item, dict):
            continue
        eid, digest = item.get("id"), item.get("sha256")
        if not isinstance(eid, str) or not ENTRY_ID.match(eid) or eid in seen:
            continue
        if not isinstance(digest, str) or not SHA256.match(digest.lower()):
            continue
        url = _address(item.get("pack_url") or item.get("url"), base, public_only=public_only)
        name = _text(item.get("name"), 120)
        version = str(item["version"]) if isinstance(item.get("version"), str) else ""
        if url is None or not name or not re.match(VERSION, version):
            continue
        size = item.get("size")
        if isinstance(size, int) and not 0 < size <= MAX_PACK_BYTES:
            continue  # it says itself it is too large
        tags = [_text(t, 30) for t in item.get("tags") or [] if isinstance(t, str)][:12]
        needs = template_preview.TemplateNeeds()
        if isinstance(item.get("needs"), dict):
            try:
                needs = template_preview.TemplateNeeds.model_validate(
                    {k: [_text(x, 120) for x in v][:20] if isinstance(v, list) else v
                     for k, v in item["needs"].items() if k in template_preview.TemplateNeeds.model_fields}
                )  # fmt: skip
            except ValidationError:
                needs = template_preview.TemplateNeeds()
        seen.add(eid)
        out.append(GalleryEntry(
            id=PUBLIC + eid, source="public", name=name, version=version,
            description=_text(item.get("description"), 600),
            author=_text(item.get("author"), 120), licence=_text(item.get("licence") or item.get("license"), 100),
            category=_text(item.get("category"), 60) or None, tags=[t for t in tags if t], needs=needs,
            size=size if isinstance(size, int) else 0, sha256=digest.lower(), pack_url=url,
            homepage=_address(item.get("homepage"), base, public_only=True) if item.get("homepage") else None,
        ))  # fmt: skip
    return out


async def _get(url: str, limit: int, what: str, *, public_only: bool) -> bytes:
    host = urlsplit(url).hostname or what
    try:
        async with client_factory(public_only) as client, client.stream("GET", url) as r:
            if r.status_code >= 400:
                raise UpstreamError(f"{what} ({host}) answered {r.status_code}")
            if 300 <= r.status_code < 400:
                raise UpstreamError(f"{what} ({host}) sent a redirect; give its final address")
            body = bytearray()
            async for chunk in r.aiter_bytes():
                body += chunk
                if len(body) > limit:
                    raise UpstreamError(f"{what} ({host}) sent more than {limit >> 10} kB")
            return bytes(body)
    except (httpx.HTTPError, OSError) as exc:
        raise UpstreamError(f"cannot reach {what} ({host}): {type(exc).__name__}") from None


async def public_entries(
    index_url: str, *, public_only: bool, clock: Callable[[], float] = time.monotonic
) -> list[GalleryEntry]:
    """The public index's entries, kept ten minutes."""
    from agentcanvas.services import oauth

    key = (index_url, public_only)
    now = clock()
    hit = _cache.get(key)
    if hit is not None and hit[0] > now:
        return hit[1]
    try:
        oauth.secure_url(index_url, "the gallery index address")
    except InvalidInput as exc:
        raise UpstreamError(f"the gallery index address is not usable: {exc}") from None
    raw = await _get(index_url, MAX_INDEX_BYTES, "the gallery index", public_only=public_only)
    try:
        body = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise UpstreamError("the gallery index is not JSON") from None
    entries = parse_index(body, index_url, public_only=public_only)
    if len(_cache) > 32:
        _cache.clear()
    _cache[key] = (now + INDEX_TTL_S, entries)
    return entries


async def fetch_public(entry: GalleryEntry, *, public_only: bool) -> bytes:
    """A public entry's pack, refused unless it is exactly the file the index names (its SHA-256)."""
    assert entry.pack_url is not None
    raw = await _get(entry.pack_url, MAX_PACK_BYTES, "the gallery", public_only=public_only)
    if hashlib.sha256(raw).hexdigest() != entry.sha256:
        raise InvalidInput(
            f"'{entry.name}' is not the pack the gallery index lists (its SHA-256 differs): not imported"
        )
    return raw


# ------------------------------------------------------------------------------------------- the server's own ----
@functools.cache
def included() -> tuple[GalleryEntry, ...]:
    """The packs that come with the server (INCLUDED_DIR), from the same kind of index a public gallery has. Blocking
    the first time: run it off the event loop."""
    body = json.loads((INCLUDED_DIR / INCLUDED_INDEX).read_text(encoding="utf-8"))
    out = []
    for entry in parse_index(body, "https://included.invalid/", public_only=False):
        own = {"id": INCLUDED + entry.id.removeprefix(PUBLIC), "source": "included", "pack_url": None}
        mine = entry.model_copy(update=own)
        out.append(mine.model_copy(update={"code": read(included_pack(mine)).code}))
    return tuple(out)


def included_pack(entry: GalleryEntry) -> bytes:
    raw = (INCLUDED_DIR / f"{entry.id.removeprefix(INCLUDED)}{SUFFIX}").read_bytes()
    if hashlib.sha256(raw).hexdigest() != entry.sha256:
        raise InvalidInput(f"'{entry.name}' is not the pack this server came with (its SHA-256 differs): not imported")
    return raw
