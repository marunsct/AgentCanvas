"""Git hosts (DEV-8): GitHub (and Enterprise Server), GitLab (and self-managed), Bitbucket Cloud, Azure DevOps (and
Server), behind one `GitHost` protocol (base.py) that the Git round trip (services/gitsync.py) and Push to GitHub use.

    async with git_hosts.connect(Remote("gitlab", "acme/agents"), token) as host:
        base = await host.default_branch()
"""

from __future__ import annotations

import httpx

from agentcanvas.services.git_hosts.azure import Azure
from agentcanvas.services.git_hosts.base import (
    DEFAULT_SECRET,
    LABEL,
    PROVIDERS,
    REPO_HINT,
    SELF_MANAGED,
    GitHost,
    GitHostError,
    Provider,
    PullRequest,
    Pushed,
    Remote,
    check,
    files_of,
    normalise_host,
)
from agentcanvas.services.git_hosts.bitbucket import Bitbucket
from agentcanvas.services.git_hosts.github import GitHub
from agentcanvas.services.git_hosts.gitlab import GitLab

__all__ = [
    "DEFAULT_SECRET", "LABEL", "PROVIDERS", "REPO_HINT", "SELF_MANAGED", "GitHost", "GitHostError", "Provider",
    "PullRequest", "Pushed", "Remote", "check", "connect", "files_of", "normalise_host",
]  # fmt: skip

_HOSTS = {"github": GitHub, "gitlab": GitLab, "bitbucket": Bitbucket, "azure": Azure}


def connect(
    remote: Remote, token: str, *, transport: httpx.AsyncBaseTransport | None = None, public_only: bool = False
) -> GitHub | GitLab | Bitbucket | Azure:
    """One repository's API for `token` (an async context manager; `transport` is a test's mock, never a host)."""
    return _HOSTS[remote.provider](remote, token, transport=transport, public_only=public_only)
