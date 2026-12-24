"""The API reference on the documentation site (scripts/gen_api_reference.py, docs/user-guide/api-reference): made from
the committed OpenAPI document, every endpoint on it with what signs in to it, and regenerated with the API."""

from __future__ import annotations

import copy
import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

from agentcanvas.security import permissions

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "gen_api_reference.py"
spec = importlib.util.spec_from_file_location("gen_api_reference", SCRIPT)
assert spec and spec.loader
ref = importlib.util.module_from_spec(spec)
sys.modules["gen_api_reference"] = ref
spec.loader.exec_module(ref)

FIX = "regenerate with `make schema` (apps/api/scripts/gen_api_reference.py) and commit docs/user-guide/api-reference"


@pytest.fixture(scope="module")
def doc() -> dict:
    return json.loads(ref.OPENAPI.read_text())


@pytest.fixture(scope="module")
def pages(doc) -> dict[Path, str]:
    return ref.render(doc)


def test_the_committed_reference_is_generated_from_the_committed_document(pages):
    assert not ref.stale(pages), f"{ref.stale(pages)}: {FIX}"


def test_a_changed_document_makes_the_reference_stale(doc):
    changed = copy.deepcopy(doc)
    changed["paths"]["/v1/brand-new"] = {
        "get": {"operationId": "brand_new_v1_brand_new_get", "summary": "Brand New", "tags": ["workflows"],
                "description": "A route added after the pages were made.", "security": [{"HTTPBearer": []}],
                "responses": {"200": {"description": "ok", "content": {"application/json": {"schema": {}}}}}}
    }  # fmt: skip
    changed["components"]["schemas"]["WorkflowOut"]["properties"]["brand_new"] = {"type": "string"}
    stale = set(ref.stale(ref.render(changed)))
    assert {"docs/user-guide/api-reference/workflows.md", "docs/user-guide/api-reference/schemas.md"} <= stale
    assert "docs/user-guide/api-reference/index.md" in stale  # the count of endpoints


def test_every_endpoint_is_on_a_page_with_its_sign_in_and_client_method(doc, pages):
    text = "\n".join(pages.values())
    missing = []
    for path, item in doc["paths"].items():
        for method, op in item.items():
            if method not in ref.METHODS:
                continue
            heading = f"## `{method.upper()} {path}` {{ #"
            at = text.find(heading)
            if at < 0:
                missing.append(f"{method.upper()} {path}")
                continue
            section = text[at : text.find("\n## ", at + 1)]
            if "security" in op and not path.startswith("/v1/operator/"):
                perm = permissions.required(method.upper(), path)
                said = f"permission `{perm}`" if perm else "any signed-in person or token, for themselves"
                assert said in section, (method, path, said)
            assert "- **Clients:** Python `" in section, (method, path)
    assert not missing, missing


def test_every_route_without_a_bearer_token_says_what_signs_in_to_it(doc):
    """A new public or link route gets a plain sign-in line, not the fallback: add it to OWN_SIGN_IN."""
    unknown = [
        f"{m.upper()} {p}"
        for p, item in doc["paths"].items()
        for m, op in item.items()
        if m in ref.METHODS and "security" not in op and not any(re.search(pat, p) for pat, _ in ref.OWN_SIGN_IN)
    ]
    assert not unknown, unknown


def test_the_pages_are_on_the_site_and_out_of_the_copilots_guide():
    root = ref.ROOT
    nav = (root / "mkdocs.yml").read_text()
    assert "user-guide/api-reference/index.md" in nav and "/user-guide/api-reference/" in nav  # nav + not_in_nav
    copies = root / "apps" / "api" / "agentcanvas" / "copilot" / "knowledge" / "user-guide"
    assert not (copies / "api-reference").exists() and not (copies / "schemas.md").exists()


def test_links_between_the_pages_lead_somewhere(pages):
    anchors = {p.name: set(re.findall(r"\{ #([A-Za-z0-9_]+) \}", t)) for p, t in pages.items()}
    guide = ref.ROOT / "docs" / "user-guide"
    for p, t in pages.items():
        for target, anchor in re.findall(r"\]\(([a-z0-9./-]*\.md)?#?([A-Za-z0-9_-]*)\)", t):
            if target.startswith("../"):
                assert (guide / target[3:]).is_file(), (p.name, target)
                continue
            page = target or p.name
            assert page in anchors, (p.name, target)
            if anchor:
                assert anchor in anchors[page], (p.name, target, anchor)
