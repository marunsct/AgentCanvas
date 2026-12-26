"""What a designed agent did before it paused for an approval, so that its step can go on from there.

LangGraph runs a step again from its start after a pause. An agent of another framework would then ask its model
again, which may word the approved call differently or not make it at all, and would run its other tools a second time.
So the step keeps a journal beside the run's checkpoint: what the model answered, what the tools answered, and which
calls a person was asked about. The rerun gets the same answers, makes the same calls, and only then goes on: an
approved call runs once, exactly as the person saw it.

The journal is kept with the checkpointer's own writes (`put_writes`, under an id of its own that LangGraph matches to
no step), so it survives a restart, is read by every replica, and is encrypted, copied and deleted with the thread.
"""

from __future__ import annotations

import json
import uuid
from collections import Counter
from typing import Any

from langchain_core.messages import AIMessage

CHANNEL = "__agentcanvas_rerun__"
Key = tuple[str, int]  # a tool call (its name and arguments as JSON), and which one of the same calls it is


class Journal:
    def __init__(self, config: dict[str, Any]):
        conf = config.get("configurable") or {}
        self._saver: Any = conf.get("__pregel_checkpointer")
        ns = str(conf.get("checkpoint_ns") or "")
        parent, _, step = ns.rpartition("|")
        self.task = step.rpartition(":")[2]
        self._at = {"thread_id": conf.get("thread_id"), "checkpoint_ns": parent,
                    "checkpoint_id": (conf.get("checkpoint_map") or {}).get(parent)}  # fmt: skip
        if not (hasattr(self._saver, "aput_writes") and self.task and self._at["checkpoint_id"]):
            self._saver = None  # no checkpoints: such a run cannot pause either
        self._seq = 0
        self._new: list[dict[str, Any]] = []
        self.clear()

    def clear(self) -> None:
        self.replies: list[dict[str, Any] | None] = []  # what the model answered, in order
        # what a person was asked, in order: about a call ("payload" is None), or by a tool in the middle of its call
        self.pauses: list[dict[str, Any]] = []
        self.started: set[Key] = set()  # approved calls that began
        self.done: dict[Key, dict[str, Any]] = {}  # what each call answered
        self._asks = 0
        self._seen: Counter[str] = Counter()
        self.paused = False  # a call of this pass waits for a person

    @property
    def asked(self) -> list[str]:
        """The calls a person was asked to approve, in order."""
        return [p["call"] for p in self.pauses if p.get("payload") is None]

    async def load(self) -> None:
        if self._saver is None:
            return
        found = await self._saver.aget_tuple({"configurable": self._at})
        writes = (found.pending_writes if found else None) or []
        entries = sorted((json.loads(v) for _, channel, v in writes if channel == CHANNEL), key=lambda e: e["seq"])
        for entry in entries:
            if entry["task"] != self.task:  # another step of the same checkpoint
                continue
            self._seq = entry["seq"]
            for event in entry["events"]:
                self._apply(event)
        if not self.pauses:  # paused before the journal was kept: the question itself says which call it was about
            for task, channel, value in writes:
                if task == self.task and channel == "__interrupt__":
                    asked = [q for i in value or () if (q := _question(getattr(i, "value", None)))][:1]
                    self.pauses += [{"call": q, "payload": None} for q in asked]

    def _apply(self, event: dict[str, Any]) -> None:
        kind = event["kind"]
        if kind == "reset":
            self.clear()
        elif kind == "reply":
            self.replies.append(event["reply"])
        elif kind == "asked":
            self.pauses.append(event)
        elif kind == "started":
            self.started.add((event["call"], event["nth"]))
        elif kind == "held":
            self.started.discard((event["call"], event["nth"]))
        elif kind == "done":
            self.done[(event["call"], event["nth"])] = event["answer"]

    def note(self, **event: Any) -> None:
        self._new.append(event)

    async def save(self) -> None:
        """Keep what was noted. Called before a pause, and before and after an approved call runs."""
        if self._saver is None or not self._new:
            return
        self._seq += 1
        entry = json.dumps({"seq": self._seq, "task": self.task, "events": self._new}, default=str)
        self._new = []
        own = str(uuid.uuid5(uuid.NAMESPACE_OID, f"{self.task}:{self._seq}"))
        await self._saver.aput_writes({"configurable": self._at}, [(CHANNEL, entry)], own)

    # ------------------------------------------------------------------ calls ----
    def key(self, call: str) -> Key:
        """The call's place among the same calls of this pass."""
        self._seen[call] += 1
        return call, self._seen[call]

    def ask(self, key: Key, payload: dict[str, Any] | None = None) -> None:
        """A person is asked about this call, or (`payload`) the tool asks a person before it answers."""
        event = {"kind": "asked", "call": key[0], "nth": key[1], "payload": payload}
        self.pauses.append(event)
        self.note(**event)
        self.paused = True

    def hold(self, key: Key) -> None:
        """The call stopped to ask a person something: it is made again with the answer."""
        self.started.discard(key)
        self.note(kind="held", call=key[0], nth=key[1])

    def start(self, key: Key) -> None:
        self.started.add(key)
        self.note(kind="started", call=key[0], nth=key[1])

    def finish(self, key: Key, **answer: Any) -> None:
        self.done[key] = answer
        self.note(kind="done", call=key[0], nth=key[1], answer=answer)

    @property
    def settled(self) -> bool:
        """A call a person was asked about has been run or turned down."""
        about = {p["call"] for p in self.pauses}
        return any(call in about for call, _ in (*self.started, *self.done))

    def made(self, key: Key) -> bool:
        """The agent made this approved call, or another call of the same tool, about which the person was asked."""
        tool = json.loads(key[0]).get("tool")
        later = self.asked[self.asked.index(key[0]) + 1 :] if key[0] in self.asked else []
        return key in self.done or any(json.loads(call).get("tool") == tool for call in later)

    def reset(self) -> None:
        self.clear()
        self.note(kind="reset")

    # ------------------------------------------------------------------ the model (adapters/langchain/bridge.py) ----
    def reply(self) -> AIMessage | None:
        """The model's answer when it is known already: the one it gave before the pause, or, while a call waits for a
        person, a word that ends the agent's turn (what it says then is not used)."""
        n, self._asks = self._asks, self._asks + 1
        if n < len(self.replies) and self.replies[n] is not None:
            return AIMessage(**self.replies[n])  # type: ignore[arg-type]
        return AIMessage(content="Waiting for a person's approval.") if self.paused else None

    def answered(self, reply: AIMessage) -> None:
        kept = reply.model_dump(mode="json", include={"content", "tool_calls", "id"})
        self.replies.append(kept)
        self.note(kind="reply", reply=kept)


def _question(payload: Any) -> str | None:
    value = payload.get("value") if isinstance(payload, dict) else None
    asked = value.get("input") if isinstance(value, dict) else None
    return asked if isinstance(asked, str) else None
