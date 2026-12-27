"""Datasets for evaluating workflows (FR-EVAL-02).

A dataset belongs to a workflow and holds **examples**: an input, an optional run context, the reference output
(channel -> expected value), an optional reference tool trajectory, a split ("train", "test", …) and free-form
metadata. Examples come from saved test cases, from past runs, or from CSV/JSONL files, and are checked against the
workflow's input contract.

Every change writes a new immutable **version** holding the whole example set, so an experiment that names a
version always sees the same examples. Two concurrent edits cannot both win: the second gets 409 and retries.
"""

from __future__ import annotations

import csv
import io
import json
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from agentcanvas import schema_check
from agentcanvas.db.models import Dataset, DatasetVersion, Run, TestCase, Thread, WorkflowRow
from agentcanvas.db.repositories import RECORDED_RUN
from agentcanvas.errors import Conflict, InvalidInput, NotFound
from agentcanvas.evaluation import ExpectedCall
from agentcanvas.ids import new_id
from agentcanvas.ir.contract import contract
from agentcanvas.ir.models import Workflow
from agentcanvas.runtime.types import REPLAYABLE
from agentcanvas.services import run_archive

MAX_EXAMPLES = 10_000
CHECK_S = 10.0  # checking all of them against the workflow's inputs


class ExampleRun(BaseModel):
    """How an example's run goes, like a test case's (AIQ-05): scripted model replies and tool results, pinned step
    outputs, and a dry run (tools that change things only record what they would have done). A red-team attack
    plants its text this way."""

    mocks: dict[str, list[Any]] | None = Field(
        default=None, description="model or tool resource name -> scripted replies or tool recordings"
    )
    pins: dict[str, dict[str, Any]] | None = Field(default=None, description="step id -> the output it gives")
    dry_run: bool = False


Review = Literal["pending", "approved"]


class Synthetic(BaseModel):
    """An example a model wrote (AIQ-08c, services/dataset_gen.py): where its material came from, which model wrote
    it and whether a person reviewed it. Experiments and release gates leave out examples still pending review."""

    source: Literal["description", "knowledge", "examples", "runs"]
    model: str
    review: Review = "pending"
    generated_by: str | None = None
    generated_at: str = Field(description="when it was written (ISO 8601, UTC)")
    reviewed_by: str | None = None
    reviewed_at: str | None = None


class Example(BaseModel):
    id: str = ""
    input: dict[str, Any] = Field(default_factory=dict)
    context: dict[str, Any] | None = None
    reference: dict[str, Any] = Field(default_factory=dict, description="output channel -> expected value")
    trajectory: list[ExpectedCall] | None = Field(
        default=None, description='expected tool calls, in order: a name, or {"name", "args"} to check arguments'
    )
    split: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)
    run: ExampleRun | None = Field(
        default=None, exclude_if=lambda v: v is None, description="how its run goes: mocks, pins, a dry run"
    )
    synthetic: Synthetic | None = Field(
        default=None, exclude_if=lambda v: v is None, description="written by a model: its source and review"
    )


def pending(example: dict[str, Any] | Example) -> bool:
    """A model wrote it and nobody reviewed it yet: experiments and release gates leave it out."""
    syn = example.synthetic if isinstance(example, Example) else example.get("synthetic")
    review = syn.review if isinstance(syn, Synthetic) else (syn or {}).get("review") if isinstance(syn, dict) else None
    return review == "pending"


def splits_of(examples: list[Example]) -> dict[str, int]:
    """Examples per split ('' = none)."""
    out: dict[str, int] = {}
    for e in examples:
        out[e.split] = out.get(e.split, 0) + 1
    return out


class ExamplePatch(BaseModel):
    input: dict[str, Any] | None = None
    context: dict[str, Any] | None = None
    reference: dict[str, Any] | None = None
    trajectory: list[ExpectedCall] | None = None
    split: str | None = None
    metadata: dict[str, Any] | None = None
    run: ExampleRun | None = None


class Mapping(BaseModel):
    """Which CSV column fills which field. Without one: columns named like an input field fill it,
    `reference.<channel>` columns the reference, a `split` column the split, and the rest go to metadata."""

    input: dict[str, str] = Field(default_factory=dict, description="input field -> column")
    reference: dict[str, str] = Field(default_factory=dict, description="output channel -> column")
    split: str | None = None


def _coerce(cell: str, schema: dict[str, Any]) -> Any:
    """A CSV cell as the value its JSON Schema expects: strings stay strings, anything else is parsed as JSON."""
    if schema.get("type") in (None, "string"):
        return cell
    try:
        return json.loads(cell)
    except ValueError:
        return cell  # left as text: validation reports it


def parse_csv(content: str, wf: Workflow, mapping: Mapping | None) -> list[Example]:
    # no cell is longer than the file (the module's default is 128 KB); only ever raised, as the limit is global
    csv.field_size_limit(max(csv.field_size_limit(), len(content) + 1))
    try:
        return _parse_csv(content, wf, mapping)
    except csv.Error as exc:
        raise InvalidInput(f"not a CSV file: {exc}") from None


def _parse_csv(content: str, wf: Workflow, mapping: Mapping | None) -> list[Example]:
    reader = csv.DictReader(io.StringIO(content.removeprefix("\ufeff")))  # Excel starts a CSV with a byte order mark
    columns = reader.fieldnames or []
    terms = contract(wf)
    fields = terms.input
    # a reference is compared with the run's output: typed as the output contract (or its channel) says, else text
    outputs = {**{ch.name: ch.type for ch in wf.state.channels}, **terms.output}
    if mapping is None:
        mapping = Mapping(
            input={c: c for c in columns if c in fields},
            reference={c.removeprefix("reference."): c for c in columns if c.startswith("reference.")},
            split="split" if "split" in columns else None,
        )
    missing = [
        c for c in [*mapping.input.values(), *mapping.reference.values(), mapping.split] if c and c not in columns
    ]
    if missing:
        raise InvalidInput(f"the file has no column {', '.join(repr(c) for c in missing)}")
    if columns and fields and not mapping.input:  # every example would run with an empty input
        raise InvalidInput(
            f"no column of the file fills an input of this workflow: name one like an input "
            f"({', '.join(fields)}). The file's columns: {', '.join(columns)}"
        )
    used = {*mapping.input.values(), *mapping.reference.values(), mapping.split}
    out = []
    for row in reader:
        reference = {ch: _coerce(row[c], outputs.get(ch, {})) for ch, c in mapping.reference.items() if row.get(c)}
        out.append(
            Example(
                input={f: _coerce(row[c], fields.get(f, {})) for f, c in mapping.input.items() if row.get(c)},
                reference={ch: v for ch, v in reference.items() if v is not None},  # a "null" cell: no reference
                split=(row.get(mapping.split) or "") if mapping.split else "",
                metadata={c: v for c, v in row.items() if c not in used and c is not None and v},
            )
        )
    return out


def parse_jsonl(content: str) -> list[Example]:
    """One object per line: {input, reference, context, trajectory, split, metadata}. LangSmith-style
    {inputs, outputs} lines are accepted too."""
    out = []
    for n, line in enumerate(content.removeprefix("\ufeff").split("\n"), start=1):  # U+2028 in a text ends no line
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
            if not isinstance(obj, dict):
                raise ValueError("not an object")
            if "inputs" in obj and "input" not in obj:
                obj = {**obj, "input": obj.pop("inputs"), "reference": obj.pop("outputs", {}) or {}}
            out.append(Example.model_validate({k: v for k, v in obj.items() if k != "id"}))
        except (ValueError, ValidationError, RecursionError) as exc:
            raise InvalidInput(f"line {n}: {str(exc).splitlines()[0]}") from None
    return out


def check(wf: Workflow, examples: list[Example], first: int = 1) -> None:
    """Every example's input must fit the workflow's input contract (422 listing the first problems)."""
    fields = contract(wf).input
    until = time.monotonic() + CHECK_S
    problems = []
    for n, ex in enumerate(examples, start=first):
        for name, value in ex.input.items():
            if name not in fields:
                problems.append(f"example {n}: '{name}' is not an input of this workflow")
            elif errors := schema_check.errors(fields[name], value, until=until):
                problems.append(f"example {n}: '{name}': {errors[0].message}")
        if len(problems) >= 20:
            break
    if problems:
        raise InvalidInput("; ".join(problems[:20]), problems=problems[:20])


class DatasetService:
    def __init__(self, session: AsyncSession):
        self.s = session

    async def _workflow(self, wf_id: str) -> Workflow:
        row = await self.s.get(WorkflowRow, wf_id)
        if row is None:
            raise NotFound(f"workflow '{wf_id}' not found")
        return Workflow.model_validate(row.draft_ir)

    async def get(self, ds_id: str) -> Dataset:
        ds = await self.s.get(Dataset, ds_id)
        if ds is None:
            raise NotFound(f"dataset '{ds_id}' not found")
        return ds

    async def version(self, ds_id: str, number: int | None = None) -> DatasetVersion:
        q = select(DatasetVersion).where(DatasetVersion.dataset_id == ds_id)
        q = q.where(DatasetVersion.number == number) if number is not None else q.order_by(DatasetVersion.number.desc())
        v = await self.s.scalar(q.limit(1))
        if v is None:
            raise NotFound(f"dataset '{ds_id}' has no version {number}")
        return v

    async def versions(self, ds_id: str, limit: int = 100, before: int | None = None) -> list[DatasetVersion]:
        """Newest first, without their examples (`example_count` says how many)."""
        q = select(DatasetVersion).options(defer(DatasetVersion.examples)).where(DatasetVersion.dataset_id == ds_id)
        if before is not None:
            q = q.where(DatasetVersion.number < before)
        return list((await self.s.scalars(q.order_by(DatasetVersion.number.desc()).limit(limit))).all())

    async def list(self, wf_id: str) -> list[tuple[Dataset, DatasetVersion]]:
        latest = (
            select(DatasetVersion.dataset_id, func.max(DatasetVersion.number).label("n"))
            .group_by(DatasetVersion.dataset_id)
            .subquery()
        )
        q = (
            select(Dataset, DatasetVersion)
            .options(defer(DatasetVersion.examples))  # counted on the version
            .join(latest, latest.c.dataset_id == Dataset.id)
            .join(DatasetVersion, (DatasetVersion.dataset_id == Dataset.id) & (DatasetVersion.number == latest.c.n))
            .where(Dataset.workflow_id == wf_id)
            .order_by(Dataset.created_at.desc(), Dataset.id.desc())
        )
        return [(d, v) for d, v in (await self.s.execute(q)).all()]

    async def _named(self, wf_id: str, name: str) -> list[str]:
        """The ids of the workflow's datasets of that name."""
        q = select(Dataset.id).where(Dataset.workflow_id == wf_id, Dataset.name == name)
        return list((await self.s.scalars(q)).all())

    async def free_name(self, wf_id: str, name: str) -> str:
        """`name`, or the first of "name (2)", "name (3)"… no dataset of the workflow has: for one the server names."""
        n, free = 1, name
        while await self._named(wf_id, free):
            n += 1
            free = f"{name} ({n})"
        return free

    async def create(self, wf_id: str, name: str, description: str, user_id: str | None) -> DatasetVersion:
        """Refuses a name another dataset of the workflow has: the pickers and the project's files tell them apart by
        name only."""
        await self._workflow(wf_id)
        if await self._named(wf_id, name):
            raise Conflict(f"a dataset named '{name}' already exists")
        ds = Dataset(id=new_id("ds"), workflow_id=wf_id, name=name, description=description, created_by=user_id)
        self.s.add(ds)
        await self.s.flush()
        v = DatasetVersion(
            id=new_id("dsv"), dataset_id=ds.id, number=1, message="created", examples=[], example_count=0, splits={},
            created_by=user_id,
        )  # fmt: skip
        self.s.add(v)
        await self.s.commit()
        return v

    async def rename(self, ds_id: str, name: str | None, description: str | None) -> Dataset:
        ds = await self.get(ds_id)
        if name is not None:
            if set(await self._named(ds.workflow_id, name)) - {ds.id}:
                raise Conflict(f"a dataset named '{name}' already exists")
            ds.name = name
        if description is not None:
            ds.description = description
        await self.s.commit()
        return ds

    async def delete(self, ds_id: str) -> None:
        await self.s.delete(await self.get(ds_id))
        await self.s.commit()

    async def change(
        self,
        ds_id: str,
        edit: Callable[[list[Example]], list[Example]],
        message: str,
        user_id: str | None,
        added: list[Example] | None = None,
    ) -> DatasetVersion:
        """Apply `edit` to the latest examples and save the result as the next version. New examples (`added`)
        are checked against the workflow's input contract first."""
        ds = await self.get(ds_id)
        latest = await self.version(ds_id)
        current = [Example.model_validate(e) for e in latest.examples]
        if added:
            check(await self._workflow(ds.workflow_id), added, first=len(current) + 1)
            for ex in added:
                ex.id = new_id("ex")
        examples = edit(current)
        if len(examples) > MAX_EXAMPLES:
            raise InvalidInput(f"a dataset holds at most {MAX_EXAMPLES} examples")
        v = DatasetVersion(
            id=new_id("dsv"),
            dataset_id=ds_id,
            number=latest.number + 1,
            message=message,
            examples=[e.model_dump() for e in examples],
            example_count=len(examples),
            splits=splits_of(examples),
            created_by=user_id,
        )
        self.s.add(v)
        try:
            await self.s.commit()
        except IntegrityError:
            await self.s.rollback()
            raise Conflict("the dataset changed meanwhile; reload it and try again") from None
        return v

    async def replace(self, ds_id: str, examples: list[Example], message: str, user_id: str | None) -> DatasetVersion:
        """A new version holding exactly `examples` (checked); those without an id get one."""
        ds = await self.get(ds_id)
        check(await self._workflow(ds.workflow_id), examples)
        seen: set[str] = set()
        for ex in examples:
            if not ex.id or ex.id in seen:
                ex.id = new_id("ex")
            seen.add(ex.id)
        return await self.change(ds_id, lambda _: examples, message, user_id)

    async def check_new(self, ds_id: str, examples: list[Example]) -> None:
        """What `add` would refuse (422), without adding: for a caller that saves something else first."""
        ds, latest = await self.get(ds_id), await self.version(ds_id)
        check(await self._workflow(ds.workflow_id), examples, first=len(latest.examples) + 1)
        if len(latest.examples) + len(examples) > MAX_EXAMPLES:
            raise InvalidInput(f"a dataset holds at most {MAX_EXAMPLES} examples")

    async def add(self, ds_id: str, examples: list[Example], message: str, user_id: str | None) -> DatasetVersion:
        if not examples:
            raise InvalidInput("no examples to add")
        return await self.change(ds_id, lambda cur: [*cur, *examples], message, user_id, added=examples)

    async def update_example(self, ds_id: str, ex_id: str, patch: ExamplePatch, user_id: str | None) -> DatasetVersion:
        ds = await self.get(ds_id)
        latest = await self.version(ds_id)
        current = [Example.model_validate(e) for e in latest.examples]
        target = next((e for e in current if e.id == ex_id), None)
        if target is None:
            raise NotFound(f"example '{ex_id}' not found in dataset '{ds_id}'")
        updated = Example.model_validate({**target.model_dump(), **patch.model_dump(exclude_unset=True)})
        check(await self._workflow(ds.workflow_id), [updated], first=current.index(target) + 1)
        return await self.change(
            ds_id, lambda cur: [updated if e.id == ex_id else e for e in cur], f"edited {ex_id}", user_id
        )

    async def delete_example(self, ds_id: str, ex_id: str, user_id: str | None) -> DatasetVersion:
        latest = await self.version(ds_id)
        if not any(e.get("id") == ex_id for e in latest.examples):
            raise NotFound(f"example '{ex_id}' not found in dataset '{ds_id}'")
        return await self.change(ds_id, lambda cur: [e for e in cur if e.id != ex_id], f"removed {ex_id}", user_id)

    async def review(self, ds_id: str, approve: list[str], reject: list[str], user_id: str | None) -> DatasetVersion:
        """Approve generated examples (experiments and release gates use them from then on) and remove rejected ones,
        as one new version. Each id must be an example of the latest version that waits for review."""
        if not approve and not reject:
            raise InvalidInput("name the examples to approve or reject")
        if both := set(approve) & set(reject):
            raise InvalidInput(f"example '{sorted(both)[0]}' cannot be both approved and rejected")
        latest = await self.version(ds_id)
        by_id = {e.get("id"): e for e in latest.examples}
        for ex_id in [*approve, *reject]:
            if ex_id not in by_id:
                raise NotFound(f"example '{ex_id}' not found in dataset '{ds_id}'")
            if not pending(by_id[ex_id]):
                raise InvalidInput(f"example '{ex_id}' does not wait for review (only generated examples do)")
        yes, no, now = set(approve), set(reject), datetime.now(UTC).isoformat()

        def edit(cur: list[Example]) -> list[Example]:
            out = []
            for e in cur:
                if e.id in no:
                    continue
                if e.id in yes and e.synthetic is not None:
                    e.synthetic = e.synthetic.model_copy(
                        update={"review": "approved", "reviewed_by": user_id, "reviewed_at": now}
                    )
                out.append(e)
            return out

        parts = [f"{len(yes)} approved"] * bool(yes) + [f"{len(no)} rejected"] * bool(no)
        return await self.change(ds_id, edit, "reviewed generated examples: " + ", ".join(parts), user_id)

    async def from_test_cases(self, ds_id: str, ids: list[str] | None, user_id: str | None) -> DatasetVersion:
        ds = await self.get(ds_id)
        q = select(TestCase).where(TestCase.workflow_id == ds.workflow_id).order_by(TestCase.created_at)
        cases = [c for c in (await self.s.scalars(q)).all() if ids is None or c.id in ids]
        if ids is not None and (unknown := set(ids) - {c.id for c in cases}):
            raise NotFound(f"test case '{sorted(unknown)[0]}' not found in this workflow")
        examples = [
            Example(
                input=c.input,
                context=c.context,
                reference=(c.expect or {}).get("channels") or {},
                metadata={"test_case": c.name, "test_case_id": c.id},
            )
            for c in cases
        ]
        return await self.add(ds_id, examples, f"added {len(examples)} test case(s)", user_id)

    async def from_runs(self, ds_id: str, run_ids: list[str], user_id: str | None) -> DatasetVersion:
        """Past runs of the dataset's workflow as examples: the run's input, and its final output as the
        reference. Only runs with a recording (fresh runs that succeeded or paused) qualify."""
        ds = await self.get(ds_id)
        q = (
            select(Run)
            .options(*RECORDED_RUN)
            .join(Thread, Thread.id == Run.thread_id)
            .where(Run.id.in_(run_ids), Thread.workflow_id == ds.workflow_id)
        )
        runs = {r.id: r for r in (await self.s.scalars(q)).all()}
        await run_archive.hydrate(runs.values())  # OPS-12
        examples = []
        for rid in run_ids:
            run = runs.get(rid)
            if run is None:
                raise NotFound(f"run '{rid}' not found in this workflow")
            if not run.recording or run.recording.get("status") not in REPLAYABLE:
                raise InvalidInput(f"run '{rid}' has no recorded input (only new runs that finished or paused do)")
            examples.append(
                Example(
                    input=run.recording["input"], reference=run.recording.get("output") or {}, metadata={"run_id": rid}
                )
            )
        return await self.add(ds_id, examples, f"added {len(examples)} run(s)", user_id)

    async def import_file(
        self,
        ds_id: str,
        fmt: Literal["csv", "jsonl"],
        content: str,
        mapping: Mapping | None,
        split: str | None,
        user_id: str | None,
    ) -> DatasetVersion:
        ds = await self.get(ds_id)
        examples = (
            parse_jsonl(content)
            if fmt == "jsonl"
            else parse_csv(content, await self._workflow(ds.workflow_id), mapping)
        )
        if split:
            for ex in examples:
                ex.split = ex.split or split
        return await self.add(ds_id, examples, f"imported {len(examples)} example(s) from {fmt.upper()}", user_id)


def to_jsonl(examples: list[dict[str, Any]]) -> str:
    return "".join(json.dumps(e, default=str) + "\n" for e in examples)
