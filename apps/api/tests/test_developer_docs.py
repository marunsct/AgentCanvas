"""The developer pages of the user guide (clients, cookbook, API conventions, event webhooks, command line) say what
the product does: every endpoint they name exists, every client call they show binds to the client's method, every
command line they show parses, the event types are the catalogue's, and the webhook receiver they give accepts what
AgentCanvas signs and nothing else."""

from __future__ import annotations

import ast
import inspect
import json
import re
import shlex
import sys
from pathlib import Path

import pytest
import yaml

from agentcanvas.services import outbound
from agentcanvas.services.triggers import sign

ROOT = Path(__file__).resolve().parents[3]
GUIDE = ROOT / "docs" / "user-guide"
sys.path[:0] = [str(ROOT / "packages" / "cli"), str(ROOT / "packages" / "client-python")]
from agentcanvas_cli.main import parser  # noqa: E402
from agentcanvas_client import AsyncClient, Client  # noqa: E402

PAGES = ("api.md", "clients.md", "cookbook.md", "events.md", "projects-as-code.md")
# routes the OpenAPI document leaves out on purpose: the document itself (api/v1/server.py)
UNLISTED = {("GET", "/v1/openapi.json")}
ENDPOINT = re.compile(r"`(GET|POST|PUT|PATCH|DELETE) (/v1/[A-Za-z0-9_{}./-]*[A-Za-z0-9_}])")


def _blocks(page: str, *langs: str) -> list[str]:
    text = (GUIDE / page).read_text()
    return [m.group(2) for m in re.finditer(r"```(\w+)\n(.*?)```", text, re.S) if m.group(1) in langs]


def _paths() -> set[tuple[str, str]]:
    doc = json.loads((ROOT / "packages" / "ir-schema" / "openapi.json").read_text())  # the app's, test_generated_*
    return {
        (m.upper(), re.sub(r"\{[^}]*\}", "{}", p))
        for p, item in doc["paths"].items()
        for m in item
        if m in ("get", "post", "put", "patch", "delete")
    }


@pytest.mark.parametrize("page", PAGES)
def test_every_endpoint_the_pages_name_exists(page):
    known = _paths() | UNLISTED
    named = {(m, re.sub(r"\{[^}]*\}", "{}", p)) for m, p in ENDPOINT.findall((GUIDE / page).read_text())}
    assert named, page
    assert not named - known, sorted(named - known)


def _calls(code: str) -> list[ast.Call]:
    return [
        n
        for n in ast.walk(ast.parse(code))
        if isinstance(n, ast.Call)
        and isinstance(n.func, ast.Attribute)
        and isinstance(n.func.value, ast.Name)
        and n.func.value.id in ("api", "src", "dst", "Client")
    ]


@pytest.mark.parametrize("page", ["clients.md", "cookbook.md", "api.md"])
def test_every_python_call_the_pages_show_binds_to_the_clients_method(page):
    """A method that does not exist, a path parameter too many or a keyword the method lacks fails here."""
    seen = 0
    for code in _blocks(page, "python"):
        for call in _calls(code):
            name = call.func.attr  # type: ignore[attr-defined]
            cls = Client
            method = getattr(cls, name, None)
            assert method is not None and callable(method), f"{page}: Client has no {name}"
            if name == "from_workload_identity":
                sig = inspect.signature(method)
            else:
                sig = inspect.signature(method)
                sig = sig.replace(parameters=list(sig.parameters.values())[1:])  # without self
            try:
                sig.bind(*[None] * len(call.args), **{k.arg: None for k in call.keywords if k.arg})
            except TypeError as e:
                raise AssertionError(f"{page}: {name}{sig} does not take that call: {e}") from None
            seen += 1
    assert seen, page
    assert inspect.iscoroutinefunction(AsyncClient.api_run_wait)  # the async client has the same methods


def test_every_typescript_call_the_pages_show_is_a_method_of_the_client():
    source = (ROOT / "packages" / "client-ts" / "src" / "client.ts").read_text()
    source += (ROOT / "packages" / "client-ts" / "src" / "runtime.ts").read_text()
    methods = set(re.findall(r"^\s+(?:async\s+)?\*?\s*([a-z][A-Za-z]+)\(", source, re.M))
    called = set()
    for page in ("clients.md", "cookbook.md", "api.md"):
        for code in _blocks(page, "ts"):
            called |= set(re.findall(r"\.(api[A-Z]\w*|get[A-Z]\w*|iter[A-Z]\w*|tokenExchange)\(", code))
    assert called and not called - methods, sorted(called - methods)


def _command_lines(page: str) -> list[str]:
    lines = []
    for code in _blocks(page, "bash", "yaml"):
        joined = code.replace("\\\n", " ")
        for raw in joined.splitlines():
            line = re.sub(r"^\s*(?:- )?(?:run: )?", "", raw)
            if line.startswith("agentcanvas "):
                lines += [part.strip() for part in line.split("&&")]
    return lines


@pytest.mark.parametrize("page", ["cookbook.md", "cli.md", "clients.md"])
def test_every_command_line_the_pages_show_parses(page):
    lines = _command_lines(page)
    if page != "clients.md":
        assert lines, page
    for line in lines:
        words = shlex.split(line, comments=True)[1:]
        if words in (["--version"],):
            continue
        try:
            parser().parse_args(words)
        except SystemExit as e:
            raise AssertionError(f"{page}: `{line}` does not parse") from e
        except Exception as e:  # the command line's own usage error
            raise AssertionError(f"{page}: `{line}` does not parse: {e}") from e


def test_the_event_webhooks_page_lists_exactly_the_catalogues_event_types():
    page = (GUIDE / "events.md").read_text()
    table = page.split("## Event types", 1)[1].split("\n## ", 1)[0]
    listed = re.findall(r"^\| `([a-z_.]+)` \|", table, re.M)
    assert len(listed) == len(set(listed)), "an event type listed twice"
    assert set(listed) == {*outbound.EVENT_TYPES, outbound.TEST_EVENT}, set(listed) ^ {
        *outbound.EVENT_TYPES,
        outbound.TEST_EVENT,
    }


def _verify():
    code = next(c for c in _blocks("cookbook.md", "python") if "def verify(" in c)
    tree = ast.parse(code)
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "verify")
    imports = [n for n in tree.body if isinstance(n, ast.Import | ast.ImportFrom)]
    scope: dict = {}
    exec(compile(ast.Module(body=[*imports, fn], type_ignores=[]), "cookbook.md", "exec"), scope)
    return scope["verify"]


def test_the_cookbooks_webhook_receiver_accepts_what_agentcanvas_signs_and_nothing_else():
    verify = _verify()
    secret, body, now = "whsec_test", b'{"id": "evt_1", "type": "run.failed"}', 1_800_000_000
    signature = sign(secret, body, now)  # how deliveries, callbacks and incoming webhooks are signed
    assert verify(secret, str(now), signature, body, now=now + 10)
    assert not verify(secret, str(now), signature, body + b" ", now=now)  # another body
    assert not verify("whsec_other", str(now), signature, body, now=now)  # another secret
    assert not verify(secret, str(now), signature, body, now=now + 301)  # too old
    assert not verify(secret, str(now + 1), signature, body, now=now)  # another time
    assert not verify(secret, "", signature, body, now=now)


def test_the_developer_pages_are_on_the_site():
    nav = str(yaml.safe_load((ROOT / "mkdocs.yml").read_text().replace("!!python", "#"))["nav"])
    for page in ("api.md", "clients.md", "cookbook.md", "events.md", "cli.md", "ci.md", "projects-as-code.md"):
        assert f"user-guide/{page}" in nav, page


@pytest.mark.parametrize("page", ["clients.md", "cookbook.md", "api.md", "events.md"])
def test_links_between_the_pages_lead_somewhere(page):
    def slugs(target: Path) -> set[str]:
        text = target.read_text()
        explicit = set(re.findall(r"\{ #([A-Za-z0-9_-]+) \}", text))
        headings = re.findall(r"^#+ (.+?)(?: \{ #[^}]+ \})?$", text, re.M)
        return explicit | {re.sub(r"[^a-z0-9 _-]", "", h.lower()).strip().replace(" ", "-") for h in headings}

    text = (GUIDE / page).read_text()
    for link, anchor in re.findall(r"\]\(([a-z0-9_/.-]*\.md)?(?:#([A-Za-z0-9_-]+))?\)", text):
        target = GUIDE / link if link else GUIDE / page
        assert target.is_file(), (page, link)
        if anchor:
            assert anchor in slugs(target), (page, link, anchor)


def test_the_permissions_ci_names_exist():
    """The CI page says which permissions to give the pipeline's account: they are the ones the server has."""
    from agentcanvas.security.permissions import PERMISSIONS

    text = (GUIDE / "ci.md").read_text()
    named = set(re.findall(r"`([a-z]+[.:][a-z]+)`", text)) - {"smoke.json"}
    assert {"workspace.read", "eval.manage", "deployment.publish", "secrets.manage"} <= named
    assert named <= set(PERMISSIONS), "a permission the server does not have"


INSTALL_PAGES = (
    *(GUIDE / p for p in ("clients.md", "cli.md", "ci.md", "cookbook.md")),
    *(ROOT / "packages" / p / "README.md" for p in ("client-python", "client-ts", "cli")),
    ROOT / ".github" / "actions" / "agentcanvas" / "README.md",
)


@pytest.mark.parametrize("page", INSTALL_PAGES, ids=lambda p: str(p.relative_to(ROOT)))
def test_the_commands_that_install_something_need_no_release_tag_and_no_published_package(page):
    """There is no release tag and nothing on PyPI or npm: what a reader copies names a commit. What needs a release
    is said in the text, outside the code blocks."""
    code = "\n".join(re.findall(r"```\w*\n(.*?)```", page.read_text(), re.S))
    assert "<commit>" in code, "no command that works today"
    assert not re.search(r"agentcanvas@v\d|AgentCanvas\.git@v\d|--branch v|v<release>|<release tag", code)
    # by name alone (a path or a `name @ git+…` address is not)
    assert not re.search(r"install (-\S+ )*[\"']?(@agentcanvas/|agentcanvas-(client|cli)\b(?! @ |-))", code)
    for folder in re.findall(r"#subdirectory=([\w/-]+)", code):
        assert (ROOT / folder / "pyproject.toml").is_file(), folder
