"""Agents from other frameworks as canvas steps (S16): wrapped agents, remote A2A agents and MCP agents.

Part of the node library the interpreter and the generated code share (ADR 0004), so it is vendored into exports.
Each wrapped agent is a black box: one step on the canvas runs the whole agent through its framework's own entry
point. Frameworks are imported only when such a step runs, so none of them is a dependency of AgentCanvas itself.
"""

from __future__ import annotations

import asyncio
import functools
import inspect
import json
import uuid
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from langchain_core.messages import AIMessage
from langchain_core.tools import ToolException
from langgraph.config import get_stream_writer
from langgraph.errors import GraphBubbleUp
from langgraph.types import interrupt

from agentcanvas.expr import render_template


@dataclass(frozen=True)
class Framework:
    label: str
    package: str  # what an export installs (tested in CI's `frameworks` job with these versions)
    module: str  # importable when the package is installed
    entry: str  # how the step calls the agent, for docs and errors


FRAMEWORKS: dict[str, Framework] = {
    "openai_agents": Framework("OpenAI Agents SDK", "openai-agents==0.24.0", "agents", "Runner.run(agent, input)"),
    "crewai": Framework("CrewAI", "crewai==1.15.39", "crewai", "crew.kickoff_async(inputs=…) or agent.kickoff_async"),
    "google_adk": Framework("Google ADK", "google-adk==2.14.0", "google.adk", "InMemoryRunner(agent).run_async"),
    "pydantic_ai": Framework("Pydantic AI", "pydantic-ai-slim==2.66.0", "pydantic_ai", "agent.run(input)"),
    "agno": Framework("Agno", "agno==3.1.12", "agno", "agent.arun(input)"),
    "strands": Framework("Strands Agents", "strands-agents==1.64.0", "strands", "agent.invoke_async(input)"),
    "llamaindex": Framework(
        "LlamaIndex Workflows", "llama-index-workflows==2.26.1", "workflows", "workflow.run(input=…)"
    ),
    "microsoft_agent_framework": Framework(
        "Microsoft Agent Framework", "agent-framework-core==1.25.0", "agent_framework", "agent.run(input)"
    ),
    "claude_agent_sdk": Framework(
        "Claude Agent SDK", "claude-agent-sdk==0.2.179", "claude_agent_sdk", "query(prompt, options)"
    ),
    "callable": Framework("Python function", "", "", "async def run(input: dict, ctx) -> str | dict"),
}


class AgentError(RuntimeError):
    """A wrapped or remote agent failed; the message says which agent and why, in plain words."""


def _text(value: Any) -> str:
    """The plain text of an agent's answer (str, a Pydantic model, a dict or anything with `.text`/`.raw`)."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    for attr in ("raw", "text", "content", "final_output", "output", "result"):
        inner = getattr(value, attr, None)
        if isinstance(inner, str):
            return inner
    if hasattr(value, "model_dump_json"):
        return value.model_dump_json()
    if isinstance(value, dict | list):
        return json.dumps(value, default=str)
    return str(value)


def _require(framework: str) -> None:
    fw = FRAMEWORKS[framework]
    try:
        __import__(fw.module)
    except ImportError as exc:
        raise AgentError(
            f"{fw.label} is not installed here: add `{fw.package}` to the project's packages ({exc})"
        ) from None


# ------------------------------------------------------------------ runners ----
async def _openai_agents(agent: Any, text: str, state: dict[str, Any]) -> Any:
    from agents import Runner  # pyright: ignore[reportMissingImports]

    return (await Runner.run(agent, text)).final_output


async def _crewai(obj: Any, text: str, state: dict[str, Any]) -> Any:
    inputs = {**_scalars(state), "input": text}  # the step's input wins over a field that is also called "input"
    if hasattr(obj, "tasks") and hasattr(obj, "agents"):  # a Crew: its task texts use {input} and {field} names
        return await obj.kickoff_async(inputs=inputs)
    if hasattr(obj, "role") and hasattr(obj, "goal"):  # a single Agent
        return await obj.kickoff_async(text)
    return await obj.kickoff_async(inputs=inputs)  # a Flow


async def _google_adk(agent: Any, text: str, state: dict[str, Any]) -> Any:
    from google.adk.runners import InMemoryRunner  # pyright: ignore[reportMissingImports]
    from google.genai import types

    runner = InMemoryRunner(agent=agent, app_name="agentcanvas")
    session = await runner.session_service.create_session(app_name="agentcanvas", user_id="agentcanvas")
    final = ""
    message = types.Content(role="user", parts=[types.Part(text=text)])
    async for event in runner.run_async(user_id="agentcanvas", session_id=session.id, new_message=message):
        if event.is_final_response() and event.content and event.content.parts:
            final = "".join(p.text or "" for p in event.content.parts)
    return final


async def _pydantic_ai(agent: Any, text: str, state: dict[str, Any]) -> Any:
    return (await agent.run(text)).output


async def _agno(agent: Any, text: str, state: dict[str, Any]) -> Any:
    return (await agent.arun(text)).content


async def _strands(agent: Any, text: str, state: dict[str, Any]) -> Any:
    return str(await agent.invoke_async(text))


_LLAMA_RESERVED = {"input", "ctx", "stepwise", "start_event", "checkpoint_callback"}  # Workflow.run's own arguments


async def _llamaindex(workflow: Any, text: str, state: dict[str, Any]) -> Any:
    extra = {k: v for k, v in _scalars(state).items() if k not in _LLAMA_RESERVED}
    return await workflow.run(input=text, **extra)


async def _microsoft(agent: Any, text: str, state: dict[str, Any]) -> Any:
    return (await agent.run(text)).text


async def _claude(options: Any, text: str, state: dict[str, Any]) -> Any:
    from claude_agent_sdk import (  # pyright: ignore[reportMissingImports]
        AssistantMessage,
        ResultMessage,
        TextBlock,
        query,
    )

    said: list[str] = []
    result: str | None = None
    async for message in query(prompt=text, options=options):
        if isinstance(message, AssistantMessage):
            said += [b.text for b in message.content if isinstance(b, TextBlock)]
        elif isinstance(message, ResultMessage):
            if message.is_error:
                raise AgentError(f"the Claude agent stopped with an error: {message.result or message.subtype}")
            result = message.result
    return result if result is not None else "\n".join(said)


async def _callable(fn: Any, text: str, state: dict[str, Any]) -> Any:
    args = ({"input": text, "state": dict(state)}, {"framework": "callable"})
    if inspect.iscoroutinefunction(fn):
        return await fn(*args)
    return await asyncio.to_thread(fn, *args)


RUNNERS: dict[str, Callable[[Any, str, dict[str, Any]], Awaitable[Any]]] = {
    "openai_agents": _openai_agents,
    "crewai": _crewai,
    "google_adk": _google_adk,
    "pydantic_ai": _pydantic_ai,
    "agno": _agno,
    "strands": _strands,
    "llamaindex": _llamaindex,
    "microsoft_agent_framework": _microsoft,
    "claude_agent_sdk": _claude,
    "callable": _callable,
}


def _scalars(state: Any) -> dict[str, Any]:
    return {k: v for k, v in dict(state).items() if isinstance(v, str | int | float | bool)}


def _input_text(prompt: str, state: Any) -> str:
    """The rendered prompt, or (empty prompt) the latest message of the conversation."""
    if prompt.strip():
        return render_template(prompt, state)
    messages = state.get("messages") or []
    if messages:
        last = messages[-1]
        content = getattr(last, "content", None) if not isinstance(last, dict) else last.get("content")
        return content if isinstance(content, str) else json.dumps(content, default=str)
    return ""


def _approve(node_id: str, name: str, framework: str, text: str) -> bool:
    """Ask a person before the agent runs (the same approval card as an Approval step)."""
    decision = interrupt({"kind": "approval", "canvas_node_id": node_id,
                          "value": {"agent": name, "framework": framework, "input": text}})  # fmt: skip
    if isinstance(decision, dict):
        decision = decision.get("approved")
    if isinstance(decision, str):
        return decision.strip().lower() in ("yes", "y", "approve", "approved", "ok", "okay", "true")
    return bool(decision)


# what came in from outside as the flow may read it: the server's organisation guards (adapters/toolguard.py)
Check = Callable[[Any], Awaitable[Any]]


def _update(output: str, name: str, text: str) -> dict[str, Any]:
    if output == "messages":
        return {"messages": [AIMessage(content=text, name=name)]}
    return {output: text}


def _trace(**event: Any) -> None:
    """One `ac.agent` event per call (input, answer, framework), shown in the run's trace and exported with it."""
    try:
        write = get_stream_writer()
    except RuntimeError:  # called outside a graph run (tests)
        return
    write({"ac_agent": {k: (v[:4000] if isinstance(v, str) else v) for k, v in event.items()}})


def framework_agent_node(
    *,
    node_id: str,
    name: str,
    framework: str,
    import_path: str,
    workspace: Path | None = None,
    prompt: str = "",
    output: str = "messages",
    approve: bool = False,
    check: Check | None = None,
) -> Callable:
    """An agent built with another framework, run as one step. `import_path` names the agent (or crew, workflow,
    options or function) in the workspace; a zero-argument factory there is called once per run."""
    if framework not in RUNNERS:
        raise AgentError(f"unknown framework '{framework}'")
    runner = RUNNERS[framework]
    label = FRAMEWORKS[framework].label

    async def run(state: Any) -> dict:
        text = _input_text(prompt, state)
        if approve and not _approve(node_id, name, framework, text):
            _trace(node=name, framework=framework, input=text, skipped=True)
            return {}
        if framework != "callable":
            _require(framework)
        from agentcanvas.adapters.langchain.nodes import safe_import

        obj = safe_import(import_path, workspace)
        if framework != "callable" and inspect.isfunction(obj):
            obj = obj()  # a factory: build a fresh agent for this run
            if inspect.isawaitable(obj):
                obj = await obj
        try:
            answer = await runner(obj, text, dict(state))
        except AgentError:
            raise
        except Exception as exc:
            raise AgentError(f"the {label} agent '{name}' failed: {type(exc).__name__}: {exc}") from exc
        if framework == "callable" and isinstance(answer, dict):  # a function may update several fields
            answer = {k: await check(v) for k, v in answer.items()} if check else answer
            _trace(node=name, framework=framework, input=text, output=json.dumps(answer, default=str))
            return answer
        reply = _text(answer)
        reply = await check(reply) if check else reply  # before anything records it
        _trace(node=name, framework=framework, input=text, output=reply)
        return _update(output, name, reply)

    run.__name__ = name
    return run


# ------------------------------------------------------------- remote: A2A ----
def _a2a_text(result: dict[str, Any]) -> tuple[str, str | None, str | None, str]:
    """(text, task id, context id, state) of a `message/send` result: a Task or a Message."""
    if result.get("kind") == "message" or ("parts" in result and "status" not in result):
        return _parts_text(result.get("parts") or []), result.get("taskId"), result.get("contextId"), "completed"
    status = result.get("status") or {}
    state = str(status.get("state") or "completed")
    texts = [_parts_text(a.get("parts") or []) for a in result.get("artifacts") or []]
    question = _parts_text((status.get("message") or {}).get("parts") or [])
    text = (
        question
        if state in ("input-required", "auth-required", "failed", "rejected")
        else "\n".join(t for t in texts if t) or question
    )
    return text, result.get("id"), result.get("contextId"), state


def _parts_text(parts: list[dict[str, Any]]) -> str:
    out = []
    for p in parts:
        if "text" in p:
            out.append(str(p["text"]))
        elif "data" in p:
            out.append(json.dumps(p["data"], default=str))
    return "\n".join(out)


_SENT_MAX = 1000


class MemoryReplies:
    """The replies a remote A2A agent gave each step so far, in this process (an export, a test): bounded, oldest
    step dropped first. The server installs a store in its database instead (`install_replies`), so a step that
    paused for a question can be continued on any replica and after a restart."""

    def __init__(self) -> None:
        self._steps: OrderedDict[tuple[str, str], list[dict[str, Any]]] = OrderedDict()

    async def get(self, thread_id: str, step: str) -> list[dict[str, Any]]:
        return list(self._steps.get((thread_id, step), []))

    async def add(self, thread_id: str, step: str, reply: dict[str, Any]) -> None:
        key = (thread_id, step)
        self._steps.setdefault(key, []).append(reply)
        self._steps.move_to_end(key)
        while len(self._steps) > _SENT_MAX:
            self._steps.popitem(last=False)

    async def drop(self, thread_id: str, step: str) -> None:
        self._steps.pop((thread_id, step), None)

    def clear(self) -> None:
        self._steps.clear()


REPLIES: Any = MemoryReplies()  # get/add/drop as above; see `install_replies`


def install_replies(store: Any) -> None:
    """Where remote A2A replies are kept (the server's database; a `MemoryReplies` puts the in-process one back)."""
    global REPLIES  # noqa: PLW0603 - one store per process, chosen by the server
    REPLIES = store


def _step_key(node_id: str) -> tuple[str, str] | None:
    """Identifies this step within its run, as (thread, step), so that a resumed step (LangGraph runs it again from
    the top) reuses the answers it already got instead of sending the same messages to the remote agent twice."""
    from langgraph.config import get_config

    try:
        cfg = get_config().get("configurable", {})
    except RuntimeError:
        return None
    thread = cfg.get("thread_id")
    return (str(thread), f"{cfg.get('checkpoint_ns', '')}|{node_id}") if thread else None


def _answers_given() -> int:
    """How many answers this step has been resumed with (LangGraph replays them to `interrupt()` in order)."""
    from langgraph.config import get_config

    try:
        pad = get_config().get("configurable", {}).get("__pregel_scratchpad")  # LangGraph's CONFIG_KEY_SCRATCHPAD
    except RuntimeError:
        return 0
    if pad is None:
        return 0
    pending = pad.get_null_resume(False) if callable(getattr(pad, "get_null_resume", None)) else None
    return len(getattr(pad, "resume", None) or []) + (pending is not None)


A2A_V1 = "1.0"
_NO_SUCH_METHOD, _OTHER_VERSION = -32601, -32009  # nothing ran: the agent speaks another version of A2A


class _Refused(AgentError):
    def __init__(self, said: str, code: Any):
        super().__init__(said)
        self.code = code


async def _rpc(client: Any, target: _Target, method: str, params: dict[str, Any]) -> dict[str, Any]:
    body = {"jsonrpc": "2.0", "id": uuid.uuid4().hex, "method": method, "params": params}
    r = await client.post(target.url, json=body, headers=target.headers, extensions=target.extensions)
    try:
        reply = r.json()
    except ValueError:
        reply = None
    error = reply.get("error") if isinstance(reply, dict) else None
    if isinstance(error, dict):
        raise _Refused(f"the remote agent refused: {error.get('message', error)}", error.get("code"))
    if r.status_code >= 400 or not isinstance(reply, dict) or error:
        raise AgentError(f"the remote agent answered HTTP {r.status_code}: {r.text[:300]}")
    return reply.get("result") or {}


async def _a2a_send(client: Any, target: _Target, text: str, task: str | None, context: str | None) -> dict[str, Any]:
    """Send one message, in the version of A2A the agent speaks (its card says so; for a bare address 0.3 is tried
    first). The answer, a task or a message, comes back in 0.3's shape."""
    message: dict[str, Any] = {"messageId": uuid.uuid4().hex, **({"taskId": task} if task else {}),
                               **({"contextId": context} if context else {})}  # fmt: skip
    if target.version != A2A_V1:
        old = {**message, "kind": "message", "role": "user", "parts": [{"kind": "text", "text": text}]}
        try:
            return await _rpc(client, target, "message/send", {"message": old})
        except _Refused as exc:
            if target.version or exc.code not in (_NO_SUCH_METHOD, _OTHER_VERSION):
                raise
    v1 = replace(target, headers={**target.headers, "A2A-Version": A2A_V1})
    params = {"message": {**message, "role": "ROLE_USER", "parts": [{"text": text}]}, **target.params}
    result = await _rpc(client, v1, "SendMessage", params)
    if isinstance(said := result.get("message"), dict):
        return {**said, "kind": "message"}
    done = result.get("task") or {}
    status = done.get("status") or {}
    state = str(status.get("state") or "").removeprefix("TASK_STATE_").lower().replace("_", "-")
    return {**done, "kind": "task", "status": {**status, "state": state or "completed"}}


def a2a_agent_node(
    *,
    node_id: str,
    name: str,
    url: str,
    prompt: str = "",
    output: str = "messages",
    headers: dict[str, Any] | None = None,
    approve: bool = False,
    allow_private_network: bool = False,
    timeout: float = 120,
    resolve: Callable[[Any], Any] = lambda v: v,
    transport: Any = None,
    check: Check | None = None,
) -> Callable:
    """A remote agent over A2A (1.0 or 0.3). Its questions (`input-required`) pause the run as an Input step
    would; the answer goes back on the same task."""
    import httpx

    async def run(state: Any) -> dict:
        text = _input_text(prompt, state)
        if approve and not _approve(node_id, name, "a2a", text):
            _trace(node=name, framework="a2a", input=text, skipped=True)
            return {}
        from agentcanvas.adapters.langchain.nodes import RUN_HEADERS

        sent = {**(RUN_HEADERS() if RUN_HEADERS else {}), **{k: str(resolve(v)) for k, v in (headers or {}).items()}}
        async with httpx.AsyncClient(timeout=timeout, transport=transport) as client:
            endpoint = await _a2a_endpoint(client, url, sent, allow_private_network, checked=transport is None)
            task_id = context_id = None
            message_text = text
            key = _step_key(node_id)
            done = await REPLIES.get(*key) if key else []  # answers received before this step paused
            if len(done) < _answers_given():
                # the replies were kept in a process that is gone (no server database): carrying on would send the
                # first message again and start a second remote task, so stop with a clear message instead
                raise AgentError(
                    f"AgentCanvas restarted while the remote agent '{name}' was waiting for an answer, so that "
                    "conversation cannot be continued without sending its first message again. Run it again."
                )
            for turn in range(20):  # an agent asking more than 20 questions in one step is stuck
                if turn < len(done):
                    result = done[turn]
                else:
                    result = await _a2a_send(client, endpoint, message_text, task_id, context_id)
                    if key:
                        await REPLIES.add(*key, result)
                reply, task_id, context_id, status = _a2a_text(result)
                if status in ("input-required", "auth-required"):
                    answer = interrupt({"kind": "input", "canvas_node_id": node_id,
                                        "prompt": reply or "The remote agent needs more information."})  # fmt: skip
                    message_text = answer if isinstance(answer, str) else json.dumps(answer, default=str)
                    continue
                if key:
                    await REPLIES.drop(*key)  # done, or failed: a retry of the step sends the task again
                if status in ("failed", "rejected", "canceled"):
                    raise AgentError(f"the remote agent '{name}' {status} the task: {reply or 'no reason given'}")
                reply = await check(reply) if check else reply  # before anything records it
                _trace(node=name, framework="a2a", input=text, output=reply, task=task_id)
                return _update(output, name, reply)
        raise AgentError(f"the remote agent '{name}' kept asking questions; stopped after 20")

    run.__name__ = name
    return run


@dataclass(frozen=True)
class _Target:
    url: str  # with the checked IP in place of the host name
    headers: dict[str, str]
    extensions: dict[str, Any] | None  # TLS still checks the certificate of the name
    version: str = ""  # the version of A2A spoken there; "": not known
    params: dict[str, Any] = field(default_factory=dict)  # what the card's interface wants in each request


async def _pinned(url: str, headers: dict[str, str], private_ok: bool, checked: bool = True) -> _Target:
    """`url`, checked to be public (with `private_ok`: not a link-local or cloud metadata address) and pinned to the
    address that was checked, so a second DNS answer cannot send the request elsewhere (as the HTTP tool does).
    `checked=False`: tests that serve the agent in-process."""
    from urllib.parse import urlsplit

    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise AgentError(f"'{url}' is not an http(s) address")
    if not checked:
        return _Target(url, headers, None)
    from agentcanvas.adapters.langchain.nodes import _connect_address

    port = parts.port or (443 if parts.scheme == "https" else 80)
    ip = await _connect_address(parts.hostname, port, private_ok)
    netloc = f"[{ip}]:{port}" if ":" in ip else f"{ip}:{port}"
    return _Target(
        parts._replace(netloc=netloc).geturl(),
        {**headers, "Host": parts.netloc.rsplit("@", 1)[-1]},
        {"sni_hostname": parts.hostname},
    )


async def _a2a_endpoint(
    client: Any, url: str, headers: dict[str, str], private_ok: bool, checked: bool = True
) -> _Target:
    """The JSON-RPC address: `url` itself, or the one its Agent Card names when `url` is a card: the first of
    `supportedInterfaces` (A2A 1.0: "the first entry is preferred") we speak, else the `url` of a 0.3 card."""
    card = await _pinned(url, headers, private_ok, checked)
    if not url.split("?", 1)[0].endswith(".json"):
        return card
    r = await client.get(card.url, headers=card.headers, extensions=card.extensions)
    if r.status_code >= 400:
        raise AgentError(f"could not read the agent card at {url}: HTTP {r.status_code}")
    said = r.json() or {}
    offered = [i for i in said.get("supportedInterfaces") or [] if isinstance(i, dict) and i.get("url")]
    for i in offered:
        version = str(i.get("protocolVersion") or A2A_V1)
        if str(i.get("protocolBinding", "")).upper() == "JSONRPC" and version.startswith(("1.", "0.3")):
            found = await _pinned(str(i["url"]), headers, private_ok, checked)
            tenant = {"tenant": i["tenant"]} if i.get("tenant") else {}
            return replace(found, version=A2A_V1 if version.startswith("1.") else "0.3", params=tenant)
    if endpoint := str(said.get("url") or ""):
        return replace(await _pinned(endpoint, headers, private_ok, checked), version="0.3")
    if offered:
        ways = ", ".join(sorted({f"{i.get('protocolBinding')} {i.get('protocolVersion')}" for i in offered}))
        raise AgentError(f"the agent at {url} offers {ways}; this step speaks A2A 1.0 and 0.3 over JSONRPC")
    raise AgentError(f"the agent card at {url} names no address")


def dry_run_node(*, name: str, framework: str, output: str, sent: Callable[[Any], Any]) -> Callable:
    """A step that would act outside (a remote agent) as a dry run has it: it records what it would have sent
    (`sent(state)`) and answers with a note, never calling out (FR-X-02)."""

    async def run(state: Any) -> dict:
        what = json.loads(json.dumps(sent(state), default=str))
        try:
            get_stream_writer()({"ac_dry_run": {"tool": name, "args": what}})
        except Exception:  # noqa: BLE001 - outside a graph run there is no stream to record to
            pass
        _trace(node=name, framework=framework, input=json.dumps(what)[:800], skipped=True)
        return _update(output, name, f"[dry run] '{name}' was not called. It would have received: "
                       f"{json.dumps(what)[:800]}")  # fmt: skip

    run.__name__ = name
    return run


# ------------------------------------------------------------- remote: MCP ----
def mcp_agent_node(
    *, node_id: str, name: str, tools: list[Any], tool: str, arguments: dict[str, str], output: str = "messages",
    approve: bool = False, check: Check | None = None,
) -> Callable:  # fmt: skip
    """One tool of a wired MCP server (often an agent published as a tool), called once as a step with templated
    arguments; its answer is written to `output`."""
    found = {getattr(t, "name", ""): t for t in tools}

    async def run(state: Any) -> dict:
        if tool not in found:
            have = ", ".join(found) or "none"
            raise AgentError(f"'{name}': the connected server has no tool '{tool}' (it has: {have})")
        from agentcanvas.adapters.langchain.nodes import Withheld, tool_arguments

        args = tool_arguments(found[tool], arguments, state)
        if approve and not _approve(node_id, name, "mcp", json.dumps(args)):
            _trace(node=name, framework="mcp", input=json.dumps(args), skipped=True)
            return {}
        # the step reads the tool's error itself: a model would be told it as an answer
        called = found[tool].model_copy(update={"handle_tool_error": False})
        try:
            answer = await called.ainvoke(args)
        except GraphBubbleUp:  # the server asks a person something: the run pauses here
            raise
        except ToolException as exc:
            if not isinstance(exc, Withheld) or exc.failed:
                raise AgentError(f"the tool '{tool}' that '{name}' calls answered with an error: {exc}") from None
            answer = str(exc)  # a guard held the answer back
        except Exception as exc:
            raise AgentError(f"the MCP agent '{name}' failed: {type(exc).__name__}: {exc}") from exc
        if isinstance(answer, list):  # MCP content blocks
            answer = "\n".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in answer)
        reply = _text(answer)
        reply = await check(reply) if check else reply  # before anything records it
        _trace(node=name, framework="mcp", input=json.dumps(args), output=reply, tool=tool)
        return _update(output, name, reply)

    run.__name__ = name
    return run


# ------------------------------------------------------- designed on the canvas (S21) ----
_JSON_PY: dict[str, Any] = {"string": str, "integer": int, "number": float, "boolean": bool}


def _py_type(prop: Any) -> Any:
    """The Python type a framework reads from a tool argument's JSON Schema."""
    from typing import Literal

    if not isinstance(prop, dict):
        return Any
    if "enum" in prop and prop["enum"] and all(isinstance(v, str) for v in prop["enum"]):
        return Literal[tuple(prop["enum"])]  # pyright: ignore[reportInvalidTypeForm]
    t = prop.get("type")
    if isinstance(t, list):
        t = next((x for x in t if x != "null"), None)
    if t in _JSON_PY:
        return _JSON_PY[t]
    if t == "array":
        return list[_py_type(prop.get("items") or {})]  # pyright: ignore[reportInvalidTypeForm]
    if t == "object":
        return dict[str, Any]
    for key in ("anyOf", "oneOf"):
        options = [o for o in prop.get(key) or [] if isinstance(o, dict) and o.get("type") != "null"]
        if options:
            return _py_type(options[0])
    return Any


def _identifier(name: str) -> str:
    import re

    out = re.sub(r"\W", "_", name) or "tool"
    return out if not out[0].isdigit() else f"tool_{out}"


def plain_tool(t: Any, call: Callable[[Any, dict[str, Any]], Awaitable[Any]]) -> Callable:
    """A LangChain tool as a plain async function with a real signature and docstring, which every framework can
    turn into a tool of its own. `call(tool, args)` runs it (through LangChain, so it is traced and recorded)."""
    from langchain_core.utils.function_calling import convert_to_openai_tool

    spec = convert_to_openai_tool(t)["function"]
    schema = spec.get("parameters") or {}
    props: dict[str, Any] = schema.get("properties") or {}
    required = set(schema.get("required") or [])
    params, annotations, doc_args = [], {}, []
    for arg in sorted(props, key=lambda a: a not in required):  # required arguments first
        hint = _py_type(props[arg])
        if arg in required:
            params.append(inspect.Parameter(arg, inspect.Parameter.KEYWORD_ONLY, annotation=hint))
        else:
            hint = hint | None
            params.append(inspect.Parameter(arg, inspect.Parameter.KEYWORD_ONLY, annotation=hint, default=None))
        annotations[arg] = hint
        if props[arg].get("description"):
            doc_args.append(f"    {arg}: {props[arg]['description']}")

    async def fn(**kwargs: Any) -> str:
        args = {k: v for k, v in kwargs.items() if v is not None or k in required}
        out = await call(t, args)
        return out if isinstance(out, str) else json.dumps(out, default=str)

    fn.__name__ = fn.__qualname__ = _identifier(spec["name"])
    fn.__doc__ = (spec.get("description") or spec["name"]) + ("\n\nArgs:\n" + "\n".join(doc_args) if doc_args else "")
    fn.__signature__ = inspect.Signature(params, return_annotation=str)  # pyright: ignore[reportFunctionMemberAccess]
    fn.__annotations__ = {**annotations, "return": str}
    fn.spec = spec  # pyright: ignore[reportFunctionMemberAccess] - what a part's worker rebuilds the tool from (S28)
    return fn


def _conversation(state: Any) -> str:
    """What a designed agent is asked: the latest message, after the earlier turns of the conversation if any."""
    messages = list(state.get("messages") or [])

    def line(m: Any) -> tuple[str, str]:
        role = getattr(m, "type", None) or (m.get("role") if isinstance(m, dict) else "")
        content = getattr(m, "content", None) if not isinstance(m, dict) else m.get("content")
        if not isinstance(content, str):
            content = json.dumps(content, default=str)
        return {"human": "user", "ai": "assistant"}.get(str(role), str(role)), content

    turns = [line(m) for m in messages if line(m)[0] in ("user", "assistant") and line(m)[1]]
    if not turns:
        return ""
    if len(turns) == 1:
        return turns[-1][1]
    earlier = "\n".join(f"{role}: {text}" for role, text in turns[:-1])
    return f"The conversation so far:\n{earlier}\n\nThe latest message:\n{turns[-1][1]}"


def _is_mcp(t: Any) -> bool:
    return "mcp" in (getattr(t, "metadata", None) or {})


WAITING = "This tool call is waiting for a person. Do not call it again; say you are waiting."


def part_contract(output: dict[str, Any] | None = None) -> dict[str, Any]:
    """The typed boundary of an agent designed for another framework (S28; the same as `designs.contract`): the
    conversation goes in as text, and its structured output (or text) comes back."""
    return {
        "input": {
            "type": "object",
            "properties": {"text": {"type": "string", "description": "the conversation, as the host hands it over"}},
            "required": ["text"],
        },
        "output": output or {"type": "string"},
    }


def design_module(package: str | None, name: str) -> Any:
    """The generated module of the designed agent `name` in an exported project: `<package>/agents/<name>.py`, or the
    part `parts/<name>/` when its framework runs in an environment of its own (S28)."""
    import importlib

    from agentcanvas.adapters.langchain.parts import project_part

    part = project_part(package, name)
    if part is not None:
        return part
    return importlib.import_module(f"{package}.agents.{name}" if package else f"agents.{name}")


def designed_agent_node(
    *,
    node_id: str,
    name: str,
    framework: str,
    label: str,
    api: str,
    requires: str,
    source: str | None = None,
    module: Any = None,
    model: Any,
    tools: list[Any],
    approve_tools: list[str] | None = None,
    structured: bool = False,
    contract: dict[str, Any] | None = None,
    check: Callable[[Any], Awaitable[Any]] | None = None,
) -> Callable:
    """An Agent block designed for another framework, run as one step of a LangGraph flow (S21 mixed flows).

    `source` (or an imported `module`) is the agent written in that framework's own style by `agentcanvas.designs`:
    `build(tools, model=, base_url=, api_key=)` and `ask(agent, text)`. The canvas model reaches it through the model
    bridge, the canvas tools as plain functions; tools in `approve_tools` ask a person first, as in a LangGraph agent.
    The step then runs again from its start, with the answers the model and the tools gave before the pause
    (rerun.py), so the approved call is the one the person saw and nothing runs twice.

    `contract` (S28) is the agent's typed boundary (`designs.contract`): its answer must match the output schema, or
    the step fails saying how. `module` may be a part (`parts.PartModule`): the agent then runs in its framework's own
    environment. `check`: what a tool answered as the agent may read it (the server's organisation guards)."""
    from langgraph.config import get_config
    from langgraph.errors import GraphInterrupt

    from agentcanvas.adapters.langchain import mcp_questions
    from agentcanvas.adapters.langchain.bridge import model_bridge
    from agentcanvas.adapters.langchain.rerun import Journal, Key

    approve = set(approve_tools or [])
    loaded: dict[str, Any] = {"module": module}

    def agent_module() -> Any:
        if loaded["module"] is None:
            import types

            mod = types.ModuleType(f"agentcanvas_design_{name}")
            exec(compile(source or "", f"<{label} agent {name}>", "exec"), mod.__dict__)  # our generated code
            loaded["module"] = mod
        return loaded["module"]

    output_schema = (contract or {}).get("output")
    structured = structured or bool(output_schema and output_schema.get("type") == "object")

    async def run(state: Any) -> dict:
        try:
            if not getattr(loaded["module"], "PART", False):
                __import__(requires)
        except ImportError as exc:
            raise AgentError(
                f"{label} is not installed here, so the agent '{name}' cannot run ({exc}); on an AgentCanvas server, "
                f"`make framework FW={framework}` gives it an environment of its own"
            ) from None
        config = get_config()
        waiting: list[GraphInterrupt] = []
        # a tool of an MCP server may ask a person something itself
        journal = Journal(dict(config)) if approve or any(_is_mcp(t) for t in tools) else None
        decided: dict[Key, bool] = {}  # what a person answered, per call they were asked about
        told: dict[Key, list[Any]] = {}  # what a person answered a tool that asked, per call
        if journal is not None:
            await journal.load()
            for at, pause in enumerate(list(journal.pauses)):
                call_, payload = pause["call"], pause.get("payload")
                try:
                    said = interrupt(payload) if payload else _approve(node_id, name, framework, call_)
                except GraphInterrupt:
                    if at or not journal.settled:  # not answered yet: the same question again
                        raise
                    journal.reset()  # the step is run again from its checkpoint (time travel): everything anew
                    break
                if payload:
                    told.setdefault((call_, pause["nth"]), []).append(said)
                else:
                    decided[(call_, sum(1 for c, _ in decided if c == call_) + 1)] = said

        async def ask_first(j: Journal, key: Key) -> str | None:
            """What the agent is told instead of the call running, or None: a person approved this very call."""
            from langchain_core.runnables.config import var_child_runnable_config

            if key in j.started:
                return ("This tool call was approved and started, but the run stopped before its answer was kept. It "
                        "was not run again: say that somebody has to check whether it went through.")  # fmt: skip
            if key not in decided:
                if j.paused:  # one question at a time: this call is asked about when the step goes on
                    return WAITING
                j.ask(key)
                await j.save()
                token = var_child_runnable_config.set(config)  # frameworks may run tools outside the step's context
                try:
                    decided[key] = _approve(node_id, name, framework, key[0])
                except GraphInterrupt as asked:
                    waiting.append(asked)
                    return WAITING
                finally:
                    var_child_runnable_config.reset(token)
                j.paused = False
            if not decided[key]:
                return "A person rejected this tool call. Do not try it again."
            j.start(key)
            await j.save()
            return None

        def tool_asks(j: Journal, key: Key, held: list[Any], payload: dict[str, Any]) -> Any:
            """What a person answers the tool's question; without an answer yet the call stops here (GraphBubbleUp)."""
            from langchain_core.runnables.config import var_child_runnable_config

            if held:
                return held.pop(0)
            if j.paused:  # one question at a time
                raise GraphBubbleUp
            j.ask(key, payload)
            token = var_child_runnable_config.set(config)
            try:
                said = interrupt(payload)
            except GraphInterrupt as asked:
                waiting.append(asked)
                raise
            finally:
                var_child_runnable_config.reset(token)
            j.paused = False
            return said

        async def call(t: Any, args: dict[str, Any]) -> Any:
            if journal is None:
                return await answer_of(t, args)
            key = journal.key(json.dumps({"tool": t.name, "args": args}, sort_keys=True, default=str))
            if (known := journal.done.get(key)) is not None:  # it ran before the pause
                if "error" in known:
                    raise ToolException(known["error"])
                return known["answer"]
            # `approve_tools` names tool blocks (or the tools they give): a block's tools carry its name
            gated = t.name in approve or (getattr(t, "metadata", None) or {}).get("ac_resource") in approve
            if gated and (instead := await ask_first(journal, key)) is not None:
                if key in decided:
                    journal.finish(key, answer=instead)
                return instead
            keep = gated or key in told  # it may have changed something: never run again
            token = mcp_questions.PAUSE.set(functools.partial(tool_asks, journal, key, told.get(key, [])))
            try:
                answer = await answer_of(t, args)
            except GraphBubbleUp:
                if not journal.paused:
                    raise
                journal.hold(key)
                return WAITING
            except Exception as exc:
                journal.finish(
                    key, error=str(exc) if isinstance(exc, ToolException) else f"{type(exc).__name__}: {exc}"
                )
                if keep:
                    await journal.save()
                raise
            finally:
                mcp_questions.PAUSE.reset(token)
            journal.finish(key, answer=answer)
            if keep:
                await journal.save()
            return answer

        async def answer_of(t: Any, args: dict[str, Any]) -> Any:
            if check is None:
                return await t.ainvoke(args, config=config)
            try:
                answer = await t.ainvoke(args, config=config)
            except GraphBubbleUp:  # not an error: the tool pauses the run
                raise
            except Exception as exc:  # noqa: BLE001 - the agent is told what went wrong: that too is an answer
                told = await check(f"{type(exc).__name__}: {exc}")
                raise ToolException(told) from None
            return await check(answer)

        functions = [plain_tool(t, call) for t in tools]
        text = _conversation(state)
        bridge = await model_bridge()
        with bridge.serving(model, config, journal) as key:
            base_url = bridge.root + ("/v1" if api == "openai" else "")
            try:
                mod = agent_module()
                agent = mod.build(functions, model="canvas", base_url=base_url, api_key=key)
                answer = await mod.ask(agent, text)
            except Exception as exc:
                if waiting:
                    await journal.save()  # type: ignore[union-attr] - only a journal's step asks
                    raise waiting[0] from None
                raise AgentError(f"the {label} agent '{name}' failed: {type(exc).__name__}: {exc}") from exc
        if waiting:  # a tool asked for approval: pause here, as a LangGraph agent would
            await journal.save()  # type: ignore[union-attr]
            raise waiting[0]
        left = [k[0] for k, allowed in decided.items() if allowed and journal and not journal.made(k)]
        if left:  # never passed over in silence
            raise AgentError(f"the {label} agent '{name}' did not make the call a person approved, so it was not run: "
                             f"{left[0]}")  # fmt: skip
        if output_schema is not None:
            from agentcanvas.adapters.langchain.parts import check_answer

            try:
                answer = check_answer(output_schema, answer)
            except ValueError as broken:
                raise AgentError(f"the {label} agent '{name}' answered outside its contract: {broken}") from None
        update: dict[str, Any] = {}
        if structured and answer is not None and not isinstance(answer, str):
            data = answer.model_dump(mode="json") if hasattr(answer, "model_dump") else answer
            update["structured_response"] = data
            reply = json.dumps(data, default=str)
        else:
            reply = _text(answer)
        _trace(node=name, framework=framework, input=text, output=reply)
        return {**update, "messages": [AIMessage(content=reply, name=name)]}

    run.__name__ = name
    return run
