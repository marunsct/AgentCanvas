"""What an export of a workflow with steps that act carries: the code that runs them, the settings they need and what
is different from running here. Used by every packager and the deploy kit (adapters/deploykit.py).

The code is AgentCanvas's own (adapters/langchain/actions.py). It sends through the checked HTTP path of
adapters/langchain/nodes.py, a module that needs LangChain; an export to another framework gets a `nodes.py` holding
only those functions, taken from the module itself when the project is packed, so there is one source for the address
checks. A LangGraph export has the whole module anyway.
"""

from __future__ import annotations

import contextlib
import inspect
import re
from pathlib import Path
from typing import Any

from agentcanvas.adapters.langchain import actions as acts
from agentcanvas.ir.models import Node, Workflow

API_ROOT = Path(__file__).parents[1]  # the `agentcanvas` package directory
FILES = ["adapters/langchain/actions.py", "adapters/localactions.py", "filecontent.py", "security/__init__.py",
         "security/addresses.py"]  # fmt: skip
REQUIREMENTS = ["httpx>=0.27"]
HTTP_NAMES = ("_host_allowed", "_resolve", "_public_addresses", "_reachable_addresses", "_connect_address",
              "HttpAnswer", "http_request")  # fmt: skip
HTTP_HEAD = '''"""The checked HTTP path of the node library (adapters/langchain/nodes.py), for steps that act."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit


class ToolException(Exception):  # noqa: N818 - its name in the node library, where it is LangChain's
    """A request refused before it was made."""
'''


def acting(wf: Workflow) -> list[Node]:
    """The steps that act, those in subflows included."""
    out = [n for n in wf.nodes if acts.is_action(n.type) and not n.disabled]
    for n in wf.nodes:
        if n.type == "core.subgraph":
            with contextlib.suppress(Exception):  # an invalid subgraph cannot be exported anyway
                out += acting(wf.subworkflow(n))
    return out


def http_module() -> str:
    """The vendored `nodes.py`: the HTTP functions of the node library, as they are there."""
    from agentcanvas.adapters.langchain import nodes

    return HTTP_HEAD + "\n\n" + "\n\n".join(inspect.getsource(getattr(nodes, name)) for name in HTTP_NAMES)


def files(prefix: str = "src/agentcanvas") -> dict[str, str | bytes]:
    """The code an exported flow of another framework runs its steps that act with, by path in the project."""
    out: dict[str, str | bytes] = {f"{prefix}/{rel}": (API_ROOT / rel).read_bytes() for rel in FILES}
    out[f"{prefix}/adapters/langchain/__init__.py"] = '"""Steps that act, as every framework runs them."""\n'
    out[f"{prefix}/adapters/langchain/nodes.py"] = http_module()
    return out


def host_base(wf: Workflow) -> dict[str, str]:
    """The two places of a packager's HOST template that differ when the flow acts."""
    if not acting(wf):
        return {"acting": "", "acting_import": ""}
    return {"acting": "(LocalHost)", "acting_import": "\nfrom agentcanvas.adapters.localactions import LocalHost"}


def helper_requirements(wf: Workflow) -> list[str]:
    """What the vendored code needs in a Python environment that has nothing yet (a Mastra export's helper)."""
    return [*REQUIREMENTS, "jinja2>=3.1", "cel-python>=0.5"] if requirements(wf) else []


def requirements(wf: Workflow) -> list[str]:
    return REQUIREMENTS if acting(wf) else []


# ---------------------------------------------------------------------------------------------- settings ----
EXAMPLES = {
    "action.email": '{"kind": "smtp", "config": {"host": "smtp.example.com", "port": 587, "username": "support", '
    '"from": "support@example.com"}, "secret": {"password": "..."}}',
    "action.http": '{"kind": "http_auth", "config": {"scheme": "bearer", "hosts": ["api.example.com"]}, '
    '"secret": {"token": "..."}}',
    "action.message": '{"kind": "slack_webhook", "secret": {"url": "https://hooks.slack.com/services/..."}} (or '
    'slack_bot with {"config": {"channel": "#support"}, "secret": {"token": "xoxb-..."}}; teams_webhook or webhook '
    'with {"secret": {"url": "https://..."}})',
    "action.add_row": '{"kind": "webhook", "secret": {"url": "https://hooks.zapier.com/..."}}',
}
TABLES_DIR = "data/tables"


def connection_variable(name: str) -> str:
    return "AGENTCANVAS_CONNECTION_" + re.sub(r"[^A-Za-z0-9]", "_", name).upper()


def settings(wf: Workflow) -> list[dict[str, Any]]:
    """The environment variables the workflow's steps that act read: {name, kind, required, where, value (its value in
    .env.example), example}. kind `connection`: needed to send, not for DEMO_MODE; `action`: a limit or a folder."""
    nodes, out = acting(wf), {}
    if not nodes:
        return []
    for n in nodes:
        name = str(n.config.get("connection") or "").strip()
        if name:
            var = connection_variable(name)
            out.setdefault(var, {"name": var, "kind": "connection", "required": True, "value": "",
                                 "where": f"the connection '{name}' that '{n.name}' sends through, as one line of JSON "
                                 "in single quotes (AgentCanvas never exports what a connection keeps)",
                                 "example": EXAMPLES.get(n.type, "")})  # fmt: skip
        elif n.type == "action.email":
            for var, value, where in (
                ("HOST", "", "the mail server the e-mail steps without a connection send through"),
                ("PORT", "587", "its port"),
                ("SECURITY", "starttls", "starttls, tls or none"),
                ("USERNAME", "", 'its user name ("none" when it asks for no sign-in)'),
                ("PASSWORD", "", 'its password ("none" when it asks for no sign-in)'),
                ("FROM", "", "the address the e-mails come from"),
            ):
                name = f"AGENTCANVAS_SMTP_{var}"
                out[name] = {"name": name, "kind": "connection", "required": True, "value": value, "where": where}
        elif n.type in ("action.add_row", "action.read_rows"):
            out["AGENTCANVAS_TABLES_DIR"] = {
                "name": "AGENTCANVAS_TABLES_DIR", "kind": "action", "required": False, "value": TABLES_DIR,
                "where": "the folder where a table is kept as a CSV file",
            }  # fmt: skip
    if any(n.type == "action.email" for n in nodes):
        out["AGENTCANVAS_ACTION_EMAIL_DOMAINS"] = {
            "name": "AGENTCANVAS_ACTION_EMAIL_DOMAINS", "kind": "action", "required": False, "value": "unset",
            "where": "the domains e-mail may go to, separated by commas (unset: any)",
        }  # fmt: skip
    out["AGENTCANVAS_MAX_ACTIONS_PER_RUN"] = {
        "name": "AGENTCANVAS_MAX_ACTIONS_PER_RUN", "kind": "action", "required": False,
        "value": str(acts.DEFAULT_LIMIT),
        "where": "the most actions (e-mails, requests, messages, rows) one run may make",
    }  # fmt: skip
    return list(out.values())


def hosts(wf: Workflow) -> list[tuple[str, str]]:
    """(address, why) of each web service an HTTP request step names: `make doctor` checks it is reachable."""
    return [
        (str(n.config["url"]), f"the HTTP request step '{n.name}'")
        for n in acting(wf)
        if n.type == "action.http" and n.config.get("url") and acts.url_host(str(n.config["url"]))
    ]


def example_addresses(wf: Workflow) -> set[str]:
    """The fields that hold an e-mail address: a made-up sentence there stops the step."""
    keys = ("to", "cc", "bcc", "reply_to")
    text = " ".join(str(n.config.get(k) or "") for n in acting(wf) if n.type == "action.email" for k in keys)
    return set(re.findall(r"state\.([A-Za-z_][A-Za-z0-9_]*)", text))


# -------------------------------------------------------------------------------------------------- gaps ----
def gaps(wf: Workflow) -> list[str]:
    """What is different about the steps that act in an export that ships our code for them, for `GAPS.md`."""
    nodes = acting(wf)
    if not nodes:
        return []
    names = ", ".join(f"'{n.name}'" for n in nodes)
    out = [
        f"Steps that send ({names}) run in this project with the same preview, limits and address checks as in "
        "AgentCanvas. Their connections come from the environment (see `.env.example`). Your organisation's safety "
        "rules, the audit log and the stop button stay behind: here each send is a line in the log. "
        "`make smoke` runs the flow once for real, so it sends; `DEMO_MODE=true` and the tests only show what would "
        "be sent."
    ]
    for n in nodes:
        table = str(n.config.get("table") or "").strip()
        if n.type == "action.add_row" and table:
            file = re.sub(r"[^A-Za-z0-9_.-]", "_", table).strip("._") or "table"
            out.append(
                f"'{n.name}' adds rows to the table '{table}'. This project has no AgentCanvas tables: it writes them "
                f"to the CSV file `{TABLES_DIR}/{file}.csv` (AGENTCANVAS_TABLES_DIR) on the machine it runs on. Keep "
                "that folder on a disk that outlives the container, and run one copy of the service or give each copy "
                "the same folder. To add rows to a spreadsheet or a database instead, give the step a webhook "
                "connection."
            )
        elif n.type == "action.read_rows":
            file = re.sub(r"[^A-Za-z0-9_.-]", "_", table).strip("._") or "table"
            out.append(
                f"'{n.name}' reads the table '{table}'. This project has no AgentCanvas tables: it reads the CSV file "
                f"`{TABLES_DIR}/{file}.csv` (AGENTCANVAS_TABLES_DIR). Download the table on the Tables page and put it "
                "there, or let this project's own Add row steps write it."
            )
    return out
