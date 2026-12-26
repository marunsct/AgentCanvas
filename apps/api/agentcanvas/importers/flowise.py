"""Flowise flows (the JSON Flowise's Export Chatflow / Export Agentflow downloads) as workflows (S31).

Flowise has two kinds of flow. A chatflow is a LangChain graph: a chain or agent at the end (LLM Chain, Conversation
Chain, Tool Agent...) with a chat model, a prompt and tools plugged into it. Each chain or agent becomes a step, the
chat model its model block, the prompt its instructions (`{question}` reads the chat) and request tools HTTP tool
blocks. An agentflow (Agentflow v2) is already a sequence of steps: LLM, Agent, Condition, Human Input and Direct
Reply map onto AI steps, agents, paths, approvals and Set values, HTTP onto an HTTP request step, and a Gmail tool that
sends or drafts onto that step of the Gmail connector; anything else becomes a placeholder. A flow that a schedule or a
webhook started gets that trigger, switched off.
"""

from __future__ import annotations

import json
import re
from typing import Any

from agentcanvas.importers import (
    AGENT_REPLY,
    CHAT_INPUT,
    Builder,
    ImportError_,
    Text,
    brace_template,
    compare,
    model_id,
    number,
    obj,
    position,
    route_name,
    steps,
)
from agentcanvas.importers.n8n_apps import APPS, STEP

CHAT_MODELS = {
    "chatOpenAI": "openai", "chatOpenAICustom": "openai_compatible", "azureChatOpenAI": "azure",
    "chatAnthropic": "anthropic", "chatGoogleGenerativeAI": "google", "chatOllama": "ollama",
    "chatMistralAI": "mistral", "groqChat": "groq", "chatGroq": "groq", "chatDeepseek": "deepseek",
    "chatXAI": "xai", "chatLocalAI": "openai_compatible", "chatOpenRouter": "openai_compatible",
}  # fmt: skip
LLM_CHAINS = {"llmChain", "conversationChain"}
AGENTS = {"toolAgent", "conversationalAgent", "openAIFunctionAgent", "openAIToolAgent", "reactAgentChat",
          "mrklAgentChat", "anthropicAgent"}  # fmt: skip
PROMPTS = {"promptTemplate", "chatPromptTemplate", "fewShotPromptTemplate"}
REQUEST_TOOLS = {"requestsGet": "GET", "requestsPost": "POST"}
MEMORY = {"bufferMemory", "bufferWindowMemory", "conversationSummaryMemory", "redisBackedChatMemory",
          "zepMemory", "motorheadMemory", "upstashRedisBackedChatMemory", "agentMemory"}  # fmt: skip
_REF = re.compile(r"^\{\{\s*([A-Za-z0-9_\-]+)\.data\.instance\s*\}\}$")


def read(doc: dict[str, Any], *, wf_id: str, name: str | None = None) -> Builder:
    nodes = [n for n in doc.get("nodes") or [] if isinstance(n, dict) and isinstance(n.get("data"), dict)]
    if not nodes:
        raise ImportError_("the Flowise file has no nodes")
    title = name or doc.get("name") or "Imported Flowise flow"
    b = Builder("flowise", wf_id, title, str(doc.get("description") or ""))
    if any(str(n["data"].get("name", "")).endswith("Agentflow") for n in nodes):
        _agentflow(b, nodes, [e for e in doc.get("edges") or [] if isinstance(e, dict)])
    else:
        _chatflow(b, nodes, [e for e in doc.get("edges") or [] if isinstance(e, dict)])
    return b


def _inputs(n: dict[str, Any]) -> dict[str, Any]:
    found = n["data"].get("inputs")
    return found if isinstance(found, dict) else {}


def _label(n: dict[str, Any]) -> str:
    return str(n["data"].get("label") or n["data"].get("name") or n.get("id") or "step")


def _pos(n: dict[str, Any]) -> dict[str, float] | None:
    p = n.get("position") or {}
    return position(p.get("x"), p.get("y"))


# ------------------------------------------------------------------ chatflows ----
def _chatflow(b: Builder, nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> None:
    by_id = {str(n["id"]): n for n in nodes if n.get("id")}

    def ref(value: Any) -> dict[str, Any] | None:
        m = _REF.match(str(value or "").strip())
        return by_id.get(m.group(1)) if m else None

    def refs(value: Any) -> list[dict[str, Any]]:
        values = value if isinstance(value, list) else [value]
        return [n for n in (ref(v) for v in values) if n is not None]

    def model_of(n: dict[str, Any]) -> str | None:
        for key in ("model", "llm", "languageModel"):
            found = ref(_inputs(n).get(key))
            if found is not None:
                return _chat_model(b, found)
        return None

    steps = [n for n in nodes if n["data"].get("name") in LLM_CHAINS | AGENTS]
    if not steps:
        kinds = sorted({str(n["data"].get("name")) for n in nodes})
        raise ImportError_(f"the Flowise chatflow has no chain or agent AgentCanvas can import (found {kinds})")
    chat = b.use_chat()
    for n in steps:
        kind, label, inputs = n["data"]["name"], _label(n), _inputs(n)
        model = model_of(n)
        if model is None:
            model = b.model(model_id("openai", None, b))
            b.note(f"'{label}' had no chat model plugged in; it uses a default model.")
        if kind in AGENTS:
            tools = []
            for t in refs(inputs.get("tools")):
                tool = _chat_tool(b, t)
                if tool:
                    tools.append(tool)
            system = str(inputs.get("systemMessage") or inputs.get("systemMessagePrompt") or "")
            b.step(str(n["id"]), "core.agent", label, {"system_prompt": system}, label=label, model=model,
                   tools=tools, position=_pos(n))  # fmt: skip
            b.output("messages")
            continue
        prompt_node = ref(inputs.get("prompt"))
        if prompt_node is not None:
            prompt = _prompt(b, prompt_node, chat)
        elif kind == "conversationChain":
            system = str(inputs.get("systemMessagePrompt") or "").strip()
            prompt = "\n\n".join(p for p in (system, chat) if p)
        else:
            prompt = chat
        out = b.channel(f"{label}_reply", io="out")
        b.step(str(n["id"]), "core.llm", label, {"prompt": prompt, "output": out}, label=label, model=model,
               position=_pos(n))  # fmt: skip
    for e in edges:  # a chain whose input is another chain's answer runs after it
        src, dst = str(e.get("source")), str(e.get("target"))
        if src in b.steps and dst in b.steps:
            b.after(dst, src)
    for key, st in b.steps.items():  # the last steps answer the chat
        if not any(k == key for s in b.steps.values() for k, _ in s.after) and st.type == "core.llm":
            b.output(st.config["output"])
    for n in nodes:
        kind = str(n["data"].get("name"))
        if kind in MEMORY:
            b.note(f"'{_label(n)}' (chat memory) was left out: a conversation keeps its messages on its own.")
        elif kind not in CHAT_MODELS | REQUEST_TOOLS and kind not in PROMPTS | LLM_CHAINS | AGENTS:
            if any(n is t for s in steps for t in refs(_inputs(s).get("tools"))):
                continue  # a tool: already in the report
            used = any(n is t for s in steps for v in _inputs(s).values() for t in refs(v))
            what = "plugged into a step" if used else "not connected to a step"
            b.note(f"'{_label(n)}' ({kind}, {what}) has no counterpart in AgentCanvas and was left out.")


def _chat_model(b: Builder, n: dict[str, Any]) -> str:
    kind, inputs = str(n["data"].get("name")), _inputs(n)
    provider = CHAT_MODELS.get(kind)
    if provider is None:
        b.note(f"The chat model '{_label(n)}' ({kind}) became an OpenAI-compatible model; check it.")
        provider = "openai_compatible"
    name = inputs.get("modelName") or inputs.get("model") or inputs.get("customModelName")
    base = inputs.get("basePath") or inputs.get("baseUrl") or inputs.get("baseURL")
    return b.model(model_id(provider, name, b), temperature=_number(inputs.get("temperature")),
                   max_tokens=_int(inputs.get("maxTokens")), base_url=str(base) if base else None)  # fmt: skip


def _chat_tool(b: Builder, n: dict[str, Any]) -> str | None:
    kind, inputs, label = str(n["data"].get("name")), _inputs(n), _label(n)
    if kind in REQUEST_TOOLS:
        found = b.http_tool(label, str(inputs.get("url") or ""), method=REQUEST_TOOLS[kind],
                            description=str(inputs.get("description") or ""))  # fmt: skip
        if found:
            return found
    b.note(f"Tool '{label}' ({kind}) was not imported; add a tool block for it on the canvas.")
    return None


def _prompt(b: Builder, n: dict[str, Any], chat: str) -> str:
    inputs = _inputs(n)
    values = inputs.get("promptValues")
    if isinstance(values, str):
        try:
            values = json.loads(values) if values.strip() else {}
        except ValueError:
            values = {}
    values = values if isinstance(values, dict) else {}

    def var(name: str) -> str | None:
        given = str(values.get(name) or "").strip()
        if name in ("question", "input") and not given:
            return chat
        if given in ("{{question}}", "{{ question }}", "{{chat_history}}"):
            return chat
        m = _REF.match(given)
        if m and m.group(1) in b.steps and b.steps[m.group(1)].type == "core.llm":
            return "{{ state." + b.steps[m.group(1)].config["output"] + " }}"
        if given and "{{" not in given:
            return Text(given)
        return "{{ state." + b.channel(name, io="in") + " }}"

    if str(n["data"].get("name")) == "chatPromptTemplate":
        parts = [str(inputs.get("systemMessagePrompt") or ""), str(inputs.get("humanMessagePrompt") or "")]
        text = "\n\n".join(p for p in parts if p.strip())
    else:
        text = str(inputs.get("template") or "")
    return brace_template(text, var, b) or chat


def _number(v: Any) -> float | None:
    return number(v) if v not in (None, "") else None


def _int(v: Any) -> int | None:
    try:
        return int(v) if v not in (None, "") else None
    except (TypeError, ValueError, OverflowError):  # int(inf) overflows
        return None


# ------------------------------------------------------------------ agentflows (v2) ----
_V2_VAR = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")


def _agentflow(b: Builder, nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> None:
    by_id = {str(n["id"]): n for n in nodes if n.get("id") and n.get("type") != "stickyNote"}

    webhook: dict[str, str] = {}  # the webhook trigger's mapping: input field -> template over the delivery

    def found(v: str) -> steps.Ref | str | None:
        """What `{{ v }}` names: a value of the run, a finished template, or None."""
        if v in ("question", "$flow.input"):
            return b.use_chat()
        if v.startswith("$flow.state."):
            return steps.Ref(b.channel(v.removeprefix("$flow.state.")))
        if v.startswith("$form."):
            return steps.Ref(b.channel(v.removeprefix("$form."), io="in"))
        if v.startswith(("$webhook.body.", "$webhook.headers.")):
            _, root, *path = v.split(".")
            if not steps.usable_path(path) or not all(path):
                return None
            path = [p.lower() for p in path] if root == "headers" else path
            name = b.channel(path[-1], io="in")
            webhook.setdefault(name, "{{ " + root + steps.steps_path(path) + " }}")
            return steps.Ref(name)
        node, _, way = v.partition(".output.")
        st = b.steps.get(node)
        if st is None:
            return None
        if st.type != "action.http":
            return _answer(b, node) if way in ("", "content") else None
        path = [int(p) if p.isdigit() and len(p) < 6 else p for p in way.split(".")] if way else ["http", "data"]
        if path[:2] != ["http", "data"] or not steps.usable_path(path):
            return None
        out = st.config["output"]
        return steps.Ref(out, ("body", *path[2:]), True, f'state.{out}.status == "sent"')

    def text(value: Any) -> str:
        """An agentflow text (`{{ question }}`, `{{ $flow.state.x }}`, `{{ llmAgentflow_0 }}`) as a template."""

        def sub(m: re.Match[str]) -> str:
            v = m.group(1).strip()
            got = found(v)
            if got is not None:
                return got.template() if isinstance(got, steps.Ref) else got
            if v.startswith(("$vars.", "$flow.", "$webhook.")):
                b.note(f"The variable '{v}' has no counterpart in AgentCanvas; it was left as text.")
            return v

        return _V2_VAR.sub(sub, _plain(value))

    order = [n for n in nodes if str(n.get("id")) in by_id and n["data"].get("name") != "stickyNoteAgentflow"]
    for n in order:  # keys and outputs first: later texts refer to earlier steps by id
        nid, kind, label = str(n["id"]), str(n["data"].get("name")), _label(n)
        inputs = _inputs(n)
        if kind == "startAgentflow":
            started = inputs.get("startInputType")
            if started == "webhookTrigger":
                if b.trigger("webhook", {"auth": "token", "input_mapping": webhook}, label):
                    b.note("The webhook that started the flow became a webhook trigger with an address of its own, "
                           "switched off: under Publish > Triggers press New secret address to see it, give it to the "
                           "sending app, then switch it on.")  # fmt: skip
            elif started == "scheduleInput":
                _schedule(b, inputs, label)
            if started == "formInput":
                for f in inputs.get("formInputTypes") or []:
                    if isinstance(f, dict) and f.get("name"):
                        b.channel(str(f["name"]), io="in")
            elif started != "webhookTrigger":
                b.use_chat()
            for s in inputs.get("startState") or []:
                if isinstance(s, dict) and s.get("key"):
                    b.channel(str(s["key"]))
            continue
        if kind == "llmAgentflow":
            b.step(nid, "core.llm", label, {"prompt": "", "output": b.channel(f"{label}_reply", io="out")},
                   label=label, position=_pos(n))  # fmt: skip
        elif kind == "agentAgentflow":
            b.step(nid, "core.agent", label, {"system_prompt": ""}, label=label, position=_pos(n))
        elif kind == "conditionAgentflow":
            b.step(nid, "core.router", label, {"cases": [], "default": "else"}, label=label, position=_pos(n))
        elif kind == "humanInputAgentflow":
            out = b.channel(f"{label}_approved", io="out", type_={"type": "boolean"})
            b.step(nid, "core.approval", label, {"show": "", "output": out}, label=label, position=_pos(n))
            p = _pos(n)
            b.step(f"{nid}__check", "core.router", f"{label}_answer", {
                "cases": [{"when": f"state.{out} == true", "route": "proceed"}], "default": "reject"},
                label=f"{label}: approved?", position=p and {"x": p["x"] + 200, "y": p["y"]})  # fmt: skip
            b.after(f"{nid}__check", nid)
        elif kind == "directReplyAgentflow":
            out = b.channel(f"{label}_message", io="out")
            b.step(nid, "core.set", label, {"values": {out: ""}}, label=label, position=_pos(n))
            b.output(out)
        elif not _acts(b, nid, kind, label, inputs, _pos(n)):
            tool = str(inputs.get("toolAgentflowSelectedTool") or "") if kind == "toolAgentflow" else ""
            app = APPS.get(tool)
            what = f"the Flowise node '{kind}'" + (f" (the tool '{tool[:60]}')" if tool else "")
            b.placeholder(nid, label, what, position=_pos(n), label=label,
                          instead=f"{STEP} ({app[1]})" if app else None)  # fmt: skip
    for n in order:
        nid, kind, label, inputs = str(n["id"]), str(n["data"].get("name")), _label(n), _inputs(n)
        st = b.steps.get(nid)
        if st is None:
            continue
        if st.type == "action.http":
            got = steps.http_config(_request(inputs, text), st.config["output"],
                                    lambda line, label=label: b.note(f"'{label}': {line}"))  # fmt: skip
            if isinstance(got, str):
                b.note(f"'{label}': {got}; write its address on the step.")
            else:
                st.config = got
            if inputs.get("credential") or n["data"].get("credential"):
                b.note(f"'{label}' signed in with a Flowise credential, which stayed behind: make a connection "
                       "(Settings > Mailboxes and webhooks) and choose it under Sign in with.")  # fmt: skip
            b.note(f"'{label}' became an HTTP request step: a dry run or a saved test only shows what it would send.")
        elif st.type == "connector.action":
            st.config["arguments"] = _mail(inputs, text)
            b.note(f"'{label}' uses Gmail: an admin switches it on and connects it in Settings > Connectors.")
        elif kind in ("llmAgentflow", "agentAgentflow"):
            prefix = "llm" if kind == "llmAgentflow" else "agent"
            conf = obj(inputs.get(f"{prefix}ModelConfig"))
            provider = CHAT_MODELS.get(str(inputs.get(f"{prefix}Model") or "chatOpenAI"), "openai_compatible")
            st.model = b.model(model_id(provider, conf.get("modelName") or conf.get("model"), b),
                               temperature=_number(conf.get("temperature")))  # fmt: skip
            msgs = [m for m in inputs.get(f"{prefix}Messages") or [] if isinstance(m, dict)]
            system = "\n\n".join(text(m.get("content")) for m in msgs if m.get("role") == "system")
            user = "\n\n".join(text(m.get("content")) for m in msgs if m.get("role") != "system")
            if kind == "llmAgentflow":
                user = user or text(inputs.get("llmUserMessage")) or b.use_chat()
                st.config["prompt"] = "\n\n".join(p for p in (system, user) if p)
                if _plain(inputs.get("llmUpdateState")):
                    b.note(f"'{label}' updates the flow state in Flowise; here its answer is in "
                           f"'{st.config['output']}'.")  # fmt: skip
            else:
                st.config["system_prompt"] = system
                b.use_chat()
                b.output("messages")
                for t in inputs.get("agentTools") or []:
                    tool = t.get("agentSelectedTool") if isinstance(t, dict) else None
                    b.note(f"Agent '{label}': the tool '{tool}' was not imported; add a tool block for it.")
        elif kind == "conditionAgentflow":
            cond = inputs.get("conditions")
            rows = cond if isinstance(cond, list) else []
            for i, c in enumerate(r for r in rows if isinstance(r, dict)):
                left = text(c.get("value1"))
                one = _V2_VAR.fullmatch(_plain(c.get("value1")))
                got = found(one.group(1).strip()) if one else None
                field, guard = got.rule() if isinstance(got, steps.Ref) else (_state_field(left), "")
                rule = compare(field or "", str(c.get("operation") or "equal"), _plain(c.get("value2")))
                rule = rule and guard + rule
                if field is None or rule is None:
                    b.note(f"Condition '{label}', branch {i}: '{left} {c.get('operation')}' could not be imported; "
                           "write its rule on the path step.")  # fmt: skip
                    rule = "false"
                st.config["cases"].append({"when": rule, "route": route_name(None, i)})
        elif kind == "humanInputAgentflow":
            shows = [s for s in b.steps.values() if s.type == "core.llm"]
            st.config["show"] = shows[-1].config["output"] if shows else (b.outputs or ["messages"])[0]
        elif kind == "directReplyAgentflow":
            out = next(iter(st.config["values"]))
            st.config["values"][out] = text(inputs.get("directReplyMessage")) or AGENT_REPLY
    for e in edges:
        src, dst = str(e.get("source")), str(e.get("target"))
        if dst not in b.steps:
            continue
        if src not in b.steps:
            b.after(dst, "START")
            continue
        kind, route = by_id[src]["data"].get("name"), None
        handle = str(e.get("sourceHandle") or "")
        index = handle.rsplit("-", 1)[-1] if "-output-" in handle else ""
        if kind == "conditionAgentflow":
            cases = b.steps[src].config["cases"]
            route = cases[int(index)]["route"] if index.isdigit() and int(index) < len(cases) else "else"
        elif kind == "humanInputAgentflow":  # Flowise: output 0 proceeds, output 1 rejects
            src, route = f"{src}__check", "reject" if index == "1" else "proceed"
        b.after(dst, src, route)
    for st in b.steps.values():
        if st.type == "core.llm" and not any(k == st.key for s in b.steps.values() for k, _ in s.after):
            b.output(st.config["output"])
    if b.chat:
        for st in b.steps.values():
            if st.type == "core.llm" and not st.config["prompt"]:
                st.config["prompt"] = CHAT_INPUT


def _answer(b: Builder, key: str) -> str:
    st = b.steps[key]
    if st.type == "core.llm":
        return "{{ state." + st.config["output"] + " }}"
    if st.type == "core.set":
        return "{{ state." + next(iter(st.config["values"])) + " }}"
    if st.type == "connector.action":
        return "{{ state." + st.config["output"] + " }}"
    return AGENT_REPLY


def _state_field(text: str) -> str | None:
    t = text.strip()
    if t.startswith("{{ state.") and t.endswith(" }}") and t.count("{{") == 1:
        found = t[len("{{ state.") : -3].strip()
        return None if found.startswith("messages[") else f"state.{found}"
    return None


def _acts(b: Builder, nid: str, kind: str, label: str, inputs: dict[str, Any], pos: Any) -> bool:
    """Declare an HTTP node, or a Tool node whose tool is Gmail's Send or Create draft, as the step it becomes."""
    if kind == "httpAgentflow":
        got = steps.http_config(_request(inputs, _plain), "response", lambda _: None)
        out = b.channel(f"{label}_result", type_={"type": "object"})
        if isinstance(got, str):
            b.placeholder(nid, label, "the Flowise node 'httpAgentflow'", position=pos, label=label,
                          instead="an HTTP request step", why=got)  # fmt: skip
        else:
            b.step(nid, "action.http", label, {**got, "output": out}, label=label, position=pos)
        return True
    if kind != "toolAgentflow" or inputs.get("toolAgentflowSelectedTool") != "gmail":
        return False
    conf = obj(inputs.get("toolAgentflowSelectedToolConfig"))
    chosen = {(k, a) for k in ("messageActions", "draftActions") for a in _names(conf.get(k))}
    action = {("messageActions", "sendMessage"): "send_email", ("draftActions", "createDraft"): "create_draft"}
    if len(chosen) != 1 or not chosen <= action.keys() or not _mail(inputs, _plain).get("to"):
        return False
    b.step(nid, "connector.action", label, {
        "connector": "gmail", "action": action[chosen.pop()], "arguments": {}, "identity": "auto",
        "output": b.channel(f"{label}_result", type_={"type": "object"})}, label=label, position=pos)  # fmt: skip
    return True


def _names(value: Any) -> list[str]:
    """A multi-select of Flowise: a list, or one written as JSON."""
    if isinstance(value, str) and value.startswith("["):
        try:
            value = json.loads(value)
        except ValueError:
            return []
    return [str(v) for v in value] if isinstance(value, list) else [value] if isinstance(value, str) and value else []


def _mail(inputs: dict[str, Any], text: Any) -> dict[str, str]:
    """A Gmail tool's arguments, typed on the node or in its settings, as Send an e-mail takes them."""
    conf = obj(inputs.get("toolAgentflowSelectedToolConfig"))
    draft = bool(_names(conf.get("draftActions")))
    given = {
        k: conf.get(("draft" if draft else "message") + k.capitalize()) for k in ("to", "cc", "bcc", "subject", "body")
    }
    for r in inputs.get("toolInputArgs") or [] if isinstance(inputs.get("toolInputArgs"), list) else []:
        if isinstance(r, dict) and r.get("inputArgName") in given:
            given[r["inputArgName"]] = r.get("inputArgValue")
    out = {k: steps.json_list(steps.split_list(text(given[k]))) for k in ("to", "cc", "bcc") if text(given[k])}
    return {**out, "subject": text(given["subject"]) or "(no subject)", "text": text(given["body"]) or " "}


def _request(inputs: dict[str, Any], text: Any) -> steps.Request:
    def pairs(value: Any) -> dict[str, str]:
        rows = [r for r in value if isinstance(r, dict)] if isinstance(value, list) else []
        return {text(r["key"]): text(r.get("value")) for r in rows if r.get("key")}

    req = steps.Request(str(inputs.get("method") or "GET"), text(inputs.get("url")),
                        pairs(inputs.get("queryParams")), pairs(inputs.get("headers")))  # fmt: skip
    body, kind = inputs.get("body"), inputs.get("bodyType")
    if not body:
        return req
    req.kind = {"json": "json", "raw": "text"}.get(str(kind), "form")
    if isinstance(body, list):
        req.body = pairs(body)
    elif isinstance(body, dict):
        req.raw = text(json.dumps(body, ensure_ascii=False))
    elif kind in ("json", "raw"):
        req.raw = text(body)
    return req


_DAYS = {"sun": 0, "mon": 1, "tue": 2, "wed": 3, "thu": 4, "fri": 5, "sat": 6}


def _schedule(b: Builder, inputs: dict[str, Any], label: str) -> None:
    """The Start node's schedule as a cron trigger, whose input is the text the flow started with."""
    zone = str(inputs.get("scheduleTimezone") or "UTC")
    cron = _cron(inputs)
    if not cron:
        b.note("The schedule that started the flow could not be read; add one under Publish > Triggers.")
        return
    said = _plain(inputs.get("scheduleDefaultInput"))
    given = {"messages": [{"role": "user", "content": said}]} if said else {}
    if b.trigger("cron", {"schedule": cron, "timezone": zone, "input": given}, label):
        b.note(f"The schedule that started the flow ({cron}, {zone}) came along, switched off: switch it on under "
               f"Publish > Triggers{'; its end date did not' if inputs.get('scheduleEndDate') else ''}.")  # fmt: skip


def _cron(inputs: dict[str, Any]) -> str:
    if inputs.get("scheduleType") == "cronExpression":
        cron = str(inputs.get("scheduleCronExpression") or "").split()
        return " ".join(cron) if len(cron) == 5 else ""
    often = inputs.get("scheduleFrequency")
    if often == "hourly":
        minute = str(inputs.get("scheduleOnMinute") or 0)
        return f"{minute} * * * *" if re.fullmatch(r"[0-5]?\d", minute) else ""
    at = re.search(r"\b([01]?\d|2[0-3]):([0-5]\d)", str(inputs.get("scheduleOnTime") or ""))
    if at is None:
        return ""
    when = f"{int(at.group(2))} {int(at.group(1))}"
    if often == "daily":
        return f"{when} * * *"
    key = "scheduleOnDayOfWeek" if often == "weekly" else "scheduleOnDayOfMonth"
    value = inputs.get(key)
    picked = [p.strip().lower() for v in (value if isinstance(value, list) else [value]) for p in str(v).split(",")]
    days = {_DAYS.get(p[:3], int(p) if p.isdigit() and len(p) < 3 else -1) for p in picked}
    if not days or min(days) < (0 if often == "weekly" else 1) or max(days) > (7 if often == "weekly" else 31):
        return ""
    chosen = ",".join(map(str, sorted(days)))
    return f"{when} * * {chosen}" if often == "weekly" else f"{when} {chosen} * *" if often == "monthly" else ""


_TAGS = re.compile(r"<[^>]+>")


def _plain(value: Any) -> str:
    """Agentflow text fields hold HTML from the rich editor (`<p>...</p>`, variable spans): plain text."""
    if value is None or isinstance(value, bool | dict | list):
        return ""
    s = str(value)
    if "<" in s and ">" in s:
        s = re.sub(r"</p>\s*<p>|<br\s*/?>", "\n", s)
        s = re.sub(r'<span[^>]*data-type="mention"[^>]*data-id="([^"]+)"[^>]*>.*?</span>', r"{{ \1 }}", s)
        s = _TAGS.sub("", s)
        s = s.replace("&nbsp;", " ").replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
    return s.strip()
