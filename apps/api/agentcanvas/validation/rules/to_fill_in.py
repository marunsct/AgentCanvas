"""What a template leaves for its user to fill in, said while editing: a run used to stop there with an error that
named neither the block nor what to do.

* W136 warning: a "Search documents" step names a knowledge base the project does not have (`missing_knowledge`).
* W137 warning: a block calls an address at example.com and the like, names kept for examples (RFC 2606) where nothing
  answers (`placeholder_addresses`)."""

from __future__ import annotations

from collections.abc import Collection, Iterator
from urllib.parse import urlsplit

from agentcanvas.ir.models import Node, Resource, Workflow
from agentcanvas.validation.engine import Diagnostic, warning

RESERVED = ("example.com", "example.org", "example.net", "example", "invalid")


def _blocks(wf: Workflow) -> Iterator[Node | Resource]:
    """Every block, those of subgraphs included."""
    yield from wf.resources
    for n in wf.nodes:
        if n.disabled:
            continue
        yield n
        if n.type == "core.subgraph":
            try:
                yield from _blocks(wf.subworkflow(n))
            except Exception:  # noqa: BLE001, S110 - a broken subgraph is reported by its own rule
                pass


def searches_knowledge(wf: Workflow) -> bool:
    return any(b.type == "knowledge.search" for b in _blocks(wf))


def missing_knowledge(wf: Workflow, known: Collection[str]) -> list[Diagnostic]:
    out = []
    for b in _blocks(wf):
        name = b.config.get("knowledge_base") if b.type == "knowledge.search" else None
        if isinstance(name, str) and name and name not in known:
            out.append(
                warning(
                    "W136",
                    f"'{b.name}' searches the knowledge base '{name}', which this project does not have yet: a run "
                    "would stop there",
                    node_id=b.id,
                    path="config.knowledge_base",
                    hint="add documents under that name on the Knowledge page, or pick another one in the step",
                )
            )
    return out


def _reserved(url: object) -> str | None:
    if not isinstance(url, str) or "://" not in url:
        return None
    try:
        host = (urlsplit(url).hostname or "").rstrip(".").lower()
    except ValueError:
        return None  # E-rules say what is wrong with it
    return host if any(host == r or host.endswith("." + r) for r in RESERVED) else None


def placeholder_addresses(wf: Workflow) -> list[Diagnostic]:
    out = []
    for b in _blocks(wf):
        for key in ("url", "base_url"):
            if host := _reserved(b.config.get(key)):
                out.append(
                    warning(
                        "W137",
                        f"'{b.name}' calls {host}, an address that only stands for yours: nothing answers there",
                        node_id=b.id,
                        path=f"config.{key}",
                        hint="put in your own service's address, or remove the block",
                    )
                )
    return out
