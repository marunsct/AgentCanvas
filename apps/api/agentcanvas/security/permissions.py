"""Permissions and roles (SEC-4): what each request needs, and what each role may do.

Every signed-in route needs one **permission** (`required`), or none for what anyone does for themselves (their own
profile, preferences, API tokens, sessions, invitations and app sign-ins). A **role** is a set of permissions:

- the five built-in roles, weakest first: `user` (runs the apps shared with them, nothing else), `viewer` (reads),
  `reviewer` (reads and decides inbox items and releases), `builder` (builds, runs and publishes) and `admin`
  (everything). Each permission has the weakest built-in role that holds it (`Permission.level`), and a built-in
  role holds every permission at or below its rank, so the built-in roles allow exactly what they always did
  (tests/test_permissions.py checks every route);
- two ready-made roles, `auditor` (a viewer who also reads the audit log and spending) and `publisher` (a reviewer
  who also publishes and manages deployments, without building);
- an organisation's **custom roles** (`org_role`): a built-in base role, plus permissions it grants, minus
  permissions it denies.

Every role keeps its base role's rank (`RANK`): what compares roles (an API token's role, the strongest of a person's
project bindings, SCIM groups and the identity provider's groups) still compares base roles, and a custom role never
counts as more than its base there. A custom role is valid only with the base it was given: a membership whose role
was changed elsewhere (SCIM, the identity provider's groups) falls back to the built-in role it now has.

The service operator's routes (`/v1/operator/...`, OPS-7a) need no permission of an organisation: whether the caller
is one of the server's operators (`AGENTCANVAS_OPERATOR_EMAILS`, signed in) is not something an organisation's role
can give or take away, so `api/v1/operator.py` checks it on every one of them.

An API token may be **scoped** (SEC-5): it carries a list of these permissions and does only those, on top of its
role (`narrowed`). One more scope, `operator`, is no organisation's permission: on a token an operator of the
service made for themselves, alone, it reaches the operator API (`/v1/operator/...`) and nothing else.

Some permissions are never granted to a role below admin (`ADMIN_ONLY`): they reach every member's access at once
(everyone's API tokens and the SCIM token, the organisation's security settings and which groups give which roles,
deleting the organisation).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

# the built-in roles, weakest first
ROLES = ("user", "viewer", "reviewer", "builder", "admin")
RANK = {r: i for i, r in enumerate(ROLES)}
READS = ("GET", "HEAD", "OPTIONS")


@dataclass(frozen=True)
class Permission:
    key: str
    level: str  # the weakest built-in role that holds it
    label: str
    description: str


def _p(key: str, level: str, label: str, description: str) -> tuple[str, Permission]:
    return key, Permission(key, level, label, description)


PERMISSIONS: dict[str, Permission] = dict(
    [
        _p(
            "apps.use",
            "user",
            "Use apps",
            "open the apps shared with you, run them, and decide what names you",
        ),
        _p(
            "workspace.read",
            "viewer",
            "Read",
            "see projects, workflows, runs, deployments, datasets and the organisation's members and policies; ask "
            "the Copilot about them",
        ),
        _p("inbox.decide", "reviewer", "Decide inbox items", "approve, reject or answer what a run asks a person"),
        _p("annotations.review", "reviewer", "Review runs", "add runs to annotation queues and annotate them"),
        _p(
            "deployment.approve",
            "reviewer",
            "Approve releases",
            "approve or reject a release request, where the environment's rule lets the role approve",
        ),
        _p("workflow.edit", "builder", "Build", "create and change projects, workflows, versions, triggers and setup"),
        _p("run.start", "builder", "Run", "start, continue and cancel runs, and try models in the playground"),
        _p(
            "deployment.publish",
            "builder",
            "Publish",
            "publish, promote, roll back and take down deployments, and withdraw release requests",
        ),
        _p(
            "deployment.manage",
            "builder",
            "Manage deployments",
            "API keys, share links, sign-in, limits and the end users' data of deployments",
        ),
        _p("secrets.manage", "builder", "Manage secrets", "set and delete a project's secrets"),
        _p("code.edit", "builder", "Edit code", "change a project's files and scripts, and its sandbox"),
        _p(
            "library.publish",
            "builder",
            "Publish to the library",
            "publish a project's blocks, tools and scripts as a new version of the organisation's library",
        ),
        _p(
            "connections.manage",
            "builder",
            "Manage connections",
            "a project's action connections, the OAuth apps of app connectors, and trying connectors' actions",
        ),
        _p("knowledge.manage", "builder", "Manage knowledge", "create, fill and change knowledge bases"),
        _p(
            "eval.manage",
            "builder",
            "Manage evaluation",
            "datasets, evaluators, experiments, test cases, red-team runs and annotation queues",
        ),
        _p("members.manage", "admin", "Manage members", "invite and remove members, change roles, define roles"),
        _p("audit.read", "admin", "Read the audit log", "read and verify the organisation's audit log"),
        _p("spending.read", "admin", "Read spending", "see what the organisation and each project spent"),
        _p("spending.manage", "admin", "Manage spending caps", "set a project's spending caps"),
        _p(
            "policies.manage",
            "admin",
            "Manage policies",
            "policies, approved models and connectors, release gates, environment rules, run holds, the "
            "organisation's gallery and removing versions of its library",
        ),
        _p("runs.stop", "admin", "Stop all runs", "stop every run of the organisation at once"),
        _p(
            "data.export",
            "admin",
            "Export data",
            "export the organisation's data, answer data-subject requests and send traces to another service",
        ),
        _p(
            "projects.manage",
            "admin",
            "Manage projects",
            "rename, delete or move projects and limit their runs at once; their own admins still manage their members",
        ),
        _p("tokens.manage", "admin", "Manage API and SCIM tokens", "see and revoke everyone's API tokens, SCIM"),
        _p(
            "org.settings",
            "admin",
            "Organisation settings",
            "the organisation's settings, security, groups, notifications, event webhooks and connectors",
        ),
        _p("org.delete", "admin", "Delete the organisation", "delete the organisation, or take its deletion back"),
        _p(
            "legal.hold",
            "admin",
            "Legal holds",
            "place and release legal holds: what they cover is kept from retention, erasure and deletion",
        ),
    ]
)
# never granted below admin: they change everyone's access at once
ADMIN_ONLY = frozenset({"tokens.manage", "org.settings", "org.delete"})
# the scope of an operator's own token for the operator API (SEC-5): not an organisation's permission
OPERATOR = "operator"
SCOPES = frozenset({*PERMISSIONS, OPERATOR})


def narrowed(perms: frozenset[str], scopes: Iterable[str] | None) -> frozenset[str]:
    """What a token scoped to `scopes` (None: not scoped) may do of `perms`."""
    return perms if scopes is None else perms & frozenset(scopes)


def within(role: str, scopes: Iterable[str] | None) -> str:
    """The role a token scoped to `scopes` acts as, for checks that read the role itself (an admin may override a
    release gate, use a service connection): the highest built-in role up to `role` whose every permission the
    scopes hold, so a narrowed admin token is no admin there (SEC-5). Unscoped (None): `role`; the least: viewer,
    which only names the lowest rank, the permissions still come from the scopes (`narrowed`)."""
    if scopes is None or role not in RANK:
        return role
    held = frozenset(scopes)
    fits = [r for r in ROLES if RANK[r] <= RANK[role] and RANK[r] >= RANK["viewer"] and builtin(r) <= held]
    return max(fits, key=RANK.__getitem__, default="viewer" if RANK[role] >= RANK["viewer"] else role)


def builtin(role: str) -> frozenset[str]:
    """The permissions of a built-in role (none for an unknown one)."""
    rank = RANK.get(role)
    if rank is None:
        return frozenset()
    return _BUILTIN[role]


_BUILTIN = {r: frozenset(k for k, p in PERMISSIONS.items() if RANK[p.level] <= RANK[r]) for r in ROLES}


@dataclass(frozen=True)
class RoleDef:
    """A role besides the five built-in ones: a ready-made one, or an organisation's own."""

    key: str
    name: str
    base: str
    grants: frozenset[str] = field(default_factory=frozenset)
    denies: frozenset[str] = field(default_factory=frozenset)
    description: str = ""
    ready_made: bool = False

    @property
    def permissions(self) -> frozenset[str]:
        return (builtin(self.base) | self.grants) - self.denies


READY_MADE: dict[str, RoleDef] = {
    "auditor": RoleDef(
        "auditor", "Auditor", "viewer", frozenset({"audit.read", "spending.read"}),
        description="reads everything, the audit log and spending included; changes nothing", ready_made=True,
    ),
    "publisher": RoleDef(
        "publisher", "Publisher", "reviewer", frozenset({"deployment.publish", "deployment.manage"}),
        description="reviews, approves and publishes what builders made, without building", ready_made=True,
    ),
}  # fmt: skip
RESERVED = frozenset({*ROLES, *READY_MADE})  # keys an organisation's own role cannot take


def definition(key: str | None, defs: Mapping[str, RoleDef] | None = None) -> RoleDef | None:
    if not key:
        return None
    return READY_MADE.get(key) or (defs or {}).get(key)


def of(base: str, key: str | None = None, defs: Mapping[str, RoleDef] | None = None) -> frozenset[str]:
    """The permissions of someone with built-in role `base` and role `key` (custom or ready-made, None for none). A
    role defined on another base (or gone) gives the base's own."""
    found = definition(key, defs)
    if found is None or found.base != base:
        return builtin(base)
    return found.permissions


def check_definition(base: str, grants: Iterable[str], denies: Iterable[str]) -> list[str]:
    """What is wrong with a role definition (empty when nothing)."""
    problems: list[str] = []
    if base not in RANK:
        problems.append(f"'{base}' is not a built-in role ({', '.join(ROLES)})")
    unknown = sorted({*grants, *denies} - set(PERMISSIONS))
    if unknown:
        problems.append("unknown permissions: " + ", ".join(unknown))
    if base != "admin" and (kept := sorted(set(grants) & ADMIN_ONLY)):
        problems.append("only the admin role has " + ", ".join(kept))
    return problems


def separated(perms: frozenset[str], base: str, separate_publish: bool) -> frozenset[str]:
    """Separation of duties (`separate_publish`, Settings > Organisation > Security): who may build may not publish;
    admins still may (they can switch it off anyway)."""
    if separate_publish and base != "admin" and "workflow.edit" in perms:
        return perms - {"deployment.publish"}
    return perms


# ------------------------------------------------------------------------------------------------- routes ----
# areas whose every request (reads too) needs one permission, by path prefix (without /v1); the first match counts
_AREAS: tuple[tuple[str, str], ...] = (
    ("/org/audit", "audit.read"),
    ("/org/guards/events", "audit.read"),  # which runs a guard blocked or changed (no text): audit material
    ("/org/spending", "spending.read"),
    ("/org/tokens", "tokens.manage"),
    ("/org/rotation", "tokens.manage"),  # what is due for rotation: everyone's tokens among it (SEC-7b)
    ("/org/service-accounts", "tokens.manage"),  # identities that are not people, and their tokens (SEC-5)
    ("/org/scim", "tokens.manage"),
    ("/org/notifications", "org.settings"),
    ("/org/webhooks", "org.settings"),
    ("/org/deletion", "org.delete"),
    ("/org/export", "data.export"),
    ("/org/legal-holds", "legal.hold"),  # what is kept for a legal matter, and why (SEC-6a)
    ("/org/end-users/", "data.export"),
    # which workflows of every project use a retiring model, and replacing it in them (AIQ-06b)
    ("/org/models/retiring", "policies.manage"),
    # which workflows of every project a policy would refuse if it blocked
    ("/org/policies/blocking-preview", "policies.manage"),
    ("/server/", "org.settings"),
)
# changes inside the organisation's own pages (/org/...), by prefix; others need `org.settings`
_ORG_WRITES: tuple[tuple[str, str], ...] = (
    ("/org/members", "members.manage"),  # erasing one needs `data.export` too (api/v1/org.py)
    ("/org/roles", "members.manage"),
    ("/org/policies", "policies.manage"),
    ("/org/run-policy", "policies.manage"),
    ("/org/runs/holds", "policies.manage"),
    ("/org/runs/stop", "runs.stop"),
    ("/org/environments/", "policies.manage"),
    ("/org/guards", "policies.manage"),  # the organisation's guards: rules every run gets, like its policies
    ("/org/models", "policies.manage"),  # the model registry: approved and blocked models, prices budgets count
    ("/org/incidents", "policies.manage"),  # the AI incident register (AIQ-11): open, dismiss, close, report
    ("/org/gallery", "policies.manage"),  # the organisation's gallery: the packs everyone is offered (COMP-10)
    ("/org/library", "policies.manage"),  # removing a version of the organisation's block library (DEV-9b)
)
# requests that need something other than their area's permission
ROUTES: dict[tuple[str, str], str | None] = {
    # read-only checks and questions, and saying "I have this open"
    ("POST", "/workflows/{wf_id}/validate"): "workspace.read",
    ("POST", "/expressions/check"): "workspace.read",
    ("POST", "/knowledge/{kb_id}/search"): "workspace.read",
    ("POST", "/projects/{project_id}/runs/ask"): "workspace.read",
    ("POST", "/workflows/{wf_id}/copilot/messages"): "workspace.read",  # Ask mode; Build checks workflow.edit
    ("POST", "/workflows/{wf_id}/copilot/stop"): "workspace.read",
    ("DELETE", "/workflows/{wf_id}/copilot"): "workspace.read",
    ("POST", "/workflows/{wf_id}/copilot/threads/{conv_id}/open"): "workspace.read",
    ("PATCH", "/workflows/{wf_id}/copilot/threads/{conv_id}"): "workspace.read",
    ("DELETE", "/workflows/{wf_id}/copilot/threads/{conv_id}"): "workspace.read",
    ("POST", "/workflows/{wf_id}/presence"): "workspace.read",
    ("POST", "/projects/{project_id}/manifest/plan"): "workspace.read",  # projects as code: a plan changes nothing
    ("POST", "/projects/import/plan"): "workspace.read",  # what a new project from files would hold: makes nothing
    ("POST", "/projects/{project_id}/packs/inspect"): "workspace.read",  # what a pack holds (COMP-10): changes nothing
    # a new version of the organisation's block library, from a project's code (DEV-9b)
    ("POST", "/projects/{project_id}/library/versions"): "library.publish",
    ("DELETE", "/workflows/{wf_id}/presence/{session_id}"): "workspace.read",
    # makes a workflow: trying a model in the playground does not give that
    ("POST", "/projects/{project_id}/playground/workflow"): "workflow.edit",
    # each person's own app sign-ins (the endpoints check whose they are)
    ("POST", "/connections/authorize"): None,
    ("POST", "/connections/callback"): None,
    ("DELETE", "/connections/{connection_id}"): None,
    ("POST", "/connectors/{connector_id}/authorize"): None,
    ("PUT", "/connectors/{connector_id}/credentials"): None,
    ("POST", "/connectors/{connector_id}/test"): None,
    # a list to choose a field's value from while building: changes nothing, read with the caller's own connection
    ("POST", "/connectors/{connector_id}/options/{action}"): "workflow.edit",
    # the folders of the service connection, to pick one a knowledge source follows (the endpoint checks for admins)
    ("GET", "/connectors/{connector_id}/browse"): "knowledge.manage",
    # the organisation's service connections of an app, with what uses them, across its projects
    ("GET", "/org/connectors/{connector_id}/connections"): "org.settings",
    # deciding
    ("POST", "/inbox/{interrupt_id}/decision"): "inbox.decide",
    ("POST", "/workflows/{wf_id}/inbox/decisions"): "inbox.decide",
    ("POST", "/threads/{thread_id}/resume"): "inbox.decide",
    ("POST", "/annotation-queues/{aq_id}/items"): "annotations.review",
    ("POST", "/annotation-items/{item_id}/annotations"): "annotations.review",
    ("POST", "/release-requests/{req_id}/approve"): "deployment.approve",
    ("POST", "/release-requests/{req_id}/reject"): "deployment.approve",
    # publishing
    ("POST", "/workflows/{wf_id}/publish"): "deployment.publish",
    ("POST", "/workflows/{wf_id}/promote"): "deployment.publish",
    ("POST", "/deployments/{dep_id}/rollback"): "deployment.publish",
    ("POST", "/deployments/{dep_id}/rollout"): "deployment.publish",  # staged rollouts (AIQ-03): what runs there
    ("POST", "/deployments/{dep_id}/rollout/advance"): "deployment.publish",
    ("POST", "/deployments/{dep_id}/rollout/abort"): "deployment.publish",
    ("DELETE", "/deployments/{dep_id}"): "deployment.publish",
    ("POST", "/release-requests/{req_id}/withdraw"): "deployment.publish",
    ("GET", "/deployments/{dep_id}/share"): "deployment.manage",  # the link is a capability
    ("GET", "/deployments/{dep_id}/keys"): "deployment.manage",
    # the organisation admin's (or a project admin's) controls
    ("PUT", "/workflows/{wf_id}/gates/{environment}"): "policies.manage",
    ("DELETE", "/workflows/{wf_id}/gates/{environment}"): "policies.manage",
    ("PUT", "/projects/{project_id}/trace-export"): "data.export",
    ("DELETE", "/projects/{project_id}/trace-export"): "data.export",
    ("PATCH", "/projects/{project_id}"): "projects.manage",
    ("DELETE", "/projects/{project_id}"): "projects.manage",
    ("PUT", "/projects/{project_id}/workspace"): "projects.manage",
    ("GET", "/projects/{project_id}/spending-caps"): "spending.read",
    ("PUT", "/projects/{project_id}/spending-caps"): "spending.manage",
    ("PUT", "/projects/{project_id}/run-limit"): "projects.manage",  # its share of the run queue (OPS-4)
    ("PUT", "/projects/{project_id}/members"): "members.manage",
    ("DELETE", "/projects/{project_id}/members/{member_id}"): "members.manage",
    ("DELETE", "/org"): "org.delete",
    ("GET", "/status"): None,  # public: the service's status in one word (api/v1/operator.py), no sign-in at all
    # public: a workload's own identity token for a service account's (SEC-5); the token it presents is the check
    ("POST", "/auth/token-exchange"): None,
    ("GET", "/org/members/{user_id}/export"): "data.export",
}
# requests that may do something more than their own permission covers, and what that needs as well: checked where it is
# done, once the request is known to do it (`api/deps.also`, or left out and said to be). A route that writes such a
# thing and is not here fails tests/test_side_effect_permissions.py
SIDE_EFFECTS: dict[tuple[str, str], tuple[str, ...]] = {
    ("PUT", "/projects/{project_id}/setup"): ("secrets.manage",),  # the model's key, kept as a project secret
    # what a template, wizard or pack brings: code (refused), a dataset, evaluators and tests (left out)
    ("POST", "/projects/{project_id}/workflows"): ("code.edit", "eval.manage"),
    ("POST", "/projects/{project_id}/recipes/{recipe_key}/apply"): ("code.edit", "eval.manage"),
    ("POST", "/projects/{project_id}/packs/import"): ("code.edit", "eval.manage"),
    ("POST", "/projects/{project_id}/workflows/import"): ("code.edit",),  # an Agents SDK file's function tools
    # the files and tests of a proposal the person keeps
    ("POST", "/workflows/{wf_id}/copilot/proposals/{proposal_id}"): ("code.edit", "eval.manage"),
    ("POST", "/workflows/{wf_id}/copilot/proposals/{proposal_id}/accept"): ("code.edit", "eval.manage"),
    ("POST", "/workflows/{wf_id}/go-live/{check_id}/fix"): ("eval.manage", "org.settings"),  # a sample test; notices
    # projects as code: each item by its kind (`services/manifest.check_permissions`)
    ("POST", "/projects/{project_id}/manifest/apply"): ("code.edit", "eval.manage", "secrets.manage"),
}
# changes outside the organisation's pages that need something narrower than `workflow.edit`, by path pattern
_WRITES: tuple[tuple[str, str], ...] = (
    (r"^/workflows/\{wf_id\}/runs/", "run.start"),
    (r"^/threads/\{thread_id\}/(continue|fork|state)$", "run.start"),
    (r"^/runs/\{run_id\}/cancel$", "run.start"),
    (r"^/batches/\{batch_id\}/cancel$", "run.start"),  # stop a bulk run of the project's apps (HELP-7)
    (r"^/runs/\{run_id\}/summary-links", "run.start"),  # links to a run's summary page (HELP-7)
    (r"^/projects/\{project_id\}/(playground/|events|uploads)", "run.start"),
    (r"^/deployments/\{dep_id\}/(runs|threads/|files$|mcp$|a2a$|ag-ui$)", "run.start"),
    (r"^/share/", "run.start"),
    (r"^/hooks/", "run.start"),
    (r"^/forms/", "run.start"),
    (r"^/channels/", "run.start"),  # Slack's and Teams' calls (HELP-5a/5b): public, their signatures are the check
    (r"^/deployments/\{dep_id\}/(online-evaluators|scores/backfill$)", "eval.manage"),
    (r"^/deployments/\{dep_id\}/", "deployment.manage"),
    (r"^/projects/\{project_id\}/secrets/", "secrets.manage"),
    (r"^/projects/\{project_id\}/(files/|files-move$|scripts$|sandbox$|library$)", "code.edit"),
    (r"^/workflows/\{wf_id\}/copilot/code$", "code.edit"),
    (r"^/projects/\{project_id\}/action-connections", "connections.manage"),
    (r"^/connections/clients$", "connections.manage"),
    (r"^/connectors/\{connector_id\}/actions/", "connections.manage"),
    (r"^/mcp/inspect$", "connections.manage"),
    (r"^/mcp-registry/probe$", "connections.manage"),
    (r"^/knowledge/", "knowledge.manage"),
    (r"^/projects/\{project_id\}/knowledge", "knowledge.manage"),
    (r"^/(datasets|evaluators|experiments|online-evaluators|annotation-queues|annotation-items)/", "eval.manage"),
    (r"^/workflows/\{wf_id\}/(datasets|evaluators|experiments|annotation-queues|test-cases|red-team|finetune-export)",
     "eval.manage"),
    (r"^/runs/\{run_id\}/test-case$", "eval.manage"),
)  # fmt: skip
_WRITES_RE = tuple((re.compile(p), perm) for p, perm in _WRITES)


def required(method: str, path: str) -> str | None:
    """The permission `method` on the route template `path` (with or without the /v1 prefix) needs; None: anyone
    signed in may, for themselves."""
    path = path.removeprefix("/v1")
    if (method, path) in ROUTES:
        return ROUTES[(method, path)]
    if path.startswith("/operator/"):  # the service's operators: no organisation's role, api/v1/operator.py checks
        return None
    for prefix, perm in _AREAS:
        if path.startswith(prefix):
            return perm
    if path in ("/me", "/guide") or path.startswith(("/me/", "/guide/")):  # the user guide says the same to everyone
        return None
    if path in ("/apps", "/waiting") or path.startswith(("/apps/", "/waiting/")):  # /waiting: what names the caller
        return "apps.use"
    if path.startswith("/org/"):
        if method in READS:
            return "workspace.read"
        return next((perm for prefix, perm in _ORG_WRITES if path.startswith(prefix)), "org.settings")
    if method in READS:
        return "workspace.read"
    return next((perm for pattern, perm in _WRITES_RE if pattern.search(path)), "workflow.edit")


def level(perm: str | None) -> str:
    """The weakest built-in role a permission (None: none) needs."""
    return "user" if perm is None else PERMISSIONS[perm].level
