"""The language of what a wizard makes (HELP-8): the texts of a new workflow that people read, said in the language of
the person who ran the wizard.

People read a step's label, a data field's description, the form a trigger puts online, the e-mails and messages a step
sends, the question it asks a person, and the names and samples of the saved tests. They are written in English in the
recipes and templates; `say` gives each in another language (`i18n/recipes/<locale>.json`, found by the English text).
Names the workflow goes by (steps, fields, tables), settings, and what is told to an AI stay as they are.

`say` gets a text before the answers are put in, so its translation has the same `{{ ... }}` parts.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from agentcanvas import i18n

Say = Callable[[str], str]

_CODE = re.compile(r"\{\{.*?\}\}|\{%.*?%\}", re.DOTALL)
_MESSAGE = ("subject", "title", "text", "body")
# what people read of a block's settings, by block type (its label they always read)
READ: dict[str, tuple[str, ...]] = {
    "core.human_input": ("config.prompt",),
    "core.set": ("config.values.status",),
    "action.email": tuple(f"config.{k}" for k in _MESSAGE),
    "action.message": tuple(f"config.{k}" for k in _MESSAGE),
    "connector.action": tuple(f"config.arguments.{k}" for k in _MESSAGE),
}


def as_written(text: str) -> str:
    """The `Say` of English: the text itself."""
    return text


def in_language(locale: str) -> Say:
    return as_written if locale == i18n.DEFAULT else lambda text: i18n.recipe_text(text, locale)


def worded(text: Any) -> bool:
    """Whether there is anything to translate: words besides the `{{ ... }}` parts."""
    return isinstance(text, str) and re.search(r"[^\W\d_]{2}", _CODE.sub("", text)) is not None


def read_by_people(node: dict[str, Any], path: str) -> bool:
    return path == "label" or path in READ.get(str(node.get("type")), ())


def _tell(holder: Any, key: str, say: Say) -> None:
    if isinstance(holder, dict) and worded(holder.get(key)):
        holder[key] = say(holder[key])


def tell_nodes(nodes: list[dict[str, Any]], say: Say) -> list[dict[str, Any]]:
    """The steps, changed in place (like everything here) and given back."""
    for node in nodes:
        for path in ("label", *READ.get(str(node.get("type")), ())):
            *into, last = path.split(".")
            holder: Any = node
            for k in into:
                holder = holder.get(k) if isinstance(holder, dict) else None
            _tell(holder, last, say)
    return nodes


def tell_channels(channels: list[dict[str, Any]], say: Say) -> list[dict[str, Any]]:
    for c in channels:
        _tell(c, "description", say)
    return channels


def tell_input(given: dict[str, Any], say: Say) -> dict[str, Any]:
    """A sample's or a schedule's input: its sentences, not its ids, numbers and addresses (one word each)."""
    for k, v in given.items():
        if worded(v) and re.search(r"\s", _CODE.sub("", v).strip()):
            given[k] = say(v)
    return given


def tell_doc(doc: dict[str, Any], say: Say) -> dict[str, Any]:
    """A whole workflow document, with its sample input and its kit's saved tests."""
    _tell(doc, "description", say)
    tell_channels((doc.get("state") or {}).get("channels") or [], say)
    tell_nodes([*(doc.get("nodes") or []), *(doc.get("resources") or [])], say)
    meta = doc.get("metadata") or {}
    tell_input((meta.get("gallery") or {}).get("sample_input") or {}, say)
    for test in (meta.get("kit") or {}).get("tests") or []:
        _tell(test, "name", say)
        _tell((test.get("expect") or {}).get("channels"), "status", say)  # what a step above now says
    return doc


def tell_trigger(kind: str, config: dict[str, Any], say: Say) -> dict[str, Any]:
    """What the form page says, and what a schedule gives the run."""
    if kind == "form":
        for key in ("title", "description", "submit_label", "success_message"):
            _tell(config, key, say)
        for part in ("labels", "help"):
            for field in config.get(part) or {}:
                _tell(config[part], field, say)
    if isinstance(config.get("input"), dict):
        tell_input(config["input"], say)
    return config
