"""A project's secrets as its runs read them: `{name: value}`, and the names of those that are set but cannot be read
just now (`unread`): the organisation's encryption key is refused, the value was encrypted with another key, or its
secret manager does not answer.

Without `unread` such a secret looks like one that was never set, and a model would quietly use the server's key of
the same name: the wrong account pays, and the prompts go to it. So whoever falls back to a server variable asks here
first (`or_servers`); the blocks' own code asks `unread` itself (adapters/langchain/nodes.py, which exports carry)."""

from __future__ import annotations

import os
from collections.abc import Iterable, Mapping


class ProjectSecrets(dict[str, str]):
    """Updated in place, so every resolver that holds it sees a change."""

    def __init__(self, values: Mapping[str, str] | None = None, unread: Iterable[str] = ()):
        super().__init__(values or {})
        self.unread = frozenset(unread)

    def replace(self, values: Mapping[str, str], unread: Iterable[str]) -> None:
        if dict(self) != values:
            self.clear()
            self.update(values)
        self.unread = frozenset(unread)

    def copy(self) -> ProjectSecrets:
        return ProjectSecrets(self, self.unread)


def unread(secrets: Mapping[str, str]) -> frozenset[str]:
    """The names that are set but cannot be read; none for a plain dict."""
    return getattr(secrets, "unread", frozenset())


def or_servers(name: str, secrets: Mapping[str, str]) -> str | None:
    """The project's secret `name`, else the server's variable of that name, but never the server's for a project
    whose own cannot be read."""
    if value := secrets.get(name):
        return value
    return None if name in unread(secrets) else os.environ.get(name) or None
