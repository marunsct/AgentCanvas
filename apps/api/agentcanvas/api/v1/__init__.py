"""Versioned public API (/v1).

Every route requires a signed-in user (M7-T1), and every id it names must belong to the user's
organisation (M7-T2) and the user's role must allow it (M7-T3), except the deployment endpoints and their MCP, A2A and
AG-UI faces (deployment API keys), signed webhooks (HMAC, from triggers and Matura), share links and the links in
approval notifications (their token) and the sign-in configuration.
"""

from fastapi import APIRouter, Depends

from agentcanvas.api import idempotency
from agentcanvas.api.confined import environment_policy
from agentcanvas.api.conventions import RATE_LIMITED
from agentcanvas.api.deps import current_user, org_scope, role_policy
from agentcanvas.api.v1 import (
    action_connections,
    agui,
    annotation,
    approval_links,
    apps,
    auth,
    batches,
    bridges,
    catalog,
    channels,
    connections,
    connector_options,
    connectors,
    copilot,
    datasets,
    deployments,
    designs,
    digests,
    evaluators,
    events,
    experiments,
    files,
    finetune,
    forms,
    gates,
    gitsync,
    guide,
    inbox,
    incidents,
    knowledge,
    legal_holds,
    library,
    live,
    manifest,
    matura,
    mcp_registry,
    memory,
    model_choices,
    notifications,
    online,
    operator,
    org,
    org_encryption,
    org_guards,
    org_models,
    org_webhooks,
    packs,
    playground,
    presence,
    projects,
    prompts,
    protocols,
    recipes,
    red_team,
    releases,
    roles,
    rollouts,
    rotation,
    run_notify,
    run_queue,
    run_summaries,
    runs,
    saml,
    secrets,
    server,
    service_accounts,
    setup,
    share,
    system_record,
    tables,
    tokens,
    tools,
    traces,
    triggers,
    variables,
    versions,
    waiting,
    workflows,
    workspace,
)

signed_in = APIRouter(
    dependencies=[
        Depends(current_user),
        Depends(role_policy),
        Depends(org_scope),
        Depends(environment_policy),
        Depends(idempotency.for_created),  # last: a key is claimed only for a request that may be made
    ]
)
signed_in.include_router(auth.router)
signed_in.include_router(catalog.router)
signed_in.include_router(mcp_registry.router)
signed_in.include_router(org.router)
signed_in.include_router(roles.router)
signed_in.include_router(notifications.router)
signed_in.include_router(org_webhooks.router)
signed_in.include_router(org_encryption.router)
signed_in.include_router(legal_holds.router)  # data kept for a legal matter (SEC-6a)
signed_in.include_router(library.router)  # the organisation's block library (DEV-9b)
signed_in.include_router(org_guards.router)
signed_in.include_router(org_models.router)
signed_in.include_router(incidents.router)
signed_in.include_router(org.org_router)
signed_in.include_router(connections.router)
signed_in.include_router(connectors.router)
signed_in.include_router(connector_options.router)
signed_in.include_router(tokens.router)
signed_in.include_router(service_accounts.router)  # identities that are not people (SEC-5)
signed_in.include_router(manifest.router)  # projects as code (DEV-5): before projects, for /projects/import
signed_in.include_router(projects.router)
signed_in.include_router(live.router)
signed_in.include_router(model_choices.router)
signed_in.include_router(workflows.router)
signed_in.include_router(designs.router)
signed_in.include_router(bridges.router)
signed_in.include_router(copilot.router)
signed_in.include_router(runs.router)
signed_in.include_router(inbox.router)
signed_in.include_router(run_queue.router)  # the run queue, and projects' and deployments' own limits (OPS-4)
signed_in.include_router(digests.router)
signed_in.include_router(tools.router)
signed_in.include_router(memory.router)
signed_in.include_router(knowledge.router)
signed_in.include_router(files.router)
signed_in.include_router(workspace.router)
signed_in.include_router(secrets.router)
signed_in.include_router(rotation.router)
signed_in.include_router(variables.router)
signed_in.include_router(prompts.router)  # the prompt registry (AIQ-10)
signed_in.include_router(action_connections.router)
signed_in.include_router(tables.router)
signed_in.include_router(setup.router)
signed_in.include_router(playground.router)
signed_in.include_router(events.router)
signed_in.include_router(versions.router)
signed_in.include_router(gitsync.router)
signed_in.include_router(datasets.router)
signed_in.include_router(evaluators.router)
signed_in.include_router(experiments.router)
signed_in.include_router(red_team.router)
signed_in.include_router(presence.router)
signed_in.include_router(finetune.router)
signed_in.include_router(gates.router)
signed_in.include_router(online.router)
signed_in.include_router(traces.router)
signed_in.include_router(annotation.router)
signed_in.include_router(deployments.router)
signed_in.include_router(releases.router)
signed_in.include_router(rollouts.router)  # staged rollouts: canary and shadow (AIQ-03)
signed_in.include_router(share.router)
signed_in.include_router(apps.router)  # apps for the organisation's own people (HELP-6)
signed_in.include_router(waiting.router)  # what waits for one of them by name (LAST-H)
signed_in.include_router(batches.router)  # bulk runs of an app from a CSV file (HELP-7)
signed_in.include_router(run_summaries.router)  # links to a run's summary page (HELP-7)
signed_in.include_router(channels.router)  # a deployment's Slack app and Teams bot (HELP-5a/5b)
signed_in.include_router(system_record.router)
signed_in.include_router(triggers.router)
signed_in.include_router(run_notify.router)
signed_in.include_router(recipes.router)  # outcome wizards and the Go-live checklist (HELP-8)
signed_in.include_router(packs.router)  # packs and the gallery (COMP-10)
signed_in.include_router(server.router)
signed_in.include_router(guide.router)
signed_in.include_router(operator.router)  # the service's operators only (OPS-7a)

router = APIRouter(prefix="/v1")
router.include_router(signed_in)
router.include_router(auth.public_router)
router.include_router(saml.public_router)  # SAML sign-in (SEC-3): the provider's signed answer is the check
router.include_router(service_accounts.public_router)  # POST /v1/auth/token-exchange: a workload's identity token
router.include_router(operator.public_router)  # GET /v1/status
router.include_router(connections.public_router)  # our OAuth client metadata document: fetched by servers
# every call of these is counted against the deployment's, the webhook's and the project's rate limits
router.include_router(deployments.public_router, responses=RATE_LIMITED)
router.include_router(protocols.router)  # MCP and A2A, deployment keys (their calls declare RATE_LIMITED)
router.include_router(agui.router)  # AG-UI, deployment keys
router.include_router(triggers.public_router, responses=RATE_LIMITED)
# form triggers' pages (HELP-4): the token is the capability
router.include_router(forms.public_router, responses=RATE_LIMITED)
router.include_router(channels.public_router)  # Slack's and Teams' calls (HELP-5a/5b): their signatures are the check
# the token is the capability: share links (S23), a run's summary page (HELP-7), approval notifications' links (F-9)
router.include_router(share.public_router, responses=RATE_LIMITED)
router.include_router(run_summaries.public_router, responses=RATE_LIMITED)
router.include_router(approval_links.public_router, responses=RATE_LIMITED)
router.include_router(org.exports_router)  # an organisation export's download link (E-7): the token is the capability
router.include_router(matura.public_router)  # Matura's webhooks (TS9a): HMAC
