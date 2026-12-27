"""Deploy kit (S16, DEV-11): what an export needs to run as a service in the person's own environment.

The person picks a target (their laptop, a Linux server, Kubernetes, Cloud Run, AWS, Azure). The export then holds
the service (the same API as an AgentCanvas deployment), deploy files for that target only, four guides written for
this workflow (prerequisites, setup, deploy, verify and operate) with its names, keys and hosts filled in, `make
doctor` to check the environment first and `make smoke` to check the deployed service.

Every framework gets the kit. The service is written for the export's stack (`Stack`): a LangGraph graph
(`kit/app.py.tmpl`), a Python flow of another framework (`kit/flow_app.py.tmpl`: the OpenAI Agents SDK, CrewAI,
Google ADK, Pydantic AI, Agno, the Microsoft Agent Framework, Strands, LlamaIndex) or a TypeScript Mastra flow
(`kit/server.ts.tmpl`, on Node.js). The targets, guides, doctor and smoke are the same for all of them.

`kit.json` carries the workflow's facts to the generated scripts, so they stay plain files that need no
generation-time templating beyond the package name. AgentCanvas never holds the person's cloud credentials: every
cloud step runs on their machine with their own CLI.
"""

from __future__ import annotations

import json
import re
import shlex
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

from agentcanvas import cloudmodels, designs
from agentcanvas.adapters import actionkit
from agentcanvas.adapters.langchain.codegen import one_line
from agentcanvas.errors import InvalidInput
from agentcanvas.ir.contract import output_names
from agentcanvas.ir.models import SECRET_NAME, Workflow

KIT_DIR = Path(__file__).with_name("kit")  # the generated service, doctor and smoke, as templates
# Base images by version and digest, so a build next month gets the same bytes (bump them together, deliberately)
PYTHON_IMAGE = "python:3.12.16-slim@sha256:8523d6abeb48ceae0b7240d30c5808fc26cb79c1a635bacdf19cf3baecfbec07"
UV_IMAGE = "ghcr.io/astral-sh/uv:0.11.33@sha256:77280f2f771df71f90786c314fe1bbc1e023feac652969bbf139c280babf2eb7"
POSTGRES_IMAGE = "postgres:16.15-alpine@sha256:0cefaabd882e42bcb2a2f3dc56d3ce4770560ba62fd7f197f1a2e008fd5731ab"
CADDY_IMAGE = "caddy:2.11.7-alpine@sha256:eb4d35b7452d1ab6171fbdbe8d9275b2301dad6dad92115d91e19fb9b24d510f"
# a Mastra flow's service: Node.js 22.18+ runs TypeScript as it is (adapters/mastra/codegen.NODE_VERSION)
NODE_IMAGE = "node:22.23.5-alpine@sha256:1314fb30ec37592d5845e5a160d522c0e680972aa534549940b8d73bde88481a"
INTERRUPTING = {"core.approval", "core.human_input", "core.wait"}
AGENTS = {"core.agent", "agent.deep"}
MEMORY = {"core.memory_recall", "core.memory_remember", "core.memory_forget", "tool.memory", "backend.store"}

PROVIDER_HOSTS = {
    "openai": "api.openai.com",
    "anthropic": "api.anthropic.com",
    "google_genai": "generativelanguage.googleapis.com",
    "mistralai": "api.mistral.ai",
    "groq": "api.groq.com",
    "deepseek": "api.deepseek.com",
    "xai": "api.x.ai",
}
PROVIDER_KEYS = {  # provider -> (key variable, label)
    "openai": ("OPENAI_API_KEY", "OpenAI"),
    "azure_openai": ("AZURE_OPENAI_API_KEY", "Azure OpenAI"),
    "anthropic": ("ANTHROPIC_API_KEY", "Anthropic"),
    "google_genai": ("GOOGLE_API_KEY", "Google AI Studio"),
    "mistralai": ("MISTRAL_API_KEY", "Mistral AI"),
    "groq": ("GROQ_API_KEY", "Groq"),
    "deepseek": ("DEEPSEEK_API_KEY", "DeepSeek"),
    "xai": ("XAI_API_KEY", "xAI"),
}
LOCAL_PROVIDERS = {
    "ollama": "http://localhost:11434",
    "lmstudio": "http://localhost:1234/v1",
    "vllm": "http://localhost:8000/v1",
    "llamacpp": "http://localhost:8080/v1",
}


@dataclass(frozen=True)
class Tool:
    name: str
    command: list[str]
    why: str
    install: str
    optional: bool = False


@dataclass(frozen=True)
class Target:
    id: str
    label: str
    summary: str
    tools: list[Tool]
    deploy_env: list[tuple[str, str]]  # (variable, what it is) the deploy script needs
    database: str
    shared_database: bool  # several copies of the service run at once: conversations must live in Postgres
    sizing: str


DOCKER = Tool("docker", ["docker", "--version"], "builds the service's image", "https://docs.docker.com/get-docker/")
COMPOSE = Tool(
    "docker compose", ["docker", "compose", "version"], "starts the service and its database",
    "Docker Desktop includes it; on Linux install the docker-compose-plugin package",
)  # fmt: skip
MAKE = Tool("make", ["make", "--version"], "runs the commands in the guides", "macOS: xcode-select --install; "
            "Debian/Ubuntu: sudo apt install make; Windows: use WSL")  # fmt: skip
PYTHON = Tool(
    "python3", ["python3", "--version"], "runs make doctor and make smoke", "https://www.python.org/downloads/"
)
UV = Tool(
    "uv", ["uv", "--version"], "runs the tests and the service without Docker",
    "https://docs.astral.sh/uv/getting-started/installation/", optional=True,
)  # fmt: skip
NODE = Tool(
    "node", ["node", "--version"], "runs the tests and the service without Docker (Node.js 22.18 or later)",
    "https://nodejs.org/en/download", optional=True,
)  # fmt: skip

TARGETS: dict[str, Target] = {
    t.id: t
    for t in [
        Target(
            "local", "Your computer (Docker)", "The service and a Postgres database on your own computer.",
            [DOCKER, COMPOSE, MAKE, PYTHON, UV], [],
            "Postgres in Docker Compose (included)", False,
            "1 CPU and 1 GB of memory for the service is plenty to start.",
        ),
        Target(
            "server", "Linux server or VM with Docker",
            "The service, Postgres and Caddy (automatic HTTPS) on one Linux machine you control.",
            [DOCKER, COMPOSE, MAKE, PYTHON, UV],
            [("DOMAIN", "the public name of the server, e.g. agent.example.com, with a DNS A record pointing at it"),
             ("POSTGRES_PASSWORD", "a password for the bundled database (make setup fills one in)")],
            "Postgres in Docker Compose (included), or a managed Postgres via DATABASE_URL", False,
            "A 2 CPU / 4 GB machine runs the service, Postgres and Caddy comfortably.",
        ),
        Target(
            "kubernetes", "Kubernetes (Helm)", "A Helm chart: Deployment, Service, optional Ingress and autoscaling.",
            [DOCKER, MAKE, PYTHON, UV,
             Tool("kubectl", ["kubectl", "version", "--client"], "talks to your cluster",
                  "https://kubernetes.io/docs/tasks/tools/"),
             Tool("helm", ["helm", "version", "--short"], "installs the chart", "https://helm.sh/docs/intro/install/")],
            [("IMAGE_REPOSITORY", "your registry path for the image, e.g. ghcr.io/acme/support-bot"),
             ("K8S_NAMESPACE", "the namespace to deploy into (created if missing)"),
             ("INGRESS_HOST", "optional: a public host name; leave empty to reach the service inside the cluster")],
            "A managed Postgres your cluster can reach (DATABASE_URL)", True,
            "Requests 250m CPU / 512 Mi, limits 1 CPU / 1 Gi per pod; 2 replicas; autoscaling up to 5 on CPU.",
        ),
        Target(
            "cloudrun", "Google Cloud Run", "A Cloud Run service built with Cloud Build; keys in Secret Manager.",
            [MAKE, PYTHON, UV,
             Tool("gcloud", ["gcloud", "--version"], "builds and deploys on Google Cloud",
                  "https://cloud.google.com/sdk/docs/install")],
            [("GCP_PROJECT", "your Google Cloud project id"), ("GCP_REGION", "the region, e.g. europe-west1"),
             ("GCP_SERVICE_ACCOUNT", "optional: the account the service runs as (default: the project's compute "
              "account); the deploy lets it read the secrets")],
            "Cloud SQL for PostgreSQL (DATABASE_URL)", True,
            "1 CPU / 1 GiB per instance, 0 to 5 instances, 80 concurrent requests each.",
        ),
        Target(
            "aws", "AWS (ECS Fargate)", "An ECS Fargate service; the image in ECR, keys in Secrets Manager.",
            [DOCKER, MAKE, PYTHON, UV,
             Tool("aws", ["aws", "--version"], "pushes the image and deploys on AWS",
                  "https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html")],
            [("AWS_REGION", "the region, e.g. eu-west-1"), ("ECS_CLUSTER", "an existing ECS cluster name"),
             ("ECS_SUBNETS", "comma-separated subnet ids the service runs in"),
             ("ECS_SECURITY_GROUP", "a security group that allows inbound 8000 from your load balancer or callers"),
             ("ECS_EXECUTION_ROLE_ARN", "a task execution role that can pull from ECR and read the secret")],
            "Amazon RDS for PostgreSQL (DATABASE_URL)", True,
            "0.5 vCPU / 1 GB per task, 2 tasks; put an Application Load Balancer in front for HTTPS.",
        ),
        Target(
            "azure", "Azure Container Apps", "A Container App built in Azure Container Registry; keys as app secrets.",
            [MAKE, PYTHON, UV,
             Tool("az", ["az", "version"], "builds and deploys on Azure",
                  "https://learn.microsoft.com/cli/azure/install-azure-cli")],
            [("AZ_RESOURCE_GROUP", "an existing resource group"), ("AZ_ACR_NAME", "an Azure Container Registry name"),
             ("AZ_CONTAINERAPP_ENV", "an existing Container Apps environment")],
            "Azure Database for PostgreSQL (DATABASE_URL)", True,
            "0.5 CPU / 1 Gi per replica, 1 to 5 replicas on HTTP load; HTTPS is built in.",
        ),
    ]
}  # fmt: skip


# A Python flow of another framework (S25-S35): its runtime module, and where the generated flow and its object are
FLOW_STACKS: dict[str, tuple[str, str, str]] = {  # framework -> (label, module of src/<pkg>/, object)
    "openai_agents": ("the OpenAI Agents SDK", "flow", "FLOW"),
    "crewai": ("CrewAI", "flow", "CANVAS"),
    "google_adk": ("Google ADK", "workflow", "CANVAS"),
    "pydantic_ai": ("Pydantic AI", "workflow", "FLOW"),
    "agno": ("Agno", "workflow", "FLOW"),
    "microsoft_agent_framework": ("the Microsoft Agent Framework", "workflow", "FLOW"),
    "strands": ("Strands Agents", "workflow", "FLOW"),
    "llamaindex": ("LlamaIndex", "workflow", "FLOW"),
}
# the service's own packages in a Python flow's project: lower bounds, so uv resolves them with the framework's own
# pins (google-adk and crewai pin fastapi, starlette and uvicorn themselves); `make setup` locks the result
FLOW_SERVICE = ["fastapi>=0.115", "uvicorn[standard]>=0.30", "psycopg[binary]>=3.2"]
FLOW_SERVICE_DEV = ["httpx>=0.27"]  # FastAPI's TestClient, for tests/test_service.py


@dataclass
class Stack:
    """What the export's service is written in and runs: a LangGraph graph, a Python flow of another framework, or a
    TypeScript Mastra flow on Node.js."""

    kind: Literal["langgraph", "python", "node"]
    label: str  # the framework, as the guides name it
    framework: str = "langchain"  # the adapter id (a Python flow imports agentcanvas.adapters.<framework>.runtime)
    flow_module: str = ""  # a Python flow: src/<pkg>/<flow_module>.py holds `flow_object`
    flow_object: str = ""
    # a flow's model blocks as its host reaches them (openai_agents.packager.model_specs): model, base_url, key_env
    models: dict[str, dict[str, Any]] = field(default_factory=dict)


LANGGRAPH = Stack("langgraph", "LangGraph")


def stack_for(wf: Workflow, framework: str | None = None) -> Stack | None:
    """The stack an export of `wf` for `framework` (default: its own) runs on; None for a framework without a deploy
    kit (the Echo demo engine, a third-party adapter). Raises InvalidInput (P009) for a model a flow cannot reach, as
    the export does."""
    framework = framework or wf.framework
    if framework == "langchain":
        return LANGGRAPH
    if framework not in FLOW_STACKS and framework != "mastra":
        return None
    from agentcanvas.adapters.openai_agents.packager import model_specs

    models = model_specs(wf, backups=framework == "openai_agents")  # only the SDK's export keeps backup models
    if framework == "mastra":
        return Stack("node", "Mastra", "mastra", models=models)
    label, module, obj = FLOW_STACKS[framework]
    return Stack("python", label, framework, module, obj, models)


def flow_kit(
    wf: Workflow, framework: str, pkg: str, version: str, cases: list[dict[str, Any]], target: str
) -> tuple[dict[str, str], str]:
    """(the deploy kit's files, the README's section on them) of a flow framework's export for `target`."""
    stack = stack_for(wf, framework)
    assert stack is not None and stack.kind != "langgraph", framework
    if target not in TARGETS:
        raise InvalidInput(f"no deploy target '{target}'; one of {', '.join(TARGETS)}")
    f = facts(wf, pkg, version, cases, stack)
    kit = files(wf, f, TARGETS[target])
    return kit, readme_section(f, kit.pop("_readme_targets"))


def zip_mode(rel: str) -> int:
    """A file's mode in an export's zip: deploy scripts run as ./deploy.sh."""
    return (0o755 if rel.endswith(".sh") else 0o644) << 16


@dataclass
class Facts:
    """What the workflow needs from an environment, read from its IR."""

    name: str
    pkg: str
    slug: str
    version: str
    models: list[dict[str, Any]] = field(default_factory=list)
    env: list[dict[str, Any]] = field(default_factory=list)  # model keys and secrets the service reads
    hosts: list[dict[str, Any]] = field(default_factory=list)
    parts: list[dict[str, str]] = field(default_factory=list)  # agents in an environment of their own (S28)
    pauses: bool = False
    memory: bool = False
    chat: bool = False
    example_input: dict[str, Any] = field(default_factory=dict)
    example_context: dict[str, Any] = field(default_factory=dict)
    stack: Stack = field(default_factory=lambda: LANGGRAPH)
    demo_mocks: dict[str, list[Any]] = field(default_factory=dict)  # a flow's DEMO_MODE: replies per model block
    sends: list[str] = field(default_factory=list)  # the steps that act: a real run sends something
    tables: bool = False  # one of them keeps its rows in a CSV file here
    python_helper: bool = False  # a Mastra flow with Python workspace code or knowledge search (python/sidecar.py)

    @property
    def needs_database(self) -> bool:
        return self.pauses or self.memory or self.chat

    @property
    def postgres(self) -> bool:
        """The service keeps its state in Postgres when DATABASE_URL is set (a Mastra service keeps files)."""
        return self.stack.kind != "node"

    @property
    def single_copy(self) -> bool:
        """Paused runs live on the service's own disk, so the deploy files run one copy of it."""
        return not self.postgres and self.needs_database

    @property
    def kit_dir(self) -> str:
        """Where doctor, smoke and kit.json are in the export: next to the Python service, or in kit/."""
        return "kit" if self.stack.kind == "node" else f"src/{self.pkg}"

    @property
    def local_store(self) -> str:
        """Where the service keeps its state without DATABASE_URL."""
        if self.stack.kind == "langgraph":
            return "a SQLite file on this machine (SQLITE_PATH)"
        return "files on this machine (RUNS_DIR)"


def _walk(wf: Workflow) -> tuple[list[Any], list[Any]]:
    nodes, resources = list(wf.nodes), list(wf.resources)
    for n in wf.nodes:
        if n.type == "core.subgraph":
            try:
                inner = _walk(wf.subworkflow(n))
            except Exception:  # noqa: BLE001 - an invalid subgraph cannot be exported anyway
                continue
            nodes += inner[0]
            resources += inner[1]
    return nodes, resources


def _secret_names(value: Any, key: str = "$secret") -> set[str]:
    if isinstance(value, dict):
        if isinstance(value.get(key), str):
            name = value[key]
            if not SECRET_NAME.fullmatch(name):  # it becomes a shell and Makefile variable in the export
                raise InvalidInput(f"{key[1:]} name {name!r} is not a variable name (letters, digits and _)")
            return {name}
        return set().union(*(_secret_names(v, key) for v in value.values())) if value else set()
    if isinstance(value, list):
        return set().union(*(_secret_names(v, key) for v in value)) if value else set()
    return set()


def _var_names(value: Any) -> set[str]:
    """The project variables (`{"$var": NAME}`, DEV-2) the workflow uses: environment variables of the export."""
    return _secret_names(value, "$var")


def _host(url: str) -> tuple[str, int] | None:
    u = urlparse(url if "://" in url else f"https://{url}")
    if not u.hostname or "{" in u.hostname:
        return None
    return u.hostname, u.port or (80 if u.scheme == "http" else 443)


def _request_body(f: Facts) -> str:
    body: dict[str, Any] = {"input": f.example_input}
    if f.example_context:
        body["context"] = f.example_context
    return json.dumps(body, ensure_ascii=False)


def _example_context(wf: Workflow, cases: list[dict[str, Any]]) -> dict[str, Any]:
    """Context for `make smoke` and the service tests: the first test case's, else a value per required input field
    (a required one missing makes the service answer 400)."""
    fields = [c for c in wf.context.fields if c.source == "input"]
    for c in cases:
        if isinstance(c.get("context"), dict) and c["context"]:
            return {k: v for k, v in c["context"].items() if any(f.name == k for f in fields)}
    out: dict[str, Any] = {}
    for f in fields:
        if f.required:
            kind = (f.type or {}).get("type", "string")
            out[f.name] = 1 if kind in ("number", "integer") else True if kind == "boolean" else f"example-{f.name}"
    return out


def _hinted(schema: dict[str, Any]) -> Any:
    """A value the channel's JSON Schema suggests: `examples`, `default`, or the first of `enum`; None if it has none."""
    if isinstance(schema.get("examples"), list) and schema["examples"]:
        return schema["examples"][0]
    if schema.get("default") not in (None, ""):
        return schema["default"]
    if isinstance(schema.get("enum"), list) and schema["enum"]:
        return schema["enum"][0]
    return None


EXAMPLE_ADDRESS = "person@example.com"


def _sample_input(wf: Workflow) -> dict[str, Any]:
    """The workflow's sample input (`metadata.sample_input`), or its template's (`metadata.gallery.sample_input`)."""
    meta = wf.metadata if isinstance(wf.metadata, dict) else {}
    gallery = meta.get("gallery")
    for found in (meta.get("sample_input"), gallery.get("sample_input") if isinstance(gallery, dict) else None):
        if isinstance(found, dict) and found:
            return found
    return {}


def _example(wf: Workflow, cases: list[dict[str, Any]]) -> dict[str, Any]:
    """An input for `make smoke`: the first saved test case's, or one value per input channel (the sample input's,
    else what the channel's type suggests, else a made-up one)."""
    for c in cases:
        if isinstance(c.get("input"), dict) and c["input"]:
            return c["input"]
    sample = _sample_input(wf)
    wanted = set(wf.settings.input_channels or [])
    addresses = actionkit.example_addresses(wf)
    out: dict[str, Any] = {}
    for ch in wf.state.channels:
        if (wanted and ch.name not in wanted) or (not wanted and ch.io not in ("in", "inout")):
            continue
        if ch.name in sample:
            out[ch.name] = sample[ch.name]
            continue
        kind = (ch.type or {}).get("type", "string")
        hinted = _hinted(ch.type or {})
        if (
            hinted is not None
        ):  # the channel's own example, default or first allowed value: a made-up string may not parse
            out[ch.name] = hinted
        elif kind == "string" and ch.name in addresses:  # an e-mail step sends there: a sentence is no address
            out[ch.name] = EXAMPLE_ADDRESS
        elif ch.reducer == "add_messages":
            out[ch.name] = [{"role": "user", "content": "Hello! What can you do?"}]
        elif kind == "boolean":
            out[ch.name] = True
        elif kind in ("number", "integer"):
            out[ch.name] = 1
        elif kind == "array":
            out[ch.name] = ["example"]
        elif kind == "object":
            out[ch.name] = {}
        else:
            out[ch.name] = f"An example {ch.description or ch.name}".strip()
    return out


def first_run(wf: Workflow, pkg: str, cases: list[dict[str, Any]]) -> str:
    """The commands that run an exported Python project once, as its README gives them (`src/` holds the packages, and
    is not installed: PYTHONPATH names it)."""
    request = json.dumps({"input": _example(wf, cases)}, ensure_ascii=False)
    if len(request) > 400:  # a long saved case is in tests/test_cases.json
        request = json.dumps({"input": _example(wf, [])}, ensure_ascii=False)
    return f"""```bash
uv sync
cp .env.example .env    # then fill in your keys (or DEMO_MODE=true: made-up replies, no keys)
PYTHONPATH=src uv run python -m {pkg} {shlex.quote(request)}
```"""


def facts(
    wf: Workflow, pkg: str, version: str, cases: list[dict[str, Any]] | None = None, stack: Stack | None = None
) -> Facts:
    """What `wf` needs from an environment; `stack` (default LangGraph) is what the export's service runs on."""
    stack = stack or LANGGRAPH
    nodes, resources = _walk(wf)
    # the name heads comments in shell, YAML and Makefiles: one line, no trailing \ joining the next line
    f = Facts(name=one_line(wf.name).rstrip("\\ ") or pkg, pkg=pkg, slug=pkg.replace("_", "-"), version=version)
    f.stack = stack
    env: dict[str, dict[str, Any]] = {}
    hosts: dict[str, dict[str, Any]] = {}
    for r in resources:
        cfg = r.config or {}
        if r.type == "model.chat":
            model = str(cfg.get("model", ""))
            provider = model.partition(":")[0]
            f.models.append({"resource": r.name, "model": model, "config": cfg})
            secret_key = _secret_names(cfg.get("api_key"))
            if provider in PROVIDER_KEYS and not secret_key and not cfg.get("base_url"):  # never to another address
                var, label = PROVIDER_KEYS[provider]
                env.setdefault(var, {"name": var, "kind": "model_key", "required": True,
                                     "where": f"an API key from your {label} account"})  # fmt: skip
            base = cfg.get("base_url") or LOCAL_PROVIDERS.get(provider)
            cloud_host = cloudmodels.host(model, cfg, {})  # AWS Bedrock, Vertex AI: the block's region's address
            host = (
                _host(str(base)) if base
                else _host(f"https://{cloud_host}") if cloud_host
                else (_host(PROVIDER_HOSTS[provider]) if provider in PROVIDER_HOSTS else None)
            )  # fmt: skip
            if host:
                hosts.setdefault(host[0], {"host": host[0], "port": host[1], "kind": "model",
                                           "why": f"the AI model {model}"})  # fmt: skip
        elif r.type == "mcp.server" and cfg.get("transport", "http") == "http" and cfg.get("url"):
            if host := _host(str(cfg["url"])):
                hosts.setdefault(host[0], {"host": host[0], "port": host[1], "kind": "tool",
                                           "why": f"the app connector (MCP) '{r.name}'"})  # fmt: skip
        elif r.type == "tool.http":
            allowed = cfg.get("allowed_domains")
            for d in [cfg.get("url"), *(allowed if isinstance(allowed, list) else [])]:
                if isinstance(d, str) and (host := _host(d.removeprefix("*."))):
                    hosts.setdefault(host[0], {"host": host[0], "port": host[1], "kind": "tool",
                                               "why": f"the web API tool '{r.name}'"})  # fmt: skip
        if r.type in MEMORY:
            f.memory = True
    for name in sorted(_secret_names(wf.model_dump(mode="json"))):
        env.setdefault(name, {"name": name, "kind": "secret", "required": True,
                              "where": f"the value of the project secret {name} in AgentCanvas (Workspace → "
                              "Secrets); AgentCanvas never exports secret values"})  # fmt: skip
    for name in sorted(_var_names(wf.model_dump(mode="json"))):
        env.setdefault(name, {"name": name, "kind": "variable", "required": True,
                              "where": f"the value of the project variable {name} for the environment this runs as, "
                              "in AgentCanvas (Settings → Variables)"})  # fmt: skip
    for n in nodes:
        if n.type in INTERRUPTING or (n.type in AGENTS and n.config.get("approve_tools")):
            f.pauses = True
        fw = designs.AGENT_FRAMEWORKS.get(str(n.engine)) if n.type in designs.DESIGN_TYPES else None
        if fw is not None and fw.own_env:
            f.parts.append({"name": n.name, "framework": fw.id, "label": fw.label})
        if n.type == "agent.a2a" and n.config.get("url") and (host := _host(str(n.config["url"]))):
            hosts.setdefault(host[0], {"host": host[0], "port": host[1], "kind": "agent",
                                       "why": f"the remote agent (A2A) '{n.name}'"})  # fmt: skip
        if n.type in MEMORY:
            f.memory = True
    f.chat = any(c.reducer == "add_messages" and c.io in ("in", "inout") for c in wf.state.channels)
    if stack.kind != "langgraph":  # a flow starts afresh each run: only a pause outlives a request
        f.chat = f.memory = False
        f.parts = []
        for spec in stack.models.values():  # the key variable each model block's host reads (MODEL_API_KEY, ...)
            for one in [spec, *spec.get("fallbacks", [])]:
                if one["key_env"] not in env:
                    why = "a backup model's key" if one is not spec else f"the key of the server at {one['base_url']}"
                    env[one["key_env"]] = {"name": one["key_env"], "kind": "model_key", "required": False,
                                           "where": f"optional: {why}, if it needs one"}  # fmt: skip
        f.demo_mocks = demo_mocks(wf, stack)
        f.python_helper = stack.kind == "node" and needs_python(wf)
    for v in actionkit.settings(wf):
        env.setdefault(v["name"], v)
    for url, why in actionkit.hosts(wf):
        if host := _host(url):
            hosts.setdefault(host[0], {"host": host[0], "port": host[1], "kind": "action", "why": why})
    f.sends = [n.name for n in actionkit.acting(wf)]
    f.tables = any(v["name"] == "AGENTCANVAS_TABLES_DIR" for v in env.values())
    f.env, f.hosts = list(env.values()), list(hosts.values())
    f.example_input = _example(wf, cases or [])
    f.example_context = _example_context(wf, cases or []) if stack.kind == "langgraph" else {}
    return f


DEMO_REPLY = "Demo reply (no model key configured)."
PYTHON_HELPER = {"tool.python", "core.script", "knowledge.search"}  # what a Mastra flow runs in python/sidecar.py


def needs_python(wf: Workflow) -> bool:
    """Whether a Mastra export holds python/: Python code, knowledge search, or steps that act (the helper sends)."""
    return bool(actionkit.acting(wf)) or any(
        el.type in PYTHON_HELPER and not (el.type == "core.script" and el.config.get("language") == "javascript")
        for el in [*wf.nodes, *wf.resources]
    )


GUARDRAIL_PASS = json.dumps({"valid": True, "feedback": None})  # CrewAI's LLMGuardrailResult: the check is content


def demo_mocks(wf: Workflow, stack: Stack) -> dict[str, list[Any]]:
    """A flow's DEMO_MODE replies, one per model block: text, or a JSON value shaped as the typed answer of a step the
    block serves, so the step can read it. Never a tool call (a saved case's replies fit that case's path only: after
    an approval the run may take another). A CrewAI task's guardrail asks the task's own model for a verdict, so that
    block's reply carries one next to its text (ScriptedLLM, adapters/crewai/packager.py): with the text alone every
    check fails, and so does every demo run."""
    by_id = {r.id: r.name for r in wf.resources if r.type == "model.chat"}
    typed: dict[str, str] = {}
    checked: set[str] = set()
    for e in wf.edges:
        if e.kind != "wiring" or e.source.node not in by_id or (e.target.port or "") != "model":
            continue
        node = next((n for n in wf.nodes if n.id == e.target.node), None)
        schema = (node.config.get("response_format") or node.config.get("response_schema")) if node else None
        if isinstance(schema, dict) and by_id[e.source.node] not in typed:
            typed[by_id[e.source.node]] = json.dumps(_demo_value(schema))
        if node and node.type.startswith("crewai.") and _has_guardrail(node.config):
            checked.add(by_id[e.source.node])
    texts = {name: typed.get(name, DEMO_REPLY) for name in stack.models}
    return {name: [{"content": text, "guardrail": GUARDRAIL_PASS} if name in checked else text]
            for name, text in texts.items()}  # fmt: skip


def _has_guardrail(config: dict[str, Any]) -> bool:
    """A task block's guardrail, or one on a task of a crew block (adapters/crewai/codegen.py writes both)."""
    tasks = config.get("tasks") or []
    return bool(config.get("guardrail") or any(isinstance(t, dict) and t.get("guardrail") for t in tasks))


def _demo_value(schema: dict[str, Any], depth: int = 0) -> Any:
    """A value the JSON Schema accepts: its example, default or first allowed value, else the simplest of its type."""
    hinted = _hinted(schema)
    if hinted is not None or depth > 6:
        return hinted
    if "const" in schema:
        return schema["const"]
    for key in ("anyOf", "oneOf"):
        if isinstance(schema.get(key), list) and schema[key]:
            return _demo_value(schema[key][0], depth + 1)
    kind = schema.get("type", "object" if "properties" in schema else "string")
    if isinstance(kind, list):
        kind = next((k for k in kind if k != "null"), "null")
    if kind == "object":
        props = schema.get("properties") or {}
        return {k: _demo_value(v if isinstance(v, dict) else {}, depth + 1) for k, v in props.items()}
    if kind == "array":
        items = schema.get("items")
        return [_demo_value(items, depth + 1)] if isinstance(items, dict) and schema.get("minItems") else []
    return {"boolean": True, "integer": 1, "number": 1, "null": None}.get(kind, "demo")


def kit_json(wf: Workflow, f: Facts, target: Target) -> str:
    s = wf.settings
    outputs = output_names(wf)
    tools = [{"name": t.name, "command": t.command, "why": t.why, "optional": t.optional} for t in tools_of(f, target)]
    env = [*f.env, *({"name": n, "kind": "deploy", "required": not w.startswith("optional"), "where": w}
                     for n, w in target.deploy_env)]  # fmt: skip
    if f.stack.kind == "langgraph":
        models = [{"resource": m["resource"], "model": m["model"], "config": m["config"]} for m in f.models]
    else:  # a flow reaches each model over the OpenAI chat-completions API (`make doctor ARGS=--live` calls it)
        models = [{"resource": name, "model": m["model"], "base_url": m["base_url"], "key_env": m["key_env"]}
                  for name, m in f.stack.models.items()]  # fmt: skip
    return json.dumps(
        {
            "name": f.name, "slug": f.slug, "version": f.version, "target": target.id,
            "stack": f.stack.kind, "framework": f.stack.label, "postgres": f.postgres, "single_copy": f.single_copy,
            "local_store": f.local_store, "env": env, "hosts": f.hosts, "tools": tools, "models": models,
            "demo_mocks": f.demo_mocks,
            "needs_database": f.needs_database, "example_input": f.example_input, "parts": f.parts,
            "example_context": f.example_context, "sends": f.sends,
            "node_ids": {n.name: n.id for n in wf.nodes}, "output_channels": outputs,
            "context_fields": [{"name": c.name, "source": c.source, "required": c.required}
                               for c in wf.context.fields],
            "recursion_limit": s.recursion_limit,
            # the per-run limits of the workflow budget (the service enforces them; agentcanvas/.../spend.py)
            "budget": {k: v for k, v in (s.budget.model_dump() if s.budget else {}).items()
                       if k in ("max_tokens", "max_cost_usd", "max_seconds") and v is not None},
            "error_routes": any(n.policies and n.policies.error_route for n in wf.nodes),
        },
        indent=2,
        ensure_ascii=False,
    ) + "\n"  # fmt: skip


def service_vars(f: Facts) -> list[str]:
    """The variables the running service reads (what the deploy scripts hand to the platform)."""
    return ["API_KEYS", *(["DATABASE_URL"] if f.postgres else []), *(v["name"] for v in f.env)]


def tools_of(f: Facts, target: Target) -> list[Tool]:
    """The target's tools; a Node.js service is tested and run without Docker by node instead of uv."""
    if f.stack.kind != "node":
        return list(target.tools)
    return [NODE if t is UV else t for t in target.tools]


# ------------------------------------------------------------------------------------------------ files ----
def _template(name: str, pkg: str, **more: str) -> str:
    text = (KIT_DIR / name).read_text(encoding="utf-8").replace("__PKG__", pkg)
    for key, value in more.items():
        text = text.replace(f"__{key}__", value)
    return text


def env_example(f: Facts, target: Target) -> str:
    lines = [
        "# Settings for the service. `make setup` copies this file to .env with a fresh API key; then fill in",
        "# the empty values (docs/2-SETUP.md). Never commit .env.",
        "",
        "# The keys callers send as `Authorization: Bearer <key>` (comma-separated; rotate by adding a new one first)",
        "API_KEYS=",
    ]
    keys = [v for v in f.env if v["kind"] == "model_key"]
    if keys:
        lines += ["", "# AI model keys"] + [f"# {v['where']}\n{v['name']}=" for v in keys]
    secrets = [v for v in f.env if v["kind"] == "secret"]
    if secrets:
        lines += ["", "# Secrets the workflow uses (copy the values from AgentCanvas → Workspace → Secrets)"]
        lines += [f"{v['name']}=" for v in secrets]
    variables = [v for v in f.env if v["kind"] == "variable"]
    if variables:
        lines += ["", "# Variables the workflow uses: the values of the environment this runs as (AgentCanvas →",
                  "# Settings → Variables)"]  # fmt: skip
        lines += [f"{v['name']}=" for v in variables]
    connections = [v for v in f.env if v["kind"] == "connection"]
    if connections:
        lines += ["", "# What the steps that send something send through (DEMO_MODE=true sends nothing and needs none)"]
        for v in connections:
            lines += [f"# {one_line(v['where'])}"]
            lines += [f"#   {v['name']}='{v['example']}'"] if v.get("example") else []
            lines += [f"{v['name']}={v['value']}"]
    limits = [v for v in f.env if v["kind"] == "action"]
    if limits:
        lines += ["", "# Limits and folders of those steps"]
        lines += [line for v in limits for line in (f"# {v['where']}", f"{v['name']}={v['value']}")]
    if f.stack.kind != "langgraph" and f.stack.models:
        lines += ["", "# Optional: another model or address for a model block (any OpenAI-compatible server), e.g."]
        lines += [f"# {name.upper()}_MODEL=  {name.upper()}_BASE_URL=" for name in f.stack.models]
        lines += ["# MODEL_BASE_URL= (every block)"]
    if f.postgres:
        kept = "conversations and memories" if f.stack.kind == "langgraph" else "paused runs"
        lines += ["", f"# Database: Postgres keeps {kept} (see docs/1-PREREQUISITES.md#data)"]
        if target.id in ("local", "server"):
            lines += ["# Docker Compose sets DATABASE_URL to its own Postgres; set it here only to use another one."]
            lines += ["POSTGRES_PASSWORD="] if target.id == "server" else []
        lines += ["DATABASE_URL="]
    if f.stack.kind == "langgraph":
        lines += ["# Without DATABASE_URL: a SQLite file (one machine only)", "SQLITE_PATH=data/checkpoints.sqlite"]
    else:
        lines += ["", "# Paused runs (approvals, questions) are kept as files here"
                  + (" without DATABASE_URL (one machine only)" if f.postgres else " (one copy of the service)"),
                  "RUNS_DIR=data/runs"]  # fmt: skip
    if target.deploy_env:
        lines += ["", f"# Deploying to {target.label}"]
        lines += [f"# {w}\n{n}=" for n, w in target.deploy_env if n != "POSTGRES_PASSWORD"]
    lines += [
        "",
        "# Optional",
        "PORT=8000",
        "LOG_LEVEL=INFO",
        "RUN_TIMEOUT_SECONDS=300",
        "# DEMO_MODE=true answers with canned replies instead of calling AI models (for a first try without keys)",
        "DEMO_MODE=false",
        "# FEEDBACK_FILE=data/feedback.jsonl",
    ]
    if f.stack.kind == "langgraph":
        lines += ["LANGSMITH_TRACING=false", "LANGSMITH_API_KEY="]
    return "\n".join(lines) + "\n"


def dockerfile(f: Facts) -> str:
    """The service's image for the export's stack."""
    if f.stack.kind == "node":
        return node_dockerfile(f)
    return python_dockerfile(f.pkg, f.parts if f.stack.kind == "langgraph" else None)


PYTHON_HEALTHCHECK = [
    "python",
    "-c",
    "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4)",
]
NODE_HEALTHCHECK = [
    "node",
    "-e",
    "fetch('http://127.0.0.1:8000/healthz').then((r) => process.exit(r.ok ? 0 : 1), () => process.exit(1))",
]


def healthcheck(f: Facts) -> list[str]:
    return NODE_HEALTHCHECK if f.stack.kind == "node" else PYTHON_HEALTHCHECK


def node_dockerfile(f: Facts) -> str:
    """A Mastra flow's service on Node.js, which runs the TypeScript as it is; the flow's Python helper (workspace
    tools, code steps, knowledge search) in a Python environment of its own when the flow has one."""
    python = ""
    if f.python_helper:
        python = """
# The flow's Python helper (python/sidecar.py: workspace tools, code steps, knowledge search) and its packages
RUN apk add --no-cache python3 && python3 -m venv /opt/helper
COPY python/requirements.txt ./python/requirements.txt
RUN /opt/helper/bin/pip install --no-cache-dir -r python/requirements.txt
ENV PYTHON=/opt/helper/bin/python
COPY python ./python"""
    return f"""# The service: port 8000, a non-root user, a health check. Build: docker build -t {f.slug} .
FROM {NODE_IMAGE}
ENV NODE_ENV=production NODE_NO_WARNINGS=1 RUNS_DIR=/app/data/runs
WORKDIR /app
# package-lock.json pins every package: the set AgentCanvas tests the flow with
COPY package.json package-lock.json ./
RUN npm ci --omit=dev --no-audit --no-fund{python}
COPY src ./src
COPY kit/kit.json ./kit/kit.json
COPY workflow.ir.json ./
RUN adduser -D -u 10001 app && mkdir -p /app/data && chown app /app/data
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \\
  CMD {json.dumps(NODE_HEALTHCHECK)}
CMD ["node", "src/server.ts", "--port", "8000"]
"""


def python_dockerfile(pkg: str, parts: list[dict[str, str]] | None = None) -> str:
    part_lines = ""
    if parts:  # S28: each framework that clashes with LangGraph gets its own environment, inside the same image
        names = " ".join(p["name"] for p in parts)
        part_lines = f"""
# Parts of this mixed flow, each in its own Python environment ({", ".join(f"{p['name']}: {p['label']}" for p in parts)})
COPY parts ./parts
RUN for p in {names}; do uv venv parts/$p/.venv && uv pip install --python parts/$p/.venv/bin/python \\
      -r parts/$p/requirements.txt || exit 1; done"""
    return f"""# The service: port 8000, a non-root user, a health check. Build: docker build -t {pkg.replace("_", "-")} .
FROM {PYTHON_IMAGE}
COPY --from={UV_IMAGE} /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never \\
    PYTHONUNBUFFERED=1 PYTHONPATH=/app/src PATH=/app/.venv/bin:$PATH
WORKDIR /app
# uv.lock (written by `make setup`, `make install` or `uv lock`) pins every package; without it uv resolves afresh
COPY pyproject.toml uv.lock* ./
RUN uv sync --no-dev --no-install-project $([ -f uv.lock ] && echo --locked){part_lines}
COPY src ./src
COPY workflow.ir.json ./
RUN useradd --uid 10001 --create-home app && mkdir -p /app/data && chown app /app/data
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \\
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4)"]
CMD ["uvicorn", "{pkg}.app:app", "--host", "0.0.0.0", "--port", "8000", "--app-dir", "src", "--proxy-headers"]
"""


DOCKERIGNORE = ".env\n.venv/\nparts/*/.venv/\n**/__pycache__/\ndata/\n.runs/\nnode_modules/\n.git/\n"


def makefile(f: Facts, target: Target) -> str:
    logs = {
        "local": "docker compose --env-file .env -f deploy/local/docker-compose.yml logs -f app",
        "server": "docker compose --env-file .env -f deploy/server/docker-compose.yml logs -f app",
        "kubernetes": f"kubectl -n $${{K8S_NAMESPACE:-default}} logs -f deploy/{f.slug}",
        "cloudrun": f"gcloud run services logs tail {f.slug} --region $$GCP_REGION --project $$GCP_PROJECT",
        "aws": f"aws logs tail /ecs/{f.slug} --follow --region $$AWS_REGION",
        "azure": f"az containerapp logs show -n {f.slug} -g $$AZ_RESOURCE_GROUP --follow",
    }[target.id]
    parts_install = parts_cmd = ""
    if f.parts:  # S28: and each part's, in an environment of its own
        parts_install = ", and each framework part's in its own environment"
        parts_cmd = (
            "\n\t@for p in $(PARTS); do uv venv -q --allow-existing parts/$$p/.venv && "
            "uv pip install -q --python parts/$$p/.venv/bin/python -r parts/$$p/requirements.txt || exit 1; done"
        )
    kit = f.kit_dir.replace(f"src/{f.pkg}", "src/$(PKG)")
    if f.stack.kind == "node":
        helper = (
            "\n\t@if [ -f python/requirements.txt ]; then python3 -m venv .venv && "
            ".venv/bin/pip install -q -r python/requirements.txt; fi"
        )
        setup, install = "", f"npm ci --no-audit --no-fund{helper}"
        installs = "install the service's packages (needs Node.js and npm; the Python helper's with python3)"
        test = gate = "PYTHON=$$([ -x .venv/bin/python ] && echo .venv/bin/python || echo python3) npm test"
        run = "PYTHON=$$([ -x .venv/bin/python ] && echo .venv/bin/python || echo python3) node src/server.ts"
        tested = "the flow loads, the saved test cases pass and the service answers the API, offline"
    else:
        setup, install = "\n\tuv lock -q", f"uv sync{parts_cmd}"
        installs = f"install the service's Python packages (needs uv){parts_install}"
        test, run = "uv run pytest -q", "uv run uvicorn $(PKG).app:app --app-dir src"
        if f.stack.kind == "langgraph":
            gate = "uv run pytest -q tests/test_smoke.py tests/test_service.py"
            tested = "the graph builds and the saved test cases pass, offline"
        else:
            gate = test
            tested = "the flow loads, the saved test cases pass and the service answers the API, offline"
    lock = ", and lock the packages (uv.lock)" if setup else ""
    return f"""# {f.name}: the commands the guides in docs/ use. `make` lists them.
PKG := {f.pkg}{f"{chr(10)}PARTS := {' '.join(p['name'] for p in f.parts)}" if f.parts else ""}
URL ?= http://localhost:8000
SHELL := /bin/bash

.PHONY: help doctor setup install test gate run deploy smoke logs
help:  ## list the commands
\t@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | sed -E 's/:.*## /\\t/'

doctor:  ## check this environment has everything (ARGS=--live also tries each model key)
\t@python3 {kit}/checks.py $(ARGS)

setup:  ## create .env with a fresh API key (then fill in the empty values){lock}
\t@python3 {kit}/checks.py --init{setup}

install:  ## {installs}
\t{install}

test: install  ## {tested}
\t{test}

gate: install  ## the release gate: every saved test case passes, and the service answers the API
\t{gate}

run: install  ## run the service here without Docker, on PORT (default 8000)
\tset -a; source .env; set +a; {run}{" --port $${PORT:-8000}" if f.stack.kind != "node" else ""}

deploy:  ## deploy to {target.label}
\tbash deploy/{target.id}/deploy.sh

smoke:  ## call the deployed service once: make smoke URL=https://...
\t@python3 {kit}/smoke.py $(URL)

logs:  ## follow the service's logs
\tset -a; source .env; set +a; {logs}
"""


# --------------------------------------------------------------------------------------------- targets ----
def _load_env_sh() -> str:
    return 'cd "$(dirname "$0")/../.."\n[ -f .env ] || { echo "No .env: run make setup first"; exit 1; }\nset -a; . ./.env; set +a\n'


def target_files(f: Facts, target: Target) -> dict[str, str]:
    slug, svc_vars = f.slug, service_vars(f)
    secret_vars = [v for v in svc_vars if v != "DATABASE_URL"]
    stored = [*secret_vars, *(["DATABASE_URL"] if f.postgres else [])]  # what the platform's secret store holds
    most = 1 if f.single_copy else 5  # paused runs on the service's own disk: one copy keeps them all
    if target.id in ("local", "server"):
        return _compose_files(f, target)
    if target.id == "kubernetes":
        return _helm_files(f)
    if target.id == "cloudrun":
        sets = ",".join(f"{v}={slug}-{v.lower().replace('_', '-')}:latest" for v in stored)
        return {
            "deploy/cloudrun/deploy.sh": f"""#!/usr/bin/env bash
# Build with Cloud Build, keep the settings in Secret Manager and deploy to Cloud Run (docs/3-DEPLOY.md).
set -euo pipefail
{_load_env_sh()}: "${{GCP_PROJECT:?set GCP_PROJECT in .env}}" "${{GCP_REGION:?set GCP_REGION in .env}}"
REPO=${{ARTIFACT_REPO:-agentcanvas}}
IMAGE="$GCP_REGION-docker.pkg.dev/$GCP_PROJECT/$REPO/{slug}:${{TAG:-$(date +%Y%m%d-%H%M%S)}}"
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com \\
  secretmanager.googleapis.com --project "$GCP_PROJECT"
gcloud artifacts repositories describe "$REPO" --location "$GCP_REGION" --project "$GCP_PROJECT" >/dev/null 2>&1 ||
  gcloud artifacts repositories create "$REPO" --repository-format docker --location "$GCP_REGION" --project "$GCP_PROJECT"
gcloud builds submit --tag "$IMAGE" --project "$GCP_PROJECT" .
# the service runs as this account; it must be able to read the secrets below
SA=${{GCP_SERVICE_ACCOUNT:-$(gcloud projects describe "$GCP_PROJECT" --format 'value(projectNumber)')-compute@developer.gserviceaccount.com}}
for var in {" ".join(stored)}; do
  name="{slug}-$(echo "$var" | tr 'A-Z_' 'a-z-')"
  value="${{!var:-}}"
  [ -n "$value" ] || {{ [ "$var" = DATABASE_URL ] && value="unset"; }} || {{ echo "$var is empty in .env"; exit 1; }}
  gcloud secrets describe "$name" --project "$GCP_PROJECT" >/dev/null 2>&1 ||
    gcloud secrets create "$name" --replication-policy automatic --project "$GCP_PROJECT"
  printf %s "$value" | gcloud secrets versions add "$name" --data-file=- --project "$GCP_PROJECT" >/dev/null
  gcloud secrets add-iam-policy-binding "$name" --member "serviceAccount:$SA" \\
    --role roles/secretmanager.secretAccessor --project "$GCP_PROJECT" >/dev/null
done
gcloud run deploy {slug} --image "$IMAGE" --region "$GCP_REGION" --project "$GCP_PROJECT" \\
  --port 8000 --cpu 1 --memory 1Gi --min-instances 0 --max-instances {most} --concurrency 80 --timeout 600 \\
  --allow-unauthenticated --service-account "$SA" --set-secrets "{sets}"
echo "Deployed. Next: make smoke URL=$(gcloud run services describe {slug} --region "$GCP_REGION" \\
  --project "$GCP_PROJECT" --format 'value(status.url)')"
""",
        }
    if target.id == "aws":
        secrets = ",\n".join(f'        {{"name": "{v}", "valueFrom": "$SECRET_ARN:{v}::"}}' for v in stored)
        task = f"""{{
  "family": "{slug}",
  "requiresCompatibilities": ["FARGATE"],
  "networkMode": "awsvpc",
  "cpu": "512",
  "memory": "1024",
  "executionRoleArn": "$ECS_EXECUTION_ROLE_ARN",
  "containerDefinitions": [
    {{
      "name": "{slug}",
      "image": "$IMAGE",
      "essential": true,
      "portMappings": [{{"containerPort": 8000, "protocol": "tcp"}}],
      "secrets": [
{secrets}
      ],
      "healthCheck": {{
        "command": {json.dumps(["CMD", *healthcheck(f)])},
        "interval": 30, "timeout": 5, "retries": 3, "startPeriod": 20
      }},
      "logConfiguration": {{
        "logDriver": "awslogs",
        "options": {{"awslogs-group": "/ecs/{slug}", "awslogs-region": "$AWS_REGION", "awslogs-stream-prefix": "app",
                    "awslogs-create-group": "true"}}
      }}
    }}
  ]
}}
"""
        return {
            "deploy/aws/task-definition.json": task,
            "deploy/aws/deploy.sh": f"""#!/usr/bin/env bash
# Push the image to ECR, keep the settings in Secrets Manager and run it on ECS Fargate (docs/3-DEPLOY.md).
set -euo pipefail
{_load_env_sh()}for v in AWS_REGION ECS_CLUSTER ECS_SUBNETS ECS_SECURITY_GROUP ECS_EXECUTION_ROLE_ARN; do
  [ -n "${{!v:-}}" ] || {{ echo "set $v in .env"; exit 1; }}
done
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
REGISTRY="$ACCOUNT.dkr.ecr.$AWS_REGION.amazonaws.com"
IMAGE="$REGISTRY/{slug}:${{TAG:-$(date +%Y%m%d-%H%M%S)}}"
aws ecr describe-repositories --repository-names {slug} --region "$AWS_REGION" >/dev/null 2>&1 ||
  aws ecr create-repository --repository-name {slug} --region "$AWS_REGION" >/dev/null
aws ecr get-login-password --region "$AWS_REGION" | docker login --username AWS --password-stdin "$REGISTRY"
docker build --platform linux/amd64 -t "$IMAGE" . && docker push "$IMAGE"
SECRET_JSON=$(python3 - <<'PY'
import json, os
print(json.dumps({{v: os.environ.get(v) or ("unset" if v == "DATABASE_URL" else "") for v in {json.dumps(stored)}}}))
PY
)
SECRET_ARN=$(aws secretsmanager describe-secret --secret-id {slug} --region "$AWS_REGION" --query ARN --output text \\
  2>/dev/null || aws secretsmanager create-secret --name {slug} --secret-string "$SECRET_JSON" --region "$AWS_REGION" \\
  --query ARN --output text)
aws secretsmanager put-secret-value --secret-id {slug} --secret-string "$SECRET_JSON" --region "$AWS_REGION" >/dev/null
export IMAGE SECRET_ARN
TASK=$(python3 -c 'import os,sys; print(os.path.expandvars(open(sys.argv[1]).read()))' deploy/aws/task-definition.json)
REVISION=$(aws ecs register-task-definition --cli-input-json "$TASK" --region "$AWS_REGION" \\
  --query taskDefinition.taskDefinitionArn --output text)
NET="awsvpcConfiguration={{subnets=[$ECS_SUBNETS],securityGroups=[$ECS_SECURITY_GROUP],assignPublicIp=ENABLED}}"
if aws ecs describe-services --cluster "$ECS_CLUSTER" --services {slug} --region "$AWS_REGION" \\
    --query 'services[?status==`ACTIVE`]' --output text | grep -q .; then
  aws ecs update-service --cluster "$ECS_CLUSTER" --service {slug} --task-definition "$REVISION" \\
    --region "$AWS_REGION" >/dev/null
else
  aws ecs create-service --cluster "$ECS_CLUSTER" --service-name {slug} --task-definition "$REVISION" \\
    --desired-count {1 if f.single_copy else 2} --launch-type FARGATE --network-configuration "$NET" --region "$AWS_REGION" >/dev/null
fi
aws ecs wait services-stable --cluster "$ECS_CLUSTER" --services {slug} --region "$AWS_REGION"
echo "Deployed {slug} ($REVISION). Point your load balancer at port 8000, then: make smoke URL=https://<its address>"
""",
        }
    # azure
    secret_args = " ".join(
        f'{v.lower().replace("_", "-")}="${{{v}:-unset}}"' for v in stored
    )  # unset: DATABASE_URL only
    env_args = " ".join(f"{v}=secretref:{v.lower().replace('_', '-')}" for v in stored)
    return {
        "deploy/azure/deploy.sh": f"""#!/usr/bin/env bash
# Build in Azure Container Registry and run on Azure Container Apps; settings become app secrets (docs/3-DEPLOY.md).
set -euo pipefail
{_load_env_sh()}for v in AZ_RESOURCE_GROUP AZ_ACR_NAME AZ_CONTAINERAPP_ENV {" ".join(secret_vars)}; do
  [ -n "${{!v:-}}" ] || {{ echo "set $v in .env"; exit 1; }}
done
IMAGE="$AZ_ACR_NAME.azurecr.io/{slug}:${{TAG:-$(date +%Y%m%d-%H%M%S)}}"
az acr build --registry "$AZ_ACR_NAME" --image "${{IMAGE#*/}}" .
if az containerapp show -n {slug} -g "$AZ_RESOURCE_GROUP" >/dev/null 2>&1; then
  az containerapp secret set -n {slug} -g "$AZ_RESOURCE_GROUP" --secrets {secret_args} >/dev/null
  az containerapp update -n {slug} -g "$AZ_RESOURCE_GROUP" --image "$IMAGE" --set-env-vars {env_args} >/dev/null
else
  az containerapp create -n {slug} -g "$AZ_RESOURCE_GROUP" --environment "$AZ_CONTAINERAPP_ENV" \\
    --image "$IMAGE" --registry-server "$AZ_ACR_NAME.azurecr.io" --registry-identity system \\
    --target-port 8000 --ingress external --cpu 0.5 --memory 1Gi --min-replicas 1 --max-replicas {most} \\
    --secrets {secret_args} --env-vars {env_args} >/dev/null
fi
echo "Deployed. Next: make smoke URL=https://$(az containerapp show -n {slug} -g "$AZ_RESOURCE_GROUP" \\
  --query properties.configuration.ingress.fqdn -o tsv)"
""",
    }


def _compose_files(f: Facts, target: Target) -> dict[str, str]:
    t = target.id
    password = "${POSTGRES_PASSWORD:?run make setup}" if t == "server" else "app"
    app_ports = '    ports: ["${PORT:-8000}:8000"]\n' if t == "local" else '    expose: ["8000"]\n'
    if f.postgres:
        app_data = f"""    environment:
      DATABASE_URL: ${{DATABASE_URL:-postgresql://app:{password}@db:5432/app}}
{app_ports}{"    volumes: [data:/app/data]" + chr(10) if f.tables else ""}    depends_on:
      db: {{condition: service_healthy}}
"""
    else:  # a Mastra service keeps paused runs as files: on a volume, so a restart keeps them
        app_data = f"{app_ports}    volumes: [data:/app/data]\n"
    compose = f"""# {f.name} on {target.label}: `make deploy` (docs/3-DEPLOY.md)
name: {f.slug}
services:
  app:
    build: ../..
    image: {f.slug}:latest
    env_file: ../../.env
{app_data}    restart: unless-stopped
"""
    if f.postgres:
        compose += f"""  db:
    image: {POSTGRES_IMAGE}
    environment: {{POSTGRES_USER: app, POSTGRES_PASSWORD: "{password}", POSTGRES_DB: app}}
    volumes: [db:/var/lib/postgresql/data]
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U app"]
      interval: 5s
      retries: 20
    restart: unless-stopped
"""
    if t == "server":
        compose += f"""  proxy:
    image: {CADDY_IMAGE}
    ports: ["80:80", "443:443"]
    environment: {{DOMAIN: "${{DOMAIN:?set DOMAIN in .env}}"}}
    volumes: ["./Caddyfile:/etc/caddy/Caddyfile:ro", "caddy:/data"]
    depends_on: [app]
    restart: unless-stopped
"""
    compose += (
        "volumes:\n"
        + ("  db: {}\n" if f.postgres else "")
        + ("  data: {}\n" if f.tables or not f.postgres else "")
        + ("  caddy: {}\n" if t == "server" else "")
    )
    files = {
        f"deploy/{t}/docker-compose.yml": compose,
        f"deploy/{t}/deploy.sh": f"""#!/usr/bin/env bash
# Build and start the service{" behind Caddy (automatic HTTPS for $DOMAIN)" if t == "server" else ""} (docs/3-DEPLOY.md).
set -euo pipefail
{_load_env_sh()}docker compose --env-file .env -f deploy/{t}/docker-compose.yml up -d --build --wait
echo "Running. Next: make smoke URL={"https://$DOMAIN" if t == "server" else "http://localhost:${PORT:-8000}"}"
""",
    }
    if t == "server":
        files["deploy/server/Caddyfile"] = "{$DOMAIN} {\n\tencode gzip\n\treverse_proxy app:8000\n}\n"
    return files


def _helm_files(f: Facts) -> dict[str, str]:
    s = f.slug
    return {
        "deploy/kubernetes/deploy.sh": f"""#!/usr/bin/env bash
# Push the image, store the settings as a Kubernetes secret and install the Helm chart (docs/3-DEPLOY.md).
set -euo pipefail
{_load_env_sh()}: "${{IMAGE_REPOSITORY:?set IMAGE_REPOSITORY in .env}}"
NS=${{K8S_NAMESPACE:-default}}
TAG=${{TAG:-$(date +%Y%m%d-%H%M%S)}}
docker build --platform linux/amd64 -t "$IMAGE_REPOSITORY:$TAG" . && docker push "$IMAGE_REPOSITORY:$TAG"
kubectl get namespace "$NS" >/dev/null 2>&1 || kubectl create namespace "$NS"
python3 - <<'PY' > /tmp/{s}-env
import os
for v in {json.dumps(service_vars(f))}:
    print(f"{{v}}={{os.environ.get(v, '')}}")
PY
kubectl -n "$NS" create secret generic {s}-env --from-env-file=/tmp/{s}-env --dry-run=client -o yaml | kubectl apply -f -
rm -f /tmp/{s}-env
helm upgrade --install {s} deploy/kubernetes/chart -n "$NS" --wait \\
  --set image.repository="$IMAGE_REPOSITORY" --set image.tag="$TAG" \\
  ${{INGRESS_HOST:+--set ingress.enabled=true --set ingress.host=$INGRESS_HOST}}
echo "Deployed. Try it: kubectl -n $NS port-forward svc/{s} 8000:80 & make smoke"
""",
        "deploy/kubernetes/chart/Chart.yaml": f"""apiVersion: v2
name: {s}
description: {json.dumps(f"{f.name}, exported from AgentCanvas")}
type: application
version: 0.1.0
appVersion: "{f.version}"
""",
        "deploy/kubernetes/chart/values.yaml": f"""image:
  repository: ""   # set by deploy.sh from IMAGE_REPOSITORY
  tag: latest
  pullPolicy: IfNotPresent
replicas: {1 if f.single_copy else 2}{"   # paused runs are files on the pod's own disk: one copy keeps them all" if f.single_copy else ""}
secretName: {s}-env   # created by deploy.sh from .env
resources:
  requests: {{cpu: 250m, memory: 512Mi}}
  limits: {{cpu: "1", memory: 1Gi}}
autoscaling:
  enabled: {"false" if f.single_copy else "true"}
  minReplicas: 2
  maxReplicas: 5
  targetCPUUtilizationPercentage: 70
service:
  port: 80
ingress:
  enabled: false
  className: ""      # e.g. nginx
  host: ""
  tls: true          # needs cert-manager or an existing secret named <host>-tls
  annotations: {{}}
""",
        "deploy/kubernetes/chart/templates/deployment.yaml": f"""apiVersion: apps/v1
kind: Deployment
metadata:
  name: {s}
  labels: {{app: {s}}}
spec:
  {{{{- if not .Values.autoscaling.enabled }}}}
  replicas: {{{{ .Values.replicas }}}}
  {{{{- end }}}}
  selector:
    matchLabels: {{app: {s}}}
  template:
    metadata:
      labels: {{app: {s}}}
    spec:
      securityContext: {{runAsNonRoot: true, runAsUser: 10001, fsGroup: 10001}}
      containers:
        - name: app
          image: "{{{{ .Values.image.repository }}}}:{{{{ .Values.image.tag }}}}"
          imagePullPolicy: {{{{ .Values.image.pullPolicy }}}}
          ports: [{{name: http, containerPort: 8000}}]
          envFrom: [{{secretRef: {{name: {{{{ .Values.secretName }}}}}}}}]
          readinessProbe: {{httpGet: {{path: /healthz, port: http}}, periodSeconds: 10}}
          livenessProbe: {{httpGet: {{path: /healthz, port: http}}, initialDelaySeconds: 20, periodSeconds: 20}}
          resources: {{{{- toYaml .Values.resources | nindent 12 }}}}
          securityContext: {{allowPrivilegeEscalation: false, readOnlyRootFilesystem: true}}
          volumeMounts: [{{name: data, mountPath: /app/data}}, {{name: tmp, mountPath: /tmp}}]
      volumes: [{{name: data, emptyDir: {{}}}}, {{name: tmp, emptyDir: {{}}}}]
""",
        "deploy/kubernetes/chart/templates/service.yaml": f"""apiVersion: v1
kind: Service
metadata:
  name: {s}
  labels: {{app: {s}}}
spec:
  selector: {{app: {s}}}
  ports: [{{name: http, port: {{{{ .Values.service.port }}}}, targetPort: http}}]
""",
        "deploy/kubernetes/chart/templates/hpa.yaml": f"""{{{{- if .Values.autoscaling.enabled }}}}
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata:
  name: {s}
spec:
  scaleTargetRef: {{apiVersion: apps/v1, kind: Deployment, name: {s}}}
  minReplicas: {{{{ .Values.autoscaling.minReplicas }}}}
  maxReplicas: {{{{ .Values.autoscaling.maxReplicas }}}}
  metrics:
    - type: Resource
      resource:
        name: cpu
        target: {{type: Utilization, averageUtilization: {{{{ .Values.autoscaling.targetCPUUtilizationPercentage }}}}}}
{{{{- end }}}}
""",
        "deploy/kubernetes/chart/templates/ingress.yaml": f"""{{{{- if .Values.ingress.enabled }}}}
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: {s}
  annotations: {{{{- toYaml .Values.ingress.annotations | nindent 4 }}}}
spec:
  {{{{- with .Values.ingress.className }}}}
  ingressClassName: {{{{ . }}}}
  {{{{- end }}}}
  {{{{- if .Values.ingress.tls }}}}
  tls: [{{hosts: ["{{{{ .Values.ingress.host }}}}"], secretName: "{{{{ .Values.ingress.host }}}}-tls"}}]
  {{{{- end }}}}
  rules:
    - host: {{{{ .Values.ingress.host | quote }}}}
      http:
        paths:
          - path: /
            pathType: Prefix
            backend: {{service: {{name: {s}, port: {{name: http}}}}}}
{{{{- end }}}}
""",
    }


# ---------------------------------------------------------------------------------------------- guides ----
def prerequisites(f: Facts, target: Target) -> dict[str, Any]:
    """What the person needs before deploying (the export dialog's preview and 1-PREREQUISITES.md)."""
    return {
        "target": target.id,
        "label": target.label,
        "summary": target.summary,
        "framework": f.stack.label,
        "tools": [
            {"name": t.name, "why": t.why, "install": t.install, "optional": t.optional} for t in tools_of(f, target)
        ],
        "keys": [{"name": v["name"], "kind": v["kind"], "where": v["where"]} for v in f.env if v["kind"] != "action"],
        "deploy_settings": [{"name": n, "what": w} for n, w in target.deploy_env],
        "hosts": [{"host": h["host"], "port": h["port"], "why": h["why"]} for h in f.hosts],
        "database": {
            "needed": f.needs_database,
            "why": _database_why(f),
            "where": target.database
            if f.postgres
            else "files on the service's own disk (RUNS_DIR)"
            + ("; the deploy files run one copy of the service" if f.single_copy else ""),
            "shared": target.shared_database and f.postgres,
        },
        "sizing": target.sizing,
    }


def _database_why(f: Facts) -> str:
    reasons = [
        *(["it pauses for people (approvals or questions) and must remember where it stopped"] if f.pauses else []),
        *(["it keeps memories between conversations"] if f.memory else []),
        *(["it continues chats across messages"] if f.chat else []),
    ]
    return "; ".join(reasons) if reasons else "optional: each run stands alone"


def _md_list(items: list[str]) -> str:
    return "\n".join(f"- {i}" for i in items) if items else "- (none)"


def guides(f: Facts, target: Target) -> dict[str, str]:
    p = prerequisites(f, target)
    tools = [
        f"**{t['name']}**{' (optional)' if t['optional'] else ''}: {t['why']}. Install: {t['install']}."
        for t in p["tools"]
    ]
    keys = [f"`{k['name']}`: {k['where']}." for k in p["keys"]]
    hosts = [f"`{h['host']}:{h['port']}`: {h['why']}." for h in p["hosts"]]
    deploy_settings = [f"`{d['name']}`: {d['what']}." for d in p["deploy_settings"]]
    db = p["database"]
    local_model = any(m["model"].partition(":")[0] in LOCAL_PROVIDERS for m in f.models)
    node, langgraph = f.stack.kind == "node", f.stack.kind == "langgraph"
    kept = "conversations" if langgraph else "paused runs"
    tested = {
        "langgraph": "the graph builds and the saved test cases pass (needs uv)",
        "python": "the flow loads, the saved test cases pass and the service answers (needs uv)",
        "node": "the flow loads, the saved test cases pass and the service answers (needs Node.js)",
    }[f.stack.kind]
    if node:
        database = ("No database: the service keeps paused runs as files in `RUNS_DIR` (`data/runs`"
                    + (", on a Docker volume" if target.id in ("local", "server") else "")
                    + "), so the deploy files run one copy of it.")  # fmt: skip
    elif target.id in ("local", "server"):
        database = "The bundled Postgres in Docker Compose is used automatically; leave `DATABASE_URL` empty."
    else:
        database = (f"Create a Postgres database ({target.database}) and set "
                    "`DATABASE_URL=postgresql://user:password@host:5432/dbname` in `.env`. The service creates its "
                    "tables on start.")  # fmt: skip
    without = ("Without a database the service keeps conversations in a SQLite file on one machine (`SQLITE_PATH`)."
               if langgraph else "" if node else
               "Without a database the service keeps paused runs as files on one machine (`RUNS_DIR`).")  # fmt: skip
    if node:
        backup = ("Back up the `data` volume if paused runs matter: `docker compose -f deploy/" + target.id
                  + "/docker-compose.yml cp app:/app/data ./backup`." if target.id in ("local", "server")
                  else "Paused runs are files on the service's disk: a new revision starts without them.")  # fmt: skip
    elif target.id in ("local", "server"):
        backup = ("Back up the `db` volume: `docker compose -f deploy/" + target.id
                  + "/docker-compose.yml exec db pg_dump -U app app > backup.sql`.")  # fmt: skip
    else:
        backup = f"Turn on automated backups of your managed Postgres ({target.database})."
    pre = f"""# 1. Prerequisites: {f.name} on {target.label}

{target.summary} Check all of this with `make doctor`: it lists anything missing and the section here that fixes it.

## Tools

{_md_list(tools)}

## Accounts and keys

{_md_list([*keys, "`API_KEYS`: the key(s) your callers will send. `make setup` creates one."])}

{"You also need: " + chr(10) + _md_list(deploy_settings) if deploy_settings else ""}

## Network

The service makes outbound HTTPS calls to:

{_md_list(hosts)}
{chr(10) + "A model on `localhost` is not reachable from inside a container: use `host.docker.internal` (Docker Desktop) or the machine's address in the model's base URL." + chr(10) if local_model else ""}
Callers reach the service on port 8000 (behind {"Caddy on 80/443" if target.id == "server" else "your load balancer or ingress" if target.shared_database else "localhost"}).

## Data

Database needed: **{"yes" if db["needed"] else "no"}**: {db["why"]}. Use: {db["where"]}.
{"Every copy of the service must share it, so set `DATABASE_URL`." if db["needed"] and db["shared"] else ""}
{"The service keeps paused runs as files on its own disk, so the deploy files run one copy of it." if f.single_copy else ""}

## Sizing

{target.sizing}
"""
    deploy_cmds = {
        "local": "make deploy        # builds the image and starts the service and Postgres\nmake smoke",
        "server": "make deploy        # on the server: builds, starts Postgres, the service and Caddy\n"
        "make smoke URL=https://$DOMAIN",
        "kubernetes": "make deploy        # pushes the image, creates the secret, installs the chart\n"
        f"kubectl -n $K8S_NAMESPACE port-forward svc/{f.slug} 8000:80 &\nmake smoke",
        "cloudrun": "gcloud auth login && gcloud config set project $GCP_PROJECT\n"
        "make deploy        # Cloud Build, Secret Manager, Cloud Run\nmake smoke URL=<the URL it prints>",
        "aws": "aws configure      # or aws sso login\nmake deploy        # ECR, Secrets Manager, ECS Fargate\n"
        "make smoke URL=https://<your load balancer>",
        "azure": "az login\nmake deploy        # Azure Container Registry build, Container Apps\n"
        "make smoke URL=<the URL it prints>",
    }[target.id]
    setup = f"""# 2. Setup

## 1. Fill in the settings

```bash
make setup          # creates .env with a fresh API key
```

Open `.env` and fill in every empty value:

{_md_list(keys + deploy_settings)}

To try it before you have keys, set `DEMO_MODE=true`: the AI models answer with canned replies.

## 2. Database

{database}
{without if not db["needed"] else ""}

## 3. Check and test

```bash
make doctor         # everything ready?
make doctor ARGS=--live   # also one tiny call to each AI model
make test           # {tested}
```
"""
    deploy = f"""# 3. Deploy to {target.label}

```bash
{deploy_cmds}
```

`make deploy` runs `deploy/{target.id}/deploy.sh`; read it first, every step is a plain command you can also run by
hand. Re-running it deploys a new version (a new image tag) with no downtime{"" if target.shared_database else " beyond a restart"}.

The service answers the same API as an AgentCanvas deployment (runs, resume, feedback; not its MCP and A2A
addresses), so an existing client only changes its base URL and key:

```bash
curl -s $URL/v1/deployments/{f.slug}/runs/wait -H "Authorization: Bearer $KEY" \\
  -H 'Content-Type: application/json' -d '{_request_body(f)}'
```

`/runs/stream` streams the same run as Server-Sent Events, `/threads/{{id}}/resume` answers an approval or a
question{"" if node else ","} {"and " if node else ""}`/runs/{{id}}/feedback` records a thumbs up or down{"" if node else ", and `/docs` shows them all"}.
{"" if langgraph else chr(10) + f"Each run of this {f.stack.label} flow starts afresh: a thread is one run and its pauses (an approval, a question), and a new run on a thread that waits for an answer is refused until `/resume` answers it." + chr(10)}"""
    operate = f"""# 4. Verify and operate

## Check it works

```bash
make smoke URL=<the service's URL>
```

It calls `/healthz`, runs the workflow once with an example input (answering "yes" to approvals) and prints the
answer.

## Logs

`make logs` follows them. Each failed run is logged with its run and thread ids{"; set `LANGSMITH_TRACING=true` and" + chr(10) + "`LANGSMITH_API_KEY` to trace every run in LangSmith" if langgraph else ""}.

## Scale

{target.sizing} {"The service keeps paused runs as files on its own disk: run one copy (the deploy files do), or give every copy the same volume at `RUNS_DIR`." if node else "The service keeps no state in memory between requests except recent run ids for feedback, so you can" + chr(10) + f"run more copies once {kept} live in Postgres."}

## Upgrade

Change the workflow in AgentCanvas, export it again for the same target, copy your `.env` into the new folder and run
`make test && make deploy`. `workflow.ir.json` records which version is deployed (import it into AgentCanvas to see
it).

## Roll back

Deploy the previous image tag: `TAG=<previous tag> make deploy` after checking out the previous export, or point the
platform at the previous image ({"docker compose: keep the old folder and run make deploy there" if target.id in ("local", "server") else "the platform keeps every revision"}).

## Back up

{backup}

## Rotate keys

API keys: add the new key to `API_KEYS` (comma-separated), deploy, move callers over, then remove the old one and
deploy again. Model keys and secrets: change them in `.env` and run `make deploy`.

## If something is wrong

- `make doctor` (on the machine you deploy from) lists missing settings and unreachable hosts.
- The service refuses to start without its settings and logs exactly which ones are missing.
- `401`: the caller's key is not in `API_KEYS`. `404 thread not found`: the {"conversation" if langgraph else "run"} is in another {"database" if f.postgres else "copy's RUNS_DIR"}.
- A run fails with a model error: try `make doctor ARGS=--live` with the same `.env`.
"""
    readme_targets = (
        f"Deploy target: **{target.label}**. Guides: [prerequisites](docs/1-PREREQUISITES.md), "
        "[setup](docs/2-SETUP.md), [deploy](docs/3-DEPLOY.md), [verify and operate](docs/4-VERIFY-AND-OPERATE.md)."
    )
    return {
        "docs/1-PREREQUISITES.md": re.sub(r"\n{3,}", "\n\n", pre),
        "docs/2-SETUP.md": re.sub(r"\n{3,}", "\n\n", setup),
        "docs/3-DEPLOY.md": deploy,
        "docs/4-VERIFY-AND-OPERATE.md": operate,
        "_readme_targets": readme_targets,
    }


def files(wf: Workflow, f: Facts, target: Target) -> dict[str, str]:
    """Every deploy-kit file for `target`, by path in the export (the service written for `f.stack`)."""
    kit, up = f.kit_dir, "1" if f.stack.kind == "node" else "2"  # checks.py finds the project's root from its folder
    out = {
        "Dockerfile": dockerfile(f),
        ".dockerignore": DOCKERIGNORE,
        ".env.example": env_example(f, target),
        "Makefile": makefile(f, target),
        f"{kit}/kit.json": kit_json(wf, f, target),
        f"{kit}/checks.py": _template("checks.py.tmpl", f.pkg, UP=up),
        f"{kit}/smoke.py": _template("smoke.py.tmpl", f.pkg),
        "workflow.ir.json": json.dumps(wf.model_dump(mode="json", exclude_none=True), indent=2, ensure_ascii=False)
        + "\n",
        **target_files(f, target),
        **guides(f, target),
    }
    if f.stack.kind == "langgraph":
        out[f"src/{f.pkg}/app.py"] = _template("app.py.tmpl", f.pkg)
        out["tests/test_service.py"] = _template("test_service.py.tmpl", f.pkg)
    elif f.stack.kind == "python":
        more = {"FRAMEWORK": f.stack.framework, "MODULE": f.stack.flow_module, "OBJECT": f.stack.flow_object}
        out[f"src/{f.pkg}/app.py"] = _template("flow_app.py.tmpl", f.pkg, **more)
        out["tests/test_service.py"] = _template("flow_test_service.py.tmpl", f.pkg)
    else:
        out["src/server.ts"] = _template("server.ts.tmpl", f.pkg)
        out["tests/service.test.ts"] = _template("service.test.ts.tmpl", f.pkg)
    return out


def readme_section(f: Facts, targets: str) -> str:
    """What a framework's own README says about the deploy kit (the LangGraph README has it built in)."""
    test = "`npm test`" if f.stack.kind == "node" else "`uv run pytest`"
    return f"""
## Run it as a service

{targets}

```bash
make doctor      # is this machine ready? lists what is missing and where the guide explains it
make setup       # .env with a fresh API key; fill in the empty values
make test        # the flow loads, the saved test cases pass and the service answers, offline
make deploy      # see docs/3-DEPLOY.md
make smoke URL=https://...   # call the deployed service once
```

The service (`{"src/server.ts" if f.stack.kind == "node" else f"src/{f.pkg}/app.py"}`) answers the same API as an
AgentCanvas deployment: `POST /v1/deployments/<name>/runs/wait`, `/runs/stream`, `/threads/<id>/resume` and
`/runs/<id>/feedback`, with `Authorization: Bearer <one of API_KEYS>`. `make run` starts it here without Docker. A
paused run waits {"as a file in `RUNS_DIR`" if not f.postgres else "in Postgres (`DATABASE_URL`), or as a file in `RUNS_DIR` without it"}; `/resume` continues it. {test} runs the service's
tests too (`DEMO_MODE`: scripted model replies, no keys).
"""
