"""SEC-8: run content encrypted at rest with each organisation's data key.

Covers what is stored (raw SQL shows ciphertext only), what reads back (the API, a resumed approval, the shared event
stream, an end user's export and erasure), rows written before (readable, then encrypted by the resumable backfill),
an organisation turning it on for itself, a revoked organisation key (503, nothing written in clear), and the list
of every column of the schema: a new column that may hold run content fails `test_every_column_is_sealed_or_exempt`
until it is sealed or exempted here with a reason.
"""

from __future__ import annotations

import sqlite3

import pytest
from sqlalchemy import JSON, LargeBinary, String, Text, select, text, update
from sqlalchemy.exc import StatementError
from test_kms_providers import ARN, org_keys  # noqa: F401 - fixture
from test_publish import bearer
from test_runs_v1 import events, triage_api  # noqa: F401 - fixture
from test_share import ADA, publish, say, share_on

from agentcanvas.adapters.langchain.persistence import _sqlite_path
from agentcanvas.db import sealed
from agentcanvas.db.models import Base, ContentSealProgress, Run, RunEvent, Thread
from agentcanvas.security import run_content
from agentcanvas.security.kms import KeyUnavailable

SECRET = "Ada-Lovelace-7731"
ORG = "org_default"


@pytest.fixture
async def settings(settings, request):
    """Every organisation's run content encrypted, unless a test asks for `settings` with False."""
    return settings.model_copy(update={"encrypt_run_content": getattr(request, "param", True)})


off = pytest.mark.parametrize("settings", [False], indirect=True)


async def raw(app, sql: str) -> str:
    """What the database holds, read past the column types."""
    async with app.state.db.engine.connect() as c:
        return " ".join(str(v) for row in (await c.execute(text(sql))).all() for v in row if v is not None)


RUN_COLUMNS = "SELECT context, recording, events, output, interrupts, pending FROM run"


async def ask(api, dep: str, key: str, who: str = SECRET, **body) -> dict:
    r = await api.post(f"/v1/deployments/{dep}/runs/wait", json={"input": {"who": who}, **body}, headers=bearer(key))
    assert r.status_code == 200, r.text
    return r.json()


async def result(api, dep: str, key: str, done: dict) -> dict:
    r = await api.get(f"/v1/deployments/{dep}/runs/{done['run_id']}", headers=bearer(key))
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------------------------------------------- stored, read ----
async def test_a_deployment_run_is_stored_encrypted_and_reads_back(app, api_client):
    _, dep, key = await publish(api_client)
    done = await ask(api_client, dep, key)
    assert done["output"]["out"] == f"Hello {SECRET}"
    stored = await raw(app, RUN_COLUMNS) + await raw(app, "SELECT title FROM thread")
    assert SECRET not in stored and "$enc" in stored and ORG in stored  # the envelope names whose key it is
    # the API reads it back: the run's result, its conversation
    assert (await result(api_client, dep, key, done))["output"]["out"] == f"Hello {SECRET}"
    assert (await api_client.get(f"/v1/threads/{done['thread_id']}")).json()["title"] == SECRET
    async with app.state.db.sessionmaker() as s:  # and so do the models, without anyone saying whose it is
        row = await s.scalar(select(Run).where(Run.id == done["run_id"]))
        assert row is not None and row.context is not None and SECRET in str(row.recording)


@off
async def test_off_by_default_nothing_changes(app, api_client):
    assert app.state.settings.encrypt_run_content is False
    _, dep, key = await publish(api_client)
    await ask(api_client, dep, key)
    stored = await raw(app, RUN_COLUMNS)
    assert SECRET in stored and "$enc" not in stored


async def test_checkpoints_are_encrypted_with_the_organisations_key(app, api_client, triage_api):  # noqa: F811
    api, wf = triage_api, triage_api.wf_id
    r = await api.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"ticket": SECRET}, "thread_id": "th_cp"})
    assert events(r.text)[-1]["status"] == "interrupted", r.text
    if app.state.db.is_postgres:  # checkpoints' values are in checkpoint_blobs (the checkpoint row holds versions)
        async with app.state.db.engine.connect() as c:
            blobs = (await c.execute(text("SELECT type, blob FROM checkpoint_blobs WHERE type <> 'empty'"))).all()
            writes = (await c.execute(text("SELECT type, blob FROM checkpoint_writes"))).all()
            rows = " ".join(str(r) for r in (await c.execute(text("SELECT checkpoint::text FROM checkpoints"))).all())
        assert SECRET not in rows
    else:
        with sqlite3.connect(_sqlite_path(app.state.settings.database_url)) as db:
            blobs = db.execute("SELECT type, checkpoint FROM checkpoints").fetchall()
            writes = db.execute("SELECT type, value FROM writes").fetchall()
    assert blobs and all(f"+acorg:{ORG}" in t for t, _ in blobs)
    assert not any(SECRET.encode() in bytes(v) for _, v in [*blobs, *writes] if v)
    state = (await api.get("/v1/threads/th_cp")).json()  # read back with the key
    assert SECRET in str(state)


async def test_an_approval_waits_encrypted_and_resumes(app, triage_api):  # noqa: F811
    api, wf = triage_api, triage_api.wf_id
    r = await api.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"ticket": SECRET}, "thread_id": "th_ok"})
    assert events(r.text)[-1]["status"] == "interrupted", r.text
    stored = await raw(app, "SELECT payload, decision FROM interrupt_task") + await raw(app, RUN_COLUMNS)
    assert SECRET not in stored and "$enc" in stored
    [item] = [i for i in (await api.get("/v1/inbox")).json() if i["thread_id"] == "th_ok"]
    note = f"approved for {SECRET}"
    body = {"value": {"decisions": [{"type": "approve", "message": note}]}}
    r = await api.post(f"/v1/inbox/{item['id']}/decision", params={"stream": "true"}, json=body)
    assert events(r.text)[-1]["outcome"] == "success", r.text
    assert note not in await raw(app, "SELECT decision FROM interrupt_task")
    assert SECRET not in await raw(app, RUN_COLUMNS)


async def test_a_share_links_transcript_is_encrypted(app, api_client):
    _, dep, _ = await publish(api_client)
    token = (await share_on(api_client, dep))["token"]
    assert (await say(api_client, token, SECRET)).status_code == 200
    assert SECRET not in await raw(app, "SELECT transcript FROM share_thread")
    saved = (await api_client.get(f"/v1/share/{token}/conversation", headers={"x-visitor": ADA})).json()
    assert saved["messages"][0]["text"] == SECRET


async def test_the_shared_event_stream_writes_each_runs_rows_with_its_organisations_key(app, api_client):
    _, dep, key = await publish(api_client)
    done = await ask(api_client, dep, key)
    stream = app.state.runner.stream
    with run_content.as_org(ORG):
        stream.append(done["run_id"], {"seq": 1, "type": "TEXT_MESSAGE_CONTENT", "delta": SECRET})
    stream.append(done["run_id"], {"seq": 2, "type": "STEP_STARTED"})  # whoever appends, the run's org was kept
    await stream.flush()
    assert SECRET not in await raw(app, "SELECT payload FROM run_event")
    async with app.state.db.sessionmaker() as s:
        rows = (await s.scalars(select(RunEvent.payload).order_by(RunEvent.seq))).all()
    assert rows[0]["delta"] == SECRET


async def test_an_end_users_export_and_erasure_work_on_encrypted_runs(app, api_client):
    _, dep, key = await publish(api_client)
    await ask(api_client, dep, key, who="bob", user_id="bob")
    r = await api_client.post(f"/v1/deployments/{dep}/end-users/export", json={"user_id": "bob"}, headers=bearer(key))
    assert r.status_code == 200, r.text
    assert r.json()["conversations"][0]["runs"][0]["output"]["out"] == "Hello bob"
    r = await api_client.post(f"/v1/deployments/{dep}/end-users/erase", json={"user_id": "bob"}, headers=bearer(key))
    assert r.status_code == 200 and r.json()["conversations"] == 1, r.text
    assert await raw(app, "SELECT id FROM run") == ""


# -------------------------------------------------------------------------------------------- fail closed ----
async def test_without_knowing_whose_it_is_nothing_is_written_in_clear(app):
    async with app.state.db.sessionmaker() as s:
        s.add(Thread(id="th_nobody", workflow_id="wf_x", status="idle", title=SECRET))
        with pytest.raises(StatementError, match="without knowing its organisation") as refused:
            await s.flush()
        assert isinstance(refused.value.orig, KeyUnavailable)  # the API answers 503 (api/problems.py)
        await s.rollback()


async def test_a_revoked_organisation_key_stops_runs_and_reads_with_a_503(app, api_client, org_keys):  # noqa: F811
    _, dep, key = await publish(api_client)
    done = await ask(api_client, dep, key)
    assert (await api_client.put("/v1/org/encryption-key", json={"key": ARN})).status_code == 200
    org_keys.keys[ARN].revoked = True
    app.state.keyring.forget()  # the cache time has passed
    r = await api_client.get(f"/v1/threads/{done['thread_id']}")  # its title is read from the database
    assert r.status_code == 503 and "revoked" in r.json()["detail"], r.text
    body = {"input": {"who": "never-stored-9182"}}
    r = await api_client.post(f"/v1/deployments/{dep}/runs/wait", json=body, headers=bearer(key))
    assert r.status_code == 503, r.text
    assert await raw(app, "SELECT count(*) FROM thread") == "1"  # nothing started, nothing kept in clear
    assert "never-stored" not in await raw(app, "SELECT title FROM thread")

    org_keys.keys[ARN].revoked = False  # access restored
    app.state.keyring.forget()
    assert (await api_client.get(f"/v1/threads/{done['thread_id']}")).json()["title"] == SECRET


# ------------------------------------------------------------------------------- an organisation's choice ----
@off
async def test_an_organisation_turns_it_on_for_itself(app, api_client):
    _, dep, key = await publish(api_client)
    before = await ask(api_client, dep, key, who="before")
    r = await api_client.put("/v1/org/settings", json={"limits": {"encrypt_run_content": True}})
    assert r.status_code == 200, r.text
    assert r.json()["limits"]["effective"]["encrypt_run_content"] is True
    after = await ask(api_client, dep, key, who="after")
    stored = await raw(app, RUN_COLUMNS)
    assert "before" in stored and "after" not in stored  # new runs only; old ones until the backfill
    for done, who in ((before, "before"), (after, "after")):
        assert (await result(api_client, dep, key, done))["output"]["out"] == f"Hello {who}"
    # every other server learns it within REFRESH_S
    app.state.run_content.orgs_on.clear()
    await app.state.run_content.refresh()
    assert run_content.seals(ORG)


async def test_an_organisation_cannot_switch_it_off_when_the_server_encrypts(api_client):
    r = await api_client.put("/v1/org/settings", json={"limits": {"encrypt_run_content": False}})
    assert r.status_code == 422 and "cannot switch it off" in r.json()["detail"]


# ------------------------------------------------------------------------------------ rows written before ----
async def test_rows_written_before_read_back_and_the_backfill_encrypts_them_and_resumes(app, api_client):
    policy = app.state.run_content
    policy.server_on = False  # written before encryption was switched on
    _, dep, key = await publish(api_client)
    first = await ask(api_client, dep, key, who="first-plain")
    await ask(api_client, dep, key, who="second-plain")
    assert "first-plain" in await raw(app, RUN_COLUMNS)

    policy.server_on = True
    assert (await result(api_client, dep, key, first))["output"]["out"] == "Hello first-plain"
    found = await run_content.seal_existing(app.state.db, batch=1, dry_run=True)
    assert found["run"] == 2 and "first-plain" in await raw(app, RUN_COLUMNS)  # counted, nothing changed

    # stopped after the first run: the progress row says where it was, and the next pass goes on from there
    real = run_content.seal_existing
    found = await real(app.state.db, batch=1)
    assert found["run"] == 2 and found["thread"] == 2
    stored = await raw(app, RUN_COLUMNS) + await raw(app, "SELECT title FROM thread")
    assert "plain" not in stored
    async with app.state.db.sessionmaker() as s:
        progress = await s.get(ContentSealProgress, "run")
        assert progress is not None and progress.done and progress.sealed == 2 and progress.last_key
        # a stopped pass: half way through the run table
        progress.done, progress.last_key = False, f'["{first["run_id"]}"]'
        await s.commit()
    again = await real(app.state.db, batch=1)
    assert again["run"] == 0 and again["thread"] == 0  # only rows after the mark were looked at, all sealed already
    assert (await result(api_client, dep, key, first))["output"]["out"] == "Hello first-plain"
    async with app.state.db.sessionmaker() as s:  # the conversations list order is kept (no updated_at bump)
        thread = await s.scalar(select(Thread).where(Thread.id == first["thread_id"]))
        assert thread is not None and thread.title and "first-plain" in thread.title


async def test_a_value_already_sealed_is_kept_as_it_is(app):
    with run_content.as_org(ORG):
        await run_content.ready(ORG)
        once = sealed.seal_json({"a": SECRET})
        assert sealed.seal_json(once) is once and sealed.open_json(once) == {"a": SECRET}
        text_once = sealed.seal_text(SECRET)
        assert sealed.seal_text(text_once) == text_once and sealed.open_text(text_once) == SECRET
    assert sealed.open_json({"plain": True}) == {"plain": True} and sealed.open_text("plain") == "plain"
    async with app.state.db.sessionmaker() as s:  # NULL stays NULL: `IS NULL` filters keep working
        await s.execute(update(Run).values(output=None))
        assert await s.scalar(select(Run.id).where(Run.output.is_not(None))) is None


# ------------------------------------------------------------------------------- every column, classified ----
SEALED = {
    "run.context", "run.recording", "run.events", "run.output", "run.interrupts", "run.pending",
    "run_event.payload", "batch_item.input", "share_thread.transcript", "interrupt_task.payload",
    "interrupt_task.decision", "a2a_reply.replies", "answer_cache.answer", "experiment_result.output",
    "experiment_result.trajectory", "event_log.data", "event_log.results", "thread.title", "thread.paused_state",
    "run_search.text",
}  # fmt: skip

# encrypted by the code that writes them (the organisation's data key, security/kms.py), or a hash
ENCRYPTED = "encrypted with the organisation's data key by the service that writes it"
HASHED = "a hash, never the value"
CONFIG = "configuration a builder or admin wrote (the workflow's design, settings), not what a run was given or made"
IDS = "ids, names, statuses or counts that say which and how many, not what a run was given or made"
ACCESS = "organisation, people and access settings, not run content"

# JSON and binary columns that stay as they are, and why: every JSON and binary column is SEALED or here, one by one
EXEMPT: dict[str, str] = {
    # configuration and counts, no run content
    "evaluator.calibration": "agreement figures, confusion counts and run ids of a judge calibration (AIQ-08b)",
    "gallery_item.meta": "a shared pack's name, version, author and file list (COMP-10)",
    "gallery_item.data": "a shared pack: a workflow, its code and one dataset, like exports and datasets (COMP-10)",
    "library_version.files": "the organisation library's code, like a workspace's files (DEV-9b)",
    "library_version.meta": "the blocks, tools and scripts a library version offers, and where it came from (DEV-9b)",
    "run.models": "the model ids that answered a run, so its scores count for them (AIQ-06b)",
    "deployment_rollout.steps": "a rollout's percentages (AIQ-03)",
    "deployment_rollout.rules": "a rollout's rollback thresholds (AIQ-03)",
    "deployment_rollout.stats": "error and guard-block rates and mean scores of a rollout's runs, no content (AIQ-03)",
    "trigger.state": "an app trigger's poll cursor and primed flag; its sample item is kept apart, encrypted (COMP-5)",
    # encrypted elsewhere
    "org_data_key.wrapped_key": "the data key itself, wrapped by the master key",
    "deployment_share.token_enc": ENCRYPTED,
    "channel_binding.secret_enc": ENCRYPTED,
    "channel_reply.message": ENCRYPTED + " (the rendered answer, a run's content)",
    "run_notice.message": ENCRYPTED + " (the rendered result, a run's content)",
    "org_notifier.slack_url": ENCRYPTED,
    "org_notifier.teams_url": ENCRYPTED,
    "org_notifier.webhook_secret": ENCRYPTED,
    "secret.ciphertext": ENCRYPTED,
    "connection.secret_enc": ENCRYPTED,
    "idempotency_key.body_enc": ENCRYPTED + " (a replayed answer)",
    "run_notify_rule.target": ENCRYPTED,
    "event_subscription.secret": ENCRYPTED,
    "guard_connection.secret_enc": ENCRYPTED,
    "oauth_client.client_secret_enc": ENCRYPTED,
    "oauth_connection.client_secret_enc": ENCRYPTED,
    "oauth_connection.access_token_enc": ENCRYPTED,
    "oauth_connection.refresh_token_enc": ENCRYPTED,
    "oauth_flow.client_secret_enc": ENCRYPTED,
    "oauth_flow.verifier_enc": ENCRYPTED,
    # what runs produce, plain on purpose
    "run.labels": "the caller's tags, filtered in SQL by the deployment API (mcp_task, a2a_task, search by label)",
    "run_digest.summary": "a week's counts, spend and failure groups by error class: figures, not conversations",
    "run_summary_link.hidden": IDS,
    "batch_run.mapping": "which column of the uploaded file fills which input field: names, not values",
    "online_job.online_ids": IDS + " (it holds no run content: the scorer reads the run's own row)",
    "experiment_result.scores": "scores, pass/fail and the evaluator's short reason, aggregated for reports",
    "annotation.scores": "a reviewer's scores of a run, by rubric criterion",
    "interrupt_task.approvers": "who may decide (roles, groups, people): the step's setting, not the run's content",
    "idempotency_key.headers": "the replayed answer's own headers (Location...), not its body",
    "guard_event.categories": "which kinds of thing a guard matched, never the text it matched",
    "deployment.tool_drift": "which MCP tools changed since publishing: names and hashes",
    "test_case.last_result": "a test case's last result on the builder's own input (follow-up: seal with test runs)",
    "dataset_version.examples": "examples builders curate, maybe copied from runs (follow-up: seal datasets)",
    "dataset_version.splits": IDS,
    "data_row.values": "a project's data table, which workflows write on purpose and look rows up in",
    "stored_file.data": "attached files' bytes: in the blob store when there is one (its own encryption); follow-up",
    "org_export_part.data": "an organisation export, downloaded once, deleted after AGENTCANVAS_ORG_EXPORT_KEEP_HOURS",
    "knowledge_chunk.vector": "embedding vectors of knowledge documents, not run content",
    "run_search.vector": "the run search's embedding: search ranks by it; the text itself is sealed",
    "copilot_conversation.messages": "a builder's chat with Copilot about the workflow (AIQ-12), not a run's",
    "copilot_conversation.brief": "Copilot's working notes about the workflow",
    "copilot_conversation.proposals": "Copilot's proposed workflow changes",
    "copilot_conversation.usage": IDS,
    "audit_log.detail": "what changed and who did it: the audit log keeps no run content (S-9 masking)",
    "event_delivery.payload": "the event webhook's body: ids and statuses only",
    "knowledge_source.cursor": "a provider's change cursor",
    "knowledge_source.last": "a sync's outcome: counts and an error",
    "knowledge_document.acl": "who may read a knowledge document at its source",
    "knowledge_document.meta": "a knowledge document's source details (path, revision)",
    "red_team_schedule.last": "a schedule's last outcome: ids and pass/fail",
    "release_request.approvals": "who approved a release, when, and their comment",
    "release_request.evidence": "a release gate's figures",
    "deployment_release.approved_by": IDS,
    "auth_session.claims": "a person's sign-in claims (cookie sessions)",
    # configuration and access
    "app_user.preferences": ACCESS,
    "organization.environments": ACCESS,
    "organization.settings": ACCESS,
    "organization.sso_groups": ACCESS,
    "environment_rule.approver_roles": ACCESS,
    "org_notifier.email_to": ACCESS,
    "org_policy.environments": ACCESS,
    "org_role.grants": ACCESS,
    "org_role.denies": ACCESS,
    "service_account.scopes": ACCESS,
    "service_account.project_ids": ACCESS,
    "service_account.environments": ACCESS,
    "service_account.federations": ACCESS,
    "personal_token.scopes": ACCESS,
    "personal_token.project_ids": ACCESS,
    "personal_token.environments": ACCESS,
    "release_request.approver_roles": ACCESS,
    "guard_connection.config": CONFIG,
    "oauth_client.resources": CONFIG,
    "oauth_connection.meta": CONFIG,
    "oauth_flow.meta": CONFIG,
    "org_connector.params": CONFIG,
    "org_connector.manifest": CONFIG,
    "project.settings": CONFIG,
    "project.draft_handlers": "event handlers' names and the hashes of their files, not what a run was given or made",
    "connection.config": CONFIG + " (secrets are in secret_enc)",
    "data_table.columns": CONFIG,
    "prompt.labels": CONFIG + " (which version each label of a saved prompt points at, AIQ-10)",
    "event_subscription.types": CONFIG,
    "knowledge_base.embedding": CONFIG,
    "knowledge_base.chunking": CONFIG,
    "knowledge_base.recrawl": CONFIG,
    "knowledge_base.rerank": CONFIG,
    "knowledge_source.config": CONFIG,
    "org_guard.settings": CONFIG,
    "org_guard.environments": CONFIG,
    "org_guard.projects": CONFIG,
    "workflow.draft_ir": CONFIG,
    "workflow.layout": CONFIG,
    "workflow_version.ir": CONFIG,
    "workflow_version.layout": CONFIG,
    "workflow_version.copilot_changes": CONFIG,
    "workflow_version.project_model": CONFIG,  # a model's name and address and a secret's name, never its value
    "annotation_queue.rubric": CONFIG,
    "annotation_queue.rules": CONFIG,
    "dataset.langsmith": CONFIG,
    "evaluator.config": CONFIG,
    "deployment.oauth": CONFIG,
    "deployment.system_record": CONFIG,
    "deployment.limits": CONFIG,
    "release_gate.min_scores": CONFIG,
    "release_gate.evaluators": CONFIG,
    "release_gate.red_team_categories": CONFIG,
    "channel_binding.config": CONFIG,
    "deployment_app.output_layout": CONFIG,
    "deployment_share.suggestions": CONFIG,
    "deployment_share.frame_origins": CONFIG,
    "online_evaluator.filter": CONFIG,
    "red_team_schedule.config": CONFIG,
    "trigger.config": CONFIG,
    "run_notify_rule.events": CONFIG,
    "run_notify_rule.template": CONFIG,
    "experiment.targets": CONFIG + " (the workflow each target runs)",
    "experiment.evaluators": CONFIG,
    "experiment.red_team": CONFIG + " (which attacks were run and how many held; the attacks' texts are results)",
    "experiment.simulation": CONFIG + " (the simulated user's persona)",
    "test_case.input": CONFIG + " (inputs a builder wrote to test the draft)",
    "test_case.context": CONFIG,
    "test_case.mocks": CONFIG,
    "test_case.pins": CONFIG,
    "test_case.expect": CONFIG,
}

# tables that hold a run's own data: every text column is listed (sealed in SEALED, or here with why not)
RUN_TABLES = {"run", "thread", "run_event", "interrupt_task", "share_thread", "batch_item", "a2a_reply"}
RUN_TEXT = {
    "run.id": IDS, "run.thread_id": IDS, "run.ir_hash": IDS, "run.mode": IDS, "run.status": IDS,
    "run.trace_url": IDS, "run.stop_reason": IDS, "run.queue_key": IDS, "run.origin": IDS, "run.trigger_id": IDS,
    "run.workflow_version_id": IDS,
    "run.archive_key": "where its archived events are (OPS-12): ids and a month; the object seals what the row did",
    "run.error": "the engine's error message (secrets masked): what support reads in the run list",
    "thread.id": IDS, "thread.workflow_id": IDS, "thread.deployment_id": IDS, "thread.status": IDS,
    "thread.preview": IDS,
    "thread.created_by": IDS, "thread.end_user": "the end user's id: data-subject requests find conversations by it",
    "run_event.run_id": IDS, "interrupt_task.id": IDS, "interrupt_task.thread_id": IDS, "interrupt_task.run_id": IDS,
    "interrupt_task.canvas_node_id": IDS, "interrupt_task.kind": IDS, "interrupt_task.status": IDS,
    "interrupt_task.assignee_role": IDS, "interrupt_task.requested_by": IDS, "interrupt_task.decided_by": IDS,
    "interrupt_task.noticed": IDS, "interrupt_task.wait_event": IDS,
    "interrupt_task.wait_key": "the key an event wait is woken by, matched in SQL (an order id, say)",
    "share_thread.thread_id": IDS, "share_thread.deployment_id": IDS, "share_thread.visitor_hash": HASHED,
    "batch_item.batch_id": IDS, "batch_item.status": IDS, "batch_item.thread_id": IDS,
    "batch_item.error": "why a row did not start (a limit, a missing field): the server's words",
    "a2a_reply.thread_id": IDS, "a2a_reply.step": IDS,
}  # fmt: skip


def _classify_everything() -> tuple[list[str], list[str]]:
    """(columns that may hold run content but are neither sealed nor exempt, sealed columns not in SEALED)."""
    missing, unexpected = [], []
    for table in Base.metadata.sorted_tables:
        for col in table.columns:
            name = f"{table.name}.{col.name}"
            is_sealed = isinstance(col.type, sealed.SealedJson | sealed.SealedText)
            if is_sealed and name not in SEALED:
                unexpected.append(name)
            if is_sealed or name in SEALED:
                continue
            if isinstance(col.type, JSON | LargeBinary) and name not in EXEMPT:
                missing.append(name)
            if isinstance(col.type, Text | String) and table.name in RUN_TABLES and name not in RUN_TEXT:
                missing.append(name)
    return missing, unexpected


def test_every_column_is_sealed_or_exempt():
    """A new column that may hold run content (any JSON or binary column, any text column of a run's tables) must be
    sealed (`db/sealed.py`) or listed in EXEMPT / RUN_TEXT with the reason it stays plain."""
    missing, unexpected = _classify_everything()
    assert not missing, f"seal these (db/sealed.py SealedJson / SealedText) or exempt them with a reason: {missing}"
    assert not unexpected, f"sealed columns this test does not know of: add them to SEALED: {unexpected}"
    sealed_now = {f"{t}.{c}" for t, cols in run_content.sealed_columns().items() for c in cols}
    assert sealed_now == SEALED  # and the backfill goes through every one
    columns = {f"{t.name}.{c.name}" for t in Base.metadata.sorted_tables for c in t.columns}
    stale = sorted((set(EXEMPT) | set(RUN_TEXT) | SEALED) - columns)
    assert not stale, f"listed here but no longer in the schema: {stale}"


def test_the_inventory_catches_a_new_plain_column():
    """The check above is not vacuous: a JSON column added to the run table without sealing it is reported."""
    from sqlalchemy import Column

    table = Base.metadata.tables["run"]
    extra = Column("summary_text", JSON())
    table.append_column(extra)
    try:
        missing, _ = _classify_everything()
        assert "run.summary_text" in missing
    finally:
        table._columns.remove(extra)  # type: ignore[attr-defined]
    assert "run.summary_text" not in _classify_everything()[0]
