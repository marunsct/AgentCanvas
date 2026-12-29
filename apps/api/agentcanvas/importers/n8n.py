"""n8n workflows (the JSON n8n's Download or copy-paste gives) as workflows (S31).

An n8n workflow is a list of nodes and a `connections` map: `main` connections carry items from step to step, and
AI connections (`ai_languageModel`, `ai_tool`, `ai_memory`) plug sub-nodes into an AI Agent or LLM Chain. The
importer keeps the AI Agent, Basic LLM Chain, If, Switch and Edit Fields (Set) nodes as steps, chat-model sub-nodes as
model blocks, HTTP Request tools as HTTP tool blocks and app tools (`slackTool`) as business app blocks. HTTP Request
nodes become HTTP request steps, and app nodes (Slack, Gmail, Google Sheets…) business-app steps with their settings
(`n8n_apps`). A Chat Trigger makes the workflow a chatbot; Schedule, Webhook and app triggers become triggers of the
workflow, made switched off, that fill its input fields; any other trigger starts it with input fields. Expressions
such as `{{ $json.body.name }}` or `{{ $('Node').item.json.output }}` become `{{ state.<field> }}`; ones that do not
translate are kept as text and listed in the report. A node's `credentials` are never read.
"""

from __future__ import annotations

import json
import re
from collections import deque
from collections.abc import Callable
from typing import Any

from agentcanvas import schema_check
from agentcanvas.connectors.manifest import builtin
from agentcanvas.importers import (
    AGENT_REPLY,
    CHAT_INPUT,
    Builder,
    ImportError_,
    compare,
    jinja_text,
    model_id,
    n8n_apps,
    obj,
    position,
    route_name,
    steps,
)
from agentcanvas.importers.n8n_apps import APPS, Path, Unmapped, rows_of

LC = "@n8n/n8n-nodes-langchain."
BASE = "n8n-nodes-base."
CHAT_TRIGGERS = {LC + "chatTrigger", LC + "manualChatTrigger"}
AGENTS = {LC + "agent", LC + "openAiAssistant"}
CHAINS = {LC + "chainLlm"}
MODELS = {
    "lmChatOpenAi": "openai", "lmOpenAi": "openai", "lmChatAnthropic": "anthropic", "lmChatGoogleGemini": "google",
    "lmChatGoogleVertex": "google", "lmChatOllama": "ollama", "lmOllama": "ollama", "lmChatMistralCloud": "mistral",
    "lmChatGroq": "groq", "lmChatDeepSeek": "deepseek", "lmChatAzureOpenAi": "azure", "lmChatXAiGrok": "xai",
    "lmChatOpenRouter": "openrouter", "lmChatAwsBedrock": "bedrock",
}  # fmt: skip
HTTP_TOOLS = {LC + "toolHttpRequest", BASE + "httpRequestTool"}
IGNORED = {BASE + "stickyNote", BASE + "noOp"}
OLD_TRIGGERS = {BASE + "cron", BASE + "interval"}  # schedule starters n8n 3.0 removed (for the Schedule Trigger)
SCRIPT = "a Run code step"
KNOWLEDGE = "a knowledge base (the Knowledge page) and a Search knowledge step"
# n8n nodes with no counterpart here: (what it was, what to use instead). Those n8n 3.0 removed say so, since exports
# from n8n 2.x still contain them (https://docs.n8n.io/changelog/v30-breaking-changes).
INSTEAD = {
    LC + "code": ("LangChain Code, removed in n8n 3.0", SCRIPT),
    BASE + "function": ("Function, removed in n8n 3.0", SCRIPT),
    BASE + "functionItem": ("Function Item, removed in n8n 3.0", SCRIPT),
    BASE + "code": ("Code", SCRIPT),
    BASE + "aiTransform": ("AI Transform, removed in n8n 3.0", f"an Ask AI step or {SCRIPT}"),
    BASE + "itemLists": ("Item Lists, removed in n8n 3.0", SCRIPT),
    BASE + "readPDF": ("Read PDF, removed in n8n 3.0", f"{KNOWLEDGE}, or {SCRIPT} that reads it"),
    LC + "toolSerpApi": ("SerpApi, removed in n8n 3.0", "an HTTP tool for a search API, or an app connector (MCP)"),
    LC + "toolCode": ("Code Tool", "a Python tool"),
    LC + "documentBinaryInputLoader": ("Binary Input Loader, removed in n8n 3.0", KNOWLEDGE),
    LC + "documentJsonInputLoader": ("JSON Input Loader, removed in n8n 3.0", KNOWLEDGE),
    LC + "documentGithubLoader": ("GitHub Document Loader, removed in n8n 3.0", KNOWLEDGE),
}
# AI Agent version 1 modes; n8n 3.0 kept only the Tools Agent, which is how every agent imports here
AGENT_MODES = {
    "conversationalAgent": "Conversational Agent", "openAiFunctionsAgent": "OpenAI Functions Agent",
    "reActAgent": "ReAct Agent", "planAndExecuteAgent": "Plan and Execute Agent", "sqlAgent": "SQL Agent",
}  # fmt: skip
_EXPR = re.compile(r"\{\{\s*(.+?)\s*\}\}", re.S)
_WAY = r"""((?:\??\.[A-Za-z_$][A-Za-z0-9_$]*|\[\s*\d+\s*\]|\[\s*'[^'\\]*'\s*\]|\[\s*"[^"\\]*"\s*\])*)"""
_JSON = re.compile(r"^\$(?:json|input\.(?:item|first\(\)|last\(\))\.json)" + _WAY + "$")
_NODE = re.compile(r"""^\$(?:\(\s*(?:'([^']+)'|"([^"]+)")\s*\)\.(?:item|first\(\)|last\(\))"""
                   r"""|node\[\s*(?:'([^']+)'|"([^"]+)")\s*\])"""
                   r"""\.json""" + _WAY + "$")  # fmt: skip
_WAY_STEP = re.compile(r"""\.([A-Za-z_$][A-Za-z0-9_$]*)|\[\s*(\d+)\s*\]|\[\s*'([^']*)'\s*\]|\[\s*"([^"]*)"\s*\]""")
_AS_JSON = re.compile(r"^JSON\.stringify\((.+)\)$|^(.+)\.toJsonString\(\)$", re.S)
HTTP = BASE + "httpRequest"
WEBHOOK = BASE + "webhook"
SCHEDULE = BASE + "scheduleTrigger"
MANUAL = {BASE + "manualTrigger", BASE + "executeWorkflowTrigger"}
PASSES = {BASE + "if", BASE + "switch", BASE + "filter"}  # items go through unchanged
STARTS_ELSEWHERE = {
    BASE + "formTrigger": "add a form under Publish, which makes the page and its link",
    BASE + "emailReadImap": "add an e-mail trigger under Publish, with the mailbox's connection",
}


def read(doc: dict[str, Any], *, wf_id: str, name: str | None = None) -> Builder:
    nodes = {str(n["name"]): n for n in doc.get("nodes") or [] if isinstance(n, dict) and n.get("name")}
    if not nodes:
        raise ImportError_("the n8n file has no nodes")
    b = Builder("n8n", wf_id, name or doc.get("name") or "Imported n8n workflow", "")
    zone = obj(doc.get("settings")).get("timezone")
    return _N8n(b, nodes, doc.get("connections") or {}, zone if isinstance(zone, str) else "").read()


class _N8n:
    def __init__(self, b: Builder, nodes: dict[str, dict[str, Any]], connections: dict[str, Any], zone: str = ""):
        self.b, self.nodes, self.zone = b, nodes, zone
        self.inputs: dict[str, dict[str, str]] = {}  # trigger -> its mapping: input field -> template over `body`
        self.named: dict[tuple[str, Path], str] = {}  # (trigger, path of the item) -> input field
        self.ways: dict[str, Callable[[Path], steps.Ref | str | None]] = {}  # node -> how `$json.<path>` reads after it
        self.items: dict[str, Callable[[Path], Path | None]] = {}  # trigger -> `$json.<path>` in a delivery's names
        self.apps: dict[str, str] = {}  # the connectors used, with their titles
        self.blocks: dict[tuple[str, str], dict[str, Any]] = {}  # (agent, connector) -> its business app block
        self.emails: dict[str, str] = {}  # a Gmail trigger -> the step that reads its e-mail
        self.main: list[tuple[str, int, str]] = []  # (source, output index, target)
        self.ai: list[tuple[str, str, str]] = []  # (sub-node, connection type, parent)
        for src, kinds in connections.items():
            if src not in nodes or not isinstance(kinds, dict):
                continue
            for ctype, outputs in kinds.items():
                for index, targets in enumerate(outputs if isinstance(outputs, list) else []):
                    for t in targets if isinstance(targets, list) else []:
                        dst = str((t or {}).get("node") or "")
                        if dst not in nodes:
                            continue
                        if ctype == "main":
                            self.main.append((src, index, dst))
                        else:
                            self.ai.append((src, ctype, dst))
        self.sub = {s for s, _, _ in self.ai}

    def type(self, name: str) -> str:
        return str(self.nodes[name].get("type") or "")

    def params(self, name: str) -> dict[str, Any]:
        p = self.nodes[name].get("parameters")
        return p if isinstance(p, dict) else {}

    def pos(self, name: str) -> dict[str, float] | None:
        p = self.nodes[name].get("position")
        return position(p[0], p[1]) if isinstance(p, list) and len(p) == 2 else None

    def is_trigger(self, name: str) -> bool:
        t = self.type(name)
        starts = CHAT_TRIGGERS | OLD_TRIGGERS | STARTS_ELSEWHERE.keys() | {WEBHOOK}
        return t in starts or t.lower().endswith("trigger")

    # ---- expressions ----
    def text(self, value: Any, here: str) -> str:
        """An n8n parameter (`=Hello {{ $json.name }}` is an expression) as a template for the step `here`; text that
        would read as a template tag stays text."""
        if not isinstance(value, str):
            return "" if value is None else str(value).lower() if isinstance(value, bool) else str(value)
        if not value.startswith("="):
            return jinja_text(value)
        out, pos = "", 1
        for m in _EXPR.finditer(value, 1):
            out += jinja_text(value[pos : m.start()]) + self.expr(m.group(1).strip(), here)
            pos = m.end()
        return out + jinja_text(value[pos:])

    def expr(self, code: str, here: str) -> str:
        m = _AS_JSON.match(code)
        found = self.found((m.group(1) or m.group(2)).strip() if m else code, here)
        if found is not None:
            template = found.template() if isinstance(found, steps.Ref) else found
            return "{{ (" + template[2:-2].strip() + ") | tojson }}" if m and template.startswith("{{") else template
        self.b.note(f"'{here}': the expression {{{{ {code} }}}} was kept as text; rewrite it with state fields.")
        return jinja_text(f"[{code}]")

    def found(self, code: str, here: str) -> steps.Ref | str | None:
        """What an expression that is a path (`$json.body.name`, `$('Node').first().json["a b"]`) names here: a value
        of the run, or a finished template; None when it is no path, or leads nowhere."""
        m = _JSON.match(code)
        if m:
            source, way = self.previous(here), m.group(1)
        else:
            m = _NODE.match(code)
            source = next((g for g in m.groups()[:4] if g), None) if m else None
            if m is None or source not in self.nodes:
                return None
            way = m.group(5)
        path: Path = tuple(
            int(i) if i and len(i) < 6 else i or name or a or b for name, i, a, b in _WAY_STEP.findall(way or "")
        )
        return self.value(path, source) if steps.usable_path(path) else None

    def previous(self, name: str) -> str | None:
        found = [s for s, _, t in self.main if t == name]
        return found[0] if found else None

    def field(self, key: str, source: str | None) -> str:
        """`$json.<key>` as seen after `source` (the node that produced the item), as a template."""
        got = self.value((key,) if key else (), source)
        return got.template() if isinstance(got, steps.Ref) else got or ""

    def value(self, path: Path, source: str | None) -> steps.Ref | str | None:
        passed: set[str] = set()  # a loop of pass-through nodes has no producer: stop at the first repeat
        while source is not None and self.passes(source, path):
            passed.add(source)
            source = self.previous(source)  # these pass items through unchanged
            if source in passed:
                source = None
        key = path[0] if path else ""
        if key == "chatInput" or (source is not None and self.type(source) in CHAT_TRIGGERS):
            return self.b.use_chat()
        if source is not None and source in self.b.steps:
            st = self.b.steps[source]
            if st.type == "core.agent" and key in ("output", ""):
                return AGENT_REPLY
            if st.type == "core.llm" and key in ("text", "output", "response", ""):
                return steps.Ref(st.config["output"])
            if source in self.ways:
                return self.ways[source](path)
        elif source is not None and source in self.inputs:
            return self.from_trigger(source, path)
        if not key:
            return AGENT_REPLY
        if source is None or self.is_trigger(source):
            return steps.Ref(self.b.channel(str(path[-1] if isinstance(path[-1], str) else key), io="in"))
        return steps.Ref(self.b.channel(str(key)), path[1:])

    def passes(self, source: str, path: Path) -> bool:
        """Whether what is at `path` of an item comes from before `source`."""
        t = self.type(source)
        if t == BASE + "set" and path and source in self.b.steps:
            sets = [str(r.get("name")).split(".")[0] for r in self.assigned(source)]
            return path[0] not in sets and self.previous(source) is not None
        return t in IGNORED | PASSES

    def from_trigger(self, source: str, path: Path) -> steps.Ref | str | None:
        """The input field a trigger fills with what is at `path` of its item, added to its mapping when first read."""
        if (source, path) in self.named:
            return steps.Ref(self.named[source, path])
        if source in self.ways and (own := self.ways[source](path)) is not None:
            return own
        way = self.items[source](path)
        if way is None:
            return None
        root, *rest = way
        wanted = next((str(s) for s in reversed(path) if isinstance(s, str)), source)
        taken = {f for (_, p), f in self.named.items() if p != path}
        if wanted in self.b.channels and self.b.channels[wanted]["name"] in taken:
            wanted = "_".join(str(s) for s in path)
        whole = path in ((), ("body",), ("headers",))
        name = self.b.channel(wanted, io="in", type_={"type": "object"} if whole else None)
        self.named[source, path] = name
        self.inputs[source][name] = "{{ " + f"{root}{steps.steps_path(rest)}" + " }}"
        return steps.Ref(name)

    # ---- triggers ----
    def start(self, n: str) -> None:
        """A trigger node: a chat, a trigger of the workflow (made switched off), or only its input fields."""
        b, t, p = self.b, self.type(n), self.params(n)
        kind = t.rsplit(".", 1)[-1]
        if t in CHAT_TRIGGERS:
            b.use_chat()
            return
        if t in MANUAL:
            return
        if self.nodes[n].get("disabled") is True:
            b.note(f"'{n}' ({kind}) was switched off in n8n and was left out.")
            return
        if t == SCHEDULE:
            self.schedule(n, p)
            return
        if t == WEBHOOK:
            mapping = self.inputs[n] = {}
            self.items[n] = _webhook_item
            if b.trigger("webhook", {"auth": "token", "input_mapping": mapping}, n):
                b.note(f"'{n}' became a webhook trigger with an address of its own, switched off: under Publish > "
                       "Triggers press New secret address to see it, give it to the sending app, then switch it on. "
                       "The app must send POST, and gets the run's number as the answer.")  # fmt: skip
                if p.get("authentication") not in (None, "", "none"):
                    b.note(f"'{n}' checked who calls with a credential, which stayed behind; here the secret address, "
                           "or the sending app's signature, does.")  # fmt: skip
            return
        try:
            made = n8n_apps.app_trigger(kind, p) if t.startswith(BASE) else None
        except Unmapped as exc:
            b.note(f"'{n}' ({kind}) started the n8n workflow and has no trigger here: {exc}. Runs start with its input "
                   "fields.")  # fmt: skip
            return
        if made is None:
            instead = STARTS_ELSEWHERE.get(t, "use a trigger on the workflow page for webhooks and schedules")
            b.note(f"'{n}' ({kind}) started the n8n workflow; here runs start with its input fields ({instead}).")
            return
        manifest = builtin()[made.connector]
        spec = manifest.trigger(made.trigger)
        assert spec is not None
        params, missing = _checked(spec.input_schema, made.params)
        if missing:
            b.note(f"'{n}' ({kind}) started the n8n workflow and has no trigger here: the file does not say its "
                   f"{_and(missing)}. Add the {manifest.title} trigger “{spec.title}” under Publish.")  # fmt: skip
            return
        self.inputs[n] = {}
        self.items[n] = lambda path: ("body", *got) if (got := made.way(path)) else None
        if made.fixed:
            self.ways[n] = lambda path: jinja_text(made.fixed.get(str(path[0]), "")) or None if path else None
        if kind == "gmailTrigger":
            self.ways[n] = lambda path: self.read_email(n, path)
        config = {"connector": made.connector, "trigger": made.trigger, "params": params,
                  "input_mapping": self.inputs[n]}  # fmt: skip
        if b.trigger("app", config, n):
            b.note(f"'{n}' became the {manifest.title} trigger “{spec.title}”, switched off: switch it on under "
                   f"Publish > Triggers{''.join('; ' + x for x in made.notes)}.")  # fmt: skip
            self.apps[made.connector] = manifest.title

    def schedule(self, n: str, p: dict[str, Any]) -> None:
        zone = self.zone if self.zone and self.zone != "DEFAULT" else "UTC"
        for cron, note in n8n_apps.schedules(p):
            if not cron:
                self.b.note(f"'{n}' (scheduleTrigger) has no schedule here: {note}.")
            elif self.b.trigger("cron", {"schedule": cron, "timezone": zone, "input": {}}, n):
                self.b.note(f"'{n}' became a schedule ({cron}, {zone}), switched off: switch it on under Publish > "
                            f"Triggers{'; ' + note if note else ''}.")  # fmt: skip

    def read_email(self, n: str, path: Path) -> steps.Ref | None:
        """What a Gmail trigger's item has besides ids: our trigger gives the ids, so a Read an e-mail step comes
        first, when nothing else starts the workflow."""
        way = n8n_apps.mail_way(path)
        others = [x for x in self.nodes if self.is_trigger(x) and x != n and self.type(x) not in MANUAL]
        if way is None or way[0] in ("id", "thread_id", "label_ids") or others:
            return None
        if n not in self.emails:
            key = f"{n} (read)"
            while key in self.nodes or key in self.b.steps:
                key += "_"
            self.emails[n] = key
            ident = self.from_trigger(n, ("id",))
            assert isinstance(ident, steps.Ref)
            out = self.b.channel(f"{n}_email", type_={"type": "object"})
            at = self.pos(n)
            self.b.step(key, "connector.action", f"{n} read", {
                "connector": "gmail", "action": "read_email", "arguments": {"id": ident.template()},
                "identity": "auto", "output": out}, label=f"{n}: read the e-mail"[:120],
                position=at and {"x": at["x"] + 100, "y": at["y"] + 120})  # fmt: skip
            self.b.note(f"A step that reads the e-mail was added after '{n}': the Gmail trigger gives its id.")
        return steps.Ref(self.b.channel(f"{n}_email"), way)

    # ---- the workflow ----
    def read(self) -> Builder:
        b = self.b
        todo = [n for n in self.nodes if n not in self.sub and not self.is_trigger(n) and self.type(n) not in IGNORED]
        for n in self.nodes:  # triggers: a chat, a trigger of the workflow, or input fields
            if self.is_trigger(n):
                self.start(n)
        ordered = self.order(todo)
        for n in ordered:  # keys first, so expressions can name earlier steps
            self.declare(n)
        for n in ordered:
            self.fill(n)
        into: dict[str, list[tuple[str, int]]] = {}
        for src, index, dst in self.main:
            into.setdefault(dst, []).append((src, index))
        for n in ordered:
            for src, index in into.get(n, ()):
                earlier = self.through(src)
                for key in earlier:
                    route = None
                    if key in b.steps and b.steps[key].type == "core.router":
                        cases = b.steps[key].config["cases"]
                        if self.type(key) == BASE + "if":
                            route = "false" if index == 1 else "true"
                        else:
                            route = cases[index]["route"] if index < len(cases) else "fallback"
                    b.after(n, key, route)
        for n in ordered:  # an e-mail read first stands before what a manual start also led to
            if any(k in self.emails.values() for k, _ in b.steps[n].after):
                b.steps[n].after = [(k, route) for k, route in b.steps[n].after if k != "START"]
        for n in self.nodes:
            t = self.type(n)
            if t.startswith(LC + "memory"):
                b.note(f"'{n}' (chat memory) was left out: a conversation keeps its messages on its own.")
            elif parents := [d for s, c, d in self.ai if s == n and c == "ai_tool"]:
                if not any(
                    self.type(d) in AGENTS and d in b.steps for d in parents
                ):  # an agent's own tools are in its step
                    self.no_tool(n, f"'{parents[0]}', which it was plugged into, is no agent here")
            elif n in self.sub and not t.startswith(LC + "lm"):
                about, instead = _instead(t)
                b.note(f"'{n}' ({t.rsplit('.', 1)[-1]}{', ' + about if about else ''}) was plugged into an AI node; it "
                       f"has no counterpart and was left out{'; use ' + instead if instead else ''}.")  # fmt: skip
        if self.apps:
            which = "it" if len(self.apps) == 1 else "each"
            b.note(f"It uses {_and(sorted(self.apps.values()))}: an admin switches {which} on and connects it in "
                   "Settings > Connectors. No credentials came with the file.")  # fmt: skip
        starts = [x["name"] for x in b.triggers if x["kind"] == "cron"]
        fields = [c["name"] for c in b.channels.values() if c["io"] == "in"]
        if starts and fields:
            b.note(f"The schedule starts runs with no input, and steps read {_and(fields[:5])}: give the schedule "
                   "their values under Publish > Triggers.")  # fmt: skip
        if not b.outputs:
            later = {k for s in b.steps.values() for k, _ in s.after}
            for key, st in b.steps.items():
                if key not in later:
                    if st.type == "core.llm":
                        b.output(st.config["output"])
                    elif st.type == "core.agent":
                        b.output("messages")
        return b

    def order(self, todo: list[str]) -> list[str]:
        """Steps from the trigger onwards (so expressions see earlier steps first), then any others."""
        nexts: dict[str, list[str]] = {}
        for s, _, t in self.main:
            nexts.setdefault(s, []).append(t)
        seen: dict[str, None] = {}  # insertion-ordered set: linear on large files
        queue = deque(n for n in self.nodes if self.is_trigger(n))
        while queue:
            n = queue.popleft()
            if n in seen:
                continue
            seen[n] = None
            queue.extend(nexts.get(n, ()))
        wanted = set(todo)
        return [n for n in seen if n in wanted] + [n for n in todo if n not in seen]

    def through(self, src: str, seen: frozenset[str] = frozenset()) -> list[str]:
        """The step keys an item from `src` comes from: triggers are the start, ignored nodes are looked through
        (a loop of ignored nodes is looked through once)."""
        if self.is_trigger(src):
            return [self.emails.get(src, "START")]
        if src in self.b.steps:
            return [src]
        found: list[str] = []
        for s, _, t in self.main:
            if t == src and s not in seen:
                found += [k for k in self.through(s, seen | {src}) if k not in found]
        return found or ["START"]

    def declare(self, n: str) -> None:
        b, t, pos = self.b, self.type(n), self.pos(n)
        if t in AGENTS:
            b.step(n, "core.agent", n, {"system_prompt": ""}, label=n, position=pos)
        elif t in CHAINS:
            b.step(n, "core.llm", n, {"prompt": "", "output": b.channel(f"{n}_reply", io="out")}, label=n,
                   position=pos)  # fmt: skip
        elif t in (BASE + "if", BASE + "filter"):
            b.step(n, "core.router", n, {"cases": [], "default": "false"}, label=n, position=pos)
        elif t == BASE + "switch":
            b.step(n, "core.router", n, {"cases": [], "default": "fallback"}, label=n, position=pos)
        elif t == BASE + "set":
            b.step(n, "core.set", n, {"values": {}}, label=n, position=pos)
            self.ways[n] = lambda path: self.of_set(n, path)
        elif not self.acts(n):
            about, instead = _instead(t)
            what = f"the n8n node '{t.rsplit('.', 1)[-1] or t}'" + (f" ({about})" if about else "")
            b.placeholder(n, n, what, position=pos, label=n, instead=instead)

    def of_set(self, n: str, path: Path) -> steps.Ref | None:
        """A field of an Edit Fields step, or one that came to it from nowhere the importer knows."""
        if not path:
            return None
        return steps.Ref(self.b.channel(str(path[0])), path[1:])

    # ---- steps that act ----
    def acts(self, n: str) -> bool:
        """Declare an HTTP Request node or an app node as the step it becomes; False: it stays a placeholder."""
        b, t, pos = self.b, self.type(n), self.pos(n)
        plain = lambda v: v.removeprefix("=") if isinstance(v, str) else "" if v is None else str(v)  # noqa: E731
        try:
            if t == HTTP:
                got = steps.http_config(self.request(n, plain), "response", lambda _: None)
                if isinstance(got, str):
                    raise Unmapped(got)
                out = b.channel(f"{n}_result", type_={"type": "object"})
                b.step(n, "action.http", n, {**got, "output": out}, label=n, position=pos)
                whole = self.full_response(n)
                self.ways[n] = lambda path: _http_answer(out, path, whole)
                return True
            kind = t.removeprefix(BASE)
            mapped = n8n_apps.app_step(kind, self.params(n), plain, plain) if t.startswith(BASE) else None
        except Unmapped as exc:
            app = APPS.get(t.removeprefix(BASE))
            what = f"the n8n node '{t.rsplit('.', 1)[-1]}'"
            instead = f"{n8n_apps.STEP} ({app[1]})" if app else "an HTTP request step"
            b.placeholder(n, n, what, position=pos, label=n, instead=instead, why=str(exc))
            return True
        if mapped is None:
            return False
        action = builtin()[mapped.connector].action(mapped.action)
        assert action is not None
        out = b.channel(f"{n}_result", type_={"type": "object"})
        b.step(n, "connector.action", n, {"connector": mapped.connector, "action": mapped.action, "arguments": {},
               "identity": "auto", "output": out}, label=n, position=pos)  # fmt: skip
        first: Path = (("rows" if mapped.action == "read_rows" else "items"), 0) if mapped.many else ()
        loose = action.effect == "write"

        def way(path: Path) -> steps.Ref | None:
            if not path:
                return steps.Ref(out)
            got = mapped.way(path)
            return None if got is None else steps.Ref(out, (*first, *got), loose)

        self.ways[n] = way
        self.apps[mapped.connector] = builtin()[mapped.connector].title
        return True

    def fill_app(self, n: str) -> None:
        b, st = self.b, self.b.steps[n]
        here = lambda v: self.text(v, n)  # noqa: E731
        column = lambda c: self.expr(f'$json["{c}"]', n)  # noqa: E731
        mapped = n8n_apps.app_step(self.type(n).removeprefix(BASE), self.params(n), here, column)
        assert mapped is not None
        manifest = builtin()[mapped.connector]
        action = manifest.action(mapped.action)
        assert action is not None
        st.config["arguments"], missing = _checked(action.input_schema, mapped.args)
        if missing:
            b.note(f"'{n}' ({manifest.title}: {action.title}): the file does not say its {_and(missing)}; fill it in "
                   "on the step.")  # fmt: skip
        if mapped.many and any(s == n for s, _, _ in self.main):
            b.note(f"'{n}' gives a list: n8n ran the steps after it once for each item, here they read the first one. "
                   "Put them in a Repeat for each item step to do all.")  # fmt: skip
        for note in [*mapped.notes, *mapped.step_notes]:
            b.note(f"'{n}' ({manifest.title}: {action.title}): {note}.")

    def full_response(self, n: str) -> bool:
        options = obj(self.params(n).get("options"))
        return obj(obj(options.get("response")).get("response")).get("fullResponse") is True

    def request(self, n: str, text: Callable[[Any], str]) -> steps.Request:
        """An HTTP Request node (versions 3 and 4, or 1 and 2 with `requestMethod`) as a request."""
        p = self.params(n)

        def pairs(send: str, how: str, listed: str, raw: str) -> dict[str, str]:
            if p.get(send) is not True:
                return {}
            if p.get(how) == "json":
                return _flat(p.get(raw), text)
            return named(p.get(listed))

        def named(value: Any) -> dict[str, str]:
            return {text(r["name"]): text(r.get("value")) for r in rows_of(value, "parameters") if r.get("name")}

        req = steps.Request(text(p.get("method") or p.get("requestMethod") or "GET"), text(p.get("url")),
                            pairs("sendQuery", "specifyQuery", "queryParameters", "jsonQuery"),
                            pairs("sendHeaders", "specifyHeaders", "headerParameters", "jsonHeaders"))  # fmt: skip
        if p.get("sendBody") is not True:
            return req
        sends = str(p.get("contentType") or "json")
        if sends in ("multipart-form-data", "binaryData"):
            raise Unmapped("it sends a file; an HTTP request step sends fields or text")
        req.kind = {"json": "json", "form-urlencoded": "form", "raw": "text"}.get(sends, "json")
        if sends == "raw":
            req.raw = text(p.get("body"))
            if p.get("rawContentType"):
                req.headers = {**req.headers, "Content-Type": text(p.get("rawContentType"))}
        elif p.get("specifyBody") == "json":
            req.raw = text(p.get("jsonBody"))
        elif p.get("specifyBody") == "string":
            req.raw = text(p.get("body"))
        else:
            req.body = named(p.get("bodyParameters"))
        return req

    def fill_http(self, n: str) -> None:
        st, p = self.b.steps[n], self.params(n)
        got = steps.http_config(self.request(n, lambda v: self.text(v, n)), st.config["output"],
                                lambda line: self.b.note(f"'{n}': {line}"))  # fmt: skip
        if isinstance(got, str):  # an expression in its address could not be read
            self.b.note(f"'{n}': {got}; write its address on the step.")
        else:
            st.config = got
        if p.get("authentication") not in (None, "", "none"):
            self.b.note(f"'{n}' signed in with an n8n credential, which stayed behind: make a connection (Settings > "
                        "Mailboxes and webhooks) and choose it under Sign in with.")  # fmt: skip
        if obj(obj(p.get("options")).get("pagination")):
            self.b.note(f"'{n}' read page after page in n8n; here it asks once.")
        method = st.config["method"]
        self.b.note(
            f"'{n}' became an HTTP request step ({method}): a dry run or a saved test only shows what it would send."
        )

    def assigned(self, n: str) -> list[dict[str, Any]]:
        """What an Edit Fields (Set) node sets: rows of a name and a value."""
        p = self.params(n)
        rows = rows_of(p.get("assignments"), "assignments")
        for old in obj(p.get("values")).values():  # older Set nodes: values.string[...]
            rows += [r for r in old if isinstance(r, dict)] if isinstance(old, list) else []
        return [r for r in rows if r.get("name")]

    def fill(self, n: str) -> None:
        b, t, p = self.b, self.type(n), self.params(n)
        st = b.steps[n]
        if st.type == "action.http":
            self.fill_http(n)
            return
        if st.type == "connector.action":
            self.fill_app(n)
            return
        if t in AGENTS or t in CHAINS:
            st.model = self.model(n)
            options = obj(p.get("options"))
            prompt = self.text(p.get("text"), n) if p.get("promptType") == "define" or p.get("text") else ""
            if t in AGENTS:
                system = options.get("systemMessage") or (p.get("instructions") if t == LC + "openAiAssistant" else "")
                st.config["system_prompt"] = self.text(system or "", n)
                self.legacy_agent(n, t, p)
                tools = (self.tool(s, n) for s, c, d in self.ai if d == n and c == "ai_tool")
                st.tools = list(dict.fromkeys(r for r in tools if r))  # an app's tools share one block
                if prompt and prompt != b.use_chat():
                    b.note(f"Agent '{st.name}' read '{_short(prompt)}' in n8n; here it answers the chat, so start "
                           "runs with a chat message.")  # fmt: skip
                b.use_chat()
            else:
                messages = (p.get("messages") or {}).get("messageValues") if isinstance(p.get("messages"), dict) else []
                system = "\n\n".join(
                    self.text(m.get("message"), n)
                    for m in messages or []
                    if isinstance(m, dict)
                    and m.get("type", "SystemMessagePromptTemplate") == "SystemMessagePromptTemplate"
                )
                user = prompt or self.field("chatInput", self.previous(n))
                st.config["prompt"] = "\n\n".join(x for x in (system, user) if x)
        elif t in (BASE + "if", BASE + "filter"):
            rule = self.rule(p.get("conditions"), n)
            st.config["cases"] = [{"when": rule, "route": "true"}]
        elif t == BASE + "switch":
            rules = (p.get("rules") or {}).get("values") or (p.get("rules") or {}).get("rules") or []
            for i, r in enumerate(x for x in rules if isinstance(x, dict)):
                route = route_name(r.get("outputKey"), i)
                st.config["cases"].append({"when": self.rule(r.get("conditions"), n), "route": route})
            if p.get("mode") == "expression":
                b.note(f"Switch '{n}' picks its output with an expression in n8n; write its rules on the path step.")
        elif t == BASE + "set":
            values: dict[str, str] = {}
            for r in self.assigned(n):
                value = self.text(r.get("value"), n)
                if steps.names_secret(r["name"]) and steps.written_out(value):
                    b.note(f"'{n}': the value of '{str(r['name'])[:60]}' looks like a credential and stayed behind; "
                           "keep it in a connection.")  # fmt: skip
                    value = ""
                values[b.channel(str(r["name"]))] = value
            if not values:
                values[b.channel(f"{n}_result")] = ""
                b.note(f"Edit Fields '{n}' set no fields that could be imported.")
            st.config["values"] = values

    def model(self, n: str) -> str:
        for s, c, d in self.ai:
            if d == n and c == "ai_languageModel":
                kind = self.type(s).removeprefix(LC)
                p = self.params(s)
                raw = p.get("model") or p.get("modelName") or ""
                name = raw.get("value") if isinstance(raw, dict) else raw
                options = obj(p.get("options"))
                return self.b.model(model_id(MODELS.get(kind, kind), name, self.b),
                                    temperature=options.get("temperature"), max_tokens=options.get("maxTokens"),
                                    base_url=options.get("baseURL") or p.get("baseUrl"))  # fmt: skip
        self.b.note(f"'{n}' had no chat model plugged in; it uses a default model.")
        return self.b.model(model_id("openai", None, self.b))

    def tool(self, s: str, agent: str) -> str | None:
        t, p = self.type(s), self.params(s)
        if _app_of(t):
            return self.app_tool(s, agent)
        if t in HTTP_TOOLS:
            about = str(p.get("toolDescription") or p.get("description") or "")
            found = self.b.http_tool(
                s, str(p.get("url") or ""), method=str(p.get("method") or "GET"), description=about
            )
            if found:
                return found
        self.no_tool(s, "", agent)
        return None

    def app_tool(self, s: str, agent: str) -> str | None:
        """An app node plugged into an agent: its actions on the agent's business app block for that app."""
        p, b, name = self.params(s), self.b, self.b.steps[agent].name
        kind = _app_of(self.type(s))
        if self.nodes[s].get("disabled") is True:
            b.note(f"Tool '{s}' ({kind}Tool) was switched off in n8n and was left out.")
            return None
        try:
            made = n8n_apps.app_tool(kind, p)
        except Unmapped as exc:
            self.no_tool(s, str(exc), agent)
            return None
        if made is None:
            self.no_tool(s, "", agent)
            return None
        manifest = builtin()[made.connector]
        if (agent, made.connector) not in self.blocks:
            self.blocks[agent, made.connector] = b.app_block(made.connector)
        block = self.blocks[agent, made.connector]
        listed = block["config"]["actions"]
        listed += [a for a in made.actions if a not in listed]
        self.apps[made.connector] = manifest.title
        actions = [a for a in manifest.actions if a.name in made.actions]
        asks = "; a person approves it first" if any(a.effect == "write" for a in actions) else ""
        line = (f"Tool '{s}' ({kind}Tool) became {_and([f'“{a.title}”' for a in actions])} of the {manifest.title} "
                f"block '{block['name']}', plugged into agent '{name}'{asks}.")  # fmt: skip
        said = {**made.settings}
        if p.get("descriptionType") == "manual" and isinstance(p.get("toolDescription"), str):
            said["when to use it"] = p["toolDescription"].removeprefix("=")
        if said:  # scrubbed before it is cut: half a key is not recognisable as one
            shown = "; ".join(f"{k.replace('_', ' ')}: {_short(steps.scrub(v))}" for k, v in said.items() if v)
            line += f" n8n had set this, which the agent now decides, so write it in its instructions: {shown}."
        if made.lost:
            line += " What else n8n had set for it did not come along: write that in the agent's instructions."
        b.note(line + "".join(f" Also, {x}." for x in made.notes))
        return block["id"]

    def no_tool(self, s: str, why: str, agent: str = "") -> None:
        """Say that a tool was not imported, why when it is known, and what to add in its place."""
        t = self.type(s)
        about, instead = _instead(t)
        kind = _app_of(t)
        if kind in APPS:
            app = builtin()[APPS[kind][0]].title
            instead = f"a Business app block for {app}, with the actions the agent may take ticked"
        elif kind:
            why = why or "AgentCanvas has no connector for it"
            instead = "an App connector (MCP) or a Web API tool block"
        todo = f"use {instead}" if instead else "add a tool block for it on the canvas"
        if kind:
            todo += f", plugged into {f'agent {self.b.steps[agent].name!r}' if agent else 'an agent'}"
        self.b.note(f"Tool '{s}' ({t.rsplit('.', 1)[-1]}{', ' + about if about else ''}) was not imported"
                    f"{': ' + why if why else ''}; {todo}.")  # fmt: skip

    def legacy_agent(self, n: str, t: str, p: dict[str, Any]) -> None:
        """Say what an agent n8n 3.0 no longer has (an OpenAI Assistant, an AI Agent v1 mode) became here."""
        name = self.b.steps[n].name
        if t == LC + "openAiAssistant":
            self.b.note(f"Agent '{name}' was an n8n OpenAI Assistant (removed in n8n 3.0); it imports as an agent "
                        "with the assistant's instructions only when the file has them: check its system prompt, "
                        "model and tools.")  # fmt: skip
            return
        mode = p.get("agent")
        if mode == "sqlAgent":
            self.b.note(f"Agent '{name}' was an n8n SQL Agent (removed in n8n 3.0); it imports without its database: "
                        "give it a database tool (an app connector (MCP) for Postgres or MySQL).")  # fmt: skip
        elif isinstance(mode, str) and mode in AGENT_MODES:
            self.b.note(f"Agent '{name}' used the n8n {AGENT_MODES[mode]} mode (removed in n8n 3.0); it imports as a "
                        "tool-calling agent, like n8n 3.0's Tools Agent.")  # fmt: skip

    def rule(self, conditions: Any, here: str) -> str:
        """An If / Switch / Filter condition list (v2: conditions.conditions[], v1: conditions.string[]) as CEL."""
        rules: list[str] = []
        combinator = "&&"
        if isinstance(conditions, dict) and isinstance(conditions.get("conditions"), list):
            combinator = "||" if conditions.get("combinator") == "or" else "&&"
            for c in conditions["conditions"]:
                if isinstance(c, dict):
                    op = (c.get("operator") or {}).get("operation") if isinstance(c.get("operator"), dict) else None
                    rules.append(self.one(c.get("leftValue"), op, c.get("rightValue"), here))
        elif isinstance(conditions, dict):  # v1
            for rows in conditions.values():
                for c in rows if isinstance(rows, list) else []:
                    if isinstance(c, dict):
                        rules.append(self.one(c.get("value1"), c.get("operation") or "equal", c.get("value2"), here))
        if not rules:
            self.b.note(f"'{here}' had no conditions that could be imported; write its rule on the path step.")
            return "false"
        return f" {combinator} ".join(f"({r})" if len(rules) > 1 else r for r in rules)

    def one(self, left: Any, op: Any, right: Any, here: str) -> str:
        shown = self.text(left, here).strip()
        code = _EXPR.fullmatch(left[1:].strip()) if isinstance(left, str) and left.startswith("=") else None
        got = self.found(code.group(1).strip(), here) if code else None
        field, guard = None, ""
        if isinstance(got, steps.Ref):
            field, guard = got.rule()
        elif got == CHAT_INPUT:
            field = "state.messages[size(state.messages) - 1].content"
        value = self.text(right, here) if isinstance(right, str) else right
        rule = compare(field, str(op or "equals"), "" if value is None else value) if field else None
        if rule is None:
            self.b.note(f"'{here}': the condition '{shown} {op} {value}' could not be imported; write it on the path "
                        "step.")  # fmt: skip
            return "false"
        return guard + rule


def _webhook_item(path: Path) -> Path | None:
    """`$json.body.name` and `$json.headers["x-event"]` in a delivery's own names; a delivery's address parameters do
    not come along. A bare `$json.name` (webhook nodes before version 2) is the body's."""
    if not path:
        return ("body",)
    if path[0] in ("query", "params"):
        return None
    if path[0] == "headers":
        return ("headers", *(str(s).lower() for s in path[1:]))
    return path if path[0] == "body" else ("body", *path)


def _http_answer(out: str, path: Path, whole: bool) -> steps.Ref | None:
    """`$json.<path>` after an HTTP Request node: the answer's body, or (Include Response Headers and Status) body and
    statusCode."""
    guard = f'state.{out}.status == "sent"'
    if whole:
        if path[:1] == ("statusCode",):
            return steps.Ref(out, ("status_code",), True, guard)
        if path and path[0] != "body":
            return None
        path = path[1:]
    return steps.Ref(out, ("body", *path), True, guard)


def _flat(raw: Any, text: Callable[[Any], str]) -> dict[str, str]:
    """Headers or parameters written as one JSON object, when it is one with plain values."""
    try:
        got = json.loads(raw.removeprefix("=")) if isinstance(raw, str) and raw.strip() else raw
    except ValueError:
        raise Unmapped("its headers or parameters are JSON that an expression builds") from None
    lead = "=" if isinstance(raw, str) and raw.startswith("=") else ""
    return {str(k): text(lead + v if isinstance(v, str) else v) for k, v in obj(got).items()}


def _checked(schema: dict[str, Any], args: dict[str, str]) -> tuple[dict[str, str], list[str]]:
    """The fields a step or trigger can use (empty ones and written-out ones that are no such value left out), and the
    required ones that are missing."""
    props = schema.get("properties") or {}
    kept = {}
    for key, value in args.items():
        pattern = obj(props.get(key)).get("pattern")
        if value.strip() and not (pattern and "{{" not in value and not schema_check.fits(pattern, value)):
            kept[key] = value
    return kept, [k for k in schema.get("required") or [] if k not in kept]


def _and(names: list[str]) -> str:
    names = [n.replace("_", " ") for n in names]
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _app_of(t: str) -> str:
    """The app node an n8n tool node was made of (`n8n-nodes-base.slackTool`: `slack`); "" for any other node."""
    if not t.startswith(BASE) or not t.endswith("Tool") or t in HTTP_TOOLS:
        return ""
    return t.removeprefix(BASE).removesuffix("Tool")


def _instead(t: str) -> tuple[str | None, str | None]:
    """(what an n8n node was, what to use here instead), for the nodes that have no counterpart; Nones otherwise."""
    if t in INSTEAD:
        return INSTEAD[t]
    kind = t.removeprefix(LC)
    if kind.startswith("vectorStore") and kind != t:  # one node per store since n8n 3.0; Insert/Load ones removed
        store = kind.removeprefix("vectorStore")
        removed = store.endswith(("Insert", "Load")) or store.startswith("Zep")
        return f"{store} vector store{', removed in n8n 3.0' if removed else ''}", KNOWLEDGE
    return None, None


def _short(text: str) -> str:
    return text if len(text) <= 60 else text[:57] + "..."
