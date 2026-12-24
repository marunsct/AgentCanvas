"""The prompt registry (AIQ-10): a project's saved prompts, with numbered versions, labels, diffs and where each is
used.

A saved prompt is a name (`support-triage`) with versions 1, 2, 3 ... whose text never changes once saved, and
labels (`production`, `staging` ...) that point at version numbers; `latest` is always the newest version. A block's
prompt setting takes one by name and label (`Node.prompts` in the IR: config key -> `PromptRef`):

* a test run of the draft reads the version the label points at when it starts (`resolve_run`), and says which
  (`ac.prompts`), so moving a label changes what the next test run says without editing the workflow;
* saving a version of the workflow or publishing it first copies that text into the block's own setting and notes
  the version on the reference (`pinned`), so a published version never changes when the prompt does, and what
  was checked before publishing is what runs;
* the block's own text is the fallback: when the prompt or its label cannot be found, the run uses it and says so
  (W133 while editing; publishing is refused, E134, since it would pin text nobody chose).

Prompt text is a template like a block's own (`{{ state.x }}`); a version whose template does not parse is refused.
Exports and code view use the block's text as it was last copied in; the manifest (projects as code) carries every
prompt with all its versions and labels (`PromptKind`).
"""

from __future__ import annotations

import difflib
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from jinja2 import TemplateSyntaxError
from jinja2.sandbox import SandboxedEnvironment
from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.db.models import Deployment, Prompt, PromptVersion, WorkflowRow, WorkflowVersion
from agentcanvas.errors import Conflict, InvalidInput, NotFound
from agentcanvas.ids import new_id
from agentcanvas.ir.models import LATEST, PROMPT_LABEL, PROMPT_NAME, Node, Workflow

MAX_TEXT = 100_000  # characters of one version
MAX_PROMPTS = 500  # per project
MAX_VERSIONS = 1000  # per prompt
MAX_LABELS = 20  # per prompt
MAX_DESCRIPTION = 2000
MAX_MESSAGE = 500
EVENT = "ac.prompts"  # a draft run's note: which saved prompt versions its blocks used
PROMPT_FORMAT = "prompt"  # the config settings a saved prompt may fill (their schema's `format`)
_jinja = SandboxedEnvironment()


# ------------------------------------------------------------------------------------------- checks ----
def check_name(name: str) -> str:
    if not PROMPT_NAME.match(name):
        raise InvalidInput("a prompt's name is lower case letters, digits, '-' and '_' (at most 63), e.g. triage")
    return name


def check_label(label: str) -> str:
    if label == LATEST:
        raise InvalidInput("'latest' is every prompt's newest version: it cannot be moved")
    if not PROMPT_LABEL.match(label):
        raise InvalidInput("a label is lower case letters, digits and '-' (at most 31), e.g. production")
    return label


def check_text(text: str) -> str:
    """A version's text: not empty, not too long, and a template that parses (as a block's prompt must)."""
    if not text.strip():
        raise InvalidInput("a prompt's text cannot be empty")
    if len(text) > MAX_TEXT:
        raise InvalidInput(f"a prompt's text is at most {MAX_TEXT} characters")
    try:
        _jinja.parse(text)
    except TemplateSyntaxError as exc:
        raise InvalidInput(f"the prompt's template does not read: {exc.message} (line {exc.lineno})") from None
    return text


# ---------------------------------------------------------------------------------------- IR walking ----
@dataclass(frozen=True)
class Link:
    """One prompt setting of one block that names a saved prompt."""

    path: tuple[str, ...]  # the subflow blocks it sits in, by name, outermost first (empty: the workflow itself)
    node_id: str
    node_name: str
    field: str
    name: str
    label: str
    version: int | None
    text: Any  # the block's own text

    @property
    def where(self) -> str:
        return "/".join([*self.path, self.node_name])


def links(doc: dict[str, Any], path: tuple[str, ...] = ()) -> Iterator[Link]:
    """Every prompt setting that names a saved prompt, subflows included (a workflow as JSON)."""
    for n in doc.get("nodes") or []:
        if not isinstance(n, dict):
            continue
        given = n.get("config")
        config: dict[str, Any] = given if isinstance(given, dict) else {}
        for field, ref in (n.get("prompts") or {}).items():
            if isinstance(ref, dict) and isinstance(ref.get("name"), str):
                yield Link(path, str(n.get("id")), str(n.get("name")), str(field), ref["name"],
                           str(ref.get("label") or LATEST), ref.get("version"), config.get(field))  # fmt: skip
        inner = config.get("workflow")
        if n.get("type") == "core.subgraph" and isinstance(inner, dict):
            yield from links(inner, (*path, str(n.get("name"))))


def uses_prompts(doc: dict[str, Any]) -> bool:
    return next(links(doc), None) is not None


def _rewrite(doc: dict[str, Any], texts: dict[tuple[str, str], tuple[int, str]], pin: bool) -> set[str]:
    """Put each linked setting's text in place (and, `pin`, the version on its reference), in `doc` itself; the ids of
    the top-level blocks that changed (a subflow block changes when anything inside it does)."""
    changed: set[str] = set()
    for n in doc.get("nodes") or []:
        if not isinstance(n, dict):
            continue
        config = n.get("config") if isinstance(n.get("config"), dict) else None
        if config is None:
            continue
        for field, ref in (n.get("prompts") or {}).items():
            if not isinstance(ref, dict) or not isinstance(ref.get("name"), str):
                continue
            found = texts.get((ref["name"], str(ref.get("label") or LATEST)))
            if found is None:
                continue
            number, text = found
            if config.get(field) != text:
                config[field] = text
                changed.add(str(n.get("id")))
            if pin and ref.get("version") != number:
                ref["version"] = number
                changed.add(str(n.get("id")))
        inner = config.get("workflow")
        if n.get("type") == "core.subgraph" and isinstance(inner, dict) and _rewrite(inner, texts, pin):
            changed.add(str(n.get("id")))
    return changed


# ------------------------------------------------------------------------------------------- service ----
class PromptService:
    def __init__(self, session: AsyncSession):
        self.s = session

    async def list(self, project_id: str, limit: int | None = None, after: str | None = None) -> list[Prompt]:
        """By name; `limit` rows after the name `after`."""
        q = select(Prompt).where(Prompt.project_id == project_id)
        if after is not None:
            q = q.where(Prompt.name > after)
        return list((await self.s.scalars(q.order_by(Prompt.name).limit(limit))).all())

    async def get(self, project_id: str, name: str) -> Prompt:
        row = await self.s.scalar(select(Prompt).where(Prompt.project_id == project_id, Prompt.name == name))
        if row is None:
            raise NotFound(f"prompt '{name}' not found")
        return row

    async def create(
        self,
        project_id: str,
        name: str,
        text: str,
        *,
        description: str = "",
        message: str = "",
        labels: list[str] | None = None,
        user_id: str | None = None,
    ) -> tuple[Prompt, PromptVersion]:
        """A new prompt with its first version (and `labels` pointing at it)."""
        check_name(name)
        check_text(text)
        for label in labels or []:
            check_label(label)
        if await self.s.scalar(select(Prompt.id).where(Prompt.project_id == project_id, Prompt.name == name)):
            raise Conflict(f"the project already has a prompt named '{name}'")
        count = await self.s.scalar(select(func.count()).select_from(Prompt).where(Prompt.project_id == project_id))
        if (count or 0) >= MAX_PROMPTS:
            raise InvalidInput(f"a project has at most {MAX_PROMPTS} saved prompts")
        row = Prompt(
            id=new_id("pmt"), project_id=project_id, name=name, description=description[:MAX_DESCRIPTION],
            labels=dict.fromkeys(labels or [], 1), latest=1, created_by=user_id,
        )  # fmt: skip
        version = PromptVersion(id=new_id("pmv"), prompt_id=row.id, number=1, text=text,
                                message=message[:MAX_MESSAGE], created_by=user_id)  # fmt: skip
        try:
            self.s.add(row)
            await self.s.flush()  # the prompt before its version (the foreign key)
            self.s.add(version)
            await self.s.commit()
        except IntegrityError:  # someone made one by that name a moment ago
            await self.s.rollback()
            raise Conflict(f"the project already has a prompt named '{name}'") from None
        await self.s.refresh(row)
        await self.s.refresh(version)
        return row, version

    async def add_version(
        self,
        project_id: str,
        name: str,
        text: str,
        *,
        message: str = "",
        labels: list[str] | None = None,
        user_id: str | None = None,
    ) -> PromptVersion:
        """The prompt's next version (and `labels` moved to it). The same text as the newest version is refused:
        there is nothing to save."""
        check_text(text)
        for label in labels or []:
            check_label(label)
        for attempt in range(2):
            row = await self.get(project_id, name)
            if row.latest >= MAX_VERSIONS:
                raise InvalidInput(f"a prompt keeps at most {MAX_VERSIONS} versions: save it under a new name")
            newest = await self.version(row, row.latest) if row.latest else None
            if newest is not None and newest.text == text:
                raise Conflict(f"nothing changed since version {newest.number}", version=newest.number)
            number = row.latest + 1
            version = PromptVersion(id=new_id("pmv"), prompt_id=row.id, number=number, text=text,
                                    message=message[:MAX_MESSAGE], created_by=user_id)  # fmt: skip
            self.s.add(version)
            row.latest = number
            if labels:
                row.labels = {**(row.labels or {}), **dict.fromkeys(labels, number)}
                self._label_count(row)
            try:
                await self.s.commit()
            except IntegrityError:  # another version was saved at the same moment: number again
                await self.s.rollback()
                if attempt:
                    raise Conflict("another version was saved at the same moment; try again") from None
                continue
            await self.s.refresh(version)
            return version
        raise AssertionError("unreachable")

    async def update(self, project_id: str, name: str, description: str) -> Prompt:
        row = await self.get(project_id, name)
        row.description = description[:MAX_DESCRIPTION]
        await self.s.commit()
        await self.s.refresh(row)
        return row

    async def set_label(self, project_id: str, name: str, label: str, number: int) -> Prompt:
        """Point `label` at version `number` (moving it if it pointed elsewhere)."""
        check_label(label)
        row = await self.get(project_id, name)
        await self.version(row, number)  # 404 for a version it does not have
        row.labels = {**(row.labels or {}), label: number}
        self._label_count(row)
        await self.s.commit()
        await self.s.refresh(row)
        return row

    async def remove_label(self, project_id: str, name: str, label: str) -> Prompt:
        row = await self.get(project_id, name)
        if label not in (row.labels or {}):
            raise NotFound(f"prompt '{name}' has no label '{label}'")
        row.labels = {k: v for k, v in (row.labels or {}).items() if k != label}
        await self.s.commit()
        await self.s.refresh(row)
        return row

    @staticmethod
    def _label_count(row: Prompt) -> None:
        if len(row.labels or {}) > MAX_LABELS:
            raise InvalidInput(f"a prompt has at most {MAX_LABELS} labels")

    async def delete(self, project_id: str, name: str) -> None:
        """Delete the prompt and every version. Refused while a workflow's draft names it: its blocks would fall back
        to their own text without anyone choosing that. Published versions hold their own copy of the text."""
        row = await self.get(project_id, name)
        used = (await self.usage(project_id, name))["drafts"]
        if used:
            names = ", ".join(f"'{u['workflow_name']}'" for u in used[:5])
            raise Conflict(f"prompt '{name}' is used by {names}: unlink it there first",
                           workflows=[u["workflow_id"] for u in used])  # fmt: skip
        await self.s.delete(row)
        await self.s.commit()

    async def versions(self, row: Prompt, limit: int | None = None, before: int | None = None) -> list[PromptVersion]:
        """Newest first; `limit` versions older than `before`."""
        q = select(PromptVersion).where(PromptVersion.prompt_id == row.id)
        if before is not None:
            q = q.where(PromptVersion.number < before)
        return list((await self.s.scalars(q.order_by(PromptVersion.number.desc()).limit(limit))).all())

    async def version(self, row: Prompt, number: int) -> PromptVersion:
        found = await self.s.scalar(
            select(PromptVersion).where(PromptVersion.prompt_id == row.id, PromptVersion.number == number)
        )
        if found is None:
            raise NotFound(f"prompt '{row.name}' has no version {number}")
        return found

    @staticmethod
    def number_of(row: Prompt, label: str) -> int | None:
        """The version `label` points at (None: the prompt has no such label)."""
        if label == LATEST:
            return row.latest or None
        number = (row.labels or {}).get(label)
        return int(number) if isinstance(number, int) else None

    async def diff(self, row: Prompt, a: int, b: int) -> list[str]:
        """Version `a` to version `b`, as unified diff lines."""
        before, after = await self.version(row, a), await self.version(row, b)
        return list(difflib.unified_diff(
            before.text.splitlines(), after.text.splitlines(), f"{row.name} v{a}", f"{row.name} v{b}", lineterm="",
        ))  # fmt: skip

    async def texts(self, project_id: str, wanted: set[tuple[str, str]]) -> dict[tuple[str, str], tuple[int, str]]:
        """(name, label) -> (version, text) for each that can be found in the project."""
        if not wanted:
            return {}
        q = select(Prompt).where(Prompt.project_id == project_id, Prompt.name.in_({n for n, _ in wanted}))
        rows = {r.name: r for r in (await self.s.scalars(q)).all()}
        numbers = {}
        for name, label in wanted:
            row = rows.get(name)
            number = self.number_of(row, label) if row is not None else None
            if row is not None and number is not None:
                numbers[(name, label)] = (row.id, number)
        if not numbers:
            return {}
        q2 = select(PromptVersion.prompt_id, PromptVersion.number, PromptVersion.text).where(
            or_(*(and_(PromptVersion.prompt_id == pid, PromptVersion.number == n) for pid, n in set(numbers.values())))
        )
        by = {(pid, n): text for pid, n, text in (await self.s.execute(q2)).all()}
        return {key: (n, by[(pid, n)]) for key, (pid, n) in numbers.items() if (pid, n) in by}

    async def problems(self, project_id: str, doc: dict[str, Any]) -> list[tuple[Link, str]]:
        """Each linked setting whose prompt or label cannot be found, and why."""
        found = list(links(doc))
        if not found:
            return []
        names = {lk.name for lk in found}
        q = select(Prompt).where(Prompt.project_id == project_id, Prompt.name.in_(names))
        rows = {r.name: r for r in (await self.s.scalars(q)).all()}
        out = []
        for lk in found:
            row = rows.get(lk.name)
            if row is None:
                out.append((lk, f"the project has no saved prompt named '{lk.name}'"))
            elif self.number_of(row, lk.label) is None:
                out.append((lk, f"prompt '{lk.name}' has no label '{lk.label}'"))
        return out

    async def usage(self, project_id: str, name: str) -> dict[str, list[dict[str, Any]]]:
        """Which workflows' drafts name the prompt (and with what label), and which deployments run a version
        published with its text (and which version of the prompt that was)."""
        drafts = []
        q = select(WorkflowRow.id, WorkflowRow.name, WorkflowRow.draft_ir).where(WorkflowRow.project_id == project_id)
        for wf_id, wf_name, ir in (await self.s.execute(q.order_by(WorkflowRow.name))).all():
            used = [lk for lk in links(ir or {}) if lk.name == name]
            if used:
                drafts.append({"workflow_id": wf_id, "workflow_name": wf_name, "blocks": [
                    {"node_id": lk.node_id, "block": lk.where, "field": lk.field, "label": lk.label} for lk in used
                ]})  # fmt: skip
        published = []
        columns = (Deployment.id, Deployment.environment, WorkflowRow.id, WorkflowRow.name, WorkflowVersion.semver)
        q2 = (
            select(*columns, WorkflowVersion.ir)
            .join(WorkflowVersion, WorkflowVersion.id == Deployment.version_id)
            .join(WorkflowRow, WorkflowRow.id == Deployment.workflow_id)
            .where(WorkflowRow.project_id == project_id, Deployment.active.is_(True))
        )
        for dep_id, env, wf_id, wf_name, semver, ir in (await self.s.execute(q2.order_by(WorkflowRow.name))).all():
            used = [lk for lk in links(ir or {}) if lk.name == name]
            if used:
                published.append({
                    "deployment_id": dep_id, "environment": env, "workflow_id": wf_id, "workflow_name": wf_name,
                    "semver": semver, "versions": sorted({lk.version for lk in used if lk.version is not None}),
                })  # fmt: skip
        return {"drafts": drafts, "deployments": published}


# ------------------------------------------------------------------------------- runs and publishing ----
async def resolve_run(session: AsyncSession, wf: Workflow, project_id: str) -> tuple[Workflow, list[dict[str, Any]]]:
    """The draft as a test run executes it: each linked setting holds the text its label points at now. With the
    run's note (`ac.prompts`): which version each block used, and which fell back to their own text."""
    doc = wf.model_dump(mode="json")
    found = list(links(doc))
    if not found:
        return wf, []
    texts = await PromptService(session).texts(project_id, {(lk.name, lk.label) for lk in found})
    _rewrite(doc, texts, pin=False)
    used, missing = [], []
    for lk in found:
        hit = texts.get((lk.name, lk.label))
        entry = {"block": lk.where, "field": lk.field, "prompt": lk.name, "label": lk.label}
        if hit is None:
            missing.append({**entry, "detail": "not found: the block's own text was used"})
        else:
            used.append({**entry, "version": hit[0]})
    note = {"type": "CUSTOM", "name": EVENT, "value": {"used": used, "missing": missing}}
    return Workflow.model_validate(doc), [note]


async def pinned(session: AsyncSession, wf: Workflow, project_id: str) -> list[Node]:
    """The blocks of the draft whose linked settings differ from what their labels point at now, as they become when
    that text is copied in and its version noted (what saving a version or publishing does first). Empty: nothing
    to change."""
    doc = wf.model_dump(mode="json")
    found = list(links(doc))
    if not found:
        return []
    texts = await PromptService(session).texts(project_id, {(lk.name, lk.label) for lk in found})
    changed = _rewrite(doc, texts, pin=True)
    return [Node.model_validate(n) for n in doc.get("nodes") or [] if isinstance(n, dict) and n.get("id") in changed]


def prompt_fields(schema: dict[str, Any]) -> set[str]:
    """The settings of a block type a saved prompt may fill: its config's prompt-format text settings."""
    props = schema.get("properties") or {}
    return {k for k, v in props.items() if isinstance(v, dict) and v.get("format") == PROMPT_FORMAT}
