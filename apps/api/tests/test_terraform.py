"""The reference architectures' Terraform (OPS-11, infra/terraform) checked without terraform: CI runs terraform fmt,
validate, tflint and `terraform test` with mocked providers (scripts/terraform-check.sh); these checks need neither
terraform nor a network, so a broken reference is caught on any machine.

They read the HCL with a small scanner (comments dropped, string text blanked but interpolations kept), then check
what `terraform validate` would: every var./local./resource/data/module reference is declared in its module and every
declaration is used; each module call passes only variables the module has and every one it requires; and what
validate cannot: the chart values each cloud gives helm match the chart's values.schema.json and render, and the
defaults that keep the data safe (no public database, encrypted, versioned private bucket) are there."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

import jsonschema
import pytest
import yaml

from tests.test_deploy_files import CHART, HELM, ROOT, needs_helm

TF = ROOT / "infra" / "terraform"
CLOUDS = ("aws", "gcp", "azure")
RELEASE = TF / "modules" / "release"
MODULES = [RELEASE, *(TF / c for c in CLOUDS)]
EXAMPLES = [TF / "examples" / c for c in CLOUDS]
PROVIDERS = ("aws", "google", "azurerm", "kubernetes", "helm", "random")
META_ARGUMENTS = {"source", "version", "depends_on", "providers", "count", "for_each"}


def scan(text: str, keep_strings: bool) -> str:
    """The text, as long as before, with comments blanked and (unless keep_strings) each string's own characters
    blanked while its ${...} interpolations stay. Heredocs are refused: the modules use yamlencode and templates."""
    out: list[str] = []
    stack = ["code"]  # code | str | interp
    depth: list[int] = []  # open braces inside each interpolation
    i, n = 0, len(text)

    def blank(s: str) -> str:
        return re.sub(r"[^\n]", " ", s)

    while i < n:
        c, top = text[i], stack[-1]
        if top in ("code", "interp"):
            if c == "#" or text.startswith("//", i):
                j = text.find("\n", i)
                j = n if j < 0 else j
                out.append(blank(text[i:j]))
                i = j
                continue
            if text.startswith("/*", i):
                j = text.index("*/", i) + 2
                out.append(blank(text[i:j]))
                i = j
                continue
            assert not text.startswith("<<", i), "heredoc: use yamlencode() or a template file"
            if c == '"':
                stack.append("str")
            elif top == "interp" and c == "{":
                depth[-1] += 1
            elif top == "interp" and c == "}":
                if depth[-1] == 0:
                    stack.pop()
                    depth.pop()
                else:
                    depth[-1] -= 1
            out.append(c)
            i += 1
            continue
        # inside a string
        if c == "\\":
            out.append(text[i : i + 2] if keep_strings else "  ")
            i += 2
        elif text.startswith("$${", i) or text.startswith("%%{", i):
            out.append(text[i : i + 3] if keep_strings else "   ")
            i += 3
        elif text.startswith("${", i):
            stack.append("interp")
            depth.append(0)
            out.append("${")
            i += 2
        elif c == '"':
            stack.pop()
            out.append(c)
            i += 1
        else:
            out.append(c if keep_strings or c == "\n" else " ")
            i += 1
    assert stack == ["code"], "unterminated string or interpolation"
    result = "".join(out)
    assert len(result) == len(text)
    return result


class Hcl:
    """One file: `text` without comments (strings kept), `code` with string text blanked too."""

    def __init__(self, path: Path):
        self.path = path
        raw = path.read_text()
        self.text = scan(raw, keep_strings=True)
        self.code = scan(raw, keep_strings=False)

    def block(self, start: int) -> str:
        """The code of the block whose `{` is the first at or after `start`, braces included."""
        i = self.code.index("{", start)
        level = 0
        for j in range(i, len(self.code)):
            level += {"{": 1, "}": -1}.get(self.code[j], 0)
            if level == 0:
                return self.code[i : j + 1]
        raise AssertionError(f"{self.path}: unbalanced braces")

    def headers(self, kind: str) -> list[tuple[tuple[str, ...], str]]:
        """((labels...), body) of every top-level `kind "a" "b" {` block."""
        found = []
        for m in re.finditer(rf'^{kind}((?:\s+"[\w.-]+")*)\s*\{{', self.text, re.M):
            labels = tuple(re.findall(r'"([\w.-]+)"', m.group(1)))
            found.append((labels, self.block(m.start())))
        return found


def files(folder: Path, pattern: str = "*.tf") -> list[Hcl]:
    return [Hcl(p) for p in sorted(folder.glob(pattern))]


def arguments(body: str) -> set[str]:
    """The arguments set at the first level of a block (terraform fmt indents them by two spaces)."""
    return set(re.findall(r"^  (\w+)\s*=", body, re.M))


class Module:
    def __init__(self, folder: Path):
        self.folder = folder
        self.files = files(folder)
        assert self.files, folder
        self.code = "\n".join(f.code for f in self.files)
        self.variables: dict[str, str] = {}
        self.outputs: set[str] = set()
        self.resources: set[tuple[str, str]] = set()
        self.data: set[tuple[str, str]] = set()
        self.modules: dict[str, tuple[str, str]] = {}  # name -> (source, body)
        self.locals: set[str] = set()
        for f in self.files:
            self.variables |= {labels[0]: body for labels, body in f.headers("variable")}
            self.outputs |= {labels[0] for labels, _ in f.headers("output")}
            self.resources |= {(labels[0], labels[1]) for labels, _ in f.headers("resource")}
            self.data |= {(labels[0], labels[1]) for labels, _ in f.headers("data")}
            for labels, body in f.headers("module"):
                m = re.search(r'^\s*source\s*=\s*"([^"]+)"', f.text[f.text.index(f'module "{labels[0]}"') :], re.M)
                assert m, (f.path, labels)
                self.modules[labels[0]] = (m.group(1), body)
            for _, body in f.headers("locals"):
                self.locals |= arguments(body)

    def required(self) -> set[str]:
        return {name for name, body in self.variables.items() if not re.search(r"^\s+default\s*=", body, re.M)}


def refs(code: str, pattern: str) -> set[Any]:
    return set(re.findall(pattern, code))


RESOURCE_REF = rf"(?<![\w.])((?:{'|'.join(PROVIDERS)})_\w+)\.(\w+)"


@pytest.mark.parametrize("folder", MODULES + EXAMPLES, ids=lambda p: str(p.relative_to(TF)))
def test_every_reference_is_declared_and_every_declaration_used(folder: Path):
    mod = Module(folder)
    for f in mod.files:  # brackets balance outside strings and comments
        assert all(f.code.count(a) == f.code.count(b) for a, b in ("{}", "[]", "()")), f.path
    used_vars = refs(mod.code, r"\bvar\.(\w+)")
    assert used_vars <= set(mod.variables), used_vars - set(mod.variables)
    assert set(mod.variables) <= used_vars, f"declared, never used: {set(mod.variables) - used_vars}"
    used_locals = refs(mod.code, r"\blocal\.(\w+)")
    assert used_locals <= mod.locals, used_locals - mod.locals
    assert mod.locals <= used_locals, f"defined, never used: {mod.locals - used_locals}"
    used_data = refs(mod.code, r"\bdata\.(\w+)\.(\w+)")
    assert used_data <= mod.data, used_data - mod.data
    assert mod.data <= used_data, f"read, never used: {mod.data - used_data}"
    used_resources = refs(mod.code, RESOURCE_REF)
    assert used_resources <= mod.resources, used_resources - mod.resources
    used_modules = refs(mod.code, r"\bmodule\.(\w+)")
    assert used_modules <= set(mod.modules), used_modules - set(mod.modules)


@pytest.mark.parametrize("folder", MODULES + EXAMPLES, ids=lambda p: str(p.relative_to(TF)))
def test_every_variable_and_output_is_typed_and_described(folder: Path):
    mod = Module(folder)
    for f in mod.files:
        for (name,), _ in f.headers("variable"):
            body = f.block(f.text.index(f'variable "{name}"'))
            original = f.text[f.text.index(f'variable "{name}"') :][: len(body) + 20]
            assert re.search(r"^\s+type\s*=", body, re.M), (f.path, name)
            assert re.search(r'^\s+description\s*=\s*"[^"]{8,}', original, re.M), (f.path, name)
        for (name,), _ in f.headers("output"):
            original = f.text[f.text.index(f'output "{name}"') :]
            assert re.search(r'^\s+description\s*=\s*"[^"]{8,}', original, re.M), (f.path, name)


@pytest.mark.parametrize("folder", MODULES + EXAMPLES, ids=lambda p: str(p.relative_to(TF)))
def test_module_calls_pass_what_the_module_takes_and_requires(folder: Path):
    mod = Module(folder)
    for name, (source, body) in mod.modules.items():
        assert source.startswith("../"), f"{name}: a local module of this repository, not a download"
        child = Module((folder / source).resolve())
        given = arguments(body) - META_ARGUMENTS
        assert given <= set(child.variables), f"{folder}: {name} has no {given - set(child.variables)}"
        assert child.required() <= given, f"{folder}: {name} needs {child.required() - given}"
        for output in refs(mod.code, rf"\bmodule\.{name}\.(\w+)"):
            assert output in child.outputs, f"{folder}: module.{name}.{output}"


def _versions(folder: Path) -> dict[str, str]:
    (block,) = [body for f in files(folder) for _, body in f.headers("terraform")]
    text = next(f.text for f in files(folder) if "required_providers" in f.text)
    found = dict(re.findall(r'(\w+)\s*=\s*\{\s*source\s*=\s*"[^"]+"\s*version\s*=\s*"([^"]+)"', text))
    assert "required_version" in block, folder
    return found


@pytest.mark.parametrize("folder", MODULES + EXAMPLES, ids=lambda p: str(p.relative_to(TF)))
def test_every_provider_is_pinned_with_an_upper_bound(folder: Path):
    versions = _versions(folder)
    assert versions, folder
    for name, constraint in versions.items():
        assert "<" in constraint or "~>" in constraint, f"{folder}: {name} {constraint!r} lets a new major version in"
    # mock_provider in a test needs terraform 1.7
    assert any(re.search(r'required_version\s*=\s*">= 1\.([7-9]|\d\d)', f.text) for f in files(folder)), folder


@pytest.mark.parametrize("cloud", CLOUDS)
def test_each_example_uses_its_cloud_module_with_the_same_providers(cloud: str):
    example, module = Module(TF / "examples" / cloud), Module(TF / cloud)
    assert [source for source, _ in example.modules.values()] == [f"../../{cloud}"]
    assert set(_versions(TF / "examples" / cloud)) == set(_versions(TF / cloud)) | set(_versions(RELEASE))
    # the release module's providers are the cloud module's too, so one lock file covers the example
    assert set(_versions(RELEASE)) <= set(_versions(TF / cloud))
    example_vars = refs(Hcl(TF / "examples" / cloud / "terraform.tfvars.example").text, r"(?m)^(\w+)\s*=")
    assert example_vars == example.required(), example_vars ^ example.required()
    assert module.required() <= arguments(next(iter(example.modules.values()))[1])


def _test_file(cloud: str) -> Hcl:
    (path,) = (TF / cloud / "tests").glob("*.tftest.hcl")
    return Hcl(path)


@pytest.mark.parametrize("cloud", CLOUDS)
def test_terraform_tests_mock_every_provider_and_name_what_exists(cloud: str):
    """`terraform test` (CI) runs with mock_provider for each provider, so it needs no credentials and reaches no
    cloud; and what its runs refer to exists, so a renamed resource fails here before it fails there."""
    test, mod = _test_file(cloud), Module(TF / cloud)
    mocked = {labels[0] for labels, _ in test.headers("mock_provider")}
    assert mocked == set(_versions(TF / cloud)), mocked ^ set(_versions(TF / cloud))
    assert not test.headers("provider"), "a real provider block in a test would reach the cloud"
    assert refs(test.code, r"\boutput\.(\w+)") <= mod.outputs
    assert refs(test.code, RESOURCE_REF) <= mod.resources, refs(test.code, RESOURCE_REF) - mod.resources
    assert refs(test.code, r"\bvar\.(\w+)") <= set(mod.variables)
    for _, body in test.headers("variables"):
        assert arguments(body) <= set(mod.variables), arguments(body) - set(mod.variables)
    assert mod.required() <= arguments(test.headers("variables")[0][1])
    runs = [labels[0] for labels, _ in test.headers("run")]
    assert len(runs) >= 4 and len(set(runs)) == len(runs)
    assert re.search(r"command\s*=\s*apply", test.code), "one run applies (to the mocks) and checks the chart values"


# --- the chart values each cloud gives helm

TEMPLATE_CALL = re.compile(r'templatefile\("\$\{path\.module\}/([\w.-]+)",\s*\{')
SAMPLES: dict[str, Any] = {
    # modules/release/values.yaml.tftpl
    "edition": "dev",
    "oidc_issuer": "https://login.example.com/realms/acme",
    "oidc_audience": "agentcanvas",
    "oidc_client_id": "agentcanvas",
    "bootstrap_admin_emails": ["admin@example.com"],
    "secret_name": "agentcanvas-secrets",
    "migrate_secret_name": "agentcanvas-migrate",
    "api_replicas": 2,
    "worker_enabled": True,
    "ingress_enabled": True,
    "ingress_class_name": "nginx",
    "hostname": "agentcanvas.example.com",
    "ingress_tls": [{"secretName": "agentcanvas-tls", "hosts": ["agentcanvas.example.com"]}],
    # the clouds' cloud-values.yaml.tftpl
    "service_account_name": "agentcanvas-api",
    "role_arn": "arn:aws:iam::123456789012:role/prod-agentcanvas-api",
    "s3_endpoint": "https://s3.eu-west-1.amazonaws.com",
    "s3_region": "eu-west-1",
    "bucket": "prod-agentcanvas-20261224",
    "google_account": "prod-agentcanvas-api@acme-prod.iam.gserviceaccount.com",
    "client_id": "00000000-0000-0000-0000-000000000005",
    "workspaces_storage_class": "agentcanvas-files-nfs",
    "workspaces_size": "100Gi",
    "backup_storage_class": "managed-csi-premium",
}


def _templates(folder: Path) -> dict[Path, set[str]]:
    """Each template the module renders, with the names its templatefile() call passes."""
    found = {}
    for f in files(folder):
        for m in TEMPLATE_CALL.finditer(f.text):
            found[folder / m.group(1)] = arguments("\n" + re.sub(r"^ {2}", "", f.block(m.end() - 1), flags=re.M))
    return found


def render(template: Path) -> dict[str, Any]:
    text = template.read_text()
    body = re.sub(r"\$\{jsonencode\((\w+)\)\}", lambda m: json.dumps(SAMPLES[m.group(1)]), text)
    assert "${" not in body and "%{" not in body, f"{template.name}: only ${{jsonencode(name)}} placeholders"
    return yaml.safe_load(body)


def merge(base: dict[str, Any], over: dict[str, Any]) -> dict[str, Any]:
    """As helm merges values files: maps deeply, anything else replaced."""
    out = dict(base)
    for k, v in over.items():
        out[k] = merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def cloud_values(cloud: str) -> list[dict[str, Any]]:
    return [render(RELEASE / "values.yaml.tftpl"), render(TF / cloud / "cloud-values.yaml.tftpl")]


@pytest.mark.parametrize("folder", MODULES, ids=lambda p: str(p.relative_to(TF)))
def test_each_template_gets_exactly_the_names_it_uses(folder: Path):
    for template, passed in _templates(folder).items():
        used = set(re.findall(r"\$\{jsonencode\((\w+)\)\}", template.read_text()))
        assert used == passed, (
            f"{template.name}: passed but unused {passed - used}, used but not passed {used - passed}"
        )
        assert used <= set(SAMPLES), used - set(SAMPLES)


@pytest.mark.parametrize("cloud", CLOUDS)
def test_the_values_each_cloud_gives_the_chart_match_its_schema(cloud: str):
    schema = json.loads((CHART / "values.schema.json").read_text())
    chart_defaults = yaml.safe_load((CHART / "values.yaml").read_text())
    values = chart_defaults
    for layer in cloud_values(cloud):
        jsonschema.validate(merge(chart_defaults, layer), schema)
        values = merge(values, layer)
    jsonschema.validate(values, schema)
    sa = values["api"]["serviceAccount"]
    assert sa["create"] and sa["name"] == SAMPLES["service_account_name"] and sa["annotations"]
    assert values["secrets"]["existingSecret"] and values["secrets"]["migrateExistingSecret"]
    assert values["backup"]["enabled"] and values["migrations"]["preDump"]
    if cloud == "azure":  # no S3 on Azure: the workspaces share a volume
        assert values["workspaces"]["storage"] == "volume" and values["blobStore"]["kind"] == "db"
        assert values["workspaces"]["persistence"]["accessModes"] == ["ReadWriteMany"]
    else:  # no ReadWriteMany volume: workspaces, files and backups in the bucket
        assert values["workspaces"]["storage"] == "object" and values["blobStore"]["kind"] == "s3"
        assert values["backup"]["target"] == "s3"


@needs_helm
@pytest.mark.parametrize("cloud", CLOUDS)
def test_the_chart_renders_with_each_clouds_values(cloud: str, tmp_path: Path):
    args = [str(HELM), "template", "agentcanvas", str(CHART)]
    for i, layer in enumerate(cloud_values(cloud)):
        path = tmp_path / f"{i}.yaml"
        path.write_text(yaml.safe_dump(layer))
        args += ["-f", str(path)]
    done = subprocess.run(args, capture_output=True, text=True, timeout=60, check=False)
    assert done.returncode == 0, done.stderr
    docs = [d for d in yaml.safe_load_all(done.stdout) if d]
    (account,) = [d for d in docs if d["kind"] == "ServiceAccount" and d["metadata"]["name"] == "agentcanvas-api"]
    assert account["metadata"]["annotations"]
    api = next(d for d in docs if d["kind"] == "Deployment" and d["metadata"]["name"].endswith("-api"))
    pod = api["spec"]["template"]
    assert pod["spec"]["serviceAccountName"] == "agentcanvas-api"
    assert any(d["kind"] == "CronJob" for d in docs), "the nightly backup"
    (ingress,) = [d for d in docs if d["kind"] == "Ingress"]
    assert ingress["spec"]["tls"][0]["hosts"] == ["agentcanvas.example.com"]
    claims = {d["metadata"]["name"]: d for d in docs if d["kind"] == "PersistentVolumeClaim"}
    if cloud == "azure":
        assert pod["metadata"]["labels"]["azure.workload.identity/use"] == "true"
        claim = claims["agentcanvas-workspaces"]["spec"]
        assert claim["accessModes"] == ["ReadWriteMany"] and claim["storageClassName"] == "agentcanvas-files-nfs"
    else:
        assert not claims, "no volume at all: the bucket holds the workspaces and the backups"


# --- the defaults that keep the data safe, and nothing secret in the repository


def _all(folder: Path) -> str:
    return "\n".join(f.text for f in files(folder))


@pytest.mark.parametrize(
    ("cloud", "patterns"),
    [
        (
            "aws",
            [
                r"storage_encrypted\s*=\s*true",
                r"publicly_accessible\s*=\s*false",
                r"skip_final_snapshot\s*=\s*false",
                r'name\s*=\s*"rds.force_ssl"\s*value\s*=\s*"1"',
                r"restrict_public_buckets\s*=\s*true",
                r'status\s*=\s*"Enabled"',
                r'"aws:SecureTransport"\s*=\s*"false"',
                r"enable_key_rotation\s*=\s*true",
            ],
        ),
        (
            "gcp",
            [
                r"ipv4_enabled\s*=\s*false",
                r'ssl_mode\s*=\s*"ENCRYPTED_ONLY"',
                r"point_in_time_recovery_enabled\s*=\s*true",
                r'public_access_prevention\s*=\s*"enforced"',
                r"versioning\s*\{\s*enabled\s*=\s*true",
                r"rotation_period",
            ],
        ),
        (
            "azure",
            [
                r"public_network_access_enabled\s*=\s*false",
                r"purge_protection_enabled\s*=\s*true",
                r'key_opts\s*=\s*\["wrapKey", "unwrapKey"\]',
                r'key_permissions\s*=\s*\["Get", "WrapKey", "UnwrapKey"\]',
                r'mode\s*=\s*"ZoneRedundant"',
                r'value\s*=\s*"VECTOR"',
            ],
        ),
    ],
)
def test_the_defaults_keep_the_data_private_encrypted_and_recoverable(cloud: str, patterns: list[str]):
    text = _all(TF / cloud)
    for pattern in patterns:
        assert re.search(pattern, text), f"{cloud}: {pattern}"
    assert re.search(r"force_destroy\s*=\s*false", text) or cloud == "azure"  # Azure keeps files in the database
    # the database refuses deletion unless the operator turns that off on purpose
    assert re.search(r'variable "deletion_protection"[^}]*default\s*=\s*true', text, re.S)


def fmt_problems(path: Path) -> list[str]:
    """What `terraform fmt` would change in the layout, by hclwrite's rules: each line is indented two spaces per
    line above it that left a bracket open (a line opening two counts once); in a run of consecutive one-line
    `name = value` lines (a line opening a multi-line value, a comment or a blank line ends the run) the `=` signs
    line up one space after the longest name; no tabs, no trailing spaces, one newline at the end."""
    raw = path.read_text()
    code = scan(raw, keep_strings=False).split("\n")
    lines = raw.split("\n")
    problems = []
    if not raw.endswith("\n") or raw.endswith("\n\n"):
        problems.append("the file must end with exactly one newline")
    indents: list[int] = []
    run: list[tuple[int, int, int]] = []  # (line number, column of "=", width of the name with its indent)

    def close_run() -> None:
        if run:
            want = max(width for _, _, width in run) + 1
            problems.extend(
                f"line {n}: '=' at column {col}, terraform fmt puts it at {want}" for n, col, _ in run if col != want
            )
        run.clear()

    def change(s: str) -> int:
        return sum(s.count(o) for o in "{[(") - sum(s.count(c) for c in "}])")

    for number, (line, c) in enumerate(zip(lines, code, strict=True), start=1):
        if "\t" in line or line != line.rstrip():
            problems.append(f"line {number}: a tab or trailing space")
        if not c.strip():
            close_run()
            continue
        net = change(c)
        if net < 0:
            closed = -net
            while closed > 0 and indents:
                if closed >= indents[-1]:
                    closed -= indents.pop()
                else:
                    indents[-1] -= closed
                    closed = 0
        indent = len(line) - len(line.lstrip(" "))
        if indent != 2 * len(indents):
            problems.append(f"line {number}: indented {indent}, terraform fmt indents {2 * len(indents)}")
        if net > 0:
            indents.append(net)
        m = re.search(r"(?<![=!<>])=(?![=>])", c)
        if m and change(c[m.end() :]) == 0 and c[: m.start()].strip():
            name_width = len(c[: m.start()].rstrip())
            if line[name_width : m.start()] != " " * (m.start() - name_width):
                problems.append(f"line {number}: only spaces before '='")
            run.append((number, m.start(), name_width))
        else:
            close_run()
    close_run()
    return problems


HCL_FILES = sorted(p for p in TF.rglob("*") if p.suffix in (".tf", ".hcl") and ".terraform" not in p.parts)


@pytest.mark.parametrize("path", HCL_FILES, ids=lambda p: str(p.relative_to(TF)))
def test_the_files_are_laid_out_as_terraform_fmt_writes_them(path: Path):
    """CI runs terraform fmt -check; this catches most of what it would, without terraform."""
    assert fmt_problems(path) == []


SECRET_NAME = re.compile(r"(?i)password|secret|token|access_key|_key$")
NAMES_OF_SECRETS = {"existing_secret", "migrate_existing_secret", "tls_secret_name"}  # a Secret's name, not its value


def test_nothing_secret_is_written_into_the_terraform():
    for path in sorted(TF.rglob("*")):
        if path.is_dir() or ".terraform" in path.parts:
            continue
        text = path.read_text()
        for name, value in re.findall(r'(\w+)\s*=\s*"([^"]*)"', text):
            if SECRET_NAME.search(name) and name not in NAMES_OF_SECRETS:
                assert not value or "${" in value, f"{path}: {name} is written out"
        assert not re.search(r"AKIA[0-9A-Z]{16}|-----BEGIN", text), path
    ignored = (TF / ".gitignore").read_text()
    for pattern in ("*.tfstate", "terraform.tfvars", ".terraform/"):
        assert pattern in ignored


def test_the_secrets_the_chart_requires_are_created_and_the_api_never_holds_the_owner():
    """The keys values.yaml says the chart requires are in the Secret the module creates; the owner's URL and the
    app role's password go only to the migration Secret (the API connects as the ordinary role, under RLS)."""
    text = _all(RELEASE)
    app = text[
        text.index('resource "kubernetes_secret_v1" "app"') : text.index('resource "kubernetes_secret_v1" "migrate"')
    ]
    migrate = text[text.index('resource "kubernetes_secret_v1" "migrate"') : text.index('resource "helm_release"')]
    values_doc = (CHART / "values.yaml").read_text()
    required = re.findall(r"^\s*#\s+(DATABASE_URL|AGENTCANVAS_\w+|LANGGRAPH_\w+)\s{2,}", values_doc, re.M)
    assert {"DATABASE_URL", "AGENTCANVAS_SECRET_KEY", "LANGGRAPH_AES_KEY"} <= set(required)
    for key in [*required, "AGENTCANVAS_KMS_KEY"]:
        assert re.search(rf"^\s+{key}\s*=", app, re.M), key
    for key in ("MIGRATE_DATABASE_URL", "APP_DB_USER", "APP_DB_PASSWORD"):
        assert re.search(rf"^\s+{key}\s*=", migrate, re.M) and key not in app, key
    assert "var.database_owner_password" not in app and "var.app_db_user}:" in app


def test_the_chart_comes_from_where_releases_publish_it():
    published = re.search(r"`(oci://[^`]+)/agentcanvas`", (ROOT / "docs/user-guide/releases.md").read_text())
    assert published
    for cloud in CLOUDS:
        text = _all(TF / cloud)
        assert re.search(rf'variable "chart_repository"[^}}]*default\s*=\s*"{re.escape(published.group(1))}"', text), (
            cloud
        )


def test_ci_and_local_ci_run_the_terraform_gate_and_the_docs_explain_each_architecture():
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text())
    steps = workflow["jobs"]["terraform"]["steps"]
    assert any(s.get("run") == "scripts/terraform-check.sh" for s in steps)
    assert "permissions" not in workflow["jobs"]["terraform"]  # the workflow's read-only token, no id-token
    script = (ROOT / "scripts" / "terraform-check.sh").read_text()
    for step in (
        "fmt -check",
        "validate",
        "tflint",
        " test ",
        "-backend=false",
        "-u AWS_ACCESS_KEY_ID",
        "-u KUBECONFIG",
    ):
        assert step in script, step
    assert not re.search(r"\b(plan|apply)\b(?! against)", script.split("set -euo pipefail", 1)[1])
    assert "s_terraform" in (ROOT / "scripts" / "ci-local.sh").read_text()
    guide = (ROOT / "docs" / "user-guide" / "reference-architectures.md").read_text()
    for heading in ("Compose on one server", "High availability in one region", "warm standby", "Air-gapped"):
        assert heading.lower() in guide.lower(), heading
    for cloud in CLOUDS:
        assert f"infra/terraform/{cloud}" in guide and f"infra/terraform/examples/{cloud}" in guide
    assert "user-guide/reference-architectures.md" in (ROOT / "mkdocs.yml").read_text()
