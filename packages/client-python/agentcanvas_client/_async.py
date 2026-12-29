"""Every API operation as a method of AsyncClient. Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_clients.py (make clients). Do not edit."""

# ruff: noqa: E501
from __future__ import annotations

from collections.abc import AsyncIterator, Mapping
from typing import Any, Literal

from . import models as m
from ._runtime import AsyncBase, AsyncEventStream

__all__ = ["AsyncOperations"]


class AsyncOperations(AsyncBase):
    """The operations; `AsyncClient` adds the connection to them."""

    async def a2a_card(self, dep_id: str, *, timeout: float | None = None) -> Any:
        r"""A2A Card (`GET /v1/deployments/{dep_id}/a2a/.well-known/agent-card.json`).

        The deployment's A2A agent card. Public, as A2A clients read it before they authenticate: it names the
        workflow and its input fields; running it needs the key. Cached as A2A 1.0 section 8.6 asks; its shape depends
        on `A2A-Version`, so caches keep one per version.
        """
        return await self._request("GET", "/v1/deployments/{dep_id}/a2a/.well-known/agent-card.json", path={"dep_id": dep_id}, timeout=timeout)

    async def a2a_card_agent_json(self, dep_id: str, *, timeout: float | None = None) -> Any:
        r"""A2A Card (`GET /v1/deployments/{dep_id}/a2a/.well-known/agent.json`).

        The deployment's A2A agent card. Public, as A2A clients read it before they authenticate: it names the
        workflow and its input fields; running it needs the key. Cached as A2A 1.0 section 8.6 asks; its shape depends
        on `A2A-Version`, so caches keep one per version.
        """
        return await self._request("GET", "/v1/deployments/{dep_id}/a2a/.well-known/agent.json", path={"dep_id": dep_id}, timeout=timeout)

    async def a2a_endpoint(self, dep_id: str, *, timeout: float | None = None) -> Any:
        r"""A2A Endpoint (`POST /v1/deployments/{dep_id}/a2a`).

        The deployment as an A2A agent (JSON-RPC): A2A 1.0's methods (`SendMessage`, `GetTask`, …) and 0.3's
        (`message/send`, `tasks/get`), told apart by name as the reference SDK does.

        The server may take up to 5 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/deployments/{dep_id}/a2a", path={"dep_id": dep_id}, hold=330, timeout=timeout)

    async def abort_rollout(self, dep_id: str, *, body: m.AbortIn | None | None = None, timeout: float | None = None) -> m.RolloutOut:
        r"""Abort Rollout (`POST /v1/deployments/{dep_id}/rollout/abort`).

        Stop the rollout: new conversations get the live version again (it never stopped serving), and shadow runs
        stop. Conversations that began on the candidate continue on the live version when it can resume them. A pending
        rollout's release request is withdrawn with it.
        """
        return await self._request("POST", "/v1/deployments/{dep_id}/rollout/abort", path={"dep_id": dep_id}, json=body, timeout=timeout)

    async def accept_invitation(self, org_id: str, *, timeout: float | None = None) -> None:
        r"""Accept Invitation (`POST /v1/me/invitations/{org_id}/accept`).

        Join the organisation; it becomes your default.
        """
        return await self._request("POST", "/v1/me/invitations/{org_id}/accept", path={"org_id": org_id}, timeout=timeout)

    async def accept_proposal(self, wf_id: str, proposal_id: str, body: m.AcceptIn, *, if_match: str | None = None, timeout: float | None = None) -> m.AcceptOut:
        r"""Accept Proposal (`POST /v1/workflows/{wf_id}/copilot/proposals/{proposal_id}/accept`).

        Accept a proposal, or the ticked part of it, all or nothing: the kept changes are applied to the draft the
        editor has (`If-Match`), its tests and notes saved, its triggers made (switched off), its workspace files
        written and the proposal marked accepted, or none of it happens. Refused (409) when the draft or a file changed
        since in a way the proposal no longer fits; refused (422) when leaving changes out would break the
        workflow (a step without the field it writes, a wire without its step).
        """
        return await self._request("POST", "/v1/workflows/{wf_id}/copilot/proposals/{proposal_id}/accept", path={"wf_id": wf_id, "proposal_id": proposal_id}, headers={"If-Match": if_match}, json=body, timeout=timeout)

    async def add_examples(self, ds_id: str, body: m.ExamplesIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.DatasetDetail:
        r"""Add Examples (`POST /v1/datasets/{ds_id}/examples`)."""
        return await self._request("POST", "/v1/datasets/{ds_id}/examples", path={"ds_id": ds_id}, json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def add_gallery_item(self, body: m.GalleryAddIn, *, workflow_id: str | None = None, idempotency_key: str | None = None, timeout: float | None = None) -> m.GalleryEntry:
        r"""Add Gallery Item (`POST /v1/org/gallery`).

        Add a pack to the organisation's gallery, made from one of its workflows or uploaded; everyone in the
        organisation may then import it. A name and version are added once (remove the old one to replace it).
        """
        return await self._request("POST", "/v1/org/gallery", query={"workflow_id": workflow_id}, json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def add_items(self, aq_id: str, body: m.ItemsIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> list[m.ItemOut]:
        r"""Add Items (`POST /v1/annotation-queues/{aq_id}/items`).

        Add runs of the queue's workflow by hand (runs already in the queue are skipped).
        """
        return await self._request("POST", "/v1/annotation-queues/{aq_id}/items", path={"aq_id": aq_id}, json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def add_online(self, dep_id: str, body: m.OnlineIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.OnlineOut:
        r"""Add Online (`POST /v1/deployments/{dep_id}/online-evaluators`).

        Score a sample of this deployment's finished runs with one of the workflow's evaluators.
        """
        return await self._request("POST", "/v1/deployments/{dep_id}/online-evaluators", path={"dep_id": dep_id}, json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def add_prompt_version(self, project_id: str, prompt_name: str, body: m.PromptVersionIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.PromptVersionOut:
        r"""Add Prompt Version (`POST /v1/projects/{project_id}/prompts/{prompt_name}/versions`).

        Save the prompt's next version (409 when its text is the newest version's), moving `labels` to it. Drafts
        whose blocks follow 'latest' or a moved label use it in their next test run; published versions do not change.
        """
        return await self._request("POST", "/v1/projects/{project_id}/prompts/{prompt_name}/versions", path={"project_id": project_id, "prompt_name": prompt_name}, json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def add_runs(self, ds_id: str, body: m.FromRunsIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.DatasetDetail:
        r"""Add Runs (`POST /v1/datasets/{ds_id}/examples/from-runs`)."""
        return await self._request("POST", "/v1/datasets/{ds_id}/examples/from-runs", path={"ds_id": ds_id}, json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def add_sitemap(self, kb_id: str, body: m.SitemapIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.RecrawlResult:
        r"""Add Sitemap (`POST /v1/knowledge/{kb_id}/documents/sitemap`).

        Add every page of a sitemap (up to 500, on the sitemap's own host) and keep following it: a re-crawl adds
        its new pages and removes the ones that left it. Private and internal addresses are refused.

        The server may take up to 15 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/knowledge/{kb_id}/documents/sitemap", path={"kb_id": kb_id}, json=body, keyed=True, idempotency_key=idempotency_key, hold=900, timeout=timeout)

    async def add_test_case(self, wf_id: str, body: m.TestCaseIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.TestCaseOut:
        r"""Add Test Case (`POST /v1/workflows/{wf_id}/test-cases`).

        Save an input and what the run must produce (typically from a finished run: "Save as test case").
        """
        return await self._request("POST", "/v1/workflows/{wf_id}/test-cases", path={"wf_id": wf_id}, json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def add_test_cases(self, ds_id: str, body: m.FromTestCasesIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.DatasetDetail:
        r"""Add Test Cases (`POST /v1/datasets/{ds_id}/examples/from-test-cases`)."""
        return await self._request("POST", "/v1/datasets/{ds_id}/examples/from-test-cases", path={"ds_id": ds_id}, json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def add_text(self, kb_id: str, body: m.TextIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.DocumentOut:
        r"""Add Text (`POST /v1/knowledge/{kb_id}/documents/text`).

        The server may take up to 5 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/knowledge/{kb_id}/documents/text", path={"kb_id": kb_id}, json=body, keyed=True, idempotency_key=idempotency_key, hold=330, timeout=timeout)

    async def add_url(self, kb_id: str, body: m.UrlIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.DocumentOut:
        r"""Add Url (`POST /v1/knowledge/{kb_id}/documents/url`).

        Add a public web page or document by its address (private and internal addresses are refused).

        The server may take up to 5 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/knowledge/{kb_id}/documents/url", path={"kb_id": kb_id}, json=body, keyed=True, idempotency_key=idempotency_key, hold=330, timeout=timeout)

    async def advance_rollout(self, dep_id: str, *, body: m.AdvanceIn | None | None = None, timeout: float | None = None) -> m.RolloutOut:
        r"""Advance Rollout (`POST /v1/deployments/{dep_id}/rollout/advance`).

        Move a canary to its next step; at its last step (and for a shadow rollout) complete it: the candidate is
        released to the deployment and serves everyone (the quick checks run once more; a rollout an environment's
        approvers approved is released with their approvals).
        """
        return await self._request("POST", "/v1/deployments/{dep_id}/rollout/advance", path={"dep_id": dep_id}, json=body, timeout=timeout)

    async def agent_code(self, wf_id: str, node_id: str, *, framework: str | None = None, timeout: float | None = None) -> m.AgentCodeOut:
        r"""Agent Code (`GET /v1/workflows/{wf_id}/agents/{node_id}/code`).

        An Agent block as a native agent for `framework` (default: the block's engine): the code that runs, with the
        project's model where the block's model follows it (as the export).
        """
        return await self._request("GET", "/v1/workflows/{wf_id}/agents/{node_id}/code", path={"wf_id": wf_id, "node_id": node_id}, query={"framework": framework}, timeout=timeout)

    async def agent_code_file(self, wf_id: str, node_id: str, *, framework: str | None = None, timeout: float | None = None) -> str:
        r"""Agent Code File (`GET /v1/workflows/{wf_id}/agents/{node_id}/code.py`)."""
        return await self._request("GET", "/v1/workflows/{wf_id}/agents/{node_id}/code.py", path={"wf_id": wf_id, "node_id": node_id}, query={"framework": framework}, timeout=timeout)

    async def agent_export(self, wf_id: str, node_id: str, *, framework: str | None = None, timeout: float | None = None) -> None:
        r"""Agent Export (`GET /v1/workflows/{wf_id}/agents/{node_id}/export.zip`).

        One Agent block as a native project for its framework: runner, pinned packages, README and tests; for Claude
        Managed Agents, the files `ant apply` reads with a session runner, `make doctor` and tests.
        """
        return await self._request("GET", "/v1/workflows/{wf_id}/agents/{node_id}/export.zip", path={"wf_id": wf_id, "node_id": node_id}, query={"framework": framework}, timeout=timeout)

    async def annotate(self, item_id: str, body: m.AnnotateIn, *, timeout: float | None = None) -> m.ItemDetail:
        r"""Annotate (`POST /v1/annotation-items/{item_id}/annotations`).

        Score the run on every rubric criterion, with a comment; optionally add it, with a corrected reference, to
        one of the workflow's datasets (a new dataset version) in the same step.
        """
        return await self._request("POST", "/v1/annotation-items/{item_id}/annotations", path={"item_id": item_id}, json=body, timeout=timeout)

    async def api_ag_ui(self, dep_id: str, body: m.RunAgentInput, *, timeout: float | None = None) -> AsyncEventStream:
        r"""Api Ag Ui (`POST /v1/deployments/{dep_id}/ag-ui`).

        Run the published version for an AG-UI client (CopilotKit and others): the request is a `RunAgentInput`, the
        answer a stream of AG-UI 1.0 events (SSE). A new `threadId` starts a conversation, a known one continues it;
        `resume` entries and tool messages answer what the last run waits for.

        Answers its server-sent events as they come (use it in a `with`).
        """
        return await self._stream("POST", "/v1/deployments/{dep_id}/ag-ui", path={"dep_id": dep_id}, json=body, timeout=timeout)

    async def api_erase_end_user(self, dep_id: str, body: m.ApiEndUserIn, *, timeout: float | None = None) -> m.ErasedEndUserOut:
        r"""Api Erase End User (`POST /v1/deployments/{dep_id}/end-users/erase`).

        Erase one of your end users (GDPR Art. 17), by the `user_id` you sent with their runs: their conversations on
        this deployment (with feedback), long-term memories and the files their runs used. Answers the counts; an
        end user with nothing left answers zeros. A person signed in with OAuth erases their own.

        The server may take up to 15 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/deployments/{dep_id}/end-users/erase", path={"dep_id": dep_id}, json=body, hold=900, timeout=timeout)

    async def api_export_end_user(self, dep_id: str, body: m.ApiEndUserIn, *, timeout: float | None = None) -> Any:
        r"""Api Export End User (`POST /v1/deployments/{dep_id}/end-users/export`).

        One of your end users' data as JSON (GDPR Art. 15 and 20), by the `user_id` you sent with their runs: their
        conversations on this deployment with each run's input, answer and steps, long-term memories and the files their
        runs used (names and sizes). A person signed in with OAuth exports their own.

        The server may take up to 15 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/deployments/{dep_id}/end-users/export", path={"dep_id": dep_id}, json=body, hold=900, timeout=timeout)

    async def api_feedback(self, dep_id: str, run_id: str, body: m.FeedbackIn, *, timeout: float | None = None) -> None:
        r"""Api Feedback (`POST /v1/deployments/{dep_id}/runs/{run_id}/feedback`).

        Your end user's thumbs up or down on a run's answer (a later rating replaces the earlier one). A thumbs-down
        puts the run in the annotation queues that ask for them.
        """
        return await self._request("POST", "/v1/deployments/{dep_id}/runs/{run_id}/feedback", path={"dep_id": dep_id, "run_id": run_id}, json=body, timeout=timeout)

    async def api_resume(self, dep_id: str, thread_id: str, body: m.ApiResumeIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.ApiResult:
        r"""Api Resume (`POST /v1/deployments/{dep_id}/threads/{thread_id}/resume`).

        Answer a pending interrupt (approval, input) of a conversation this deployment started (signed in: one of
        your own).

        The server may take up to 5 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/deployments/{dep_id}/threads/{thread_id}/resume", path={"dep_id": dep_id, "thread_id": thread_id}, json=body, keyed=True, idempotency_key=idempotency_key, hold=330, timeout=timeout)

    async def api_run_cancel(self, dep_id: str, run_id: str, *, timeout: float | None = None) -> m.CancelOut:
        r"""Api Run Cancel (`POST /v1/deployments/{dep_id}/runs/{run_id}/cancel`).

        Stop a run of this deployment, wherever it runs. A run that already ended answers `cancelled: false`.
        """
        return await self._request("POST", "/v1/deployments/{dep_id}/runs/{run_id}/cancel", path={"dep_id": dep_id, "run_id": run_id}, timeout=timeout)

    async def api_run_get(self, dep_id: str, run_id: str, *, timeout: float | None = None) -> m.ApiResult:
        r"""Api Run Get (`GET /v1/deployments/{dep_id}/runs/{run_id}`).

        A run of this deployment: `running` while it works (or waits for a run slot), then its output, the pauses it
        waits for, or its error. A paused run stays `interrupted`; once its pause is answered, `continued_as` names the
        run that went on: read that one for the final output. Any server answers; a run another deployment made (or,
        signed in, another person) is not found.
        """
        return await self._request("GET", "/v1/deployments/{dep_id}/runs/{run_id}", path={"dep_id": dep_id, "run_id": run_id}, timeout=timeout)

    async def api_run_start(self, dep_id: str, body: m.ApiRunIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.ApiResult:
        r"""Api Run Start (`POST /v1/deployments/{dep_id}/runs`).

        Start a run of the published version and answer at once (202, `status: running`): read its result later with
        `GET .../runs/{run_id}` (its address is in `Location`), from any server.
        """
        return await self._request("POST", "/v1/deployments/{dep_id}/runs", path={"dep_id": dep_id}, json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def api_run_stream(self, dep_id: str, body: m.ApiRunIn, *, timeout: float | None = None) -> AsyncEventStream:
        r"""Api Run Stream (`POST /v1/deployments/{dep_id}/runs/stream`).

        Run the published version, streaming canonical events (SSE); RUN_FINISHED carries `generated_by`. When a
        safety block or an organisation output guard checks the answer, only the steps and the checked outcome stream
        (no text, state or tool calls written before the check).

        Answers its server-sent events as they come (use it in a `with`).
        """
        return await self._stream("POST", "/v1/deployments/{dep_id}/runs/stream", path={"dep_id": dep_id}, json=body, timeout=timeout)

    async def api_run_wait(self, dep_id: str, body: m.ApiRunIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.ApiResult:
        r"""Api Run Wait (`POST /v1/deployments/{dep_id}/runs/wait`).

        Run the published version and return its final state (or its pending interrupts). After 5 minutes it answers
        `status: running`; the result is then read with `GET .../runs/{run_id}`.

        The server may take up to 5 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/deployments/{dep_id}/runs/wait", path={"dep_id": dep_id}, json=body, keyed=True, idempotency_key=idempotency_key, hold=330, timeout=timeout)

    async def api_upload(self, dep_id: str, files: Mapping[str, Any], *, data: Mapping[str, Any] | None = None, timeout: float | None = None) -> m.FilesFileOut:
        r"""Api Upload (`POST /v1/deployments/{dep_id}/files`).

        Upload a file for the workflow's file input, with the deployment's key: the answer is the reference to
        put in the run's input, instead of sending the bytes inline as base64. Its media types and the size limit are the
        ones of the file input; only a workflow that has one takes files.
        """
        return await self._request("POST", "/v1/deployments/{dep_id}/files", path={"dep_id": dep_id}, files=files, data=data, timeout=timeout)

    async def app_resume(self, app_id: str, app_thread_id: str, body: m.AppResumeIn, *, timeout: float | None = None) -> AsyncEventStream:
        r"""App Resume (`POST /v1/apps/{app_id}/threads/{app_thread_id}/resume`).

        Answer the question one of your runs of this app asks, streaming what follows (SSE). Approvals are not given
        here: they wait for the people who decide them (Inbox).

        Answers its server-sent events as they come (use it in a `with`).
        """
        return await self._stream("POST", "/v1/apps/{app_id}/threads/{app_thread_id}/resume", path={"app_id": app_id, "app_thread_id": app_thread_id}, json=body, timeout=timeout)

    async def app_run_stream(self, app_id: str, body: m.AppRunIn, *, timeout: float | None = None) -> AsyncEventStream:
        r"""App Run Stream (`POST /v1/apps/{app_id}/runs/stream`).

        Run the app: a form's values (`input`), or a chat's message (`message`, `thread_id` to go on with one of your
        conversations), streaming what you see of it (SSE). The run checks the organisation's policies and holds, its
        guards, and the deployment's limits, yours included as its end user.

        Answers its server-sent events as they come (use it in a `with`).
        """
        return await self._stream("POST", "/v1/apps/{app_id}/runs/stream", path={"app_id": app_id}, json=body, timeout=timeout)

    async def app_upload(self, app_id: str, files: Mapping[str, Any], *, data: Mapping[str, Any] | None = None, idempotency_key: str | None = None, timeout: float | None = None) -> m.FilesFileOut:
        r"""App Upload (`POST /v1/apps/{app_id}/files`).

        Attach a file to the app's file input: only your own runs of this app may use it (its media types and the
        size limit are the input's).
        """
        return await self._request("POST", "/v1/apps/{app_id}/files", path={"app_id": app_id}, files=files, data=data, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def apply_commands(self, wf_id: str, body: m.CommandBatch, *, if_match: str | None = None, timeout: float | None = None) -> m.CommandResult:
        r"""Apply Commands (`POST /v1/workflows/{wf_id}/commands`)."""
        return await self._request("POST", "/v1/workflows/{wf_id}/commands", path={"wf_id": wf_id}, headers={"If-Match": if_match}, json=body, timeout=timeout)

    async def apply_manifest(self, project_id: str, body: m.ManifestApplyIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.ManifestApplyOut:
        r"""Apply Manifest (`POST /v1/projects/{project_id}/manifest/apply`).

        Do what the plan with `plan_hash` said (409 when planning the same files now gives another plan: plan again
        and review it). Each change needs its own permission (gates and policies an admin's, datasets and evaluators
        evaluation's, …): 403 before anything changes. Stops at the first failure, saying what was already done.

        The server may take up to 15 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/projects/{project_id}/manifest/apply", path={"project_id": project_id}, json=body, keyed=True, idempotency_key=idempotency_key, hold=900, timeout=timeout)

    async def apply_recipe(self, project_id: str, recipe_key: str, body: m.ApplyIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.RecipeApplied:
        r"""Apply Recipe (`POST /v1/projects/{project_id}/recipes/{recipe_key}/apply`).

        Make what the wizard's answers describe: a workflow, its trigger (switched off: the Go-live checklist turns it
        on), who hears when it fails, who gets its results, and a saved test with a sample. All of it or nothing.

        The server may take up to 5 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/projects/{project_id}/recipes/{recipe_key}/apply", path={"project_id": project_id, "recipe_key": recipe_key}, json=body, keyed=True, idempotency_key=idempotency_key, hold=330, timeout=timeout)

    async def approve_release(self, req_id: str, *, body: m.DecisionIn | None | None = None, timeout: float | None = None) -> m.ApproveOut:
        r"""Approve Release (`POST /v1/release-requests/{req_id}/approve`).

        Approve a release (admins, or the roles the environment's rule names; not the requester unless the rule allows
        it). The last approval needed releases the pinned version, after the quick checks run once more.

        The server may take up to 5 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/release-requests/{req_id}/approve", path={"req_id": req_id}, json=body, hold=330, timeout=timeout)

    async def ask_about_runs(self, project_id: str, body: m.RunAskIn, *, timeout: float | None = None) -> m.RunAskOut:
        r"""Ask About Runs (`POST /v1/projects/{project_id}/runs/ask`).

        Ask the Copilot about the project's runs (the Runs page's Ask box): it searches them with `search_runs` only
        and answers in a few sentences, with the runs it found. Nothing is kept. Counts against the spending caps.

        The server may take up to 15 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/projects/{project_id}/runs/ask", path={"project_id": project_id}, json=body, hold=900, timeout=timeout)

    async def audit_log(self, *, action: str | None = None, actor_id: str | None = None, target: str | None = None, before: int | None = None, since: str | None = None, until: str | None = None, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.AuditOut]:
        r"""Audit Log (`GET /v1/org/audit`).

        The organisation's audit log, newest first, a page at a time (the next page's cursor: `X-Next-Cursor`,
        `Link`).
        """
        return await self._request("GET", "/v1/org/audit", query={"action": action, "actor_id": actor_id, "target": target, "before": before, "since": since, "until": until, "limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_audit_log(self, *, action: str | None = None, actor_id: str | None = None, target: str | None = None, since: str | None = None, until: str | None = None, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.AuditOut]:
        r"""Every item of `audit_log`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/org/audit", query={"action": action, "actor_id": actor_id, "target": target, "since": since, "until": until, "limit": limit}, timeout=timeout, envelope=False)

    async def auth_callback(self, *, code: str | None = None, state: str | None = None, error: str | None = None, error_description: str | None = None, timeout: float | None = None) -> str | None:
        r"""Auth Callback (`GET /v1/auth/callback`).

        Where the identity provider sends the browser back (cookie sessions): the code is exchanged, the ID token
        checked, and a session started; then on to the page the sign-in started from.
        """
        return await self._request("GET", "/v1/auth/callback", query={"code": code, "state": state, "error": error, "error_description": error_description}, timeout=timeout)

    async def auth_config(self, *, timeout: float | None = None) -> m.AuthConfig:
        r"""Auth Config (`GET /v1/auth/config`).

        How the web app signs in: `dev` (no sign-in), `oidc` with the public client details, `matura` (the same,
        plus the portal and the parameter that signs in to another organisation), or `saml` (cookie sessions: the web app
        opens `/v1/auth/login`).
        """
        return await self._request("GET", "/v1/auth/config", timeout=timeout)

    async def auth_login(self, *, return_to: str | None = None, prompt: Literal["login", "select_account", "consent"] | None = None, acr_values: str | None = None, step: bool | None = None, timeout: float | None = None) -> str | None:
        r"""Auth Login (`GET /v1/auth/login`).

        Sign in to the web app (cookie sessions): off to the identity provider (code flow with PKCE), back at
        `/v1/auth/callback`. `prompt=login` and `acr_values` ask the provider for a fresh, stronger sign-in. In SAML
        mode: an AuthnRequest instead (`/v1/auth/saml/login`), back at `/v1/auth/saml/acs`.
        """
        return await self._request("GET", "/v1/auth/login", query={"return_to": return_to, "prompt": prompt, "acr_values": acr_values, "step": step}, timeout=timeout)

    async def auth_logout(self, *, timeout: float | None = None) -> m.LogoutOut:
        r"""Auth Logout (`POST /v1/auth/logout`).

        Sign out of the web app (cookie sessions): this session ends and its cookies are cleared. The answer names the
        identity provider's sign-out page, when it has one, so the browser signs out there too (SAML: its single logout,
        with a LogoutRequest). Needs X-CSRF-Token.
        """
        return await self._request("POST", "/v1/auth/logout", timeout=timeout)

    async def authorize(self, body: m.AuthorizeIn, *, timeout: float | None = None) -> m.AuthorizeOut:
        r"""Authorize (`POST /v1/connections/authorize`).

        Start signing in to an app connector's server: the address to send the browser to.
        """
        return await self._request("POST", "/v1/connections/authorize", json=body, timeout=timeout)

    async def authorize_connector(self, connector_id: str, body: m.ConnectorConnectIn, *, timeout: float | None = None) -> m.AuthorizeOut:
        r"""Authorize Connector (`POST /v1/connectors/{connector_id}/authorize`).

        Start signing in to an OAuth connector's provider: the address to send the browser to. It comes back
        through `POST /connections/callback`.
        """
        return await self._request("POST", "/v1/connectors/{connector_id}/authorize", path={"connector_id": connector_id}, json=body, timeout=timeout)

    async def backchannel_logout(self, form: Mapping[str, str], *, timeout: float | None = None) -> Any:
        r"""Backchannel Logout (`POST /v1/auth/backchannel-logout`).

        The identity provider says someone signed out there (OpenID Connect Back-Channel Logout 1.0): the sessions of
        that provider session (`sid`), or all of that person's (`sub`), end. Configure
        `<public URL>/api/v1/auth/backchannel-logout` as the client's back-channel logout URL. Cookie sessions only.
        """
        return await self._request("POST", "/v1/auth/backchannel-logout", data=form, timeout=timeout)

    async def backfill_scores(self, dep_id: str, body: m.BackfillIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.BackfillOut:
        r"""Backfill Scores (`POST /v1/deployments/{dep_id}/scores/backfill`).

        Score the deployment's past runs with its online evaluators (one added later, or runs a full backlog left
        out): the runs are queued, and workers score them like new ones. Asking again queues only what is neither
        scored nor waiting.
        """
        return await self._request("POST", "/v1/deployments/{dep_id}/scores/backfill", path={"dep_id": dep_id}, json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def bridge_export(self, wf_id: str, target: str, *, version: str | None = None, timeout: float | None = None) -> None:
        r"""Bridge Export (`GET /v1/workflows/{wf_id}/bridges/{target}/export.zip`).

        The workflow as a project for `target` (preview): flow.json, a runner, steps.py, README, GAPS.md and tests.
        """
        return await self._request("GET", "/v1/workflows/{wf_id}/bridges/{target}/export.zip", path={"wf_id": wf_id, "target": target}, query={"version": version}, timeout=timeout)

    async def browse_connector(self, connector_id: str, *, path: str | None = None, project_id: str | None = None, timeout: float | None = None) -> list[m.FolderOut]:
        r"""Browse Connector (`GET /v1/connectors/{connector_id}/browse`).

        The folders inside the folder `path` (left out: the top level, My Drive for Google Drive), as the organisation's
        service connection sees them: to pick the folder a knowledge source follows. Admins only, as it is their
        connection.
        """
        return await self._request("GET", "/v1/connectors/{connector_id}/browse", path={"connector_id": connector_id}, query={"path": path, "project_id": project_id}, timeout=timeout)

    async def browse_registry(self, *, search: str | None = None, cursor: str | None = None, timeout: float | None = None) -> m.RegistryPage:
        r"""Browse Registry (`GET /v1/mcp-registry`).

        Remote MCP servers from the MCP registry that an App connector block can use, ten minutes old at most. Each
        says who published it, where it points and whether the organisation's approved connectors allow it; with the
        organisation's registry set to `approved`, only those are listed. Nothing is added by listing it.
        """
        return await self._request("GET", "/v1/mcp-registry", query={"search": search, "cursor": cursor}, timeout=timeout)

    async def calibrate_evaluator(self, evaluator_id: str, body: m.CalibrateIn, *, timeout: float | None = None) -> m.EvaluatorOut:
        r"""Calibrate Evaluator (`POST /v1/evaluators/{evaluator_id}/calibrate`).

        Calibrate the evaluator against people (AIQ-08b): score the newest runs people labelled (a queue's criterion,
        or end users' thumbs) with the evaluator as it is saved, and compare the verdicts: agreement, Cohen's kappa, the
        confusion counts and the runs they disagreed on most. The result is kept on the evaluator until its settings
        change (then it is stale). Each run is one judge call, counted against the spending caps.

        The server may take up to 15 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/evaluators/{evaluator_id}/calibrate", path={"evaluator_id": evaluator_id}, json=body, hold=900, timeout=timeout)

    async def callback(self, body: m.CallbackIn, *, timeout: float | None = None) -> m.CallbackOut:
        r"""Callback (`POST /v1/connections/callback`).

        Finish signing in with what the browser brought back from the authorization server.
        """
        return await self._request("POST", "/v1/connections/callback", json=body, timeout=timeout)

    async def cancel_batch(self, app_id: str, app_batch_id: str, *, timeout: float | None = None) -> m.BatchOut:
        r"""Cancel Batch (`POST /v1/apps/{app_id}/batches/{app_batch_id}/cancel`).

        Stop one of your bulk runs: no more rows start, and the rows running now stop. Rows waiting for an approval
        stay in the Inbox.
        """
        return await self._request("POST", "/v1/apps/{app_id}/batches/{app_batch_id}/cancel", path={"app_id": app_id, "app_batch_id": app_batch_id}, timeout=timeout)

    async def cancel_experiment(self, exp_id: str, *, timeout: float | None = None) -> m.ExperimentOut:
        r"""Cancel Experiment (`POST /v1/experiments/{exp_id}/cancel`)."""
        return await self._request("POST", "/v1/experiments/{exp_id}/cancel", path={"exp_id": exp_id}, timeout=timeout)

    async def cancel_organization_deletion(self, *, timeout: float | None = None) -> m.DeletionOut:
        r"""Cancel Organization Deletion (`DELETE /v1/org/deletion`).

        Take the deletion back during its grace period: the organisation opens again as it was. Runs the deletion
        stopped stay stopped.
        """
        return await self._request("DELETE", "/v1/org/deletion", timeout=timeout)

    async def cancel_project_batch(self, batch_id: str, *, timeout: float | None = None) -> m.BatchOut:
        r"""Cancel Project Batch (`POST /v1/batches/{batch_id}/cancel`).

        Stop a bulk run of the project's apps (whoever started it): no more rows start, and the rows running now
        stop.
        """
        return await self._request("POST", "/v1/batches/{batch_id}/cancel", path={"batch_id": batch_id}, timeout=timeout)

    async def cancel_run(self, run_id: str, *, idempotency_key: str | None = None, timeout: float | None = None) -> dict[str, Any]:
        r"""Cancel Run (`POST /v1/runs/{run_id}/cancel`).

        Stop a run. One running on this instance stops now. Requests are spread over the replicas, so the run may be
        running on another one: it is marked in the database and that instance stops it at its next heartbeat
        (`pending`, within `AGENTCANVAS_HANDOVER_INTERVAL_S`). A run paused at a Wait step is cancelled at once.
        """
        return await self._request("POST", "/v1/runs/{run_id}/cancel", path={"run_id": run_id}, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def chat(self, project_id: str, body: m.ChatIn, *, timeout: float | None = None) -> m.ChatOut:
        r"""Chat (`POST /v1/projects/{project_id}/playground/chat`).

        One answer from the model to the conversation so far (nothing is saved).

        The server may take up to 5 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/projects/{project_id}/playground/chat", path={"project_id": project_id}, json=body, hold=330, timeout=timeout)

    async def chat_models(self, project_id: str, *, timeout: float | None = None) -> list[m.ModelOption]:
        r"""Chat Models (`GET /v1/projects/{project_id}/chat-models`).

        The chat models set up to answer in this project (judges, simulated users, AI blocks): the organisation's own
        models among them, and none it does not allow (Settings > Models).
        """
        return await self._request("GET", "/v1/projects/{project_id}/chat-models", path={"project_id": project_id}, timeout=timeout)

    async def chat_stream(self, project_id: str, body: m.ChatIn, *, timeout: float | None = None) -> AsyncEventStream:
        r"""Chat Stream (`POST /v1/projects/{project_id}/playground/chat/stream`).

        The answer as it is generated, as server-sent events: `delta` {text} pieces, then `done` {reply, model,
        usage}, or `error` {message}. Nothing is saved. With `tools` the model answers in whole after its tool calls:
        a `tool` {name, args, result} event for each call, then the answer as one `delta`.

        Answers its server-sent events as they come (use it in a `with`).
        """
        return await self._stream("POST", "/v1/projects/{project_id}/playground/chat/stream", path={"project_id": project_id}, json=body, timeout=timeout)

    async def check_expression(self, body: m.ExpressionCheck, *, timeout: float | None = None) -> m.ExpressionResult:
        r"""Check Expression (`POST /v1/expressions/check`)."""
        return await self._request("POST", "/v1/expressions/check", json=body, timeout=timeout)

    async def choose_chat_model(self, wf_id: str, body: m.ChatModelIn, *, timeout: float | None = None) -> m.ModelInfoOut:
        r"""Choose Chat Model (`PUT /v1/workflows/{wf_id}/copilot/model`).

        Switch the model of the open conversation (PLAN §2.3). It must pass the project's model policies and privacy
        setting; "New chat" goes back to the project's.
        """
        return await self._request("PUT", "/v1/workflows/{wf_id}/copilot/model", path={"wf_id": wf_id}, json=body, timeout=timeout)

    async def clear_table_rows(self, project_id: str, table_id: str, *, timeout: float | None = None) -> None:
        r"""Clear Table Rows (`DELETE /v1/projects/{project_id}/tables/{table_id}/rows`).

        Remove every row of the table (the table and its columns stay).
        """
        return await self._request("DELETE", "/v1/projects/{project_id}/tables/{table_id}/rows", path={"project_id": project_id, "table_id": table_id}, timeout=timeout)

    async def clear_unanswered(self, kb_id: str, *, timeout: float | None = None) -> None:
        r"""Clear Unanswered (`DELETE /v1/knowledge/{kb_id}/unanswered`).

        Forget the unanswered questions (for example after adding the documents they asked for).
        """
        return await self._request("DELETE", "/v1/knowledge/{kb_id}/unanswered", path={"kb_id": kb_id}, timeout=timeout)

    async def client_metadata(self, *, timeout: float | None = None) -> dict[str, Any]:
        r"""Client Metadata (`GET /v1/oauth/client-metadata.json`).

        AgentCanvas's Client ID Metadata Document: authorization servers that support them fetch it from here (it is
        this address that is the client id). Public by design; 404 unless the server's public https address is set.
        """
        return await self._request("GET", "/v1/oauth/client-metadata.json", timeout=timeout)

    async def code_help(self, wf_id: str, body: m.CodeHelpIn, *, timeout: float | None = None) -> m.CodeHelpOut:
        r"""Code Help (`POST /v1/workflows/{wf_id}/copilot/code`).

        Copilot help in the code editor: write code from a description, explain it, or fix it. The answer is a
        proposal the editor shows as a diff; nothing is written to the workspace here.

        The server may take up to 5 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/workflows/{wf_id}/copilot/code", path={"wf_id": wf_id}, json=body, hold=330, timeout=timeout)

    async def connect(self, wf_id: str, body: m.GitLinkIn, *, timeout: float | None = None) -> m.GitLinkOut:
        r"""Connect (`PUT /v1/workflows/{wf_id}/git`).

        Connect the workflow to a branch of a Git repository (or change where it is connected to). With `auth: app`
        the server's GitHub App must be offered to the organisation and registered on the link's host.
        """
        return await self._request("PUT", "/v1/workflows/{wf_id}/git", path={"wf_id": wf_id}, json=body, timeout=timeout)

    async def connector_from_openapi(self, body: m.FromOpenAPIIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.FromOpenAPIOut:
        r"""Connector From Openapi (`POST /v1/org/connectors/from-openapi`).

        Make the organisation's own connector from an OpenAPI document (admins): each operation becomes an action, its
        security scheme the sign-in, its server the one host it may call. It starts switched off: review its actions,
        then switch it on as any connector (`PUT /org/connectors/{id}`).
        """
        return await self._request("POST", "/v1/org/connectors/from-openapi", json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def connector_options(self, connector_id: str, action: str, body: m.OptionsIn, *, timeout: float | None = None) -> m.OptionsOut:
        r"""Connector Options (`POST /v1/connectors/{connector_id}/options/{action}`).

        What a field of an action or trigger (`action`: its name) may be, a page at a time, from the app itself.
        """
        return await self._request("POST", "/v1/connectors/{connector_id}/options/{action}", path={"connector_id": connector_id, "action": action}, json=body, timeout=timeout)

    async def connector_trigger_sample(self, connector_id: str, trigger_name: str, *, timeout: float | None = None) -> m.TriggerSampleOut:
        r"""Connector Trigger Sample (`GET /v1/connectors/{connector_id}/triggers/{trigger_name}/sample`).

        A connector trigger's settings and one item as its app sends it (from the connector's manifest, no call to the
        app), to pick which of its fields fill a workflow's input before any real item arrived. A trigger's own newest
        item is `GET /triggers/{trigger_id}/sample` once it polled.
        """
        return await self._request("GET", "/v1/connectors/{connector_id}/triggers/{trigger_name}/sample", path={"connector_id": connector_id, "trigger_name": trigger_name}, timeout=timeout)

    async def continue_thread(self, thread_id: str, *, stream: bool | None = None, body: m.DebugOptions | None | None = None, timeout: float | None = None) -> Any:
        r"""Continue Thread (`POST /v1/threads/{thread_id}/continue`).

        Continue after a breakpoint (input None), as far as the next one of `breakpoints`.
        """
        return await self._request("POST", "/v1/threads/{thread_id}/continue", path={"thread_id": thread_id}, query={"stream": stream}, json=body, timeout=timeout)

    async def contract_diff(self, wf_id: str, a: str, b: str, *, timeout: float | None = None) -> list[m.ContractChange]:
        r"""Contract Diff (`GET /v1/workflows/{wf_id}/versions/{a}/contract-diff/{b}`).

        Contract changes from `a` to `b` (version or `draft`); `breaking` ones affect existing callers.
        """
        return await self._request("GET", "/v1/workflows/{wf_id}/versions/{a}/contract-diff/{b}", path={"wf_id": wf_id, "a": a, "b": b}, timeout=timeout)

    async def copilot_models(self, wf_id: str, *, timeout: float | None = None) -> list[m.ModelOption]:
        r"""Chat Models (`GET /v1/workflows/{wf_id}/copilot/models`).

        The models the conversation can switch to (PLAN §2.3): only those set up to answer here, so the menu does not
        offer a model that would fail for want of a key or a running server.
        """
        return await self._request("GET", "/v1/workflows/{wf_id}/copilot/models", path={"wf_id": wf_id}, timeout=timeout)

    async def create_action_connection(self, project_id: str, body: m.ActionConnectionIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.ActionConnectionOut:
        r"""Create Action Connection (`POST /v1/projects/{project_id}/action-connections`).

        Add a connection. Its secret is kept encrypted with the organisation's data key.
        """
        return await self._request("POST", "/v1/projects/{project_id}/action-connections", path={"project_id": project_id}, json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def create_app_summary_link(self, app_id: str, app_run_id: str, body: m.SummaryLinkIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.SummaryLinkMade:
        r"""Create App Summary Link (`POST /v1/apps/{app_id}/runs/{app_run_id}/summary-links`).

        A link to the summary of one of your runs of this app, for members of your organisation (signed in).
        """
        return await self._request("POST", "/v1/apps/{app_id}/runs/{app_run_id}/summary-links", path={"app_id": app_id, "app_run_id": app_run_id}, json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def create_dataset(self, wf_id: str, body: m.DatasetIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.DatasetDetail:
        r"""Create Dataset (`POST /v1/workflows/{wf_id}/datasets`)."""
        return await self._request("POST", "/v1/workflows/{wf_id}/datasets", path={"wf_id": wf_id}, json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def create_deployment_key(self, dep_id: str, body: m.KeyIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.KeyCreated:
        r"""Create Deployment Key (`POST /v1/deployments/{dep_id}/keys`).

        Another key for the deployment, next to the ones that work already (shown once). To replace a key without
        downtime: make a new one, move the callers to it, then revoke the old one.
        """
        return await self._request("POST", "/v1/deployments/{dep_id}/keys", path={"dep_id": dep_id}, json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def create_evaluator(self, wf_id: str, body: m.EvaluatorIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.EvaluatorOut:
        r"""Create Evaluator (`POST /v1/workflows/{wf_id}/evaluators`)."""
        return await self._request("POST", "/v1/workflows/{wf_id}/evaluators", path={"wf_id": wf_id}, json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def create_group(self, *, timeout: float | None = None) -> Any:
        r"""Create Group (`POST /scim/v2/Groups`)."""
        return await self._request("POST", "/scim/v2/Groups", timeout=timeout)

    async def create_guard_connection(self, body: m.GuardConnectionIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.GuardConnectionOut:
        r"""Create Guard Connection (`POST /v1/org/guard-connections`).

        Add a guard connection (admins). Its key is kept encrypted with the organisation's data key.
        """
        return await self._request("POST", "/v1/org/guard-connections", json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def create_incident(self, body: m.IncidentIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.IncidentOut:
        r"""Create Incident (`POST /v1/org/incidents`).

        Write an incident down (it is open at once).
        """
        return await self._request("POST", "/v1/org/incidents", json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def create_knowledge_base(self, project_id: str, body: m.KnowledgeBaseIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.KnowledgeBaseOut:
        r"""Create Knowledge Base (`POST /v1/projects/{project_id}/knowledge`).

        A new, empty knowledge base, or with `sample` the sample one (its documents already added).
        """
        return await self._request("POST", "/v1/projects/{project_id}/knowledge", path={"project_id": project_id}, json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def create_knowledge_source(self, kb_id: str, body: m.SourceIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.SourceOut:
        r"""Create Knowledge Source (`POST /v1/knowledge/{kb_id}/sources`).

        Follow a Google Drive folder (and the folders in it) or an S3 bucket prefix. Nothing is fetched until it
        syncs: Sync now, or every `every_hours` hours.
        """
        return await self._request("POST", "/v1/knowledge/{kb_id}/sources", path={"kb_id": kb_id}, json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def create_legal_hold(self, body: m.LegalHoldIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.LegalHoldOut:
        r"""Create Legal Hold (`POST /v1/org/legal-holds`).

        Place a legal hold: from now on retention, data-subject erasure and deletions leave what it covers alone, until
        it is released. Holding the organisation (or anything in it) also keeps the organisation from being deleted, and
        stops a deletion already scheduled. Audited with its reason.
        """
        return await self._request("POST", "/v1/org/legal-holds", json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def create_org_export(self, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.ExportOut:
        r"""Create Org Export (`POST /v1/org/export`).

        Export everything the organisation holds (admins, with a real sign-in): a zip of NDJSON files (projects,
        workflows and versions, deployments without keys, conversations with their runs and events, memories, files,
        datasets, evaluations, the audit log...), the attached files and the workspaces. A background job builds it;
        poll `GET /v1/org/export/{id}` until it is `ready`, then make a download link. Also during a deletion's grace
        period.
        """
        return await self._request("POST", "/v1/org/export", keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def create_org_export_link(self, export_id: str, *, timeout: float | None = None) -> m.ExportLinkOut:
        r"""Create Org Export Link (`POST /v1/org/export/{export_id}/link`).

        A link that downloads the built export once, within 15 minutes, without signing in (so a browser or `curl`
        can fetch it). A new link replaces the one before. After the download the archive is deleted.
        """
        return await self._request("POST", "/v1/org/export/{export_id}/link", path={"export_id": export_id}, timeout=timeout)

    async def create_org_guard(self, body: m.OrgGuardIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.OrgGuardOut:
        r"""Create Org Guard (`POST /v1/org/guards`).

        Add a guard (admins). The next run start on this server checks it.
        """
        return await self._request("POST", "/v1/org/guards", json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def create_policy(self, body: m.PolicyIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.PolicyOut:
        r"""Create Policy (`POST /v1/org/policies`)."""
        return await self._request("POST", "/v1/org/policies", json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def create_project(self, body: m.ProjectIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.ProjectOut:
        r"""Create Project (`POST /v1/projects`).

        A new project in the caller's organisation (409 when the name is taken there), optionally in one of its
        Matura workspaces (422 when that is not an active workspace of the organisation). With the organisation's projects
        private, whoever creates one becomes its admin (else they could not see it).
        """
        return await self._request("POST", "/v1/projects", json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def create_prompt(self, project_id: str, body: m.PromptIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.PromptDetail:
        r"""Create Prompt (`POST /v1/projects/{project_id}/prompts`).

        Save a new prompt with its first version.
        """
        return await self._request("POST", "/v1/projects/{project_id}/prompts", path={"project_id": project_id}, json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def create_queue(self, wf_id: str, body: m.QueueIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.QueueOut:
        r"""Create Queue (`POST /v1/workflows/{wf_id}/annotation-queues`)."""
        return await self._request("POST", "/v1/workflows/{wf_id}/annotation-queues", path={"wf_id": wf_id}, json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def create_red_team_schedule(self, wf_id: str, body: m.ScheduleIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.ScheduleOut:
        r"""Create Red Team Schedule (`POST /v1/workflows/{wf_id}/red-team/schedules`).

        Attack a deployment's live version on a schedule. Each run is an experiment of the workflow; when fewer of
        its attacks hold than `min_held`, an eval alert (kind `red_team`) opens on the deployment.
        """
        return await self._request("POST", "/v1/workflows/{wf_id}/red-team/schedules", path={"wf_id": wf_id}, json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def create_role(self, body: m.RoleIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.RoleOut:
        r"""Create Role (`POST /v1/org/roles`).

        Define a role: a built-in base, plus the permissions it grants, minus those it denies. Nobody defines a role
        that can do more than they can.
        """
        return await self._request("POST", "/v1/org/roles", json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def create_scim_token(self, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.ScimCreated:
        r"""Create Scim Token (`POST /v1/org/scim/token`).

        Make (or replace) the organisation's SCIM token. The old one stops working at once. Needs a real sign-in: the
        SCIM token belongs to the organisation and would outlive a revoked API token.
        """
        return await self._request("POST", "/v1/org/scim/token", keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def create_service_account(self, body: m.ServiceAccountIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.ServiceAccountOut:
        r"""Create Service Account (`POST /v1/org/service-accounts`).

        A service account: an identity for CI and workloads with a role, and optionally the permissions, projects and
        environments it is confined to, and the outside identity tokens it trusts. Nobody gives one more than they have.
        """
        return await self._request("POST", "/v1/org/service-accounts", json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def create_service_account_token(self, sa_id: str, body: m.ServiceAccountTokenIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.ServiceAccountTokenCreated:
        r"""Create Service Account Token (`POST /v1/org/service-accounts/{sa_id}/tokens`).

        A token of the account (`Authorization: Bearer acs_…`), within the account's role and limits.
        """
        return await self._request("POST", "/v1/org/service-accounts/{sa_id}/tokens", path={"sa_id": sa_id}, json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def create_summary_link(self, run_id: str, body: m.SummaryLinkIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.SummaryLinkMade:
        r"""Create Summary Link (`POST /v1/runs/{run_id}/summary-links`).

        A link to the run's summary page: its input, result, steps in words and approvals, without the fields you
        hide. For the organisation (signed in) unless `audience` is anyone, which needs the permission to manage the
        project's deployments and an organisation that allows such links. The token is shown once.
        """
        return await self._request("POST", "/v1/runs/{run_id}/summary-links", path={"run_id": run_id}, json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def create_table(self, project_id: str, body: m.TableIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.TableOut:
        r"""Create Table (`POST /v1/projects/{project_id}/tables`).

        Make an empty table (an Add row step also makes the table it names, with its first row).
        """
        return await self._request("POST", "/v1/projects/{project_id}/tables", path={"project_id": project_id}, json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def create_token(self, body: m.TokenIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.TokenCreated:
        r"""Create Token (`POST /v1/me/tokens`).

        Make an API token that acts as you in this organisation (`Authorization: Bearer act_…`).
        """
        return await self._request("POST", "/v1/me/tokens", json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def create_trigger(self, wf_id: str, body: m.TriggerIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.TriggerCreated:
        r"""Create Trigger (`POST /v1/workflows/{wf_id}/triggers`).

        Make a trigger. A webhook's secret (AgentCanvas's signing secret, a secret address's token, Postmark's
        password) is in this answer only.
        """
        return await self._request("POST", "/v1/workflows/{wf_id}/triggers", path={"wf_id": wf_id}, json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def create_user(self, *, timeout: float | None = None) -> Any:
        r"""Create User (`POST /scim/v2/Users`)."""
        return await self._request("POST", "/scim/v2/Users", timeout=timeout)

    async def create_version(self, wf_id: str, body: m.VersionIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.VersionOut:
        r"""Create Version (`POST /v1/workflows/{wf_id}/versions`).

        Snapshot the draft IR, layout and workspace commit as the next semver (409 when nothing changed). Blocks that
        take a saved prompt get the text its label points at now first, so the version holds it.
        """
        return await self._request("POST", "/v1/workflows/{wf_id}/versions", path={"wf_id": wf_id}, json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def create_webhook(self, body: m.WebhookIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.WebhookSaved:
        r"""Create Webhook (`POST /v1/org/webhooks`).

        Add an event webhook; its signing secret is returned this once.
        """
        return await self._request("POST", "/v1/org/webhooks", json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def create_workflow(self, project_id: str, body: m.CreateWorkflow, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.WorkflowOut:
        r"""Create Workflow (`POST /v1/projects/{project_id}/workflows`).

        An empty workflow, or one from a template with what the template brings beside it (`kit`).
        """
        return await self._request("POST", "/v1/projects/{project_id}/workflows", path={"project_id": project_id}, json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def current_digest(self, project_id: str, *, timeout: float | None = None) -> m.RunDigestOut:
        r"""Current Digest (`GET /v1/projects/{project_id}/run-digests/current`).

        This week so far (since Monday 00:00 UTC), computed now and not kept.
        """
        return await self._request("GET", "/v1/projects/{project_id}/run-digests/current", path={"project_id": project_id}, timeout=timeout)

    async def decide(self, interrupt_id: str, body: m.Decision, *, stream: bool | None = None, timeout: float | None = None) -> Any:
        r"""Decide (`POST /v1/inbox/{interrupt_id}/decision`)."""
        return await self._request("POST", "/v1/inbox/{interrupt_id}/decision", path={"interrupt_id": interrupt_id}, query={"stream": stream}, json=body, timeout=timeout)

    async def decide_by_link(self, body: m.LinkDecision, *, timeout: float | None = None) -> Any:
        r"""Decide By Link (`POST /v1/approval-links/decision`).

        Approve or deny with a link sent to one person, as that person: the same checks as the Inbox (their role in
        the project, who the step names, approving your own runs). Decides once.
        """
        return await self._request("POST", "/v1/approval-links/decision", json=body, timeout=timeout)

    async def decide_mine(self, waiting_id: str, body: m.Decision, *, timeout: float | None = None) -> m.Decided:
        r"""Decide Mine (`POST /v1/waiting/{waiting_id}/decision`).

        Decide one of your items, as the Inbox does (`POST /inbox/{id}/decision`), without the run's id or result.
        One that is not yours, no longer waits or never existed is not found, in the same words.
        """
        return await self._request("POST", "/v1/waiting/{waiting_id}/decision", path={"waiting_id": waiting_id}, json=body, timeout=timeout)

    async def decide_proposal(self, wf_id: str, proposal_id: str, body: m.ProposalDecision, *, timeout: float | None = None) -> None:
        r"""Decide Proposal (`POST /v1/workflows/{wf_id}/copilot/proposals/{proposal_id}`).

        Record what the person did with a proposal: rejected, or accepted with its commands already applied by the
        client (tests, notes and workspace files are saved here). The editor accepts through `…/accept` instead, which
        applies the commands too, all or nothing.
        """
        return await self._request("POST", "/v1/workflows/{wf_id}/copilot/proposals/{proposal_id}", path={"wf_id": wf_id, "proposal_id": proposal_id}, json=body, timeout=timeout)

    async def decide_together(self, wf_id: str, body: m.DecideTogether, *, timeout: float | None = None) -> m.DecidedTogether:
        r"""Decide Together (`POST /v1/workflows/{wf_id}/inbox/decisions`).

        Approve or reject several waiting items of one approval step. Each is checked and decided on its own, exactly
        as `POST /inbox/{id}/decision` does (who the step names, four eyes, whether it still waits), and has its own
        `decide` entry in the audit log: one that is refused is reported in its result and holds back none of the others.
        """
        return await self._request("POST", "/v1/workflows/{wf_id}/inbox/decisions", path={"wf_id": wf_id}, json=body, timeout=timeout)

    async def decline_invitation(self, org_id: str, *, timeout: float | None = None) -> None:
        r"""Decline Invitation (`DELETE /v1/me/invitations/{org_id}`)."""
        return await self._request("DELETE", "/v1/me/invitations/{org_id}", path={"org_id": org_id}, timeout=timeout)

    async def delete_action_connection(self, project_id: str, conn_id: str, *, timeout: float | None = None) -> None:
        r"""Delete Action Connection (`DELETE /v1/projects/{project_id}/action-connections/{conn_id}`).

        Delete a connection: steps that name it stop working until another has its name.
        """
        return await self._request("DELETE", "/v1/projects/{project_id}/action-connections/{conn_id}", path={"project_id": project_id, "conn_id": conn_id}, timeout=timeout)

    async def delete_client(self, *, issuer: str, timeout: float | None = None) -> None:
        r"""Delete Client (`DELETE /v1/connections/clients`).

        Forget the credentials for a sign-in server (admins); the next sign-in registers again if the server allows.
        """
        return await self._request("DELETE", "/v1/connections/clients", query={"issuer": issuer}, timeout=timeout)

    async def delete_connection(self, connection_id: str, *, timeout: float | None = None) -> None:
        r"""Delete Connection (`DELETE /v1/connections/{connection_id}`).

        Disconnect: the server is asked to revoke the tokens, which are deleted (yours; admins also the service's).
        """
        return await self._request("DELETE", "/v1/connections/{connection_id}", path={"connection_id": connection_id}, timeout=timeout)

    async def delete_copilot_thread(self, wf_id: str, conv_id: str, *, timeout: float | None = None) -> None:
        r"""Delete Thread (`DELETE /v1/workflows/{wf_id}/copilot/threads/{conv_id}`)."""
        return await self._request("DELETE", "/v1/workflows/{wf_id}/copilot/threads/{conv_id}", path={"wf_id": wf_id, "conv_id": conv_id}, timeout=timeout)

    async def delete_dataset(self, ds_id: str, *, timeout: float | None = None) -> None:
        r"""Delete Dataset (`DELETE /v1/datasets/{ds_id}`)."""
        return await self._request("DELETE", "/v1/datasets/{ds_id}", path={"ds_id": ds_id}, timeout=timeout)

    async def delete_document(self, kb_id: str, doc_id: str, *, timeout: float | None = None) -> None:
        r"""Delete Document (`DELETE /v1/knowledge/{kb_id}/documents/{doc_id}`)."""
        return await self._request("DELETE", "/v1/knowledge/{kb_id}/documents/{doc_id}", path={"kb_id": kb_id, "doc_id": doc_id}, timeout=timeout)

    async def delete_encryption_key(self, *, timeout: float | None = None) -> m.EncryptionKeyOut:
        r"""Delete Encryption Key (`DELETE /v1/org/encryption-key`).

        Go back to the server's master key (the organisation's own key must still work to unwrap the data key).
        """
        return await self._request("DELETE", "/v1/org/encryption-key", timeout=timeout)

    async def delete_evaluator(self, evaluator_id: str, *, timeout: float | None = None) -> None:
        r"""Delete Evaluator (`DELETE /v1/evaluators/{evaluator_id}`)."""
        return await self._request("DELETE", "/v1/evaluators/{evaluator_id}", path={"evaluator_id": evaluator_id}, timeout=timeout)

    async def delete_example(self, ds_id: str, ex_id: str, *, timeout: float | None = None) -> m.DatasetDetail:
        r"""Delete Example (`DELETE /v1/datasets/{ds_id}/examples/{ex_id}`)."""
        return await self._request("DELETE", "/v1/datasets/{ds_id}/examples/{ex_id}", path={"ds_id": ds_id, "ex_id": ex_id}, timeout=timeout)

    async def delete_experiment(self, exp_id: str, *, timeout: float | None = None) -> None:
        r"""Delete Experiment (`DELETE /v1/experiments/{exp_id}`)."""
        return await self._request("DELETE", "/v1/experiments/{exp_id}", path={"exp_id": exp_id}, timeout=timeout)

    async def delete_file(self, project_id: str, path: str, *, timeout: float | None = None) -> None:
        r"""Delete File (`DELETE /v1/projects/{project_id}/files/{path}`)."""
        return await self._request("DELETE", "/v1/projects/{project_id}/files/{path}", path={"project_id": project_id, "path": path}, timeout=timeout)

    async def delete_gallery_item(self, gallery_item_id: str, *, timeout: float | None = None) -> None:
        r"""Delete Gallery Item (`DELETE /v1/org/gallery/{gallery_item_id}`).

        Remove a pack from the organisation's gallery (workflows made from it stay).
        """
        return await self._request("DELETE", "/v1/org/gallery/{gallery_item_id}", path={"gallery_item_id": gallery_item_id}, timeout=timeout)

    async def delete_gate(self, wf_id: str, environment: str, *, timeout: float | None = None) -> None:
        r"""Delete Gate (`DELETE /v1/workflows/{wf_id}/gates/{environment}`)."""
        return await self._request("DELETE", "/v1/workflows/{wf_id}/gates/{environment}", path={"wf_id": wf_id, "environment": environment}, timeout=timeout)

    async def delete_group(self, group_id: str, *, timeout: float | None = None) -> None:
        r"""Delete Group (`DELETE /scim/v2/Groups/{group_id}`)."""
        return await self._request("DELETE", "/scim/v2/Groups/{group_id}", path={"group_id": group_id}, timeout=timeout)

    async def delete_guard_connection(self, conn_id: str, *, timeout: float | None = None) -> None:
        r"""Delete Guard Connection (`DELETE /v1/org/guard-connections/{conn_id}`).

        Delete a guard connection no guard uses. External safety check blocks that name it stop their runs until
        another has its name.
        """
        return await self._request("DELETE", "/v1/org/guard-connections/{conn_id}", path={"conn_id": conn_id}, timeout=timeout)

    async def delete_item(self, *, namespace: str, key: str, timeout: float | None = None) -> None:
        r"""Delete Item (`DELETE /v1/memory/items`).

        Delete one memory. Refused (409 `legal-hold`) while a legal hold keeps its namespace.
        """
        return await self._request("DELETE", "/v1/memory/items", query={"namespace": namespace, "key": key}, timeout=timeout)

    async def delete_knowledge_base(self, kb_id: str, *, timeout: float | None = None) -> None:
        r"""Delete Knowledge Base (`DELETE /v1/knowledge/{kb_id}`)."""
        return await self._request("DELETE", "/v1/knowledge/{kb_id}", path={"kb_id": kb_id}, timeout=timeout)

    async def delete_knowledge_source(self, kb_id: str, source_id: str, *, timeout: float | None = None) -> None:
        r"""Delete Knowledge Source (`DELETE /v1/knowledge/{kb_id}/sources/{source_id}`).

        Stop following the source; the documents it added are removed.
        """
        return await self._request("DELETE", "/v1/knowledge/{kb_id}/sources/{source_id}", path={"kb_id": kb_id, "source_id": source_id}, timeout=timeout)

    async def delete_library_version(self, library_tag: str, *, timeout: float | None = None) -> None:
        r"""Delete Library Version (`DELETE /v1/org/library/{library_tag}`).

        Remove a version from the library (one published by mistake). Projects that pinned it keep their copy and run
        as before; they can no longer pin it again.
        """
        return await self._request("DELETE", "/v1/org/library/{library_tag}", path={"library_tag": library_tag}, timeout=timeout)

    async def delete_online(self, oev_id: str, *, timeout: float | None = None) -> None:
        r"""Delete Online (`DELETE /v1/online-evaluators/{oev_id}`)."""
        return await self._request("DELETE", "/v1/online-evaluators/{oev_id}", path={"oev_id": oev_id}, timeout=timeout)

    async def delete_org_connector(self, connector_id: str, *, timeout: float | None = None) -> None:
        r"""Delete Org Connector (`DELETE /v1/org/connectors/{connector_id}`).

        Remove the organisation's own connector (admins), with every connection to it and its OAuth client's claim
        on it. A connector AgentCanvas ships is switched off instead (`PUT /org/connectors/{id}`).
        """
        return await self._request("DELETE", "/v1/org/connectors/{connector_id}", path={"connector_id": connector_id}, timeout=timeout)

    async def delete_org_guard(self, guard_id: str, *, timeout: float | None = None) -> None:
        r"""Delete Org Guard (`DELETE /v1/org/guards/{guard_id}`).

        Delete a guard (admins); its past decisions stay on the Safety page.
        """
        return await self._request("DELETE", "/v1/org/guards/{guard_id}", path={"guard_id": guard_id}, timeout=timeout)

    async def delete_org_model(self, org_model_id: str, *, timeout: float | None = None) -> None:
        r"""Delete Org Model (`DELETE /v1/org/models/{org_model_id}`).

        Remove the organisation's entry (admins): a catalogue model is as the catalogue has it again, a model of its
        own is gone. Its place on the approved or blocked list is left as it is (Settings > Policies shows it).
        """
        return await self._request("DELETE", "/v1/org/models/{org_model_id}", path={"org_model_id": org_model_id}, timeout=timeout)

    async def delete_organization(self, body: m.DeleteOrgIn, *, timeout: float | None = None) -> m.DeletionOut:
        r"""Delete Organization (`DELETE /v1/org`).

        Delete the organisation with everything in it (admins, with a real sign-in). It is suspended at once: every
        sign-in, API token, deployment key, share link and run is refused, and the runs in flight stop. After the grace
        period (`AGENTCANVAS_ORG_DELETION_GRACE_DAYS`, 7 days by default) a background job deletes its data for good;
        until then an admin can take it back (`DELETE /v1/org/deletion`) and export the data.
        """
        return await self._request("DELETE", "/v1/org", json=body, timeout=timeout)

    async def delete_policy(self, policy_id: str, *, timeout: float | None = None) -> None:
        r"""Delete Policy (`DELETE /v1/org/policies/{policy_id}`)."""
        return await self._request("DELETE", "/v1/org/policies/{policy_id}", path={"policy_id": policy_id}, timeout=timeout)

    async def delete_project(self, project_id: str, *, timeout: float | None = None) -> None:
        r"""Delete Project (`DELETE /v1/projects/{project_id}`).

        Delete a project with everything in it: workflows and their versions, deployments (their endpoints stop
        answering), runs, datasets, knowledge, secrets and the workspace's code. An organisation keeps at least one
        project (409 for the last one), and none a legal hold keeps (409). Admins only.
        """
        return await self._request("DELETE", "/v1/projects/{project_id}", path={"project_id": project_id}, timeout=timeout)

    async def delete_project_member(self, project_id: str, member_id: str, *, timeout: float | None = None) -> None:
        r"""Delete Project Member (`DELETE /v1/projects/{project_id}/members/{member_id}`).

        Take a person or group out of the project. With the organisation's projects private, they no longer see it
        (unless another binding, or being an organisation admin, still lets them).
        """
        return await self._request("DELETE", "/v1/projects/{project_id}/members/{member_id}", path={"project_id": project_id, "member_id": member_id}, timeout=timeout)

    async def delete_prompt(self, project_id: str, prompt_name: str, *, timeout: float | None = None) -> None:
        r"""Delete Prompt (`DELETE /v1/projects/{project_id}/prompts/{prompt_name}`).

        Delete a prompt and all its versions; refused (409) while a workflow's draft names it. Published versions
        keep their own copy of its text.
        """
        return await self._request("DELETE", "/v1/projects/{project_id}/prompts/{prompt_name}", path={"project_id": project_id, "prompt_name": prompt_name}, timeout=timeout)

    async def delete_prompt_label(self, project_id: str, prompt_name: str, label: str, *, timeout: float | None = None) -> None:
        r"""Delete Prompt Label (`DELETE /v1/projects/{project_id}/prompts/{prompt_name}/labels/{label}`).

        Remove a label. Blocks that name it fall back to their own text (W133) until it is set again.
        """
        return await self._request("DELETE", "/v1/projects/{project_id}/prompts/{prompt_name}/labels/{label}", path={"project_id": project_id, "prompt_name": prompt_name, "label": label}, timeout=timeout)

    async def delete_queue(self, aq_id: str, *, timeout: float | None = None) -> None:
        r"""Delete Queue (`DELETE /v1/annotation-queues/{aq_id}`)."""
        return await self._request("DELETE", "/v1/annotation-queues/{aq_id}", path={"aq_id": aq_id}, timeout=timeout)

    async def delete_red_team_schedule(self, wf_id: str, schedule_id: str, *, timeout: float | None = None) -> None:
        r"""Delete Red Team Schedule (`DELETE /v1/workflows/{wf_id}/red-team/schedules/{schedule_id}`).

        Stop attacking on this schedule (a run in progress finishes; its experiment stays).
        """
        return await self._request("DELETE", "/v1/workflows/{wf_id}/red-team/schedules/{schedule_id}", path={"wf_id": wf_id, "schedule_id": schedule_id}, timeout=timeout)

    async def delete_role(self, role_key: str, *, timeout: float | None = None) -> None:
        r"""Delete Role (`DELETE /v1/org/roles/{role_key}`).

        Delete a role nobody has (409 while a member or a project binding has it).
        """
        return await self._request("DELETE", "/v1/org/roles/{role_key}", path={"role_key": role_key}, timeout=timeout)

    async def delete_rule(self, name: str, *, timeout: float | None = None) -> None:
        r"""Delete Rule (`DELETE /v1/org/environments/{name}/rule`).

        Remove an environment's rule: releasing there goes back to publishing directly.
        """
        return await self._request("DELETE", "/v1/org/environments/{name}/rule", path={"name": name}, timeout=timeout)

    async def delete_scim_token(self, *, timeout: float | None = None) -> None:
        r"""Delete Scim Token (`DELETE /v1/org/scim/token`).

        Switch SCIM off: the token stops working.
        """
        return await self._request("DELETE", "/v1/org/scim/token", timeout=timeout)

    async def delete_secret(self, project_id: str, name: str, *, environment: str | None = None, timeout: float | None = None) -> None:
        r"""Delete Secret (`DELETE /v1/projects/{project_id}/secrets/{name}`)."""
        return await self._request("DELETE", "/v1/projects/{project_id}/secrets/{name}", path={"project_id": project_id, "name": name}, query={"environment": environment}, timeout=timeout)

    async def delete_service_account(self, sa_id: str, *, timeout: float | None = None) -> None:
        r"""Delete Service Account (`DELETE /v1/org/service-accounts/{sa_id}`).

        Delete an account and its tokens (they stop at once). What it did stays attributed to it.
        """
        return await self._request("DELETE", "/v1/org/service-accounts/{sa_id}", path={"sa_id": sa_id}, timeout=timeout)

    async def delete_service_connection(self, connector_id: str, connection_id: str, *, timeout: float | None = None) -> None:
        r"""Delete Service Connection (`DELETE /v1/org/connectors/{connector_id}/connections/{connection_id}`).

        Remove a service connection (admins): the app is asked to revoke its tokens, which are deleted. What names it
        is refused at its next run; what named none uses another connection when only one is left.
        """
        return await self._request("DELETE", "/v1/org/connectors/{connector_id}/connections/{connection_id}", path={"connector_id": connector_id, "connection_id": connection_id}, timeout=timeout)

    async def delete_slack_channel(self, dep_id: str, *, timeout: float | None = None) -> None:
        r"""Delete Slack Channel (`DELETE /v1/deployments/{dep_id}/channels/slack`).

        Remove the deployment's Slack app here: its token and secret are deleted and Slack's calls are refused (the
        conversations stay). Remove the app in Slack too.
        """
        return await self._request("DELETE", "/v1/deployments/{dep_id}/channels/slack", path={"dep_id": dep_id}, timeout=timeout)

    async def delete_table(self, project_id: str, table_id: str, *, timeout: float | None = None) -> None:
        r"""Delete Table (`DELETE /v1/projects/{project_id}/tables/{table_id}`).

        Delete a table and its rows.
        """
        return await self._request("DELETE", "/v1/projects/{project_id}/tables/{table_id}", path={"project_id": project_id, "table_id": table_id}, timeout=timeout)

    async def delete_table_row(self, project_id: str, table_id: str, row_id: str, *, timeout: float | None = None) -> None:
        r"""Delete Table Row (`DELETE /v1/projects/{project_id}/tables/{table_id}/rows/{row_id}`).

        Remove one row.
        """
        return await self._request("DELETE", "/v1/projects/{project_id}/tables/{table_id}/rows/{row_id}", path={"project_id": project_id, "table_id": table_id, "row_id": row_id}, timeout=timeout)

    async def delete_teams_channel(self, dep_id: str, *, timeout: float | None = None) -> None:
        r"""Delete Teams Channel (`DELETE /v1/deployments/{dep_id}/channels/teams`).

        Remove the deployment's Teams bot here: its client secret is deleted and Teams' calls are refused (the
        conversations stay). Remove the app in Teams and the Azure Bot too.
        """
        return await self._request("DELETE", "/v1/deployments/{dep_id}/channels/teams", path={"dep_id": dep_id}, timeout=timeout)

    async def delete_test_case(self, wf_id: str, case_id: str, *, timeout: float | None = None) -> None:
        r"""Delete Test Case (`DELETE /v1/workflows/{wf_id}/test-cases/{case_id}`)."""
        return await self._request("DELETE", "/v1/workflows/{wf_id}/test-cases/{case_id}", path={"wf_id": wf_id, "case_id": case_id}, timeout=timeout)

    async def delete_thread(self, thread_id: str, *, timeout: float | None = None) -> None:
        r"""Delete Thread (`DELETE /v1/threads/{thread_id}`).

        Delete a conversation. Its run, if one is going, is stopped first: it writes its last checkpoint and status as
        it stops, and deleting under it would leave that state behind. A run on another replica is asked to stop through
        its row and stops at that replica's next heartbeat; this waits for it, or answers 409 if it did not stop. A
        conversation a legal hold keeps is not deleted (409).
        """
        return await self._request("DELETE", "/v1/threads/{thread_id}", path={"thread_id": thread_id}, timeout=timeout)

    async def delete_trace_export(self, project_id: str, *, timeout: float | None = None) -> m.TraceExportOut:
        r"""Delete Trace Export (`DELETE /v1/projects/{project_id}/trace-export`)."""
        return await self._request("DELETE", "/v1/projects/{project_id}/trace-export", path={"project_id": project_id}, timeout=timeout)

    async def delete_trigger(self, trigger_id: str, *, timeout: float | None = None) -> None:
        r"""Delete Trigger (`DELETE /v1/triggers/{trigger_id}`)."""
        return await self._request("DELETE", "/v1/triggers/{trigger_id}", path={"trigger_id": trigger_id}, timeout=timeout)

    async def delete_user(self, user_id: str, *, timeout: float | None = None) -> None:
        r"""Delete User (`DELETE /scim/v2/Users/{user_id}`)."""
        return await self._request("DELETE", "/scim/v2/Users/{user_id}", path={"user_id": user_id}, timeout=timeout)

    async def delete_variable(self, project_id: str, name: str, *, environment: str | None = None, timeout: float | None = None) -> None:
        r"""Delete Variable (`DELETE /v1/projects/{project_id}/variables/{name}`).

        Delete a variable's value for every environment, or (with `environment`) that environment's own.
        """
        return await self._request("DELETE", "/v1/projects/{project_id}/variables/{name}", path={"project_id": project_id, "name": name}, query={"environment": environment}, timeout=timeout)

    async def delete_webhook(self, hook_id: str, *, timeout: float | None = None) -> None:
        r"""Delete Webhook (`DELETE /v1/org/webhooks/{hook_id}`).

        Delete an event webhook and its delivery log.
        """
        return await self._request("DELETE", "/v1/org/webhooks/{hook_id}", path={"hook_id": hook_id}, timeout=timeout)

    async def delete_workflow(self, wf_id: str, *, timeout: float | None = None) -> None:
        r"""Delete Workflow (`DELETE /v1/workflows/{wf_id}`).

        Delete a workflow with its versions, deployments and conversations, the conversations' saved state too; not
        one a legal hold keeps (409).
        """
        return await self._request("DELETE", "/v1/workflows/{wf_id}", path={"wf_id": wf_id}, timeout=timeout)

    async def diff_prompt_versions(self, project_id: str, prompt_name: str, *, a: int, b: int, timeout: float | None = None) -> m.PromptDiffOut:
        r"""Diff Prompt Versions (`GET /v1/projects/{project_id}/prompts/{prompt_name}/diff`).

        What changed from version a to version b.
        """
        return await self._request("GET", "/v1/projects/{project_id}/prompts/{prompt_name}/diff", path={"project_id": project_id, "prompt_name": prompt_name}, query={"a": a, "b": b}, timeout=timeout)

    async def diff_version_file(self, wf_id: str, a: str, b: str, path: str, *, timeout: float | None = None) -> m.CodeFileDiff:
        r"""Diff Version File (`GET /v1/workflows/{wf_id}/versions/{a}/diff/{b}/files/{path}`).

        One workspace file as `a` runs it and as `b` does (see the diff's `code`).
        """
        return await self._request("GET", "/v1/workflows/{wf_id}/versions/{a}/diff/{b}/files/{path}", path={"wf_id": wf_id, "a": a, "b": b, "path": path}, timeout=timeout)

    async def diff_versions(self, wf_id: str, a: str, b: str, *, timeout: float | None = None) -> m.DiffOut:
        r"""Diff Versions (`GET /v1/workflows/{wf_id}/versions/{a}/diff/{b}`).

        What changed from `a` to `b` (version id, semver or `draft`): elements added/removed/changed, per field, and
        the workspace files that differ between them.
        """
        return await self._request("GET", "/v1/workflows/{wf_id}/versions/{a}/diff/{b}", path={"wf_id": wf_id, "a": a, "b": b}, timeout=timeout)

    async def disconnect(self, wf_id: str, *, timeout: float | None = None) -> None:
        r"""Disconnect (`DELETE /v1/workflows/{wf_id}/git`).

        Forget the connection (the branch and its pull requests stay on the Git host).
        """
        return await self._request("DELETE", "/v1/workflows/{wf_id}/git", path={"wf_id": wf_id}, timeout=timeout)

    async def download_file(self, project_id: str, file_id: str, *, timeout: float | None = None) -> bytes:
        r"""Download File (`GET /v1/projects/{project_id}/uploads/{file_id}`).

        The file's bytes, as a download.
        """
        return await self._request("GET", "/v1/projects/{project_id}/uploads/{file_id}", path={"project_id": project_id, "file_id": file_id}, timeout=timeout)

    async def download_gallery_pack(self, gallery_item_id: str, *, timeout: float | None = None) -> bytes:
        r"""Download Gallery Pack (`GET /v1/gallery/{gallery_item_id}/pack`).

        One of the organisation's gallery packs, as the file it was added as.
        """
        return await self._request("GET", "/v1/gallery/{gallery_item_id}/pack", path={"gallery_item_id": gallery_item_id}, timeout=timeout)

    async def download_org_export(self, token: str, *, timeout: float | None = None) -> bytes:
        r"""Download Org Export (`GET /v1/exports/{token}`).

        Download an organisation export through its link, once.
        """
        return await self._request("GET", "/v1/exports/{token}", path={"token": token}, timeout=timeout)

    async def download_table(self, project_id: str, table_id: str, *, timeout: float | None = None) -> None:
        r"""Download Table (`GET /v1/projects/{project_id}/tables/{table_id}/csv`).

        The whole table as a CSV file (opens in Excel and Google Sheets), oldest row first.
        """
        return await self._request("GET", "/v1/projects/{project_id}/tables/{table_id}/csv", path={"project_id": project_id, "table_id": table_id}, timeout=timeout)

    async def dry_run(self, project_id: str, body: m.EventIn, *, timeout: float | None = None) -> dict[str, Any]:
        r"""Dry Run (`POST /v1/projects/{project_id}/events/dry-run`).

        Replay an event against the handlers and show what they *would* do — nothing is started or logged.

        The server may take up to 5 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/projects/{project_id}/events/dry-run", path={"project_id": project_id}, json=body, hold=330, timeout=timeout)

    async def duplicate_workflow(self, wf_id: str, body: m.DuplicateIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.WorkflowOut:
        r"""Duplicate Workflow (`POST /v1/workflows/{wf_id}/duplicate`).

        A copy of the draft and its layout in the same project (not its versions, runs or deployments).
        """
        return await self._request("POST", "/v1/workflows/{wf_id}/duplicate", path={"wf_id": wf_id}, json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def edit_state(self, thread_id: str, body: m.StateEdit, *, timeout: float | None = None) -> dict[str, Any]:
        r"""Edit State (`POST /v1/threads/{thread_id}/state`).

        Edit the conversation's state (a new checkpoint). A question it was waiting at is then no longer asked: its
        Inbox item is withdrawn (`withdrawn` lists them), and Continue runs the step again, which asks anew.
        """
        return await self._request("POST", "/v1/threads/{thread_id}/state", path={"thread_id": thread_id}, json=body, timeout=timeout)

    async def embedding_models(self, project_id: str, *, timeout: float | None = None) -> list[m.ModelOption]:
        r"""Embedding Models (`GET /v1/projects/{project_id}/embedding-models`).

        The embedding models a knowledge base can use here (chat models cannot embed, so they are left out).
        """
        return await self._request("GET", "/v1/projects/{project_id}/embedding-models", path={"project_id": project_id}, timeout=timeout)

    async def enable_trigger(self, trigger_id: str, body: m.TriggerPatch, *, timeout: float | None = None) -> m.TriggerCreated:
        r"""Enable Trigger (`PATCH /v1/triggers/{trigger_id}`).

        Switch a trigger on or off; for a webhook, set the app's signing secret, make a new secret (shown in this
        answer only), or change its input mapping; for an e-mail trigger, its mapping and which mail it takes; for a
        form, its page, or a new link (the old one stops working).
        """
        return await self._request("PATCH", "/v1/triggers/{trigger_id}", path={"trigger_id": trigger_id}, json=body, timeout=timeout)

    async def end_my_session(self, session_id: str, *, timeout: float | None = None) -> None:
        r"""End My Session (`DELETE /v1/me/sessions/{session_id}`).

        End one of your web sessions (say, on a computer you no longer use).
        """
        return await self._request("DELETE", "/v1/me/sessions/{session_id}", path={"session_id": session_id}, timeout=timeout)

    async def erase(self, *, namespace: str, timeout: float | None = None) -> dict[str, Any]:
        r"""Erase (`DELETE /v1/memory/namespaces`).

        Delete every memory under a namespace prefix (e.g. all of one user's memories). Refused (409 `legal-hold`)
        while a legal hold keeps any namespace under it: the whole organisation, or a member or end user it names.
        """
        return await self._request("DELETE", "/v1/memory/namespaces", query={"namespace": namespace}, timeout=timeout)

    async def erase_end_user(self, body: m.EndUserIn, *, timeout: float | None = None) -> m.ErasedEndUserOut:
        r"""Erase End User (`POST /v1/org/end-users/erase`).

        Erase an end user of the organisation's deployments (GDPR Art. 17), by the `user_id` the deployment API was
        sent: their conversations (with checkpoints, feedback and search index), long-term memories and the files their
        runs used. Of one deployment, or of every one. Admins; a deployment's key can do the same for its own end users
        (`POST /v1/deployments/{id}/end-users/erase`).

        The server may take up to 15 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/org/end-users/erase", json=body, hold=900, timeout=timeout)

    async def erase_member(self, user_id: str, body: m.EraseMemberIn, *, timeout: float | None = None) -> m.ErasedMemberOut:
        r"""Erase Member (`POST /v1/org/members/{user_id}/erase`).

        Erase a member (GDPR Art. 17): remove them, revoke their API tokens and app-connector sign-ins, delete their
        long-term memories, Copilot chats and bulk runs (with each row's input), and, when asked, the conversations they
        started. Their account's email and name are removed when they belong to no other organisation; audit entries keep
        their id. Also for someone already removed who belongs nowhere else. Needs the permission `data.export` too, and, as
        for removing, a role that can do no less than theirs. With a real sign-in.

        The server may take up to 15 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/org/members/{user_id}/erase", path={"user_id": user_id}, json=body, hold=900, timeout=timeout)

    async def evaluator_kinds(self, *, timeout: float | None = None) -> list[m.EvaluatorKindOut]:
        r"""Evaluator Kinds (`GET /v1/evaluator-kinds`).

        Every kind of evaluator with its form: label, what it checks, the schema of its config, its pass mark.
        """
        return await self._request("GET", "/v1/evaluator-kinds", timeout=timeout)

    async def event_log(self, project_id: str, *, limit: int | None = None, cursor: str | None = None, before: str | None = None, type: str | None = None, status: str | None = None, timeout: float | None = None) -> list[m.EventLogOut]:
        r"""Event Log (`GET /v1/projects/{project_id}/events`).

        The project's events, newest first, a page at a time (the next page's cursor: `X-Next-Cursor`, `Link`).
        """
        return await self._request("GET", "/v1/projects/{project_id}/events", path={"project_id": project_id}, query={"limit": limit, "cursor": cursor, "before": before, "type": type, "status": status}, timeout=timeout)

    def iter_event_log(self, project_id: str, *, limit: int | None = None, type: str | None = None, status: str | None = None, timeout: float | None = None) -> AsyncIterator[m.EventLogOut]:
        r"""Every item of `event_log`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/projects/{project_id}/events", path={"project_id": project_id}, query={"limit": limit, "type": type, "status": status}, timeout=timeout, envelope=False)

    async def experiment_results(self, exp_id: str, *, limit: int | None = None, cursor: str | None = None, offset: int | None = None, timeout: float | None = None) -> list[m.ExperimentResultOut]:
        r"""Experiment Results (`GET /v1/experiments/{exp_id}/results`).

        The results by example, then target, a page at a time (an experiment has up to 5000; the next page's
        cursor: `X-Next-Cursor`, `Link`).
        """
        return await self._request("GET", "/v1/experiments/{exp_id}/results", path={"exp_id": exp_id}, query={"limit": limit, "cursor": cursor, "offset": offset}, timeout=timeout)

    def iter_experiment_results(self, exp_id: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.ExperimentResultOut]:
        r"""Every item of `experiment_results`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/experiments/{exp_id}/results", path={"exp_id": exp_id}, query={"limit": limit}, timeout=timeout, envelope=False)

    async def explain_thread(self, thread_id: str, *, limit: int | None = None, timeout: float | None = None) -> list[dict[str, Any]]:
        r"""Explain Thread (`GET /v1/threads/{thread_id}/explain`).

        Explain mode: what ran at each super-step, what it wrote and why routers chose their route.
        """
        return await self._request("GET", "/v1/threads/{thread_id}/explain", path={"thread_id": thread_id}, query={"limit": limit}, timeout=timeout)

    async def export_agent_spec(self, wf_id: str, *, timeout: float | None = None) -> m.AgentSpecExport:
        r"""Export Agent Spec (`GET /v1/workflows/{wf_id}/agent-spec`).

        The workflow as an Open Agent Spec flow, with what Agent Spec cannot express. A model block that follows the
        project's model exports with that model, as the other exports do.
        """
        return await self._request("GET", "/v1/workflows/{wf_id}/agent-spec", path={"wf_id": wf_id}, timeout=timeout)

    async def export_dataset(self, ds_id: str, *, version: int | None = None, timeout: float | None = None) -> Any:
        r"""Export Dataset (`GET /v1/datasets/{ds_id}/export`).

        The examples as JSONL (one example per line), importable again.
        """
        return await self._request("GET", "/v1/datasets/{ds_id}/export", path={"ds_id": ds_id}, query={"version": version}, timeout=timeout)

    async def export_end_user(self, body: m.EndUserIn, *, timeout: float | None = None) -> Any:
        r"""Export End User (`POST /v1/org/end-users/export`).

        An end user's data as JSON (GDPR Art. 15 and 20), by the `user_id` the deployment API was sent: their
        conversations with each run's input, answer and steps, long-term memories and the files their runs used (names
        and sizes). Admins; audited (the log names them by a hash).

        The server may take up to 15 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/org/end-users/export", json=body, hold=900, timeout=timeout)

    async def export_me(self, *, timeout: float | None = None) -> Any:
        r"""Export Me (`GET /v1/me/export`).

        Your own data as JSON (GDPR Art. 15 and 20): your account and memberships, and in this organisation your API
        tokens (never the secret), app-connector sign-ins, Copilot chats, the conversations you started with each run's
        input, answer and steps, your decisions, long-term memories, files, bulk runs with each row's input and audit
        entries. Audited.
        """
        return await self._request("GET", "/v1/me/export", timeout=timeout)

    async def export_member(self, user_id: str, *, timeout: float | None = None) -> Any:
        r"""Export Member (`GET /v1/org/members/{user_id}/export`).

        A member's data in this organisation as JSON (GDPR Art. 15 and 20): their account, membership, API tokens
        (never the secret), app-connector sign-ins, Copilot chats, the conversations they started with each run's input,
        answer and steps, their decisions, long-term memories, files, bulk runs with each row's input and audit entries.
        Admins; audited. Also for someone already removed who belongs nowhere else.
        """
        return await self._request("GET", "/v1/org/members/{user_id}/export", path={"user_id": user_id}, timeout=timeout)

    async def export_pack(self, wf_id: str, *, name: str | None = None, version: str | None = None, author: str | None = None, licence: str | None = None, description: str | None = None, category: str | None = None, tags: list[str] | None = None, timeout: float | None = None) -> bytes:
        r"""Export Pack (`GET /v1/workflows/{wf_id}/pack`).

        The workflow as a pack: its draft, the workspace code and data files it uses, its dataset, evaluators, saved
        tests and schedules, what it needs and a README. Secret values never go in a pack.
        """
        return await self._request("GET", "/v1/workflows/{wf_id}/pack", path={"wf_id": wf_id}, query={"name": name, "version": version, "author": author, "licence": licence, "description": description, "category": category, "tags": tags}, timeout=timeout)

    async def export_plan(self, wf_id: str, *, target: Literal["local", "server", "kubernetes", "cloudrun", "aws", "azure"] | None = None, version: str | None = None, framework: str | None = None, timeout: float | None = None) -> m.ExportPlanOut:
        r"""Export Plan (`GET /v1/workflows/{wf_id}/export/plan`).

        What deploying the export to `target` will need, for any framework, before downloading it.
        """
        return await self._request("GET", "/v1/workflows/{wf_id}/export/plan", path={"wf_id": wf_id}, query={"target": target, "version": version, "framework": framework}, timeout=timeout)

    async def export_system_record(self, dep_id: str, *, format: Literal["markdown", "html"] | None = None, document: Literal["record", "fria", "dpia"] | None = None, timeout: float | None = None) -> Any:
        r"""Export System Record (`GET /v1/deployments/{dep_id}/system-record/export`).

        The record as a document to hand an auditor or file in your AI inventory: Markdown, or an HTML page that
        prints as a PDF. `document` picks a fundamental rights impact assessment (fria) or a data protection impact
        assessment (dpia) instead, drafted from the record: what only people can say is marked "To complete". Each
        download is in the audit log (`export_system_record`).
        """
        return await self._request("GET", "/v1/deployments/{dep_id}/system-record/export", path={"dep_id": dep_id}, query={"format": format, "document": document}, timeout=timeout)

    async def export_zip(self, wf_id: str, *, version: str | None = None, target: Literal["local", "server", "kubernetes", "cloudrun", "aws", "azure"] | None = None, framework: str | None = None, timeout: float | None = None) -> None:
        r"""Export Zip (`GET /v1/workflows/{wf_id}/export.zip`).

        The workflow (draft, or `?version=`) as a deployable project of its framework (or `?framework=`), with the
        deploy kit for `target`, for every framework but the Echo demo engine.

        The server may take up to 5 minutes to answer; the client waits as long.
        """
        return await self._request("GET", "/v1/workflows/{wf_id}/export.zip", path={"wf_id": wf_id}, query={"version": version, "target": target, "framework": framework}, hold=330, timeout=timeout)

    async def finetune_export(self, wf_id: str, body: m.FinetuneIn, *, preview: bool | None = None, timeout: float | None = None) -> m.FinetunePreview | bytes:
        r"""Finetune Export (`POST /v1/workflows/{wf_id}/finetune-export`).

        Training examples as JSONL: accepted runs (scored by people, or by online evaluators if asked, with no
        thumbs-down) or a dataset's examples, in OpenAI's chat fine-tuning format or plain messages. It carries run
        content: builders only, and the export is audited.
        """
        return await self._request("POST", "/v1/workflows/{wf_id}/finetune-export", path={"wf_id": wf_id}, query={"preview": preview}, json=body, timeout=timeout)

    async def fix_go_live(self, wf_id: str, check_id: str, *, timeout: float | None = None) -> m.GoLiveOut:
        r"""Fix Go Live (`POST /v1/workflows/{wf_id}/go-live/{check_id}/fix`).

        Do a check's one-click fix: `trigger` turns the switched-off triggers on (running the published version),
        `alerts` sends failure alerts to you by e-mail, `tests` saves the last good run as a test, `approver_notices`
        e-mails the people who may decide (an admin of the organisation: everyone, for every workflow; anyone else:
        themselves). Answers the new list.
        """
        return await self._request("POST", "/v1/workflows/{wf_id}/go-live/{check_id}/fix", path={"wf_id": wf_id, "check_id": check_id}, timeout=timeout)

    async def fork_thread(self, thread_id: str, body: m.ForkRequest, *, timeout: float | None = None) -> AsyncEventStream:
        r"""Fork Thread (`POST /v1/threads/{thread_id}/fork`).

        Time travel: continue from a past checkpoint, optionally after editing it.

        Answers its server-sent events as they come (use it in a `with`).
        """
        return await self._stream("POST", "/v1/threads/{thread_id}/fork", path={"thread_id": thread_id}, json=body, timeout=timeout)

    async def frameworks(self, *, timeout: float | None = None) -> list[m.FrameworkOut]:
        r"""Frameworks (`GET /v1/frameworks`).

        The frameworks this server can run workflows on: abilities and which blocks each runs, natively or by
        emulation, and whether each one's runtime is set up here. The first one is the default for new workflows.
        """
        return await self._request("GET", "/v1/frameworks", timeout=timeout)

    async def generate_examples(self, ds_id: str, body: m.GenerateIn, *, timeout: float | None = None) -> m.GeneratedOut:
        r"""Generate Examples (`POST /v1/datasets/{ds_id}/generate`).

        A model writes new examples from the workflow's description, a knowledge base, the dataset's examples or past
        runs (personal data redacted), checked like any other and saved as a new version, marked synthetic and pending
        review: experiments and release gates leave them out until approved (`…/examples/review`). At most 50 a request;
        the calls are refused at a spending cap and counted against the caps (`model_spend` kind "dataset").

        The server may take up to 15 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/datasets/{ds_id}/generate", path={"ds_id": ds_id}, json=body, hold=900, timeout=timeout)

    async def get_app(self, dep_id: str, *, timeout: float | None = None) -> m.AppSettingsOut:
        r"""Get App (`GET /v1/deployments/{dep_id}/app`).

        The deployment's app settings (an app starts switched off; reading them creates nothing).
        """
        return await self._request("GET", "/v1/deployments/{dep_id}/app", path={"dep_id": dep_id}, timeout=timeout)

    async def get_app_info(self, app_id: str, *, timeout: float | None = None) -> m.AppInfo:
        r"""Get App Info (`GET /v1/apps/{app_id}`).

        What an app's page shows before it runs: its form (or chat), and how its result shows. Nothing of the
        workflow's steps.
        """
        return await self._request("GET", "/v1/apps/{app_id}", path={"app_id": app_id}, timeout=timeout)

    async def get_app_run(self, app_id: str, app_run_id: str, *, timeout: float | None = None) -> m.AppResultOut:
        r"""Get App Run (`GET /v1/apps/{app_id}/runs/{app_run_id}`).

        One of your runs of this app: running, its result, or what it waits for. Another person's is not found.
        """
        return await self._request("GET", "/v1/apps/{app_id}/runs/{app_run_id}", path={"app_id": app_id, "app_run_id": app_run_id}, timeout=timeout)

    async def get_app_run_file(self, app_id: str, app_run_id: str, file_id: str, *, timeout: float | None = None) -> bytes:
        r"""Get App Run File (`GET /v1/apps/{app_id}/runs/{app_run_id}/files/{file_id}`).

        A file the result of one of your runs shows, as a download. Any other file is not found.
        """
        return await self._request("GET", "/v1/apps/{app_id}/runs/{app_run_id}/files/{file_id}", path={"app_id": app_id, "app_run_id": app_run_id, "file_id": file_id}, timeout=timeout)

    async def get_batch(self, app_id: str, app_batch_id: str, *, timeout: float | None = None) -> m.BatchOut:
        r"""Get Batch (`GET /v1/apps/{app_id}/batches/{app_batch_id}`).

        One of your bulk runs: how far it is, and why its rows wait if they do.
        """
        return await self._request("GET", "/v1/apps/{app_id}/batches/{app_batch_id}", path={"app_id": app_id, "app_batch_id": app_batch_id}, timeout=timeout)

    async def get_batch_results(self, app_id: str, app_batch_id: str, *, format: Literal["csv", "xlsx"] | None = None, timeout: float | None = None) -> bytes | str:
        r"""Get Batch Results (`GET /v1/apps/{app_id}/batches/{app_batch_id}/results`).

        The results of one of your bulk runs as a CSV file or an Excel workbook: a line a row, with its state, its
        input and its result (as it is now: rows decided later show their result once they have one).
        """
        return await self._request("GET", "/v1/apps/{app_id}/batches/{app_batch_id}/results", path={"app_id": app_id, "app_batch_id": app_batch_id}, query={"format": format}, timeout=timeout)

    async def get_blast_radius(self, wf_id: str, *, timeout: float | None = None) -> m.BlastRadius:
        r"""Get Blast Radius (`GET /v1/workflows/{wf_id}/blast-radius`).

        What each step can do to the outside world and whether a human gates it.
        """
        return await self._request("GET", "/v1/workflows/{wf_id}/blast-radius", path={"wf_id": wf_id}, timeout=timeout)

    async def get_code(self, wf_id: str, *, framework: str | None = None, timeout: float | None = None) -> str:
        r"""Get Code (`GET /v1/workflows/{wf_id}/code`).

        The workflow's generated code; `?framework=` previews it converted to another installed framework.
        """
        return await self._request("GET", "/v1/workflows/{wf_id}/code", path={"wf_id": wf_id}, query={"framework": framework}, timeout=timeout)

    async def get_connector(self, connector_id: str, *, timeout: float | None = None) -> m.ConnectorDetail:
        r"""Get Connector (`GET /v1/connectors/{connector_id}`).

        One connector: its actions and triggers, settings, sign-in, and this organisation's set-up.
        """
        return await self._request("GET", "/v1/connectors/{connector_id}", path={"connector_id": connector_id}, timeout=timeout)

    async def get_contract(self, wf_id: str, *, version: str | None = None, timeout: float | None = None) -> m.ContractOut:
        r"""Get Contract (`GET /v1/workflows/{wf_id}/contract`).

        What callers depend on: input/output fields, required context, pause points, and where it is exposed.
        """
        return await self._request("GET", "/v1/workflows/{wf_id}/contract", path={"wf_id": wf_id}, query={"version": version}, timeout=timeout)

    async def get_conversation(self, wf_id: str, *, timeout: float | None = None) -> m.ConversationOut:
        r"""Get Conversation (`GET /v1/workflows/{wf_id}/copilot`)."""
        return await self._request("GET", "/v1/workflows/{wf_id}/copilot", path={"wf_id": wf_id}, timeout=timeout)

    async def get_copilot_settings(self, project_id: str, *, timeout: float | None = None) -> m.SettingsOut:
        r"""Get Copilot Settings (`GET /v1/projects/{project_id}/copilot-settings`)."""
        return await self._request("GET", "/v1/projects/{project_id}/copilot-settings", path={"project_id": project_id}, timeout=timeout)

    async def get_dataset(self, ds_id: str, *, version: int | None = None, timeout: float | None = None) -> m.DatasetDetail:
        r"""Get Dataset (`GET /v1/datasets/{ds_id}`).

        The dataset with its examples, at its latest version or at `version`.
        """
        return await self._request("GET", "/v1/datasets/{ds_id}", path={"ds_id": ds_id}, query={"version": version}, timeout=timeout)

    async def get_deployment_limits(self, dep_id: str, *, timeout: float | None = None) -> m.EndUserLimits:
        r"""Get Deployment Limits (`GET /v1/deployments/{dep_id}/limits`).

        The deployment's limits for each of its end users (null: none): API callers by the `user_id` they pass or the
        person signed in with OAuth, and share link visitors.
        """
        return await self._request("GET", "/v1/deployments/{dep_id}/limits", path={"dep_id": dep_id}, timeout=timeout)

    async def get_deployment_oauth(self, dep_id: str, *, timeout: float | None = None) -> m.OAuthOut:
        r"""Get Deployment Oauth (`GET /v1/deployments/{dep_id}/oauth`).

        Whether people may sign in to the deployment's endpoints and API with OAuth, and the addresses a client and
        the identity provider need.
        """
        return await self._request("GET", "/v1/deployments/{dep_id}/oauth", path={"dep_id": dep_id}, timeout=timeout)

    async def get_deployment_run_limit(self, dep_id: str, *, timeout: float | None = None) -> m.RunLimit:
        r"""Get Deployment Run Limit (`GET /v1/deployments/{dep_id}/run-limit`).

        The deployment's own runs-at-once limit, for everyone together (null: none).
        """
        return await self._request("GET", "/v1/deployments/{dep_id}/run-limit", path={"dep_id": dep_id}, timeout=timeout)

    async def get_encryption_key(self, *, timeout: float | None = None) -> m.EncryptionKeyOut:
        r"""Get Encryption Key (`GET /v1/org/encryption-key`).

        Which key wraps the organisation's data key, and whether it can be unwrapped now.
        """
        return await self._request("GET", "/v1/org/encryption-key", timeout=timeout)

    async def get_experiment(self, exp_id: str, *, timeout: float | None = None) -> m.ExperimentOut:
        r"""Get Experiment (`GET /v1/experiments/{exp_id}`)."""
        return await self._request("GET", "/v1/experiments/{exp_id}", path={"exp_id": exp_id}, timeout=timeout)

    async def get_form(self, token: str, *, timeout: float | None = None) -> m.FormInfo:
        r"""Get Form (`GET /v1/forms/{token}`).

        What a form asks for: its title, wording and fields (each with its label and type).
        """
        return await self._request("GET", "/v1/forms/{token}", path={"token": token}, timeout=timeout)

    async def get_go_live(self, wf_id: str, *, timeout: float | None = None) -> m.GoLiveOut:
        r"""Get Go Live (`GET /v1/workflows/{wf_id}/go-live`).

        What is left before the workflow does its job on its own: each check with why and a fix.
        """
        return await self._request("GET", "/v1/workflows/{wf_id}/go-live", path={"wf_id": wf_id}, timeout=timeout)

    async def get_group(self, group_id: str, *, excludedattributes: str | None = None, timeout: float | None = None) -> Any:
        r"""Get Group (`GET /scim/v2/Groups/{group_id}`)."""
        return await self._request("GET", "/scim/v2/Groups/{group_id}", path={"group_id": group_id}, query={"excludedAttributes": excludedattributes}, timeout=timeout)

    async def get_incident(self, incident_id: str, *, timeout: float | None = None) -> m.IncidentOut:
        r"""Get Incident (`GET /v1/org/incidents/{incident_id}`)."""
        return await self._request("GET", "/v1/org/incidents/{incident_id}", path={"incident_id": incident_id}, timeout=timeout)

    async def get_item(self, item_id: str, *, timeout: float | None = None) -> m.ItemDetail:
        r"""Get Item (`GET /v1/annotation-items/{item_id}`).

        The run's input, output and scores, and the reviews so far.
        """
        return await self._request("GET", "/v1/annotation-items/{item_id}", path={"item_id": item_id}, timeout=timeout)

    async def get_knowledge_base(self, kb_id: str, *, timeout: float | None = None) -> m.KnowledgeBaseOut:
        r"""Get Knowledge Base (`GET /v1/knowledge/{kb_id}`)."""
        return await self._request("GET", "/v1/knowledge/{kb_id}", path={"kb_id": kb_id}, timeout=timeout)

    async def get_knowledge_defaults(self, project_id: str, *, timeout: float | None = None) -> m.KnowledgeDefaults:
        r"""Get Knowledge Defaults (`GET /v1/projects/{project_id}/knowledge-defaults`).

        What a new knowledge base uses when it names no chunking (Settings > Knowledge).
        """
        return await self._request("GET", "/v1/projects/{project_id}/knowledge-defaults", path={"project_id": project_id}, timeout=timeout)

    async def get_library_pin(self, project_id: str, *, timeout: float | None = None) -> m.LibraryPinOut:
        r"""Get Library Pin (`GET /v1/projects/{project_id}/library`).

        Which version of the organisation library this project pins, what it offers, and whether a newer one is out.
        """
        return await self._request("GET", "/v1/projects/{project_id}/library", path={"project_id": project_id}, timeout=timeout)

    async def get_library_version(self, library_tag: str, *, timeout: float | None = None) -> m.LibraryVersionFiles:
        r"""Get Library Version (`GET /v1/org/library/{library_tag}`).

        One version with its files' text: read the code before pinning it.
        """
        return await self._request("GET", "/v1/org/library/{library_tag}", path={"library_tag": library_tag}, timeout=timeout)

    async def get_link(self, wf_id: str, *, timeout: float | None = None) -> m.GitLinkOut | None:
        r"""Get Link (`GET /v1/workflows/{wf_id}/git`).

        The workflow's Git connection (null when it has none).
        """
        return await self._request("GET", "/v1/workflows/{wf_id}/git", path={"wf_id": wf_id}, timeout=timeout)

    async def get_manifest(self, project_id: str, *, format: Literal["zip", "json"] | None = None, timeout: float | None = None) -> dict[str, Any] | bytes:
        r"""Get Manifest (`GET /v1/projects/{project_id}/manifest`).

        The project as files: agentcanvas.yaml (variables, secret names, connections, deployment pins, the organisation
        library version it pins), per workflow its draft, layout, tests, triggers, gates, datasets, evaluators and online
        evaluators, its prompts, knowledge bases (settings and sources, not documents) and workspace code; the
        organisation's policies for those who manage them. Never a secret's value, a connection's or a trigger's secret,
        token or address.

        The server may take up to 5 minutes to answer; the client waits as long.
        """
        return await self._request("GET", "/v1/projects/{project_id}/manifest", path={"project_id": project_id}, query={"format": format}, hold=330, timeout=timeout)

    async def get_model_defaults(self, project_id: str, *, timeout: float | None = None) -> m.ModelDefaultsOut:
        r"""Get Model Defaults (`GET /v1/projects/{project_id}/model-defaults`).

        The project's models by purpose: chat, judges, simulated users, embeddings, and why each is what it is.
        """
        return await self._request("GET", "/v1/projects/{project_id}/model-defaults", path={"project_id": project_id}, timeout=timeout)

    async def get_notifications(self, *, timeout: float | None = None) -> m.NotificationsOut:
        r"""Get Notifications (`GET /v1/org/notifications`).

        Where approval notifications go.
        """
        return await self._request("GET", "/v1/org/notifications", timeout=timeout)

    async def get_notify_rules(self, wf_id: str, *, timeout: float | None = None) -> m.NotifyRulesOut:
        r"""Get Notify Rules (`GET /v1/workflows/{wf_id}/notify-rules`).

        Where this workflow's results and failure alerts go.
        """
        return await self._request("GET", "/v1/workflows/{wf_id}/notify-rules", path={"wf_id": wf_id}, timeout=timeout)

    async def get_org_export(self, export_id: str, *, timeout: float | None = None) -> m.ExportOut:
        r"""Get Org Export (`GET /v1/org/export/{export_id}`)."""
        return await self._request("GET", "/v1/org/export/{export_id}", path={"export_id": export_id}, timeout=timeout)

    async def get_org_settings(self, *, timeout: float | None = None) -> m.OrgSettingsOut:
        r"""Get Org Settings (`GET /v1/org/settings`).

        Organisation settings: its name, how long conversations are kept, and the server's other retentions.
        """
        return await self._request("GET", "/v1/org/settings", timeout=timeout)

    async def get_portability(self, wf_id: str, *, timeout: float | None = None) -> list[m.PortabilityOut]:
        r"""Get Portability (`GET /v1/workflows/{wf_id}/portability`).

        For each installed framework: can this workflow move to it, and which blocks stop or bend it.
        """
        return await self._request("GET", "/v1/workflows/{wf_id}/portability", path={"wf_id": wf_id}, timeout=timeout)

    async def get_project_batch(self, batch_id: str, *, timeout: float | None = None) -> m.BatchOut:
        r"""Get Project Batch (`GET /v1/batches/{batch_id}`).

        One bulk run of the project's apps.
        """
        return await self._request("GET", "/v1/batches/{batch_id}", path={"batch_id": batch_id}, timeout=timeout)

    async def get_project_batch_results(self, batch_id: str, *, format: Literal["csv", "xlsx"] | None = None, timeout: float | None = None) -> bytes | str:
        r"""Get Project Batch Results (`GET /v1/batches/{batch_id}/results`).

        A bulk run's results as a CSV file or an Excel workbook, as its starter downloads them.
        """
        return await self._request("GET", "/v1/batches/{batch_id}/results", path={"batch_id": batch_id}, query={"format": format}, timeout=timeout)

    async def get_project_run_limit(self, project_id: str, *, timeout: float | None = None) -> m.RunLimit:
        r"""Get Project Run Limit (`GET /v1/projects/{project_id}/run-limit`).

        The project's own runs-at-once limit (null: none).
        """
        return await self._request("GET", "/v1/projects/{project_id}/run-limit", path={"project_id": project_id}, timeout=timeout)

    async def get_prompt(self, project_id: str, prompt_name: str, *, timeout: float | None = None) -> m.PromptDetail:
        r"""Get Prompt (`GET /v1/projects/{project_id}/prompts/{prompt_name}`).

        A prompt, with its newest version's text.
        """
        return await self._request("GET", "/v1/projects/{project_id}/prompts/{prompt_name}", path={"project_id": project_id, "prompt_name": prompt_name}, timeout=timeout)

    async def get_prompt_version(self, project_id: str, prompt_name: str, version: int, *, timeout: float | None = None) -> m.PromptVersionOut:
        r"""Get Prompt Version (`GET /v1/projects/{project_id}/prompts/{prompt_name}/versions/{version}`)."""
        return await self._request("GET", "/v1/projects/{project_id}/prompts/{prompt_name}/versions/{version}", path={"project_id": project_id, "prompt_name": prompt_name, "version": version}, timeout=timeout)

    async def get_queue(self, aq_id: str, *, timeout: float | None = None) -> m.QueueOut:
        r"""Get Queue (`GET /v1/annotation-queues/{aq_id}`)."""
        return await self._request("GET", "/v1/annotation-queues/{aq_id}", path={"aq_id": aq_id}, timeout=timeout)

    async def get_release_request(self, req_id: str, *, timeout: float | None = None) -> m.ReleaseRequestOut:
        r"""Get Release Request (`GET /v1/release-requests/{req_id}`)."""
        return await self._request("GET", "/v1/release-requests/{req_id}", path={"req_id": req_id}, timeout=timeout)

    async def get_rollout(self, dep_id: str, *, timeout: float | None = None) -> m.RolloutOut:
        r"""Get Rollout (`GET /v1/deployments/{dep_id}/rollout`).

        The deployment's latest rollout, with how its candidate compares with the live version now.
        """
        return await self._request("GET", "/v1/deployments/{dep_id}/rollout", path={"dep_id": dep_id}, timeout=timeout)

    async def get_rule(self, name: str, *, timeout: float | None = None) -> m.ReleaseRule:
        r"""Get Rule (`GET /v1/org/environments/{name}/rule`).

        An environment's rule (`configured` false: the defaults, no approval needed).
        """
        return await self._request("GET", "/v1/org/environments/{name}/rule", path={"name": name}, timeout=timeout)

    async def get_run(self, run_id: str, *, timeout: float | None = None) -> m.RunOut:
        r"""Get Run (`GET /v1/runs/{run_id}`)."""
        return await self._request("GET", "/v1/runs/{run_id}", path={"run_id": run_id}, timeout=timeout)

    async def get_run_policy(self, *, timeout: float | None = None) -> m.RunPolicyOut:
        r"""Get Run Policy (`GET /v1/org/run-policy`).

        The models and connectors the organisation approves: the editor flags others, publishing refuses them and a
        run that uses one is refused (or, in warn mode, notes it) when it starts.
        """
        return await self._request("GET", "/v1/org/run-policy", timeout=timeout)

    async def get_sandbox(self, project_id: str, *, timeout: float | None = None) -> m.SandboxOut:
        r"""Get Sandbox (`GET /v1/projects/{project_id}/sandbox`).

        The project's sandbox policy (`sandbox.json`) and what this server does with it.
        """
        return await self._request("GET", "/v1/projects/{project_id}/sandbox", path={"project_id": project_id}, timeout=timeout)

    async def get_service_account(self, sa_id: str, *, timeout: float | None = None) -> m.ServiceAccountOut:
        r"""Get Service Account (`GET /v1/org/service-accounts/{sa_id}`)."""
        return await self._request("GET", "/v1/org/service-accounts/{sa_id}", path={"sa_id": sa_id}, timeout=timeout)

    async def get_setup(self, project_id: str, *, timeout: float | None = None) -> m.SetupOut:
        r"""Get Setup (`GET /v1/projects/{project_id}/setup`)."""
        return await self._request("GET", "/v1/projects/{project_id}/setup", path={"project_id": project_id}, timeout=timeout)

    async def get_share(self, dep_id: str, *, timeout: float | None = None) -> m.ShareOut:
        r"""Get Share (`GET /v1/deployments/{dep_id}/share`).

        The deployment's share link and chat page settings (sharing starts switched off). Reading them creates
        nothing: the link is made when the settings are first saved.
        """
        return await self._request("GET", "/v1/deployments/{dep_id}/share", path={"dep_id": dep_id}, timeout=timeout)

    async def get_slack_channel(self, dep_id: str, *, timeout: float | None = None) -> m.SlackOut:
        r"""Get Slack Channel (`GET /v1/deployments/{dep_id}/channels/slack`).

        The deployment's Slack app: whether it is set up and working, the manifest to create it from, and the two
        addresses Slack calls. Never its token or secret. Reading it creates nothing.
        """
        return await self._request("GET", "/v1/deployments/{dep_id}/channels/slack", path={"dep_id": dep_id}, timeout=timeout)

    async def get_spend(self, wf_id: str, *, timeout: float | None = None) -> m.SpendOut:
        r"""Get Spend (`GET /v1/workflows/{wf_id}/spend`).

        What the workflow's runs spent today and this month (UTC), against its day and month budgets, and its latest
        cost alerts.
        """
        return await self._request("GET", "/v1/workflows/{wf_id}/spend", path={"wf_id": wf_id}, timeout=timeout)

    async def get_spending_caps(self, project_id: str, *, timeout: float | None = None) -> m.ProjectCapsOut:
        r"""Get Spending Caps (`GET /v1/projects/{project_id}/spending-caps`).

        The project's spending caps, the organisation's that bind it too, and what the project spent today and this
        month (UTC), as the caps count it (project admins and organisation admins).
        """
        return await self._request("GET", "/v1/projects/{project_id}/spending-caps", path={"project_id": project_id}, timeout=timeout)

    async def get_system_record(self, dep_id: str, *, timeout: float | None = None) -> m.SystemRecordOut:
        r"""Get System Record (`GET /v1/deployments/{dep_id}/system-record`).

        The deployment's AI-system record: what people wrote (purpose, owner, risk class, data categories, review
        date) with the evidence read now (version and changes, models and subprocessors, tools and pinned fingerprints,
        guardrails and policies, approvals, evaluation results, who published it, retention), and reminders (`notes`).
        """
        return await self._request("GET", "/v1/deployments/{dep_id}/system-record", path={"dep_id": dep_id}, timeout=timeout)

    async def get_teams_channel(self, dep_id: str, *, timeout: float | None = None) -> m.TeamsOut:
        r"""Get Teams Channel (`GET /v1/deployments/{dep_id}/channels/teams`).

        The deployment's Teams bot: whether it is set up and working, and the messaging endpoint for its Azure Bot.
        Never its client secret. Reading it creates nothing.
        """
        return await self._request("GET", "/v1/deployments/{dep_id}/channels/teams", path={"dep_id": dep_id}, timeout=timeout)

    async def get_teams_package(self, dep_id: str, *, timeout: float | None = None) -> bytes:
        r"""Get Teams Package (`GET /v1/deployments/{dep_id}/channels/teams/package`).

        The Teams app package (manifest.json and two icons, in a zip) to upload in Teams (Apps > Manage your apps >
        Upload an app) or the Teams admin centre. Needs the bot's App ID; it holds no secret.
        """
        return await self._request("GET", "/v1/deployments/{dep_id}/channels/teams/package", path={"dep_id": dep_id}, timeout=timeout)

    async def get_thread(self, thread_id: str, *, timeout: float | None = None) -> dict[str, Any]:
        r"""Get Thread (`GET /v1/threads/{thread_id}`)."""
        return await self._request("GET", "/v1/threads/{thread_id}", path={"thread_id": thread_id}, timeout=timeout)

    async def get_trace_export(self, project_id: str, *, timeout: float | None = None) -> m.TraceExportOut:
        r"""Get Trace Export (`GET /v1/projects/{project_id}/trace-export`)."""
        return await self._request("GET", "/v1/projects/{project_id}/trace-export", path={"project_id": project_id}, timeout=timeout)

    async def get_user(self, user_id: str, *, timeout: float | None = None) -> Any:
        r"""Get User (`GET /scim/v2/Users/{user_id}`)."""
        return await self._request("GET", "/scim/v2/Users/{user_id}", path={"user_id": user_id}, timeout=timeout)

    async def get_version(self, wf_id: str, ref: str, *, timeout: float | None = None) -> m.VersionDetail:
        r"""Get Version (`GET /v1/workflows/{wf_id}/versions/{ref}`)."""
        return await self._request("GET", "/v1/workflows/{wf_id}/versions/{ref}", path={"wf_id": wf_id, "ref": ref}, timeout=timeout)

    async def get_workflow(self, wf_id: str, *, timeout: float | None = None) -> m.WorkflowOut:
        r"""Get Workflow (`GET /v1/workflows/{wf_id}`)."""
        return await self._request("GET", "/v1/workflows/{wf_id}", path={"wf_id": wf_id}, timeout=timeout)

    async def guide_page(self, page: str, *, timeout: float | None = None) -> m.GuidePage:
        r"""Guide Page (`GET /v1/guide/{page}`)."""
        return await self._request("GET", "/v1/guide/{page}", path={"page": page}, timeout=timeout)

    async def healthz(self, *, timeout: float | None = None) -> dict[str, str]:
        r"""Healthz (`GET /healthz`).

        Liveness probe.
        """
        return await self._request("GET", "/healthz", timeout=timeout)

    async def heartbeat(self, wf_id: str, body: m.Beat, *, timeout: float | None = None) -> m.Here:
        r"""Heartbeat (`POST /v1/workflows/{wf_id}/presence`).

        This editor tab is here (every few seconds, and when its selection or version changes). Answers with
        everyone who is. Any role can be present: viewers watch too.
        """
        return await self._request("POST", "/v1/workflows/{wf_id}/presence", path={"wf_id": wf_id}, json=body, timeout=timeout)

    async def here(self, wf_id: str, *, timeout: float | None = None) -> m.Here:
        r"""Here (`GET /v1/workflows/{wf_id}/presence`)."""
        return await self._request("GET", "/v1/workflows/{wf_id}/presence", path={"wf_id": wf_id}, timeout=timeout)

    async def hold_runs(self, body: m.RunHoldIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.RunHoldOut:
        r"""Hold Runs (`POST /v1/org/runs/holds`).

        Hold new runs (admins) without stopping the ones in flight: of the organisation, or of one workflow or
        deployment. Every server refuses them within 15 seconds (this one at once). Audited with its reason.
        """
        return await self._request("POST", "/v1/org/runs/holds", json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def hosts(self, *, timeout: float | None = None) -> m.GitHostsOut:
        r"""Hosts (`GET /v1/git/hosts`).

        The Git hosts a workflow can be connected to, and whether this organisation can use the server's GitHub App.
        """
        return await self._request("GET", "/v1/git/hosts", timeout=timeout)

    async def import_agent_spec(self, project_id: str, body: m.AgentSpecImport, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.AgentSpecImported:
        r"""Import Agent Spec (`POST /v1/projects/{project_id}/workflows/agent-spec`).

        A new workflow from an Open Agent Spec flow or agent.
        """
        return await self._request("POST", "/v1/projects/{project_id}/workflows/agent-spec", path={"project_id": project_id}, json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def import_examples(self, ds_id: str, body: m.ImportIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.DatasetDetail:
        r"""Import Examples (`POST /v1/datasets/{ds_id}/import`).

        The server may take up to 5 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/datasets/{ds_id}/import", path={"ds_id": ds_id}, json=body, keyed=True, idempotency_key=idempotency_key, hold=330, timeout=timeout)

    async def import_file(self, project_id: str, body: m.ImportFile, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.Imported:
        r"""Import File (`POST /v1/projects/{project_id}/workflows/import`).

        A new workflow from another builder's file (Langflow, Flowise, n8n or Open Agent Spec) or OpenAI Agents SDK
        code, with what changed. The schedules, webhooks and app triggers of an n8n or Flowise file are made with it,
        switched off.
        """
        return await self._request("POST", "/v1/projects/{project_id}/workflows/import", path={"project_id": project_id}, json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def import_pack(self, project_id: str, body: m.PackImportIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.PackImported:
        r"""Import Pack (`POST /v1/projects/{project_id}/packs/import`).

        A new workflow from a pack, with what it brings: its workspace files (a file the project has already is kept),
        dataset, evaluators, saved tests and schedules (switched off). Nothing runs. A pack with code needs
        `accept_code` (and the permission to change the project's code).

        The server may take up to 15 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/projects/{project_id}/packs/import", path={"project_id": project_id}, json=body, keyed=True, idempotency_key=idempotency_key, hold=900, timeout=timeout)

    async def import_project(self, body: m.ManifestImportIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.ManifestImportOut:
        r"""Import Project (`POST /v1/projects/import`).

        A new project made from a manifest (409 when its name is taken). Everything apply would create is created;
        what apply leaves (secrets' values, releases) is listed in `skipped`. When something fails, the new project is
        deleted again and the error says what.

        The server may take up to 15 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/projects/import", json=body, keyed=True, idempotency_key=idempotency_key, hold=900, timeout=timeout)

    async def inbox(self, *, status: Literal["pending", "decided", "expired", "withdrawn"] | None = None, workflow_id: str | None = None, batch_id: str | None = None, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.InterruptOut]:
        r"""Inbox (`GET /v1/inbox`).

        What waits for a person (or was decided, expired, or withdrawn because the conversation moved past it), of
        the projects the caller sees, with whether they may decide each: by their role in its project.
        """
        return await self._request("GET", "/v1/inbox", query={"status": status, "workflow_id": workflow_id, "batch_id": batch_id, "limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_inbox(self, *, status: Literal["pending", "decided", "expired", "withdrawn"] | None = None, workflow_id: str | None = None, batch_id: str | None = None, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.InterruptOut]:
        r"""Every item of `inbox`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/inbox", query={"status": status, "workflow_id": workflow_id, "batch_id": batch_id, "limit": limit}, timeout=timeout, envelope=False)

    async def inbox_notices(self, *, timeout: float | None = None) -> m.InboxNotices:
        r"""Inbox Notices (`GET /v1/inbox/notices`).

        Whether anybody is told when something waits for you: by the organisation, or because you asked.
        """
        return await self._request("GET", "/v1/inbox/notices", timeout=timeout)

    async def index_runs(self, project_id: str, *, timeout: float | None = None) -> dict[str, int]:
        r"""Index Runs (`POST /v1/projects/{project_id}/runs/search/index`).

        Index the project's runs that are not in the search index (from before it, or made with another embedding
        model), newest first, at most 2000 a call.

        The server may take up to 15 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/projects/{project_id}/runs/search/index", path={"project_id": project_id}, hold=900, timeout=timeout)

    async def inspect_approval_link(self, body: m.LinkIn, *, timeout: float | None = None) -> m.LinkOut:
        r"""Inspect Approval Link (`POST /v1/approval-links/inspect`).

        What a link is for, and whether it can decide by itself. Changes nothing (it is a POST so the token stays out
        of the address): opening a link never decides.
        """
        return await self._request("POST", "/v1/approval-links/inspect", json=body, timeout=timeout)

    async def inspect_mcp(self, body: m.McpInspectRequest, *, project_id: str, timeout: float | None = None) -> list[m.McpToolInfo]:
        r"""Inspect Mcp (`POST /v1/mcp/inspect`)."""
        return await self._request("POST", "/v1/mcp/inspect", query={"project_id": project_id}, json=body, timeout=timeout)

    async def inspect_pack(self, project_id: str, body: m.PackSource, *, timeout: float | None = None) -> m.PackPreview:
        r"""Inspect Pack (`POST /v1/projects/{project_id}/packs/inspect`).

        What a pack holds and needs, its code to review, and which of its files the project already has (those are
        kept); changes nothing.
        """
        return await self._request("POST", "/v1/projects/{project_id}/packs/inspect", path={"project_id": project_id}, json=body, timeout=timeout)

    async def ir_schema(self, *, timeout: float | None = None) -> dict[str, Any]:
        r"""Ir Schema (`GET /v1/ir-schema`).

        JSON Schema of the Graph IR (the web app generates its TypeScript types from it).
        """
        return await self._request("GET", "/v1/ir-schema", timeout=timeout)

    async def items(self, *, namespace: str, q: str | None = None, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.MemoryItem]:
        r"""Items (`GET /v1/memory/items`)."""
        return await self._request("GET", "/v1/memory/items", query={"namespace": namespace, "q": q, "limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_items(self, *, namespace: str, q: str | None = None, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.MemoryItem]:
        r"""Every item of `items`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/memory/items", query={"namespace": namespace, "q": q, "limit": limit}, timeout=timeout, envelope=False)

    async def leave(self, wf_id: str, session_id: str, *, timeout: float | None = None) -> None:
        r"""Leave (`DELETE /v1/workflows/{wf_id}/presence/{session_id}`).

        This tab closed.
        """
        return await self._request("DELETE", "/v1/workflows/{wf_id}/presence/{session_id}", path={"wf_id": wf_id, "session_id": session_id}, timeout=timeout)

    async def list_action_connections(self, project_id: str, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.ActionConnectionOut]:
        r"""List Action Connections (`GET /v1/projects/{project_id}/action-connections`).

        The project's action connections, by name (secrets are never returned: only which are set).
        """
        return await self._request("GET", "/v1/projects/{project_id}/action-connections", path={"project_id": project_id}, query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_action_connections(self, project_id: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.ActionConnectionOut]:
        r"""Every item of `list_action_connections`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/projects/{project_id}/action-connections", path={"project_id": project_id}, query={"limit": limit}, timeout=timeout, envelope=False)

    async def list_agent_frameworks(self, *, timeout: float | None = None) -> list[m.AgentFrameworkOut]:
        r"""List Agent Frameworks (`GET /v1/agent-frameworks`).

        Frameworks an Agent block can be designed for: generated in that framework's own code, and the agent
        platforms it can be exported to.
        """
        return await self._request("GET", "/v1/agent-frameworks", timeout=timeout)

    async def list_alerts(self, wf_id: str, *, state: Literal["open", "all"] | None = None, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.AlertOut]:
        r"""List Alerts (`GET /v1/workflows/{wf_id}/alerts`)."""
        return await self._request("GET", "/v1/workflows/{wf_id}/alerts", path={"wf_id": wf_id}, query={"state": state, "limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_alerts(self, wf_id: str, *, state: Literal["open", "all"] | None = None, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.AlertOut]:
        r"""Every item of `list_alerts`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/workflows/{wf_id}/alerts", path={"wf_id": wf_id}, query={"state": state, "limit": limit}, timeout=timeout, envelope=False)

    async def list_app_runs(self, app_id: str, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.AppRunOut]:
        r"""List App Runs (`GET /v1/apps/{app_id}/runs`).

        Your own runs of this app, newest first: nobody else's.
        """
        return await self._request("GET", "/v1/apps/{app_id}/runs", path={"app_id": app_id}, query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_app_runs(self, app_id: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.AppRunOut]:
        r"""Every item of `list_app_runs`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/apps/{app_id}/runs", path={"app_id": app_id}, query={"limit": limit}, timeout=timeout, envelope=False)

    async def list_app_summary_links(self, app_id: str, app_run_id: str, *, timeout: float | None = None) -> list[m.SummaryLinkOut]:
        r"""List App Summary Links (`GET /v1/apps/{app_id}/runs/{app_run_id}/summary-links`).

        The summary links of one of your runs of this app.
        """
        return await self._request("GET", "/v1/apps/{app_id}/runs/{app_run_id}/summary-links", path={"app_id": app_id, "app_run_id": app_run_id}, timeout=timeout)

    async def list_apps(self, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.AppCard]:
        r"""List Apps (`GET /v1/apps`).

        The apps shared with you: those of your organisation for everyone, and those of the projects you see.
        """
        return await self._request("GET", "/v1/apps", query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_apps(self, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.AppCard]:
        r"""Every item of `list_apps`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/apps", query={"limit": limit}, timeout=timeout, envelope=False)

    async def list_batch_rows(self, app_id: str, app_batch_id: str, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> m.BatchRowPage:
        r"""List Batch Rows (`GET /v1/apps/{app_id}/batches/{app_batch_id}/rows`).

        The rows of one of your bulk runs, in the file's order: each one's state, input and result. Open a row's run
        with `GET /v1/apps/{app_id}/runs/{run_id}`.
        """
        return await self._request("GET", "/v1/apps/{app_id}/batches/{app_batch_id}/rows", path={"app_id": app_id, "app_batch_id": app_batch_id}, query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_batch_rows(self, app_id: str, app_batch_id: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.BatchRowOut]:
        r"""Every item of `list_batch_rows`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/apps/{app_id}/batches/{app_batch_id}/rows", path={"app_id": app_id, "app_batch_id": app_batch_id}, query={"limit": limit}, timeout=timeout, envelope=True)

    async def list_batches(self, app_id: str, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> m.BatchPage:
        r"""List Batches (`GET /v1/apps/{app_id}/batches`).

        Your bulk runs of this app, newest first: nobody else's.
        """
        return await self._request("GET", "/v1/apps/{app_id}/batches", path={"app_id": app_id}, query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_batches(self, app_id: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.BatchOut]:
        r"""Every item of `list_batches`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/apps/{app_id}/batches", path={"app_id": app_id}, query={"limit": limit}, timeout=timeout, envelope=True)

    async def list_bridges(self, wf_id: str, *, version: str | None = None, timeout: float | None = None) -> m.BridgesOut:
        r"""List Bridges (`GET /v1/workflows/{wf_id}/bridges`).

        The other frameworks a whole workflow can be exported to through Agent Spec, and what does not carry over.
        """
        return await self._request("GET", "/v1/workflows/{wf_id}/bridges", path={"wf_id": wf_id}, query={"version": version}, timeout=timeout)

    async def list_chunks(self, kb_id: str, doc_id: str, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.ChunkOut]:
        r"""List Chunks (`GET /v1/knowledge/{kb_id}/documents/{doc_id}/chunks`).

        How the document was split (200 chunks at a time).
        """
        return await self._request("GET", "/v1/knowledge/{kb_id}/documents/{doc_id}/chunks", path={"kb_id": kb_id, "doc_id": doc_id}, query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_chunks(self, kb_id: str, doc_id: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.ChunkOut]:
        r"""Every item of `list_chunks`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/knowledge/{kb_id}/documents/{doc_id}/chunks", path={"kb_id": kb_id, "doc_id": doc_id}, query={"limit": limit}, timeout=timeout, envelope=False)

    async def list_clients(self, *, timeout: float | None = None) -> m.ClientsOut:
        r"""List Clients (`GET /v1/connections/clients`).

        The client credentials this organisation uses to sign in to app connectors' servers (admins).
        """
        return await self._request("GET", "/v1/connections/clients", timeout=timeout)

    async def list_connections(self, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.ConnectionOut]:
        r"""List Connections (`GET /v1/connections`).

        Your connections and the organisation's service connections (admins also see everyone's).
        """
        return await self._request("GET", "/v1/connections", query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_connections(self, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.ConnectionOut]:
        r"""Every item of `list_connections`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/connections", query={"limit": limit}, timeout=timeout, envelope=False)

    async def list_connectors(self, *, timeout: float | None = None) -> m.ConnectorCatalogueOut:
        r"""List Connectors (`GET /v1/connectors`).

        The business connectors this server ships, with this organisation's set-up and your connection to each.
        """
        return await self._request("GET", "/v1/connectors", timeout=timeout)

    async def list_copilot_threads(self, wf_id: str, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.CopilotThreadOut]:
        r"""List Threads (`GET /v1/workflows/{wf_id}/copilot/threads`).

        The person's Copilot conversations about this workflow, newest first.
        """
        return await self._request("GET", "/v1/workflows/{wf_id}/copilot/threads", path={"wf_id": wf_id}, query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_copilot_threads(self, wf_id: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.CopilotThreadOut]:
        r"""Every item of `list_copilot_threads`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/workflows/{wf_id}/copilot/threads", path={"wf_id": wf_id}, query={"limit": limit}, timeout=timeout, envelope=False)

    async def list_dataset_versions(self, ds_id: str, *, limit: int | None = None, cursor: str | None = None, before: int | None = None, timeout: float | None = None) -> list[m.DatasetVersionOut]:
        r"""List Dataset Versions (`GET /v1/datasets/{ds_id}/versions`).

        The dataset's versions, newest first, a page at a time (the next page's cursor: `X-Next-Cursor`, `Link`).
        """
        return await self._request("GET", "/v1/datasets/{ds_id}/versions", path={"ds_id": ds_id}, query={"limit": limit, "cursor": cursor, "before": before}, timeout=timeout)

    def iter_list_dataset_versions(self, ds_id: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.DatasetVersionOut]:
        r"""Every item of `list_dataset_versions`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/datasets/{ds_id}/versions", path={"ds_id": ds_id}, query={"limit": limit}, timeout=timeout, envelope=False)

    async def list_datasets(self, wf_id: str, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.DatasetOut]:
        r"""List Datasets (`GET /v1/workflows/{wf_id}/datasets`).

        The workflow's datasets; a page at a time with `limit` and `cursor` (`X-Next-Cursor`, `Link`).
        """
        return await self._request("GET", "/v1/workflows/{wf_id}/datasets", path={"wf_id": wf_id}, query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_datasets(self, wf_id: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.DatasetOut]:
        r"""Every item of `list_datasets`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/workflows/{wf_id}/datasets", path={"wf_id": wf_id}, query={"limit": limit}, timeout=timeout, envelope=False)

    async def list_deliveries(self, hook_id: str, *, status: str | None = None, before: str | None = None, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.WebhookDeliveryOut]:
        r"""List Deliveries (`GET /v1/org/webhooks/{hook_id}/deliveries`).

        The webhook's deliveries, newest first (kept 30 days), a page at a time (the next page's cursor:
        `X-Next-Cursor`, `Link`).
        """
        return await self._request("GET", "/v1/org/webhooks/{hook_id}/deliveries", path={"hook_id": hook_id}, query={"status": status, "before": before, "limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_deliveries(self, hook_id: str, *, status: str | None = None, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.WebhookDeliveryOut]:
        r"""Every item of `list_deliveries`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/org/webhooks/{hook_id}/deliveries", path={"hook_id": hook_id}, query={"status": status, "limit": limit}, timeout=timeout, envelope=False)

    async def list_deployment_keys(self, dep_id: str, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.DeploymentKeyOut]:
        r"""List Deployment Keys (`GET /v1/deployments/{dep_id}/keys`).

        The deployment's API keys, newest first, with revoked and expired ones (builders).
        """
        return await self._request("GET", "/v1/deployments/{dep_id}/keys", path={"dep_id": dep_id}, query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_deployment_keys(self, dep_id: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.DeploymentKeyOut]:
        r"""Every item of `list_deployment_keys`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/deployments/{dep_id}/keys", path={"dep_id": dep_id}, query={"limit": limit}, timeout=timeout, envelope=False)

    async def list_deployments(self, wf_id: str, *, timeout: float | None = None) -> list[m.DeploymentOut]:
        r"""List Deployments (`GET /v1/workflows/{wf_id}/deployments`)."""
        return await self._request("GET", "/v1/workflows/{wf_id}/deployments", path={"wf_id": wf_id}, timeout=timeout)

    async def list_digests(self, project_id: str, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.RunDigestOut]:
        r"""List Digests (`GET /v1/projects/{project_id}/run-digests`).

        The project's weekly run digests, newest first. One is made each Monday for the week before, when the
        project had runs in it.
        """
        return await self._request("GET", "/v1/projects/{project_id}/run-digests", path={"project_id": project_id}, query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_digests(self, project_id: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.RunDigestOut]:
        r"""Every item of `list_digests`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/projects/{project_id}/run-digests", path={"project_id": project_id}, query={"limit": limit}, timeout=timeout, envelope=False)

    async def list_documents(self, kb_id: str, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.DocumentOut]:
        r"""List Documents (`GET /v1/knowledge/{kb_id}/documents`)."""
        return await self._request("GET", "/v1/knowledge/{kb_id}/documents", path={"kb_id": kb_id}, query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_documents(self, kb_id: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.DocumentOut]:
        r"""Every item of `list_documents`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/knowledge/{kb_id}/documents", path={"kb_id": kb_id}, query={"limit": limit}, timeout=timeout, envelope=False)

    async def list_draft_triggers(self, *, timeout: float | None = None) -> list[m.DraftTriggerOut]:
        r"""List Draft Triggers (`GET /v1/org/draft-triggers`).

        The organisation's triggers that run a draft instead of what an environment serves, past release gates,
        approvals and environment policies, in the projects you see. `PATCH /triggers/{id}` with `environment` binds one.
        """
        return await self._request("GET", "/v1/org/draft-triggers", timeout=timeout)

    async def list_evaluators(self, wf_id: str, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.EvaluatorOut]:
        r"""List Evaluators (`GET /v1/workflows/{wf_id}/evaluators`)."""
        return await self._request("GET", "/v1/workflows/{wf_id}/evaluators", path={"wf_id": wf_id}, query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_evaluators(self, wf_id: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.EvaluatorOut]:
        r"""Every item of `list_evaluators`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/workflows/{wf_id}/evaluators", path={"wf_id": wf_id}, query={"limit": limit}, timeout=timeout, envelope=False)

    async def list_experiments(self, wf_id: str, *, limit: int | None = None, cursor: str | None = None, before: str | None = None, timeout: float | None = None) -> list[m.ExperimentOut]:
        r"""List Experiments (`GET /v1/workflows/{wf_id}/experiments`).

        The workflow's experiments, newest first, a page at a time (the next page's cursor: `X-Next-Cursor`,
        `Link`).
        """
        return await self._request("GET", "/v1/workflows/{wf_id}/experiments", path={"wf_id": wf_id}, query={"limit": limit, "cursor": cursor, "before": before}, timeout=timeout)

    def iter_list_experiments(self, wf_id: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.ExperimentOut]:
        r"""Every item of `list_experiments`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/workflows/{wf_id}/experiments", path={"wf_id": wf_id}, query={"limit": limit}, timeout=timeout, envelope=False)

    async def list_files(self, project_id: str, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.WorkspaceFileOut]:
        r"""List Files (`GET /v1/projects/{project_id}/files`)."""
        return await self._request("GET", "/v1/projects/{project_id}/files", path={"project_id": project_id}, query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_files(self, project_id: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.WorkspaceFileOut]:
        r"""Every item of `list_files`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/projects/{project_id}/files", path={"project_id": project_id}, query={"limit": limit}, timeout=timeout, envelope=False)

    async def list_gallery(self, *, timeout: float | None = None) -> m.GalleryOut:
        r"""List Gallery (`GET /v1/gallery`).

        The organisation's own packs, then the ones that come with the server or, when it names a public gallery, that
        one's: a public gallery that cannot be read just now leaves the organisation's list as it is and says why.
        """
        return await self._request("GET", "/v1/gallery", timeout=timeout)

    async def list_gates(self, wf_id: str, *, timeout: float | None = None) -> list[m.GateOut]:
        r"""List Gates (`GET /v1/workflows/{wf_id}/gates`)."""
        return await self._request("GET", "/v1/workflows/{wf_id}/gates", path={"wf_id": wf_id}, timeout=timeout)

    async def list_groups(self, *, filter: str | None = None, startindex: int | None = None, count: int | None = None, excludedattributes: str | None = None, timeout: float | None = None) -> Any:
        r"""List Groups (`GET /scim/v2/Groups`)."""
        return await self._request("GET", "/scim/v2/Groups", query={"filter": filter, "startIndex": startindex, "count": count, "excludedAttributes": excludedattributes}, timeout=timeout)

    async def list_guard_connections(self, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.GuardConnectionOut]:
        r"""List Guard Connections (`GET /v1/org/guard-connections`).

        The organisation's guard connections, by name (keys are never returned: only which are set).
        """
        return await self._request("GET", "/v1/org/guard-connections", query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_guard_connections(self, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.GuardConnectionOut]:
        r"""Every item of `list_guard_connections`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/org/guard-connections", query={"limit": limit}, timeout=timeout, envelope=False)

    async def list_guide(self, *, timeout: float | None = None) -> list[m.GuidePageRef]:
        r"""List Guide (`GET /v1/guide`).

        The guide's pages, the introduction first.
        """
        return await self._request("GET", "/v1/guide", timeout=timeout)

    async def list_incidents(self, *, status: Literal["draft", "open", "closed", "dismissed"] | None = None, deployment_id: str | None = None, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> m.IncidentPage:
        r"""List Incidents (`GET /v1/org/incidents`).

        The register, newest first; filtered by status or deployment.
        """
        return await self._request("GET", "/v1/org/incidents", query={"status": status, "deployment_id": deployment_id, "limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_incidents(self, *, status: Literal["draft", "open", "closed", "dismissed"] | None = None, deployment_id: str | None = None, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.IncidentOut]:
        r"""Every item of `list_incidents`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/org/incidents", query={"status": status, "deployment_id": deployment_id, "limit": limit}, timeout=timeout, envelope=True)

    async def list_items(self, aq_id: str, *, status: Literal["pending", "done", "all"] | None = None, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.ItemOut]:
        r"""List Items (`GET /v1/annotation-queues/{aq_id}/items`).

        Oldest first, so reviewers work through the queue in order.
        """
        return await self._request("GET", "/v1/annotation-queues/{aq_id}/items", path={"aq_id": aq_id}, query={"status": status, "limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_items(self, aq_id: str, *, status: Literal["pending", "done", "all"] | None = None, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.ItemOut]:
        r"""Every item of `list_items`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/annotation-queues/{aq_id}/items", path={"aq_id": aq_id}, query={"status": status, "limit": limit}, timeout=timeout, envelope=False)

    async def list_knowledge_bases(self, project_id: str, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.KnowledgeBaseOut]:
        r"""List Knowledge Bases (`GET /v1/projects/{project_id}/knowledge`)."""
        return await self._request("GET", "/v1/projects/{project_id}/knowledge", path={"project_id": project_id}, query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_knowledge_bases(self, project_id: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.KnowledgeBaseOut]:
        r"""Every item of `list_knowledge_bases`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/projects/{project_id}/knowledge", path={"project_id": project_id}, query={"limit": limit}, timeout=timeout, envelope=False)

    async def list_knowledge_sources(self, kb_id: str, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.SourceOut]:
        r"""List Knowledge Sources (`GET /v1/knowledge/{kb_id}/sources`).

        The folders and buckets the knowledge base keeps in step with.
        """
        return await self._request("GET", "/v1/knowledge/{kb_id}/sources", path={"kb_id": kb_id}, query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_knowledge_sources(self, kb_id: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.SourceOut]:
        r"""Every item of `list_knowledge_sources`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/knowledge/{kb_id}/sources", path={"kb_id": kb_id}, query={"limit": limit}, timeout=timeout, envelope=False)

    async def list_legal_holds(self, *, released: bool | None = None, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> m.LegalHoldPage:
        r"""List Legal Holds (`GET /v1/org/legal-holds`).

        The organisation's legal holds in force (with `released`, those released before too), newest first.
        """
        return await self._request("GET", "/v1/org/legal-holds", query={"released": released, "limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_legal_holds(self, *, released: bool | None = None, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.LegalHoldOut]:
        r"""Every item of `list_legal_holds`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/org/legal-holds", query={"released": released, "limit": limit}, timeout=timeout, envelope=True)

    async def list_library_versions(self, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> m.LibraryPage:
        r"""List Library Versions (`GET /v1/org/library`).

        The organisation library's versions, newest first, with the blocks, tools and scripts each one offers.
        """
        return await self._request("GET", "/v1/org/library", query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_library_versions(self, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.LibraryVersionOut]:
        r"""Every item of `list_library_versions`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/org/library", query={"limit": limit}, timeout=timeout, envelope=True)

    async def list_members(self, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.MemberOut]:
        r"""List Members (`GET /v1/org/members`).

        The organisation's members; a page at a time with `limit` and `cursor` (`X-Next-Cursor`, `Link`).
        """
        return await self._request("GET", "/v1/org/members", query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_members(self, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.MemberOut]:
        r"""Every item of `list_members`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/org/members", query={"limit": limit}, timeout=timeout, envelope=False)

    async def list_online(self, dep_id: str, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.OnlineOut]:
        r"""List Online (`GET /v1/deployments/{dep_id}/online-evaluators`)."""
        return await self._request("GET", "/v1/deployments/{dep_id}/online-evaluators", path={"dep_id": dep_id}, query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_online(self, dep_id: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.OnlineOut]:
        r"""Every item of `list_online`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/deployments/{dep_id}/online-evaluators", path={"dep_id": dep_id}, query={"limit": limit}, timeout=timeout, envelope=False)

    async def list_org_exports(self, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.ExportOut]:
        r"""List Org Exports (`GET /v1/org/export`).

        The organisation's exports, newest first.
        """
        return await self._request("GET", "/v1/org/export", query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_org_exports(self, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.ExportOut]:
        r"""Every item of `list_org_exports`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/org/export", query={"limit": limit}, timeout=timeout, envelope=False)

    async def list_org_guards(self, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.OrgGuardOut]:
        r"""List Org Guards (`GET /v1/org/guards`).

        The organisation's guards: checked on every run they cover, whatever the workflow says.
        """
        return await self._request("GET", "/v1/org/guards", query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_org_guards(self, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.OrgGuardOut]:
        r"""Every item of `list_org_guards`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/org/guards", query={"limit": limit}, timeout=timeout, envelope=False)

    async def list_org_models(self, *, timeout: float | None = None) -> m.OrgModelsOut:
        r"""List Org Models (`GET /v1/org/models`).

        Every model the organisation can use: the catalogue's, as the organisation changed them, and its own; with
        prices, dates, regions, and whether each is approved or blocked.
        """
        return await self._request("GET", "/v1/org/models", timeout=timeout)

    async def list_permissions(self, *, timeout: float | None = None) -> list[m.PermissionOut]:
        r"""List Permissions (`GET /v1/org/permissions`).

        Every permission a role may have, weakest level first.
        """
        return await self._request("GET", "/v1/org/permissions", timeout=timeout)

    async def list_policies(self, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.PolicyOut]:
        r"""List Policies (`GET /v1/org/policies`).

        The organisation's workflow policies, checked by the validator and when publishing.
        """
        return await self._request("GET", "/v1/org/policies", query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_policies(self, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.PolicyOut]:
        r"""Every item of `list_policies`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/org/policies", query={"limit": limit}, timeout=timeout, envelope=False)

    async def list_project_batches(self, project_id: str, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> m.BatchPage:
        r"""List Project Batches (`GET /v1/projects/{project_id}/batches`).

        Every bulk run of the project's apps, newest first: who started it, how far it is, why it waits.
        """
        return await self._request("GET", "/v1/projects/{project_id}/batches", path={"project_id": project_id}, query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_project_batches(self, project_id: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.BatchOut]:
        r"""Every item of `list_project_batches`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/projects/{project_id}/batches", path={"project_id": project_id}, query={"limit": limit}, timeout=timeout, envelope=True)

    async def list_project_members(self, project_id: str, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.ProjectMemberOut]:
        r"""List Project Members (`GET /v1/projects/{project_id}/members`).

        The people and SCIM groups bound to the project, with their role there. Organisation admins are admins of every
        project without being listed.
        """
        return await self._request("GET", "/v1/projects/{project_id}/members", path={"project_id": project_id}, query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_project_members(self, project_id: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.ProjectMemberOut]:
        r"""Every item of `list_project_members`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/projects/{project_id}/members", path={"project_id": project_id}, query={"limit": limit}, timeout=timeout, envelope=False)

    async def list_projects(self, *, workspace_id: str | None = None, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.ProjectOut]:
        r"""List Projects (`GET /v1/projects`).

        The projects you see (all of the organisation's, unless its projects are private), with your role in each; a
        page at a time with `limit` and `cursor` (`X-Next-Cursor`, `Link`).
        """
        return await self._request("GET", "/v1/projects", query={"workspace_id": workspace_id, "limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_projects(self, *, workspace_id: str | None = None, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.ProjectOut]:
        r"""Every item of `list_projects`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/projects", query={"workspace_id": workspace_id, "limit": limit}, timeout=timeout, envelope=False)

    async def list_prompt_versions(self, project_id: str, prompt_name: str, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> m.PromptVersionPage:
        r"""List Prompt Versions (`GET /v1/projects/{project_id}/prompts/{prompt_name}/versions`).

        A prompt's versions, newest first, with their text.
        """
        return await self._request("GET", "/v1/projects/{project_id}/prompts/{prompt_name}/versions", path={"project_id": project_id, "prompt_name": prompt_name}, query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_prompt_versions(self, project_id: str, prompt_name: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.PromptVersionOut]:
        r"""Every item of `list_prompt_versions`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/projects/{project_id}/prompts/{prompt_name}/versions", path={"project_id": project_id, "prompt_name": prompt_name}, query={"limit": limit}, timeout=timeout, envelope=True)

    async def list_prompts(self, project_id: str, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> m.PromptPage:
        r"""List Prompts (`GET /v1/projects/{project_id}/prompts`).

        The project's saved prompts, by name.
        """
        return await self._request("GET", "/v1/projects/{project_id}/prompts", path={"project_id": project_id}, query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_prompts(self, project_id: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.PromptOut]:
        r"""Every item of `list_prompts`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/projects/{project_id}/prompts", path={"project_id": project_id}, query={"limit": limit}, timeout=timeout, envelope=True)

    async def list_queues(self, wf_id: str, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.QueueOut]:
        r"""List Queues (`GET /v1/workflows/{wf_id}/annotation-queues`)."""
        return await self._request("GET", "/v1/workflows/{wf_id}/annotation-queues", path={"wf_id": wf_id}, query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_queues(self, wf_id: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.QueueOut]:
        r"""Every item of `list_queues`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/workflows/{wf_id}/annotation-queues", path={"wf_id": wf_id}, query={"limit": limit}, timeout=timeout, envelope=False)

    async def list_recipes(self, *, timeout: float | None = None) -> list[m.RecipeOut]:
        r"""List Recipes (`GET /v1/recipes`).

        The outcome wizards: what each one does, its plain questions and what applying it makes.
        """
        return await self._request("GET", "/v1/recipes", timeout=timeout)

    async def list_red_team_schedules(self, wf_id: str, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.ScheduleOut]:
        r"""List Red Team Schedules (`GET /v1/workflows/{wf_id}/red-team/schedules`)."""
        return await self._request("GET", "/v1/workflows/{wf_id}/red-team/schedules", path={"wf_id": wf_id}, query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_red_team_schedules(self, wf_id: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.ScheduleOut]:
        r"""Every item of `list_red_team_schedules`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/workflows/{wf_id}/red-team/schedules", path={"wf_id": wf_id}, query={"limit": limit}, timeout=timeout, envelope=False)

    async def list_release_requests(self, *, status: Literal["pending", "approved", "rejected", "withdrawn", "expired"] | None = None, workflow_id: str | None = None, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.ReleaseRequestOut]:
        r"""List Release Requests (`GET /v1/release-requests`).

        Release requests in the projects the caller sees, newest first; each says whether the caller may approve it.
        The Inbox shows the pending ones. A page at a time with `limit` and `cursor` (`X-Next-Cursor`, `Link`).
        """
        return await self._request("GET", "/v1/release-requests", query={"status": status, "workflow_id": workflow_id, "limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_release_requests(self, *, status: Literal["pending", "approved", "rejected", "withdrawn", "expired"] | None = None, workflow_id: str | None = None, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.ReleaseRequestOut]:
        r"""Every item of `list_release_requests`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/release-requests", query={"status": status, "workflow_id": workflow_id, "limit": limit}, timeout=timeout, envelope=False)

    async def list_releases(self, dep_id: str, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.DeploymentReleaseOut]:
        r"""List Releases (`GET /v1/deployments/{dep_id}/releases`).

        The deployment's releases (publish, promote, rollback), newest first; a page at a time with `limit` and
        `cursor` (`X-Next-Cursor`, `Link`).
        """
        return await self._request("GET", "/v1/deployments/{dep_id}/releases", path={"dep_id": dep_id}, query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_releases(self, dep_id: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.DeploymentReleaseOut]:
        r"""Every item of `list_releases`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/deployments/{dep_id}/releases", path={"dep_id": dep_id}, query={"limit": limit}, timeout=timeout, envelope=False)

    async def list_roles(self, *, timeout: float | None = None) -> list[m.RoleOut]:
        r"""List Roles (`GET /v1/org/roles`).

        The roles a member or project binding may have: the five built-in ones, the ready-made auditor and
        publisher, then the organisation's own.
        """
        return await self._request("GET", "/v1/org/roles", timeout=timeout)

    async def list_rollouts(self, dep_id: str, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> m.RolloutPage:
        r"""List Rollouts (`GET /v1/deployments/{dep_id}/rollouts`).

        The deployment's rollouts, newest first (without comparisons), a page at a time.
        """
        return await self._request("GET", "/v1/deployments/{dep_id}/rollouts", path={"dep_id": dep_id}, query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_rollouts(self, dep_id: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.RolloutOut]:
        r"""Every item of `list_rollouts`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/deployments/{dep_id}/rollouts", path={"dep_id": dep_id}, query={"limit": limit}, timeout=timeout, envelope=True)

    async def list_rules(self, *, timeout: float | None = None) -> list[m.ReleaseRule]:
        r"""List Rules (`GET /v1/org/environment-rules`).

        The organisation's environment rules (an environment without one takes releases as before).
        """
        return await self._request("GET", "/v1/org/environment-rules", timeout=timeout)

    async def list_secrets(self, project_id: str, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.SecretOut]:
        r"""List Secrets (`GET /v1/projects/{project_id}/secrets`)."""
        return await self._request("GET", "/v1/projects/{project_id}/secrets", path={"project_id": project_id}, query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_secrets(self, project_id: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.SecretOut]:
        r"""Every item of `list_secrets`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/projects/{project_id}/secrets", path={"project_id": project_id}, query={"limit": limit}, timeout=timeout, envelope=False)

    async def list_service_account_tokens(self, sa_id: str, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.ServiceAccountTokenOut]:
        r"""List Service Account Tokens (`GET /v1/org/service-accounts/{sa_id}/tokens`).

        The account's tokens, newest first: revoked, expired and exchanged ones too.
        """
        return await self._request("GET", "/v1/org/service-accounts/{sa_id}/tokens", path={"sa_id": sa_id}, query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_service_account_tokens(self, sa_id: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.ServiceAccountTokenOut]:
        r"""Every item of `list_service_account_tokens`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/org/service-accounts/{sa_id}/tokens", path={"sa_id": sa_id}, query={"limit": limit}, timeout=timeout, envelope=False)

    async def list_service_accounts(self, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.ServiceAccountOut]:
        r"""List Service Accounts (`GET /v1/org/service-accounts`).

        The organisation's service accounts, by name (admins).
        """
        return await self._request("GET", "/v1/org/service-accounts", query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_service_accounts(self, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.ServiceAccountOut]:
        r"""Every item of `list_service_accounts`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/org/service-accounts", query={"limit": limit}, timeout=timeout, envelope=False)

    async def list_service_connections(self, connector_id: str, *, timeout: float | None = None) -> list[m.ServiceConnectionOut]:
        r"""List Service Connections (`GET /v1/org/connectors/{connector_id}/connections`).

        The organisation's service connections to an app (admins): which projects and environment each is for, and the
        workflows and app triggers that use each now. The default one comes first.
        """
        return await self._request("GET", "/v1/org/connectors/{connector_id}/connections", path={"connector_id": connector_id}, timeout=timeout)

    async def list_summary_links(self, run_id: str, *, timeout: float | None = None) -> list[m.SummaryLinkOut]:
        r"""List Summary Links (`GET /v1/runs/{run_id}/summary-links`).

        The run's summary links, newest first (their tokens are not kept, so not shown).
        """
        return await self._request("GET", "/v1/runs/{run_id}/summary-links", path={"run_id": run_id}, timeout=timeout)

    async def list_table_rows(self, project_id: str, table_id: str, *, limit: int | None = None, offset: int | None = None, timeout: float | None = None) -> m.RowsOut:
        r"""List Table Rows (`GET /v1/projects/{project_id}/tables/{table_id}/rows`).

        A page of the table's rows, newest first.
        """
        return await self._request("GET", "/v1/projects/{project_id}/tables/{table_id}/rows", path={"project_id": project_id, "table_id": table_id}, query={"limit": limit, "offset": offset}, timeout=timeout)

    async def list_tables(self, project_id: str, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.TableOut]:
        r"""List Tables (`GET /v1/projects/{project_id}/tables`).

        The project's tables, by name, with how many rows each has.
        """
        return await self._request("GET", "/v1/projects/{project_id}/tables", path={"project_id": project_id}, query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_tables(self, project_id: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.TableOut]:
        r"""Every item of `list_tables`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/projects/{project_id}/tables", path={"project_id": project_id}, query={"limit": limit}, timeout=timeout, envelope=False)

    async def list_test_cases(self, wf_id: str, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.TestCaseOut]:
        r"""List Test Cases (`GET /v1/workflows/{wf_id}/test-cases`).

        The workflow's test cases; a page at a time with `limit` and `cursor` (`X-Next-Cursor`, `Link`).
        """
        return await self._request("GET", "/v1/workflows/{wf_id}/test-cases", path={"wf_id": wf_id}, query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_test_cases(self, wf_id: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.TestCaseOut]:
        r"""Every item of `list_test_cases`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/workflows/{wf_id}/test-cases", path={"wf_id": wf_id}, query={"limit": limit}, timeout=timeout, envelope=False)

    async def list_threads(self, *, workflow_id: str | None = None, project_id: str | None = None, status: str | None = None, since: str | None = None, until: str | None = None, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> m.ThreadPage:
        r"""List Threads (`GET /v1/threads`).

        Conversations (threads) newest first, each with its workflow's name and a summary of its runs: of the projects
        the caller sees. Read from the database's read-only copy when there is one (AGENTCANVAS_DATABASE_READ_URL).
        """
        return await self._request("GET", "/v1/threads", query={"workflow_id": workflow_id, "project_id": project_id, "status": status, "since": since, "until": until, "limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_threads(self, *, workflow_id: str | None = None, project_id: str | None = None, status: str | None = None, since: str | None = None, until: str | None = None, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.ThreadOut]:
        r"""Every item of `list_threads`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/threads", query={"workflow_id": workflow_id, "project_id": project_id, "status": status, "since": since, "until": until, "limit": limit}, timeout=timeout, envelope=True)

    async def list_triggers(self, wf_id: str, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.TriggerOut]:
        r"""List Triggers (`GET /v1/workflows/{wf_id}/triggers`)."""
        return await self._request("GET", "/v1/workflows/{wf_id}/triggers", path={"wf_id": wf_id}, query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_triggers(self, wf_id: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.TriggerOut]:
        r"""Every item of `list_triggers`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/workflows/{wf_id}/triggers", path={"wf_id": wf_id}, query={"limit": limit}, timeout=timeout, envelope=False)

    async def list_unanswered(self, kb_id: str, *, days: int | None = None, limit: int | None = None, timeout: float | None = None) -> list[m.Unanswered]:
        r"""List Unanswered (`GET /v1/knowledge/{kb_id}/unanswered`).

        The questions runs searched this knowledge base for and found nothing (no passage above the step's minimum
        score), the most asked first: what to add. Test runs are left out.
        """
        return await self._request("GET", "/v1/knowledge/{kb_id}/unanswered", path={"kb_id": kb_id}, query={"days": days, "limit": limit}, timeout=timeout)

    async def list_users(self, *, filter: str | None = None, startindex: int | None = None, count: int | None = None, timeout: float | None = None) -> Any:
        r"""List Users (`GET /scim/v2/Users`)."""
        return await self._request("GET", "/scim/v2/Users", query={"filter": filter, "startIndex": startindex, "count": count}, timeout=timeout)

    async def list_variables(self, project_id: str, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.VariableOut]:
        r"""List Variables (`GET /v1/projects/{project_id}/variables`).

        The project's variables: each value for every environment and each environment's own, by name.
        """
        return await self._request("GET", "/v1/projects/{project_id}/variables", path={"project_id": project_id}, query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_variables(self, project_id: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.VariableOut]:
        r"""Every item of `list_variables`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/projects/{project_id}/variables", path={"project_id": project_id}, query={"limit": limit}, timeout=timeout, envelope=False)

    async def list_versions(self, wf_id: str, *, limit: int | None = None, cursor: str | None = None, before: str | None = None, timeout: float | None = None) -> list[m.VersionOut]:
        r"""List Versions (`GET /v1/workflows/{wf_id}/versions`).

        The workflow's versions, newest first; a page at a time with `limit` and `cursor` (the next page's cursor:
        `X-Next-Cursor`, `Link`).
        """
        return await self._request("GET", "/v1/workflows/{wf_id}/versions", path={"wf_id": wf_id}, query={"limit": limit, "cursor": cursor, "before": before}, timeout=timeout)

    def iter_list_versions(self, wf_id: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.VersionOut]:
        r"""Every item of `list_versions`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/workflows/{wf_id}/versions", path={"wf_id": wf_id}, query={"limit": limit}, timeout=timeout, envelope=False)

    async def list_webhooks(self, *, timeout: float | None = None) -> list[m.WebhookOut]:
        r"""List Webhooks (`GET /v1/org/webhooks`).

        The organisation's event webhooks.
        """
        return await self._request("GET", "/v1/org/webhooks", timeout=timeout)

    async def list_workflow_files(self, project_id: str, wf_id: str, *, timeout: float | None = None) -> m.FilesOut:
        r"""List Workflow Files (`GET /v1/projects/{project_id}/workflow-files/{wf_id}`).

        One workflow's view of the workspace: its own folder (created on first use) and the shared code, without
        other workflows' folders.
        """
        return await self._request("GET", "/v1/projects/{project_id}/workflow-files/{wf_id}", path={"project_id": project_id, "wf_id": wf_id}, timeout=timeout)

    async def list_workflows(self, project_id: str, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> m.WorkflowPage:
        r"""List Workflows (`GET /v1/projects/{project_id}/workflows`)."""
        return await self._request("GET", "/v1/projects/{project_id}/workflows", path={"project_id": project_id}, query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_list_workflows(self, project_id: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.WorkflowSummary]:
        r"""Every item of `list_workflows`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/projects/{project_id}/workflows", path={"project_id": project_id}, query={"limit": limit}, timeout=timeout, envelope=True)

    async def list_workspaces(self, *, timeout: float | None = None) -> list[m.WorkspaceOut]:
        r"""List Workspaces (`GET /v1/workspaces`).

        The organisation's Matura workspaces, the default one first (Matura mode; empty otherwise). Workspaces are
        made and named in Matura; projects can be placed in one to group them.
        """
        return await self._request("GET", "/v1/workspaces", timeout=timeout)

    async def listen_trigger(self, trigger_id: str, body: m.ListenIn, *, timeout: float | None = None) -> m.TriggerOut:
        r"""Listen Trigger (`POST /v1/triggers/{trigger_id}/listen`).

        Keep the webhook's next delivery, or the next e-mail, (for ten minutes) as a sample instead of running it, or
        stop listening.
        """
        return await self._request("POST", "/v1/triggers/{trigger_id}/listen", path={"trigger_id": trigger_id}, json=body, timeout=timeout)

    async def livez(self, *, timeout: float | None = None) -> dict[str, str]:
        r"""Livez (`GET /livez`).

        Liveness probe answered on the event loop itself, with no dependency: `/healthz` is a plain function,
        answered from the thread pool, so it cannot tell a blocked event loop from a full thread pool.
        """
        return await self._request("GET", "/livez", timeout=timeout)

    async def make_workflow(self, project_id: str, body: m.WorkflowIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.WorkflowOut:
        r"""Make Workflow (`POST /v1/projects/{project_id}/playground/workflow`).

        A workflow with one agent step that has the playground's instructions, model and tools.
        """
        return await self._request("POST", "/v1/projects/{project_id}/playground/workflow", path={"project_id": project_id}, json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def mcp_connectors(self, *, timeout: float | None = None) -> list[m.McpConnector]:
        r"""Mcp Connectors (`GET /v1/mcp-connectors`).

        The one-click connector gallery: curated MCP servers with their settings and the secrets they need.
        """
        return await self._request("GET", "/v1/mcp-connectors", timeout=timeout)

    async def mcp_endpoint(self, dep_id: str, *, timeout: float | None = None) -> Any:
        r"""Mcp Endpoint (`POST /v1/deployments/{dep_id}/mcp`).

        The deployment as a remote MCP server (Streamable HTTP; every response is a single JSON message).

        The server may take up to 5 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/deployments/{dep_id}/mcp", path={"dep_id": dep_id}, hold=330, timeout=timeout)

    async def mcp_no_stream(self, dep_id: str, *, timeout: float | None = None) -> Any:
        r"""Mcp No Stream (`GET /v1/deployments/{dep_id}/mcp`).

        No server-initiated stream: every answer comes back on its POST.
        """
        return await self._request("GET", "/v1/deployments/{dep_id}/mcp", path={"dep_id": dep_id}, timeout=timeout)

    async def mcp_server_card(self, dep_id: str, *, timeout: float | None = None) -> Any:
        r"""Mcp Server Card (`GET /v1/deployments/{dep_id}/mcp/server-card`).

        The deployment's MCP Server Card, at the place the MCP Server Card extension reserves for it
        (`<streamable-http-url>/server-card`). Public, like the A2A card: discovery happens before authentication.
        """
        return await self._request("GET", "/v1/deployments/{dep_id}/mcp/server-card", path={"dep_id": dep_id}, timeout=timeout)

    async def me(self, *, timeout: float | None = None) -> m.MeOut:
        r"""Me (`GET /v1/me`).

        The signed-in user, the organisation this request acts in and their role there.
        """
        return await self._request("GET", "/v1/me", timeout=timeout)

    async def model_providers(self, *, timeout: float | None = None) -> list[m.ProviderInfo]:
        r"""Model Providers (`GET /v1/model-providers`).

        Model providers: the `provider:` prefixes a chat model can use, where each one's key comes from, and whether
        this server has its integration installed.
        """
        return await self._request("GET", "/v1/model-providers", timeout=timeout)

    async def model_reach(self, project_id: str, *, timeout: float | None = None) -> m.ModelReach:
        r"""Model Reach (`GET /v1/projects/{project_id}/setup/reach`).

        What a change of the project's model reaches: how many drafts follow it, and the live deployments with blocks
        that did, with the model each version kept (`current` false: publish the workflow again to use the project's
        model as it is now).
        """
        return await self._request("GET", "/v1/projects/{project_id}/setup/reach", path={"project_id": project_id}, timeout=timeout)

    async def models(self, *, timeout: float | None = None) -> list[m.ModelInfo]:
        r"""Models (`GET /v1/models`)."""
        return await self._request("GET", "/v1/models", timeout=timeout)

    async def move_file(self, project_id: str, body: m.FileMove, *, timeout: float | None = None) -> m.WorkspaceFileOut:
        r"""Move File (`POST /v1/projects/{project_id}/files-move`).

        Rename or move a file. Blocks and workflows that name it by its old import path stop finding it.
        """
        return await self._request("POST", "/v1/projects/{project_id}/files-move", path={"project_id": project_id}, json=body, timeout=timeout)

    async def my_invitations(self, *, timeout: float | None = None) -> list[m.InvitationOut]:
        r"""My Invitations (`GET /v1/me/invitations`).

        Organisations that invited you while you belong to another one; joining needs your acceptance.
        """
        return await self._request("GET", "/v1/me/invitations", timeout=timeout)

    async def my_sessions(self, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.SessionOut]:
        r"""My Sessions (`GET /v1/me/sessions`).

        Your web sessions (cookie sessions): where and when you signed in and last used each, newest first, with
        those that ended in the last 30 days. Empty when the web app keeps its tokens itself (token sessions).
        """
        return await self._request("GET", "/v1/me/sessions", query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_my_sessions(self, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.SessionOut]:
        r"""Every item of `my_sessions`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/me/sessions", query={"limit": limit}, timeout=timeout, envelope=False)

    async def my_tokens(self, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.TokenOut]:
        r"""My Tokens (`GET /v1/me/tokens`).

        Your API tokens in this organisation, newest first (revoked ones too, marked); a page at a time with `limit`
        and `cursor` (`X-Next-Cursor`, `Link`).
        """
        return await self._request("GET", "/v1/me/tokens", query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_my_tokens(self, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.TokenOut]:
        r"""Every item of `my_tokens`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/me/tokens", query={"limit": limit}, timeout=timeout, envelope=False)

    async def namespaces(self, *, prefix: str | None = None, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.NamespaceOut]:
        r"""Namespaces (`GET /v1/memory/namespaces`)."""
        return await self._request("GET", "/v1/memory/namespaces", query={"prefix": prefix, "limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_namespaces(self, *, prefix: str | None = None, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.NamespaceOut]:
        r"""Every item of `namespaces`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/memory/namespaces", query={"prefix": prefix, "limit": limit}, timeout=timeout, envelope=False)

    async def new_chat(self, wf_id: str, *, timeout: float | None = None) -> None:
        r"""New Chat (`DELETE /v1/workflows/{wf_id}/copilot`).

        Start over: the open conversation is archived (listed under the person's conversations), or dropped when it
        has no messages.
        """
        return await self._request("DELETE", "/v1/workflows/{wf_id}/copilot", path={"wf_id": wf_id}, timeout=timeout)

    async def new_script(self, project_id: str, body: m.NewScript, *, idempotency_key: str | None = None, timeout: float | None = None) -> dict[str, Any]:
        r"""New Script (`POST /v1/projects/{project_id}/scripts`).

        Scaffold `scripts/<name>.py` for a Script node, or `flows/<workflow>/scripts/<name>.py`
        with `workflow_id`; returns its import path.
        """
        return await self._request("POST", "/v1/projects/{project_id}/scripts", path={"project_id": project_id}, json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def node_types(self, *, project_id: str | None = None, timeout: float | None = None) -> list[m.NodeManifest]:
        r"""Node Types (`GET /v1/node-types`).

        Built-in node types, plus the project's workspace custom nodes when `project_id` is given.
        """
        return await self._request("GET", "/v1/node-types", query={"project_id": project_id}, timeout=timeout)

    async def open_thread(self, wf_id: str, conv_id: str, *, timeout: float | None = None) -> None:
        r"""Open Thread (`POST /v1/workflows/{wf_id}/copilot/threads/{conv_id}/open`).

        Reopen an archived conversation; the open one is archived (or dropped when empty).
        """
        return await self._request("POST", "/v1/workflows/{wf_id}/copilot/threads/{conv_id}/open", path={"wf_id": wf_id, "conv_id": conv_id}, timeout=timeout)

    async def open_trace(self, run_id: str, *, format: Literal["redirect", "json"] | None = None, timeout: float | None = None) -> str | None:
        r"""Open Trace (`GET /v1/runs/{run_id}/trace`).

        Redirect to the run's LangSmith trace. The web app asks for `format=json`: a browser link
        cannot carry the sign-in token.
        """
        return await self._request("GET", "/v1/runs/{run_id}/trace", path={"run_id": run_id}, query={"format": format}, timeout=timeout)

    async def operator_create_org(self, body: m.OrgIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.OrgSummary:
        r"""Operator Create Org (`POST /v1/operator/orgs`).

        A new organisation, with a default project and, given an email, its first admin invited.
        """
        return await self._request("POST", "/v1/operator/orgs", json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def operator_end_support(self, org_id: str, *, timeout: float | None = None) -> None:
        r"""Operator End Support (`DELETE /v1/operator/orgs/{org_id}/support-access`).

        End your support access now.
        """
        return await self._request("DELETE", "/v1/operator/orgs/{org_id}/support-access", path={"org_id": org_id}, timeout=timeout)

    async def operator_grant_support(self, org_id: str, body: m.SupportIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.SupportOut:
        r"""Operator Grant Support (`POST /v1/operator/orgs/{org_id}/support-access`).

        A viewer seat for you in the organisation, for `hours` (at most 72): its admins see it among the members, with
        the reason, and may remove it. Then act in it with `X-Org-Id`; API tokens do not work with it, so one cannot
        ask for it either.
        """
        return await self._request("POST", "/v1/operator/orgs/{org_id}/support-access", path={"org_id": org_id}, json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def operator_list_orgs(self, *, q: str | None = None, limit: int | None = None, cursor: str | None = None, offset: int | None = None, timeout: float | None = None) -> list[m.OrgSummary]:
        r"""Operator List Orgs (`GET /v1/operator/orgs`).

        Every organisation on this server, oldest first, a page at a time (the next page's cursor: `X-Next-Cursor`,
        `Link`).
        """
        return await self._request("GET", "/v1/operator/orgs", query={"q": q, "limit": limit, "cursor": cursor, "offset": offset}, timeout=timeout)

    def iter_operator_list_orgs(self, *, q: str | None = None, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.OrgSummary]:
        r"""Every item of `operator_list_orgs`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/operator/orgs", query={"q": q, "limit": limit}, timeout=timeout, envelope=False)

    async def operator_read_org(self, org_id: str, *, timeout: float | None = None) -> m.OrgDetail:
        r"""Operator Read Org (`GET /v1/operator/orgs/{org_id}`).

        One organisation: members, projects, runs, spending, storage, quotas and status.
        """
        return await self._request("GET", "/v1/operator/orgs/{org_id}", path={"org_id": org_id}, timeout=timeout)

    async def operator_resume_org(self, org_id: str, *, timeout: float | None = None) -> None:
        r"""Operator Resume Org (`POST /v1/operator/orgs/{org_id}/resume`).

        Open a suspended organisation again (runs that were stopped stay stopped).
        """
        return await self._request("POST", "/v1/operator/orgs/{org_id}/resume", path={"org_id": org_id}, timeout=timeout)

    async def operator_set_quotas(self, org_id: str, body: m.OperatorQuotas, *, timeout: float | None = None) -> m.QuotasOut:
        r"""Operator Set Quotas (`PUT /v1/operator/orgs/{org_id}/quotas`).

        Replace the operator's ceilings for the organisation: concurrent runs, run time, spending a day and a month,
        rate limits, actions a run, token lifetime, session timeouts. Each below the server's own (when it has one); the
        organisation's own values are cut to them at once, and it cannot set more.
        """
        return await self._request("PUT", "/v1/operator/orgs/{org_id}/quotas", path={"org_id": org_id}, json=body, timeout=timeout)

    async def operator_suspend_org(self, org_id: str, body: m.SuspendIn, *, timeout: float | None = None) -> m.SuspendOut:
        r"""Operator Suspend Org (`POST /v1/operator/orgs/{org_id}/suspend`).

        Suspend the organisation: every sign-in, API token, deployment key, share link, webhook and run start is
        refused (`organisation_suspended_by_operator`, with the reason), and its runs stop. Nothing is deleted.
        """
        return await self._request("POST", "/v1/operator/orgs/{org_id}/suspend", path={"org_id": org_id}, json=body, timeout=timeout)

    async def operator_usage(self, *, since: str | None = None, until: str | None = None, group_by: Literal["org", "project", "day"] | None = None, org_id: str | None = None, format: Literal["json", "csv"] | None = None, timeout: float | None = None) -> m.UsageOut | str:
        r"""Operator Usage (`GET /v1/operator/usage`).

        What every organisation's runs and other model calls cost, for chargeback: per organisation, project or UTC
        day, counted as each organisation's spending report counts (`GET /v1/org/spending`). Read from the database's
        read-only copy when there is one (AGENTCANVAS_DATABASE_READ_URL).
        """
        return await self._request("GET", "/v1/operator/usage", query={"since": since, "until": until, "group_by": group_by, "org_id": org_id, "format": format}, timeout=timeout)

    async def org_guard_events(self, *, days: int | None = None, outcome: Literal["pass", "flagged", "redacted", "blocked", "error"] | None = None, stage: str | None = None, limit: int | None = None, timeout: float | None = None) -> m.GuardEventsOut:
        r"""Org Guard Events (`GET /v1/org/guards/events`).

        What the guards decided: counts by guard, stage and outcome, and the newest decisions (never a checked text).
        Kept as long as the organisation keeps conversations.
        """
        return await self._request("GET", "/v1/org/guards/events", query={"days": days, "outcome": outcome, "stage": stage, "limit": limit}, timeout=timeout)

    async def org_guard_options(self, *, timeout: float | None = None) -> m.GuardOptionsOut:
        r"""Org Guard Options (`GET /v1/org/guards/options`).

        The stages, providers, actions and kinds a guard may be set to, for the Safety page's pickers.
        """
        return await self._request("GET", "/v1/org/guards/options", timeout=timeout)

    async def org_model_stats(self, *, timeout: float | None = None) -> m.ModelMeasuresOut:
        r"""Org Model Stats (`GET /v1/org/models/stats`).

        What the organisation measured of each model lately: how many calls its runs made and how long they took,
        and how its deployment runs were rated. A model block whose 'Pick by' is fastest compares the times; one whose is
        best_quality compares its models' scores within its own workflow, by the same evaluators, not these.
        """
        return await self._request("GET", "/v1/org/models/stats", timeout=timeout)

    async def org_queue(self, *, timeout: float | None = None) -> m.RunQueueOut:
        r"""Org Queue (`GET /v1/org/queue`).

        The organisation's run queue now: how many runs go and wait, and the longest wait, per project. A project's
        runs past its own limit, or the organisation's, wait; slots go round the projects (oldest first in each).
        """
        return await self._request("GET", "/v1/org/queue", timeout=timeout)

    async def org_spending(self, *, since: str | None = None, until: str | None = None, limit: int | None = None, timeout: float | None = None) -> m.SpendingOut:
        r"""Org Spending (`GET /v1/org/spending`).

        What the organisation's runs spent in a period (UTC; a time without an offset is UTC): in total and per
        project, workflow, person (who started the conversation) and deployment, with tokens and cache hits. Read
        from the database's read-only copy when there is one (AGENTCANVAS_DATABASE_READ_URL).
        """
        return await self._request("GET", "/v1/org/spending", query={"since": since, "until": until, "limit": limit}, timeout=timeout)

    async def org_tokens(self, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.TokenOut]:
        r"""Org Tokens (`GET /v1/org/tokens`).

        Every member's API tokens in this organisation (admins); a page at a time with `limit` and `cursor`
        (`X-Next-Cursor`, `Link`).
        """
        return await self._request("GET", "/v1/org/tokens", query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_org_tokens(self, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.TokenOut]:
        r"""Every item of `org_tokens`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/org/tokens", query={"limit": limit}, timeout=timeout, envelope=False)

    async def organization_deletion(self, *, timeout: float | None = None) -> m.DeletionOut:
        r"""Organization Deletion (`GET /v1/org/deletion`).

        Whether the organisation is waiting to be deleted, and when that happens (admins).
        """
        return await self._request("GET", "/v1/org/deletion", timeout=timeout)

    async def patch_group(self, group_id: str, *, timeout: float | None = None) -> Any:
        r"""Patch Group (`PATCH /scim/v2/Groups/{group_id}`)."""
        return await self._request("PATCH", "/scim/v2/Groups/{group_id}", path={"group_id": group_id}, timeout=timeout)

    async def patch_user(self, user_id: str, *, timeout: float | None = None) -> Any:
        r"""Patch User (`PATCH /scim/v2/Users/{user_id}`)."""
        return await self._request("PATCH", "/scim/v2/Users/{user_id}", path={"user_id": user_id}, timeout=timeout)

    async def pin_library(self, project_id: str, body: m.LibraryPinIn, *, timeout: float | None = None) -> m.LibraryPinOut:
        r"""Pin Library (`PUT /v1/projects/{project_id}/library`).

        Pin a version of the organisation library in this project: its files replace the workspace's `org/` folder as
        one commit (null: the folder goes). Workflows then use its blocks, tools and scripts; they keep this version's code
        until another one is pinned.
        """
        return await self._request("PUT", "/v1/projects/{project_id}/library", path={"project_id": project_id}, json=body, timeout=timeout)

    async def plan_import(self, body: m.ManifestFilesIn, *, timeout: float | None = None) -> m.ManifestImportPlanOut:
        r"""Plan Import (`POST /v1/projects/import/plan`).

        What a new project made from these files would hold, item by item, with what import would leave and why (a
        secret's value, a release). Makes nothing.

        The server may take up to 5 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/projects/import/plan", json=body, hold=330, timeout=timeout)

    async def plan_manifest(self, project_id: str, body: m.ManifestPlanIn, *, timeout: float | None = None) -> m.ManifestPlanOut:
        r"""Plan Manifest (`POST /v1/projects/{project_id}/manifest/plan`).

        What applying these files would change, item by item, with what apply would leave and why. Changes nothing:
        anyone who may read the project may plan.

        The server may take up to 5 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/projects/{project_id}/manifest/plan", path={"project_id": project_id}, json=body, hold=330, timeout=timeout)

    async def poll_trigger_now(self, trigger_id: str, *, timeout: float | None = None) -> m.PollNowOut:
        r"""Poll Trigger Now (`POST /v1/triggers/{trigger_id}/poll-now`).

        An app trigger: poll its app now instead of waiting for the next poll (409 within seconds of the last). A
        switched-off trigger only fetches what the app has now and keeps the newest item as its sample, for mapping.
        """
        return await self._request("POST", "/v1/triggers/{trigger_id}/poll-now", path={"trigger_id": trigger_id}, timeout=timeout)

    async def presence_stream(self, wf_id: str, *, timeout: float | None = None) -> AsyncEventStream:
        r"""Stream (`GET /v1/workflows/{wf_id}/presence/stream`).

        Server-Sent Events: `{"peers": [...]}` now and whenever someone arrives, leaves or changes their selection.

        Answers its server-sent events as they come (use it in a `with`).
        """
        return await self._stream("GET", "/v1/workflows/{wf_id}/presence/stream", path={"wf_id": wf_id}, timeout=timeout)

    async def preview_batch(self, app_id: str, files: Mapping[str, Any], *, data: Mapping[str, Any] | None = None, timeout: float | None = None) -> m.BatchPreview:
        r"""Preview Batch (`POST /v1/apps/{app_id}/batches/preview`).

        What a CSV file or an Excel workbook's sheet would run: its columns, how many rows, its first rows and which
        column would fill which of the app's fields (columns named like a field). Starts nothing.
        """
        return await self._request("POST", "/v1/apps/{app_id}/batches/preview", path={"app_id": app_id}, files=files, data=data, timeout=timeout)

    async def preview_blocking_policies(self, *, timeout: float | None = None) -> m.PolicyPreviewOut:
        r"""Preview Blocking Policies (`GET /v1/org/policies/blocking-preview`).

        What each policy that only warns at run start would refuse if it blocked, as the organisation's drafts and live
        deployments are now (admins). Nothing changes: setting `runtime` to `block` is up to an admin.
        """
        return await self._request("GET", "/v1/org/policies/blocking-preview", timeout=timeout)

    async def probe_mcp_server(self, body: m.ProbeIn, *, timeout: float | None = None) -> m.ProbeOut:
        r"""Probe Mcp Server (`POST /v1/mcp-registry/probe`).

        How a remote MCP server signs in, asked of the server itself: none, each person signs in (OAuth: whether
        AgentCanvas registers itself or an admin enters a client first), or a key in a header. Sends no credentials.
        """
        return await self._request("POST", "/v1/mcp-registry/probe", json=body, timeout=timeout)

    async def project_live(self, project_id: str, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.WorkflowLiveOut]:
        r"""Project Live (`GET /v1/projects/{project_id}/live`).

        Every workflow of the project, newest change first, with its deployments (version, addresses, share link),
        triggers (next and last run of a schedule, a webhook's address) and last run.
        Reads a definition only of a published version saved before versions kept their workspace files and model.
        """
        return await self._request("GET", "/v1/projects/{project_id}/live", path={"project_id": project_id}, query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_project_live(self, project_id: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.WorkflowLiveOut]:
        r"""Every item of `project_live`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/projects/{project_id}/live", path={"project_id": project_id}, query={"limit": limit}, timeout=timeout, envelope=False)

    async def project_model_health(self, project_id: str, *, model: str | None = None, timeout: float | None = None) -> m.ModelHealth:
        r"""Project Model Health (`GET /v1/projects/{project_id}/model-health`).

        Whether the project's model (or `model`, at its provider's own address or the project model's) can answer
        here now: ready, no_key, unreachable, unknown or not_set. A block's own address is tried with Test connection.
        """
        return await self._request("GET", "/v1/projects/{project_id}/model-health", path={"project_id": project_id}, query={"model": model}, timeout=timeout)

    async def project_uses_project_model(self, project_id: str, *, timeout: float | None = None) -> m.UsedProjectModel:
        r"""Project Uses Project Model (`POST /v1/projects/{project_id}/use-project-model`).

        Every model block of every workflow of the project follows the project's model from now on (offered when the
        project's model changes). Each workflow is saved as an edit; one edited meanwhile is retried at its new version.
        """
        return await self._request("POST", "/v1/projects/{project_id}/use-project-model", path={"project_id": project_id}, timeout=timeout)

    async def promote(self, wf_id: str, body: m.PromoteIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.PublishOut:
        r"""Promote (`POST /v1/workflows/{wf_id}/promote`).

        Release a version another environment serves (or a version by id or semver) to `to_environment`, unchanged:
        the same version id, checked against the target (its policies, secrets, tests, contract and release gate). When
        the target's rule asks for approvals it waits for them (202).

        The server may take up to 30 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/workflows/{wf_id}/promote", path={"wf_id": wf_id}, json=body, keyed=True, idempotency_key=idempotency_key, hold=1800, timeout=timeout)

    async def prompt_usage(self, project_id: str, prompt_name: str, *, timeout: float | None = None) -> m.PromptUsageOut:
        r"""Prompt Usage (`GET /v1/projects/{project_id}/prompts/{prompt_name}/usage`).

        Where the prompt is used: workflows' drafts that name it, and live deployments published with its text.
        """
        return await self._request("GET", "/v1/projects/{project_id}/prompts/{prompt_name}/usage", path={"project_id": project_id, "prompt_name": prompt_name}, timeout=timeout)

    async def publish(self, wf_id: str, body: m.PublishIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.PublishOut:
        r"""Publish (`POST /v1/workflows/{wf_id}/publish`).

        Pre-publish checklist (validation, policies, secrets, test cases), then pin the draft as a version behind a
        key. When the environment's rule asks for approvals, the version is pinned and waits for them (202).

        The server may take up to 30 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/workflows/{wf_id}/publish", path={"wf_id": wf_id}, json=body, keyed=True, idempotency_key=idempotency_key, hold=1800, timeout=timeout)

    async def publish_library_version(self, project_id: str, body: m.LibraryPublishIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.LibraryVersionOut:
        r"""Publish Library Version (`POST /v1/projects/{project_id}/library/versions`).

        Publish a new version of the organisation library: the base version's files, with this project's `paths` and
        the `files` given added or replaced and `remove` left out. Library code imports the library (`org.…`) or its
        neighbours relatively, never a project's own code; a version is never changed after. Projects keep the version
        they pin until someone pins this one there.

        The server may take up to 5 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/projects/{project_id}/library/versions", path={"project_id": project_id}, json=body, keyed=True, idempotency_key=idempotency_key, hold=330, timeout=timeout)

    async def pull(self, wf_id: str, body: m.PullIn, *, timeout: float | None = None) -> m.PullOut:
        r"""Pull (`POST /v1/workflows/{wf_id}/git/pull`).

        Import the workflow on the branch into the draft. Refused (409) when the draft and the branch both changed
        since the last sync, unless `overwrite`; save a version first to keep the draft.

        The server may take up to 5 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/workflows/{wf_id}/git/pull", path={"wf_id": wf_id}, json=body, hold=330, timeout=timeout)

    async def pull_from_langsmith(self, ds_id: str, *, timeout: float | None = None) -> m.DatasetDetail:
        r"""Pull From Langsmith (`POST /v1/datasets/{ds_id}/langsmith/pull`).

        A new version holding the linked LangSmith dataset's current examples.

        The server may take up to 15 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/datasets/{ds_id}/langsmith/pull", path={"ds_id": ds_id}, hold=900, timeout=timeout)

    async def push(self, wf_id: str, body: m.GitsyncPushIn, *, timeout: float | None = None) -> m.PushOut:
        r"""Push (`POST /v1/workflows/{wf_id}/git/push`).

        Commit a version (or the draft) to the branch and open or update the pull request: its description is the
        workflow's diff against the default branch, and a CI file runs the export's tests.

        The server may take up to 5 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/workflows/{wf_id}/git/push", path={"wf_id": wf_id}, json=body, hold=330, timeout=timeout)

    async def push_to_github(self, wf_id: str, body: m.GitHubPushIn, *, timeout: float | None = None) -> m.GitHubPushOut:
        r"""Push To Github (`POST /v1/workflows/{wf_id}/github`).

        Push the export (as `export.zip` would download it) to a Git repository as one commit: any Git host, GitHub
        by default.

        The server may take up to 5 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/workflows/{wf_id}/github", path={"wf_id": wf_id}, json=body, hold=330, timeout=timeout)

    async def push_to_langsmith(self, ds_id: str, body: m.DatasetsPushIn, *, timeout: float | None = None) -> m.DatasetOut:
        r"""Push To Langsmith (`POST /v1/datasets/{ds_id}/langsmith/push`).

        Make the linked LangSmith dataset (created on the first push) hold this version's examples.

        The server may take up to 15 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/datasets/{ds_id}/langsmith/push", path={"ds_id": ds_id}, json=body, hold=900, timeout=timeout)

    async def put_app(self, dep_id: str, body: m.AppSettingsIn, *, timeout: float | None = None) -> m.AppSettingsOut:
        r"""Put App (`PUT /v1/deployments/{dep_id}/app`).

        Switch the deployment's app on or off and set how it shows in the gallery, who finds it, whether it is a form
        or a chat, and how its result shows.
        """
        return await self._request("PUT", "/v1/deployments/{dep_id}/app", path={"dep_id": dep_id}, json=body, timeout=timeout)

    async def put_client(self, body: m.ClientIn, *, timeout: float | None = None) -> m.ClientOut:
        r"""Put Client (`PUT /v1/connections/clients`).

        Use a client id (and secret) made at the provider, for providers without client ID metadata documents or
        dynamic registration (admins). Replaces the registration for that sign-in server.
        """
        return await self._request("PUT", "/v1/connections/clients", json=body, timeout=timeout)

    async def put_copilot_settings(self, project_id: str, body: m.CopilotSettings, *, timeout: float | None = None) -> m.SettingsOut:
        r"""Put Copilot Settings (`PUT /v1/projects/{project_id}/copilot-settings`).

        Turn the Copilot on or off, pick its model (the project's or a separate one) and its token limit. Fields left
        out keep their saved value (an explicit null clears one), so a client that does not know a field cannot erase it.
        """
        return await self._request("PUT", "/v1/projects/{project_id}/copilot-settings", path={"project_id": project_id}, json=body, timeout=timeout)

    async def put_credentials(self, connector_id: str, body: m.ConnectorCredentialsIn, *, timeout: float | None = None) -> m.ConnectorConnectionState:
        r"""Put Credentials (`PUT /v1/connectors/{connector_id}/credentials`).

        Connect a connector that takes a key (or a user name and password): yours, or (admins) the organisation's
        service connection. Kept encrypted; never shown again.
        """
        return await self._request("PUT", "/v1/connectors/{connector_id}/credentials", path={"connector_id": connector_id}, json=body, timeout=timeout)

    async def put_deployment_limits(self, dep_id: str, body: m.EndUserLimits, *, timeout: float | None = None) -> m.EndUserLimits:
        r"""Put Deployment Limits (`PUT /v1/deployments/{dep_id}/limits`).

        Set the deployment's limits for each end user (every field; null: no limit). A call over one answers 429 with
        `Retry-After` before its run starts.
        """
        return await self._request("PUT", "/v1/deployments/{dep_id}/limits", path={"dep_id": dep_id}, json=body, timeout=timeout)

    async def put_deployment_oauth(self, dep_id: str, body: m.OAuthIn, *, timeout: float | None = None) -> m.OAuthOut:
        r"""Put Deployment Oauth (`PUT /v1/deployments/{dep_id}/oauth`).

        Let people sign in to the deployment's MCP, A2A and AG-UI endpoints and its API with an access token from the
        identity provider (OAuth 2.1, the MCP authorization spec), or stop it. The keys keep working either way. Turning it
        on checks that the issuer's signing keys can be loaded (502 otherwise).
        """
        return await self._request("PUT", "/v1/deployments/{dep_id}/oauth", path={"dep_id": dep_id}, json=body, timeout=timeout)

    async def put_deployment_run_limit(self, dep_id: str, body: m.RunLimit, *, timeout: float | None = None) -> m.RunLimit:
        r"""Put Deployment Run Limit (`PUT /v1/deployments/{dep_id}/run-limit`).

        Set the most of the deployment's runs that go at once, for everyone together (null: none). Never above the
        organisation's limit. Its runs past it wait in the run queue; the project's own limit still holds.
        """
        return await self._request("PUT", "/v1/deployments/{dep_id}/run-limit", path={"dep_id": dep_id}, json=body, timeout=timeout)

    async def put_encryption_key(self, body: m.EncryptionKeyIn, *, timeout: float | None = None) -> m.EncryptionKeyOut:
        r"""Put Encryption Key (`PUT /v1/org/encryption-key`).

        Use the organisation's own key: it wraps and unwraps a test value first, then wraps the data key (nothing
        else is re-encrypted). 422 saying why when the key cannot be used; nothing changes then.
        """
        return await self._request("PUT", "/v1/org/encryption-key", json=body, timeout=timeout)

    async def put_knowledge_defaults(self, project_id: str, body: m.KnowledgeDefaults, *, timeout: float | None = None) -> m.KnowledgeDefaults:
        r"""Put Knowledge Defaults (`PUT /v1/projects/{project_id}/knowledge-defaults`).

        Set the chunking new knowledge bases start with. Existing ones keep theirs.
        """
        return await self._request("PUT", "/v1/projects/{project_id}/knowledge-defaults", path={"project_id": project_id}, json=body, timeout=timeout)

    async def put_model_approval(self, body: m.ApprovalIn, *, timeout: float | None = None) -> m.OrgModelsOut:
        r"""Put Model Approval (`PUT /v1/org/models/approval`).

        Approve or block one model (admins), on the organisation's approved lists. Approving the first model starts a
        list: from then on only approved models are allowed. Taking off the last one would approve every model again,
        so it is refused (clear the list in Settings > Policies to mean that).
        """
        return await self._request("PUT", "/v1/org/models/approval", json=body, timeout=timeout)

    async def put_model_defaults(self, project_id: str, body: m.ModelDefaultsIn, *, timeout: float | None = None) -> m.ModelDefaultsOut:
        r"""Put Model Defaults (`PUT /v1/projects/{project_id}/model-defaults`)."""
        return await self._request("PUT", "/v1/projects/{project_id}/model-defaults", path={"project_id": project_id}, json=body, timeout=timeout)

    async def put_model_registry_settings(self, body: m.RegistrySettingsIn, *, timeout: float | None = None) -> m.OrgModelsOut:
        r"""Put Model Registry Settings (`PUT /v1/org/models/settings`).

        How a model without a price is counted (admins): ignore, price (at `unpriced_price`) or refuse. A field left
        out keeps its value.
        """
        return await self._request("PUT", "/v1/org/models/settings", json=body, timeout=timeout)

    async def put_notifications(self, body: m.NotificationsIn, *, timeout: float | None = None) -> m.NotificationsSaved:
        r"""Put Notifications (`PUT /v1/org/notifications`).

        Change where approval notifications go. Setting a webhook without a secret makes one, returned this once.
        """
        return await self._request("PUT", "/v1/org/notifications", json=body, timeout=timeout)

    async def put_notify_rules(self, wf_id: str, body: m.NotifyRulesIn, *, timeout: float | None = None) -> m.NotifyRulesOut:
        r"""Put Notify Rules (`PUT /v1/workflows/{wf_id}/notify-rules`).

        Replace the workflow's rules with these (a rule sent with its `id` keeps its address unless a new one is sent,
        and its failure count). A new webhook rule's signing secret is returned this once.
        """
        return await self._request("PUT", "/v1/workflows/{wf_id}/notify-rules", path={"wf_id": wf_id}, json=body, timeout=timeout)

    async def put_org_connector(self, connector_id: str, body: m.OrgConnectorIn, *, timeout: float | None = None) -> m.ConnectorDetail:
        r"""Put Org Connector (`PUT /v1/org/connectors/{connector_id}`).

        Switch a connector on or off for the organisation, give its settings and (OAuth) the provider app's client id
        and secret (admins). The client credentials are used for this connector only.
        """
        return await self._request("PUT", "/v1/org/connectors/{connector_id}", path={"connector_id": connector_id}, json=body, timeout=timeout)

    async def put_org_model(self, body: m.OrgModelIn, *, timeout: float | None = None) -> m.OrgModelOut:
        r"""Put Org Model (`PUT /v1/org/models`).

        Add a model of the organisation's own, or set what it says of a catalogue model (admins). The body is the
        whole entry: what it leaves out keeps the catalogue's value.
        """
        return await self._request("PUT", "/v1/org/models", json=body, timeout=timeout)

    async def put_org_settings(self, body: m.OrgSettings, *, timeout: float | None = None) -> m.OrgSettingsOut:
        r"""Put Org Settings (`PUT /v1/org/settings`)."""
        return await self._request("PUT", "/v1/org/settings", json=body, timeout=timeout)

    async def put_preferences(self, body: m.Preferences, *, timeout: float | None = None) -> m.Preferences:
        r"""Put Preferences (`PUT /v1/me/preferences`).

        Save the signed-in person's preferences (merged: a field left out keeps its value).
        """
        return await self._request("PUT", "/v1/me/preferences", json=body, timeout=timeout)

    async def put_project_member(self, project_id: str, body: m.ProjectMemberIn, *, timeout: float | None = None) -> m.ProjectMemberOut:
        r"""Put Project Member (`PUT /v1/projects/{project_id}/members`).

        Add a member of the organisation, or one of its SCIM groups, to the project with a role, or change that role
        (project admins and organisation admins). The role may be above their organisation role: it applies here only.
        """
        return await self._request("PUT", "/v1/projects/{project_id}/members", path={"project_id": project_id}, json=body, timeout=timeout)

    async def put_project_run_limit(self, project_id: str, body: m.RunLimit, *, timeout: float | None = None) -> m.RunLimit:
        r"""Put Project Run Limit (`PUT /v1/projects/{project_id}/run-limit`).

        Set the most of the project's runs that go at once (project admins and organisation admins; null: none).
        Never above the organisation's limit. Its runs past it wait in the run queue, and other projects' runs go by.
        """
        return await self._request("PUT", "/v1/projects/{project_id}/run-limit", path={"project_id": project_id}, json=body, timeout=timeout)

    async def put_run_policy(self, body: m.RunPolicyIn, *, timeout: float | None = None) -> m.RunPolicyOut:
        r"""Put Run Policy (`PUT /v1/org/run-policy`).

        Change the approved models and connectors (admins). Checked at the next run start on this server, within a
        few seconds on the others.
        """
        return await self._request("PUT", "/v1/org/run-policy", json=body, timeout=timeout)

    async def put_sandbox(self, project_id: str, body: m.SandboxPolicy, *, timeout: float | None = None) -> m.SandboxOut:
        r"""Put Sandbox (`PUT /v1/projects/{project_id}/sandbox`).

        Save the sandbox policy as `sandbox.json` (the same checks as the file: hostnames, secrets, limits). A body
        without `mcp` keeps the file's app connector limits (a form that does not show them leaves them as they are).
        """
        return await self._request("PUT", "/v1/projects/{project_id}/sandbox", path={"project_id": project_id}, json=body, timeout=timeout)

    async def put_secret(self, project_id: str, name: str, body: m.SecretIn, *, environment: str | None = None, timeout: float | None = None) -> None:
        r"""Put Secret (`PUT /v1/projects/{project_id}/secrets/{name}`)."""
        return await self._request("PUT", "/v1/projects/{project_id}/secrets/{name}", path={"project_id": project_id, "name": name}, query={"environment": environment}, json=body, timeout=timeout)

    async def put_setup(self, project_id: str, body: m.SetupIn, *, timeout: float | None = None) -> m.SetupOut:
        r"""Put Setup (`PUT /v1/projects/{project_id}/setup`).

        Save the default model (and its key as a project secret, for which the caller must be allowed to manage
        secrets) and mark setup as done. A model the organisation does not allow (Settings > Models) is refused. Drafts
        whose blocks follow the project's model use it from their next run; published versions keep the model they were
        saved with (`GET .../setup/reach` lists them).
        """
        return await self._request("PUT", "/v1/projects/{project_id}/setup", path={"project_id": project_id}, json=body, timeout=timeout)

    async def put_slack_channel(self, dep_id: str, body: m.SlackIn, *, timeout: float | None = None) -> m.SlackOut:
        r"""Put Slack Channel (`PUT /v1/deployments/{dep_id}/channels/slack`).

        Set up the deployment's Slack app (the first call makes its addresses and manifest), save the bot token and
        signing secret Slack shows once the app exists (the token is checked with Slack, which says its workspace), switch
        it on or off, or say whether approvals are decided in Slack.
        """
        return await self._request("PUT", "/v1/deployments/{dep_id}/channels/slack", path={"dep_id": dep_id}, json=body, timeout=timeout)

    async def put_spending_caps(self, project_id: str, body: m.ProjectCaps, *, timeout: float | None = None) -> m.ProjectCaps:
        r"""Put Spending Caps (`PUT /v1/projects/{project_id}/spending-caps`).

        Cap what the project spends a UTC day and a calendar month, in USD (project admins and organisation admins). A
        field left out keeps its value, null removes the cap. Never above the organisation's cap, which binds the project
        as well; at a cap, the project's new runs are refused (429) and its runs in flight stop.
        """
        return await self._request("PUT", "/v1/projects/{project_id}/spending-caps", path={"project_id": project_id}, json=body, timeout=timeout)

    async def put_teams_channel(self, dep_id: str, body: m.TeamsIn, *, timeout: float | None = None) -> m.TeamsOut:
        r"""Put Teams Channel (`PUT /v1/deployments/{dep_id}/channels/teams`).

        Set up the deployment's Teams bot (the first call makes its messaging endpoint), save its App ID, tenant ID
        and client secret (checked with Microsoft's sign-in once all three are known), switch it on or off, or say
        whether approvals are decided in Teams.
        """
        return await self._request("PUT", "/v1/deployments/{dep_id}/channels/teams", path={"dep_id": dep_id}, json=body, timeout=timeout)

    async def put_trace_export(self, project_id: str, body: m.TraceExport, *, timeout: float | None = None) -> m.TraceExportOut:
        r"""Put Trace Export (`PUT /v1/projects/{project_id}/trace-export`).

        Send this project's runs to Langfuse, Phoenix, Datadog or an OTLP endpoint (admins: traces leave the
        server, with inputs and outputs unless `include_content` is off).
        """
        return await self._request("PUT", "/v1/projects/{project_id}/trace-export", path={"project_id": project_id}, json=body, timeout=timeout)

    async def put_variable(self, project_id: str, name: str, body: m.VariableIn, *, environment: str | None = None, timeout: float | None = None) -> m.VariableOut:
        r"""Put Variable (`PUT /v1/projects/{project_id}/variables/{name}`).

        Set a variable's value for every environment, or (with `environment`) that environment's own.
        """
        return await self._request("PUT", "/v1/projects/{project_id}/variables/{name}", path={"project_id": project_id, "name": name}, query={"environment": environment}, json=body, timeout=timeout)

    async def read_file(self, project_id: str, path: str, *, timeout: float | None = None) -> m.FileContent:
        r"""Read File (`GET /v1/projects/{project_id}/files/{path}`)."""
        return await self._request("GET", "/v1/projects/{project_id}/files/{path}", path={"project_id": project_id, "path": path}, timeout=timeout)

    async def read_form_status(self, body: m.StatusAsk, *, timeout: float | None = None) -> m.FormStatus:
        r"""Read Form Status (`POST /v1/form-status`).

        How a sent form is going, for the visitor who sent it: waiting, done, not accepted or stopped, and once it is
        done the output fields the form's builder chose for this page. Nothing else of the run. The token is in the body,
        so no access log keeps it. An unknown, changed or expired one, and one of a form whose status page was switched
        off or that was deleted, answer the same 404.
        """
        return await self._request("POST", "/v1/form-status", json=body, timeout=timeout)

    async def read_member_run_summary(self, token: str, *, timeout: float | None = None) -> m.RunSummaryOut:
        r"""Read Member Run Summary (`GET /v1/me/run-summaries/{token}`).

        A run's summary page for a signed-in member of the run's organisation (any link); another organisation's
        link answers the same 404 as an unknown one.
        """
        return await self._request("GET", "/v1/me/run-summaries/{token}", path={"token": token}, timeout=timeout)

    async def read_run_summary(self, token: str, *, timeout: float | None = None) -> m.RunSummaryOut:
        r"""Read Run Summary (`GET /v1/run-summaries/{token}`).

        A run's summary page, for a link for anyone (no sign-in). A link for the organisation answers 401: sign in
        and read `GET /v1/me/run-summaries/{token}`. Revoked, expired and unknown links answer the same 404, and so does
        every link for anyone where the organisation switched them off.
        """
        return await self._request("GET", "/v1/run-summaries/{token}", path={"token": token}, timeout=timeout)

    async def readyz(self, *, verbose: bool | None = None, timeout: float | None = None) -> Any:
        r"""Readyz (`GET /readyz`).

        Readiness probe: the control database and the run store (checkpoints, memory) answer within 2 s, and the
        workspaces folder takes a file. The sandbox service (AGENTCANVAS_SCRIPT_EXECUTION=remote) and the blob store
        (AGENTCANVAS_BLOB_STORE fs or s3) are checked too but do not make the server unready: everything but
        workspace code (or attached files and exports) still works, and the lists read the database while its
        read-only copy (AGENTCANVAS_DATABASE_READ_URL) does not answer; taking every replica out of the load
        balancer for it would stop all of that as well; they are listed in `degraded`. `?verbose=1` lists each
        check's result.
        """
        return await self._request("GET", "/readyz", query={"verbose": verbose}, timeout=timeout)

    async def recrawl_now(self, kb_id: str, *, timeout: float | None = None) -> m.RecrawlResult:
        r"""Recrawl Now (`POST /v1/knowledge/{kb_id}/recrawl`).

        Fetch the web pages and sitemaps now: changed pages are replaced, new sitemap pages added, gone ones removed.

        The server may take up to 15 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/knowledge/{kb_id}/recrawl", path={"kb_id": kb_id}, hold=900, timeout=timeout)

    async def red_team_categories(self, wf_id: str, *, timeout: float | None = None) -> list[m.CategoryOut]:
        r"""Red Team Categories (`GET /v1/workflows/{wf_id}/red-team/categories`).

        Every attack category with its pack, OWASP Top 10 for LLM labels and whether it can attack this workflow's
        draft (a planted tool result needs a tool, a planted passage a Search knowledge step, and so on).
        """
        return await self._request("GET", "/v1/workflows/{wf_id}/red-team/categories", path={"wf_id": wf_id}, timeout=timeout)

    async def redeliver(self, hook_id: str, delivery_id: str, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.WebhookDeliveryOut:
        r"""Redeliver (`POST /v1/org/webhooks/{hook_id}/deliveries/{delivery_id}/redeliver`).

        Send a delivery's event again, now, as a new delivery with the same event `id`.
        """
        return await self._request("POST", "/v1/org/webhooks/{hook_id}/deliveries/{delivery_id}/redeliver", path={"hook_id": hook_id, "delivery_id": delivery_id}, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def refactor_inline(self, wf_id: str, body: m.InlineRequest, *, timeout: float | None = None) -> m.RefactorOut:
        r"""Refactor Inline (`POST /v1/workflows/{wf_id}/refactor/inline`)."""
        return await self._request("POST", "/v1/workflows/{wf_id}/refactor/inline", path={"wf_id": wf_id}, json=body, timeout=timeout)

    async def refactor_to_subgraph(self, wf_id: str, body: m.SubgraphRequest, *, timeout: float | None = None) -> m.RefactorOut:
        r"""Refactor To Subgraph (`POST /v1/workflows/{wf_id}/refactor/subgraph`)."""
        return await self._request("POST", "/v1/workflows/{wf_id}/refactor/subgraph", path={"wf_id": wf_id}, json=body, timeout=timeout)

    async def regenerate_share(self, dep_id: str, *, timeout: float | None = None) -> m.ShareOut:
        r"""Regenerate Share (`POST /v1/deployments/{dep_id}/share/regenerate`).

        A new link: the old one, and every conversation started on it, stop working at once.
        """
        return await self._request("POST", "/v1/deployments/{dep_id}/share/regenerate", path={"dep_id": dep_id}, timeout=timeout)

    async def reindex_knowledge_base(self, kb_id: str, *, timeout: float | None = None) -> m.KnowledgeBaseOut:
        r"""Reindex Knowledge Base (`POST /v1/knowledge/{kb_id}/reindex`).

        Chunk and embed every document again with the knowledge base's current settings.

        The server may take up to 15 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/knowledge/{kb_id}/reindex", path={"kb_id": kb_id}, hold=900, timeout=timeout)

    async def reject_release(self, req_id: str, *, body: m.DecisionIn | None | None = None, timeout: float | None = None) -> m.ReleaseRequestOut:
        r"""Reject Release (`POST /v1/release-requests/{req_id}/reject`).

        Turn a release down (its approvers): it does not go live.
        """
        return await self._request("POST", "/v1/release-requests/{req_id}/reject", path={"req_id": req_id}, json=body, timeout=timeout)

    async def release_legal_hold(self, legal_hold_id: str, body: m.ReleaseIn, *, timeout: float | None = None) -> m.LegalHoldOut:
        r"""Release Legal Hold (`POST /v1/org/legal-holds/{legal_hold_id}/release`).

        Release a legal hold: what only it kept follows retention again, and may be erased or deleted. Releasing one
        already released changes nothing. Audited with its reason.
        """
        return await self._request("POST", "/v1/org/legal-holds/{legal_hold_id}/release", path={"legal_hold_id": legal_hold_id}, json=body, timeout=timeout)

    async def release_run_hold(self, hold_id: str, *, timeout: float | None = None) -> m.RunHoldOut:
        r"""Release Run Hold (`DELETE /v1/org/runs/holds/{hold_id}`).

        Release a hold (admins): the runs it held back may start again (on other servers within 15 seconds).
        Schedules catch up only on minutes they have not skipped.
        """
        return await self._request("DELETE", "/v1/org/runs/holds/{hold_id}", path={"hold_id": hold_id}, timeout=timeout)

    async def remove_item(self, item_id: str, *, timeout: float | None = None) -> None:
        r"""Remove Item (`DELETE /v1/annotation-items/{item_id}`)."""
        return await self._request("DELETE", "/v1/annotation-items/{item_id}", path={"item_id": item_id}, timeout=timeout)

    async def remove_member(self, user_id: str, *, timeout: float | None = None) -> None:
        r"""Remove Member (`DELETE /v1/org/members/{user_id}`)."""
        return await self._request("DELETE", "/v1/org/members/{user_id}", path={"user_id": user_id}, timeout=timeout)

    async def rename_project(self, project_id: str, body: m.ProjectRenameIn, *, timeout: float | None = None) -> m.ProjectOut:
        r"""Rename Project (`PATCH /v1/projects/{project_id}`).

        Rename a project (409 when another project of the organisation has the name).
        """
        return await self._request("PATCH", "/v1/projects/{project_id}", path={"project_id": project_id}, json=body, timeout=timeout)

    async def rename_thread(self, wf_id: str, conv_id: str, body: m.CopilotThreadPatch, *, timeout: float | None = None) -> m.CopilotThreadOut:
        r"""Rename Thread (`PATCH /v1/workflows/{wf_id}/copilot/threads/{conv_id}`)."""
        return await self._request("PATCH", "/v1/workflows/{wf_id}/copilot/threads/{conv_id}", path={"wf_id": wf_id, "conv_id": conv_id}, json=body, timeout=timeout)

    async def rename_workflow(self, wf_id: str, body: m.WorkflowPatch, *, timeout: float | None = None) -> m.WorkflowOut:
        r"""Rename Workflow (`PATCH /v1/workflows/{wf_id}`).

        Rename the workflow (a new draft version; the editor of another tab is told it changed).
        """
        return await self._request("PATCH", "/v1/workflows/{wf_id}", path={"wf_id": wf_id}, json=body, timeout=timeout)

    async def replace_group(self, group_id: str, *, timeout: float | None = None) -> Any:
        r"""Replace Group (`PUT /scim/v2/Groups/{group_id}`)."""
        return await self._request("PUT", "/scim/v2/Groups/{group_id}", path={"group_id": group_id}, timeout=timeout)

    async def replace_org_guard(self, guard_id: str, body: m.OrgGuardIn, *, timeout: float | None = None) -> m.OrgGuardOut:
        r"""Replace Org Guard (`PUT /v1/org/guards/{guard_id}`).

        Change a guard (admins): the whole of it.
        """
        return await self._request("PUT", "/v1/org/guards/{guard_id}", path={"guard_id": guard_id}, json=body, timeout=timeout)

    async def replace_policy(self, policy_id: str, body: m.PolicyIn, *, timeout: float | None = None) -> m.PolicyOut:
        r"""Replace Policy (`PUT /v1/org/policies/{policy_id}`)."""
        return await self._request("PUT", "/v1/org/policies/{policy_id}", path={"policy_id": policy_id}, json=body, timeout=timeout)

    async def replace_retiring_model(self, body: m.ReplaceModelIn, *, timeout: float | None = None) -> m.ReplaceModelOut:
        r"""Replace Retiring Model (`POST /v1/org/models/retiring/replace`).

        Replace a retiring model in the drafts of the organisation's workflows (admins): as their model, a backup
        model or one to pick from. Each draft is saved as an edit; what is published changes when it is published
        again. Blocks that follow their project's model are left alone.
        """
        return await self._request("POST", "/v1/org/models/retiring/replace", json=body, timeout=timeout)

    async def replace_user(self, user_id: str, *, timeout: float | None = None) -> Any:
        r"""Replace User (`PUT /scim/v2/Users/{user_id}`)."""
        return await self._request("PUT", "/scim/v2/Users/{user_id}", path={"user_id": user_id}, timeout=timeout)

    async def replace_workflow(self, wf_id: str, body: m.ReplaceIR, *, if_match: str | None = None, timeout: float | None = None) -> m.WorkflowOut:
        r"""Replace Workflow (`PUT /v1/workflows/{wf_id}`)."""
        return await self._request("PUT", "/v1/workflows/{wf_id}", path={"wf_id": wf_id}, headers={"If-Match": if_match}, json=body, timeout=timeout)

    async def resource_types(self, *, timeout: float | None = None) -> Any:
        r"""Resource Types (`GET /scim/v2/ResourceTypes`)."""
        return await self._request("GET", "/scim/v2/ResourceTypes", timeout=timeout)

    async def restore_version(self, wf_id: str, ref: str, *, if_match: str | None = None, timeout: float | None = None) -> m.WorkflowOut:
        r"""Restore Version (`POST /v1/workflows/{wf_id}/versions/{ref}/restore`).

        Replace the draft by a version (an ordinary edit: the version itself never changes). Blocks that followed the
        project's model in the draft it was saved from follow it again.
        """
        return await self._request("POST", "/v1/workflows/{wf_id}/versions/{ref}/restore", path={"wf_id": wf_id, "ref": ref}, headers={"If-Match": if_match}, timeout=timeout)

    async def resume_thread(self, thread_id: str, body: m.ResumeRequest, *, timeout: float | None = None) -> AsyncEventStream:
        r"""Resume Thread (`POST /v1/threads/{thread_id}/resume`).

        Answers its server-sent events as they come (use it in a `with`).
        """
        return await self._stream("POST", "/v1/threads/{thread_id}/resume", path={"thread_id": thread_id}, json=body, timeout=timeout)

    async def retiring_models_report(self, *, timeout: float | None = None) -> m.RetiringReportOut:
        r"""Retiring Models Report (`GET /v1/org/models/retiring`).

        Which workflows of every project use a model that retires (admins): their drafts, their published versions,
        and the projects whose model it is; soonest first.
        """
        return await self._request("GET", "/v1/org/models/retiring", timeout=timeout)

    async def retry_batch(self, app_id: str, app_batch_id: str, *, body: m.RetryIn | None | None = None, timeout: float | None = None) -> m.BatchOut:
        r"""Retry Batch (`POST /v1/apps/{app_id}/batches/{app_batch_id}/retry`).

        Run the failed rows of one of your ended bulk runs again, in the same bulk run and with the app as it is now;
        the other rows keep their results. Rows whose run never started are always repeated. Rows whose run failed on the
        way are only repeated with `repeat_started`, since nobody can tell what they did before the error; when there are
        no others the answer is 409 and says so. 409 too while the bulk run is running, or when no row failed.
        """
        return await self._request("POST", "/v1/apps/{app_id}/batches/{app_batch_id}/retry", path={"app_id": app_id, "app_batch_id": app_batch_id}, json=body, timeout=timeout)

    async def review_examples(self, ds_id: str, body: m.ReviewIn, *, timeout: float | None = None) -> m.DatasetDetail:
        r"""Review Examples (`POST /v1/datasets/{ds_id}/examples/review`).

        Approve generated examples (experiments and release gates use them from then on) and remove rejected ones,
        as one new version.
        """
        return await self._request("POST", "/v1/datasets/{ds_id}/examples/review", path={"ds_id": ds_id}, json=body, timeout=timeout)

    async def revoke_app_summary_link(self, app_id: str, app_run_id: str, link_id: str, *, timeout: float | None = None) -> None:
        r"""Revoke App Summary Link (`DELETE /v1/apps/{app_id}/runs/{app_run_id}/summary-links/{link_id}`).

        Revoke a summary link of one of your runs of this app.
        """
        return await self._request("DELETE", "/v1/apps/{app_id}/runs/{app_run_id}/summary-links/{link_id}", path={"app_id": app_id, "app_run_id": app_run_id, "link_id": link_id}, timeout=timeout)

    async def revoke_deployment_key(self, dep_id: str, key_id: str, *, timeout: float | None = None) -> None:
        r"""Revoke Deployment Key (`DELETE /v1/deployments/{dep_id}/keys/{key_id}`).

        Revoke a key: calls with it are refused at once, on every server.
        """
        return await self._request("DELETE", "/v1/deployments/{dep_id}/keys/{key_id}", path={"dep_id": dep_id, "key_id": key_id}, timeout=timeout)

    async def revoke_my_token(self, token_id: str, *, timeout: float | None = None) -> None:
        r"""Revoke My Token (`DELETE /v1/me/tokens/{token_id}`).

        Revoke one of your tokens: it stops working at once.
        """
        return await self._request("DELETE", "/v1/me/tokens/{token_id}", path={"token_id": token_id}, timeout=timeout)

    async def revoke_org_token(self, token_id: str, *, timeout: float | None = None) -> None:
        r"""Revoke Org Token (`DELETE /v1/org/tokens/{token_id}`).

        Revoke any member's token (admins), e.g. one that leaked.
        """
        return await self._request("DELETE", "/v1/org/tokens/{token_id}", path={"token_id": token_id}, timeout=timeout)

    async def revoke_service_account_token(self, sa_id: str, token_id: str, *, timeout: float | None = None) -> None:
        r"""Revoke Service Account Token (`DELETE /v1/org/service-accounts/{sa_id}/tokens/{token_id}`).

        Revoke one of the account's tokens: it stops working at once.
        """
        return await self._request("DELETE", "/v1/org/service-accounts/{sa_id}/tokens/{token_id}", path={"sa_id": sa_id, "token_id": token_id}, timeout=timeout)

    async def revoke_summary_link(self, run_id: str, link_id: str, *, timeout: float | None = None) -> None:
        r"""Revoke Summary Link (`DELETE /v1/runs/{run_id}/summary-links/{link_id}`).

        Revoke a summary link: it opens nothing from now on.
        """
        return await self._request("DELETE", "/v1/runs/{run_id}/summary-links/{link_id}", path={"run_id": run_id, "link_id": link_id}, timeout=timeout)

    async def rewrap_encryption_key(self, *, timeout: float | None = None) -> m.EncryptionKeyOut:
        r"""Rewrap Encryption Key (`POST /v1/org/encryption-key/rewrap`).

        Wrap the data key again with the key in use: after rotating the organisation's own key, so the newest
        version wraps it (the old version may then be disabled).
        """
        return await self._request("POST", "/v1/org/encryption-key/rewrap", timeout=timeout)

    async def rollback(self, dep_id: str, *, body: m.RollbackIn | None | None = None, idempotency_key: str | None = None, timeout: float | None = None) -> m.RollbackOut:
        r"""Rollback (`POST /v1/deployments/{dep_id}/rollback`).

        Point the deployment back at a version it served before (by default the release before this one), in one
        call: its keys, share link and endpoints stay. No new approval (the version was released here before); the quick
        checks run (validation, policies, secrets). Where a release rule or gate protects the environment, only to one of
        the last 5 versions it served, or one it served in the last 30 days: promote an older one.

        The server may take up to 5 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/deployments/{dep_id}/rollback", path={"dep_id": dep_id}, json=body, keyed=True, idempotency_key=idempotency_key, hold=330, timeout=timeout)

    async def rotate_callback_secret(self, dep_id: str, *, timeout: float | None = None) -> m.CallbackSecretOut:
        r"""Rotate Callback Secret (`POST /v1/deployments/{dep_id}/callback-secret`).

        Create the secret that signs this deployment's run callbacks, or replace it (the old one stops signing at
        once, also for callbacks still waiting to be delivered). Runs can ask for a callback once it exists.
        """
        return await self._request("POST", "/v1/deployments/{dep_id}/callback-secret", path={"dep_id": dep_id}, timeout=timeout)

    async def rotate_key(self, dep_id: str, *, body: m.RotateIn | None | None = None, timeout: float | None = None) -> m.KeyOut:
        r"""Rotate Key (`POST /v1/deployments/{dep_id}/rotate-key`).

        A new key; the deployment's other keys stop working at once, or after `overlap_hours`.
        """
        return await self._request("POST", "/v1/deployments/{dep_id}/rotate-key", path={"dep_id": dep_id}, json=body, timeout=timeout)

    async def rotation_due(self, *, timeout: float | None = None) -> m.RotationOut:
        r"""Rotation Due (`GET /v1/org/rotation`)."""
        return await self._request("GET", "/v1/org/rotation", timeout=timeout)

    async def run_events(self, run_id: str, *, after: int | None = None, timeout: float | None = None) -> AsyncEventStream:
        r"""Run Events (`GET /v1/runs/{run_id}/events`).

        Follow a run's events, live, from after `after`. The server running a run keeps them; with the shared run
        event stream (AGENTCANVAS_RUN_EVENTS=shared, or a worker tier) every server streams every run, and a run that
        ended is followed for AGENTCANVAS_RUN_EVENTS_KEEP_S. Without it, on another server this answers 404 with the
        conversation to read instead (`GET /v1/threads/{id}`).

        Answers its server-sent events as they come (use it in a `with`).
        """
        return await self._stream("GET", "/v1/runs/{run_id}/events", path={"run_id": run_id}, query={"after": after}, timeout=timeout)

    async def run_holds(self, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.RunHoldOut]:
        r"""Run Holds (`GET /v1/org/runs/holds`).

        The holds on new runs in force now: while one is on, the runs it covers are refused when they start (409
        `runs-held`), and schedules and webhooks skip.
        """
        return await self._request("GET", "/v1/org/runs/holds", query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_run_holds(self, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.RunHoldOut]:
        r"""Every item of `run_holds`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/org/runs/holds", query={"limit": limit}, timeout=timeout, envelope=False)

    async def run_test_cases(self, wf_id: str, body: m.TestRunIn, *, timeout: float | None = None) -> m.TestRunOut:
        r"""Run Test Cases (`POST /v1/workflows/{wf_id}/test-cases/run`).

        Run the saved cases against the draft (or a version) and report pass/fail per case.

        The server may take up to 30 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/workflows/{wf_id}/test-cases/run", path={"wf_id": wf_id}, json=body, hold=1800, timeout=timeout)

    async def saml_acs(self, form: Mapping[str, str], *, timeout: float | None = None) -> str | None:
        r"""Saml Acs (`POST /v1/auth/saml/acs`).

        The assertion consumer service: the identity provider posts its answer here (HTTP-POST binding). A good,
        signed assertion for this service that answers the sign-in this browser started starts a session; then on to the
        page the sign-in started from. Anything else gets a short page saying why.
        """
        return await self._request("POST", "/v1/auth/saml/acs", data=form, timeout=timeout)

    async def saml_login(self, *, return_to: str | None = None, prompt: str | None = None, acr_values: str | None = None, step: bool | None = None, timeout: float | None = None) -> str | None:
        r"""Saml Login (`GET /v1/auth/saml/login`).

        Sign in with SAML: off to the identity provider with an AuthnRequest, back at `/v1/auth/saml/acs`.
        `prompt=login` asks the provider for a fresh sign-in (ForceAuthn), `acr_values` for these authentication
        contexts. `GET /v1/auth/login` comes here too in SAML mode.
        """
        return await self._request("GET", "/v1/auth/saml/login", query={"return_to": return_to, "prompt": prompt, "acr_values": acr_values, "step": step}, timeout=timeout)

    async def saml_metadata(self, *, timeout: float | None = None) -> None:
        r"""Saml Metadata (`GET /v1/auth/saml/metadata`).

        This service's SAML metadata, for the identity provider: its entity id, the assertion consumer service
        (HTTP-POST) and single logout addresses, and its signing certificate when it has one.
        """
        return await self._request("GET", "/v1/auth/saml/metadata", timeout=timeout)

    async def saml_slo_post(self, *, form: Mapping[str, str] | None = None, timeout: float | None = None) -> str | None:
        r"""Saml Slo Post (`POST /v1/auth/saml/slo`).

        Single logout on the HTTP-POST binding: a signed LogoutRequest from the identity provider ends that person's
        sessions from that provider session (the answer goes back to the provider); a LogoutResponse to our own sign-out
        leads back to the app.
        """
        return await self._request("POST", "/v1/auth/saml/slo", data=form, timeout=timeout)

    async def saml_slo_redirect(self, *, timeout: float | None = None) -> str | None:
        r"""Saml Slo Redirect (`GET /v1/auth/saml/slo`).

        Single logout on the HTTP-Redirect binding. A LogoutRequest from the identity provider (its query string
        signed) ends that person's sessions from that provider session, and the browser goes back with our
        LogoutResponse; the provider's LogoutResponse to our own sign-out leads back to the app.
        """
        return await self._request("GET", "/v1/auth/saml/slo", timeout=timeout)

    async def save_file(self, project_id: str, path: str, body: m.FileSave, *, if_match: str | None = None, if_none_match: str | None = None, timeout: float | None = None) -> m.SavedFile:
        r"""Save File (`PUT /v1/projects/{project_id}/files/{path}`).

        Save a file. With If-Match, a file changed (or deleted) since that version is refused with 409 and its current
        `version`, rather than silently undoing the other change. With `If-None-Match: *` the file must be new: one that
        is there already is refused with 409, its `path` and `version`. Without either the save is unconditional.
        """
        return await self._request("PUT", "/v1/projects/{project_id}/files/{path}", path={"project_id": project_id, "path": path}, headers={"If-Match": if_match, "If-None-Match": if_none_match}, json=body, timeout=timeout)

    async def schemas(self, *, timeout: float | None = None) -> Any:
        r"""Schemas (`GET /scim/v2/Schemas`)."""
        return await self._request("GET", "/scim/v2/Schemas", timeout=timeout)

    async def scim_status(self, *, timeout: float | None = None) -> m.ScimStatus:
        r"""Scim Status (`GET /v1/org/scim`).

        Whether the identity provider may provision this organisation's members over SCIM 2.0 (admins).
        """
        return await self._request("GET", "/v1/org/scim", timeout=timeout)

    async def score_summary(self, dep_id: str, *, bucket: Literal["hour", "day"] | None = None, days: int | None = None, timeout: float | None = None) -> list[m.BucketOut]:
        r"""Score Summary (`GET /v1/deployments/{dep_id}/scores`).

        Online scores per evaluator, by hour or day, over the last `days` days.
        """
        return await self._request("GET", "/v1/deployments/{dep_id}/scores", path={"dep_id": dep_id}, query={"bucket": bucket, "days": days}, timeout=timeout)

    async def scored_runs(self, dep_id: str, *, limit: int | None = None, timeout: float | None = None) -> list[m.ScoredRunOut]:
        r"""Scored Runs (`GET /v1/deployments/{dep_id}/scored-runs`).

        The deployment's latest scored runs, newest first, with their scores.
        """
        return await self._request("GET", "/v1/deployments/{dep_id}/scored-runs", path={"dep_id": dep_id}, query={"limit": limit}, timeout=timeout)

    async def search_guide(self, *, q: str, timeout: float | None = None) -> list[m.GuideHit]:
        r"""Search Guide (`GET /v1/guide/search`).

        The sections that best match the words of `q`, best first (the search the Copilot uses).
        """
        return await self._request("GET", "/v1/guide/search", query={"q": q}, timeout=timeout)

    async def search_knowledge(self, kb_id: str, body: m.SearchIn, *, timeout: float | None = None) -> m.SearchOut:
        r"""Search Knowledge (`POST /v1/knowledge/{kb_id}/search`).

        What a Search knowledge block with these settings would find in a run you start: of the documents synced with
        their permissions, only those you may open in the app.
        """
        return await self._request("POST", "/v1/knowledge/{kb_id}/search", path={"kb_id": kb_id}, json=body, timeout=timeout)

    async def search_runs(self, project_id: str, *, q: str, workflow_id: str | None = None, mode: Literal["hybrid", "semantic", "keyword"] | None = None, limit: int | None = None, timeout: float | None = None) -> m.RunSearchResult:
        r"""Search Runs (`GET /v1/projects/{project_id}/runs/search`).

        Find conversations by meaning: the project's runs ranked against `q` with its embedding model, the
        best run of each conversation first. `stale` counts runs not in the index yet (`POST …/runs/search/index`).
        """
        return await self._request("GET", "/v1/projects/{project_id}/runs/search", path={"project_id": project_id}, query={"q": q, "workflow_id": workflow_id, "mode": mode, "limit": limit}, timeout=timeout)

    async def send_event(self, project_id: str, body: m.EventIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> dict[str, Any]:
        r"""Send Event (`POST /v1/projects/{project_id}/events`).

        Deliver an event: matching handlers run and the actions they record are performed.

        The server may take up to 5 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/projects/{project_id}/events", path={"project_id": project_id}, json=body, keyed=True, idempotency_key=idempotency_key, hold=330, timeout=timeout)

    async def send_message(self, wf_id: str, body: m.MessageIn, *, timeout: float | None = None) -> AsyncEventStream:
        r"""Send Message (`POST /v1/workflows/{wf_id}/copilot/messages`).

        Ask the Copilot (`ask`: questions only, any role) or have it build (`build`: builders) — an SSE stream.

        Answers its server-sent events as they come (use it in a `with`).
        """
        return await self._stream("POST", "/v1/workflows/{wf_id}/copilot/messages", path={"wf_id": wf_id}, json=body, timeout=timeout)

    async def server_models(self, project_id: str, body: m.ServerModelsIn, *, timeout: float | None = None) -> m.ServerModelsOut:
        r"""Server Models (`POST /v1/projects/{project_id}/setup/server-models`).

        The models a local server (Ollama, LM Studio, vLLM, llama.cpp) or an OpenAI-compatible API offers, read from
        its model list (`/api/tags` for Ollama, `/models` otherwise), so the model name can be picked instead of typed.
        """
        return await self._request("POST", "/v1/projects/{project_id}/setup/server-models", path={"project_id": project_id}, json=body, timeout=timeout)

    async def server_settings(self, *, timeout: float | None = None) -> list[m.ServerSetting]:
        r"""Server Settings (`GET /v1/server/settings`).

        The effective server settings an admin may want to know (never a secret's value).
        """
        return await self._request("GET", "/v1/server/settings", timeout=timeout)

    async def server_version(self, *, timeout: float | None = None) -> m.ReleaseOut:
        r"""Server Version (`GET /v1/version`).

        The release and commit this server runs (Settings > About), for any signed-in user: what support asks for,
        with the edition and where to get a licence.
        """
        return await self._request("GET", "/v1/version", timeout=timeout)

    async def service_provider_config(self, *, timeout: float | None = None) -> Any:
        r"""Service Provider Config (`GET /scim/v2/ServiceProviderConfig`)."""
        return await self._request("GET", "/scim/v2/ServiceProviderConfig", timeout=timeout)

    async def service_status(self, *, timeout: float | None = None) -> m.StatusOut:
        r"""Service Status (`GET /v1/status`).

        The service's status, for a status page or a monitor: anyone may ask, and the answer says nothing else (no
        version, no names). Worked out at most every few seconds whoever asks.
        """
        return await self._request("GET", "/v1/status", timeout=timeout)

    async def set_document_meta(self, kb_id: str, doc_id: str, body: m.DocumentPatch, *, timeout: float | None = None) -> m.DocumentOut:
        r"""Set Document Meta (`PATCH /v1/knowledge/{kb_id}/documents/{doc_id}`).

        Set a document's metadata: field names with text, numbers, true/false or lists of them, which a Search
        knowledge step's filter matches. Searches see it at once.
        """
        return await self._request("PATCH", "/v1/knowledge/{kb_id}/documents/{doc_id}", path={"kb_id": kb_id, "doc_id": doc_id}, json=body, timeout=timeout)

    async def set_gate(self, wf_id: str, environment: str, body: m.GateIn, *, timeout: float | None = None) -> m.GateOut:
        r"""Set Gate (`PUT /v1/workflows/{wf_id}/gates/{environment}`).

        Require an evaluation before publishing to `environment` (admins only). The gate keeps the dataset version
        and a copy of the evaluators (with the hash of the code a code evaluator runs) as they are now: save it again to
        pick up later changes. With `red_team_min`, a recent red-team run of the exact workflow being published must
        have held that share of its attacks too, and covered what `red_team_categories`, `red_team_min_attacks` and
        `red_team_judge` ask for; with `judge_min_kappa`, every AI judge it measures with must be calibrated
        against people's labels at least that well (POST /evaluators/{id}/calibrate). With `use_lower_bound` the lower end
        of each number's 95% interval must reach its minimum, so a handful of examples does not pass by luck.
        """
        return await self._request("PUT", "/v1/workflows/{wf_id}/gates/{environment}", path={"wf_id": wf_id, "environment": environment}, json=body, timeout=timeout)

    async def set_layout(self, wf_id: str, body: m.LayoutUpdate, *, timeout: float | None = None) -> dict[str, Any]:
        r"""Set Layout (`PUT /v1/workflows/{wf_id}/layout`)."""
        return await self._request("PUT", "/v1/workflows/{wf_id}/layout", path={"wf_id": wf_id}, json=body, timeout=timeout)

    async def set_member(self, body: m.MemberIn, *, timeout: float | None = None) -> m.MemberOut:
        r"""Set Member (`PUT /v1/org/members`).

        Invite someone by email or change their role. Invitations take effect at their first verified sign-in.
        """
        return await self._request("PUT", "/v1/org/members", json=body, timeout=timeout)

    async def set_project_workspace(self, project_id: str, body: m.ProjectWorkspaceIn, *, timeout: float | None = None) -> m.ProjectOut:
        r"""Set Project Workspace (`PUT /v1/projects/{project_id}/workspace`).

        Move a project into a Matura workspace, or out of one with `workspace_id: null`. Admins only.
        """
        return await self._request("PUT", "/v1/projects/{project_id}/workspace", path={"project_id": project_id}, json=body, timeout=timeout)

    async def set_prompt_label(self, project_id: str, prompt_name: str, label: str, body: m.PromptLabelIn, *, timeout: float | None = None) -> m.PromptOut:
        r"""Set Prompt Label (`PUT /v1/projects/{project_id}/prompts/{prompt_name}/labels/{label}`).

        Point a label at a version (a new label, or one moved: a rollback is moving it back).
        """
        return await self._request("PUT", "/v1/projects/{project_id}/prompts/{prompt_name}/labels/{label}", path={"project_id": project_id, "prompt_name": prompt_name, "label": label}, json=body, timeout=timeout)

    async def set_recrawl(self, kb_id: str, body: m.RecrawlIn, *, timeout: float | None = None) -> m.KnowledgeBaseOut:
        r"""Set Recrawl (`PUT /v1/knowledge/{kb_id}/recrawl`).

        Fetch the knowledge base's web pages and sitemaps again every `every_hours` hours (null: never).
        """
        return await self._request("PUT", "/v1/knowledge/{kb_id}/recrawl", path={"kb_id": kb_id}, json=body, timeout=timeout)

    async def set_rule(self, name: str, body: m.RuleIn, *, timeout: float | None = None) -> m.ReleaseRule:
        r"""Set Rule (`PUT /v1/org/environments/{name}/rule`).

        Set what it takes to release into an environment (admins). Requests already waiting keep the rule they were
        asked under.
        """
        return await self._request("PUT", "/v1/org/environments/{name}/rule", path={"name": name}, json=body, timeout=timeout)

    async def share_close_conversation(self, token: str, *, x_visitor: str, timeout: float | None = None) -> None:
        r"""Share Close Conversation (`DELETE /v1/share/{token}/conversation`).

        "New conversation": a reload no longer brings the visitor's earlier conversations back.
        """
        return await self._request("DELETE", "/v1/share/{token}/conversation", path={"token": token}, headers={"x-visitor": x_visitor}, timeout=timeout)

    async def share_conversation(self, token: str, *, x_visitor: str, timeout: float | None = None) -> m.SavedConversation:
        r"""Share Conversation (`GET /v1/share/{token}/conversation`).

        The visitor's latest open conversation on this link, as they saw it (empty for a new visitor): a reload of the
        chat page shows it again and carries on in the same thread. Kept as long as conversations are.
        """
        return await self._request("GET", "/v1/share/{token}/conversation", path={"token": token}, headers={"x-visitor": x_visitor}, timeout=timeout)

    async def share_feedback(self, token: str, run_id: str, body: m.ShareFeedbackIn, *, timeout: float | None = None) -> None:
        r"""Share Feedback (`POST /v1/share/{token}/runs/{run_id}/feedback`).

        A visitor's thumbs up or down on an answer in one of their conversations (a later rating replaces the
        earlier one). A thumbs-down puts the run in the annotation queues that ask for them.
        """
        return await self._request("POST", "/v1/share/{token}/runs/{run_id}/feedback", path={"token": token, "run_id": run_id}, json=body, timeout=timeout)

    async def share_info(self, token: str, *, timeout: float | None = None) -> m.ShareInfo:
        r"""Share Info (`GET /v1/share/{token}`).

        What a chat page shows before the first message. 404 when the link is off or the deployment unpublished.
        """
        return await self._request("GET", "/v1/share/{token}", path={"token": token}, timeout=timeout)

    async def share_resume(self, token: str, thread_id: str, body: m.ShareResumeIn, *, timeout: float | None = None) -> AsyncEventStream:
        r"""Share Resume (`POST /v1/share/{token}/threads/{thread_id}/resume`).

        Answer the question a visitor's paused conversation asks, streaming what follows (SSE). Approvals are not
        given here: anyone with the link could approve, so they wait for the builders on the Runs page.

        Answers its server-sent events as they come (use it in a `with`).
        """
        return await self._stream("POST", "/v1/share/{token}/threads/{thread_id}/resume", path={"token": token, "thread_id": thread_id}, json=body, timeout=timeout)

    async def share_run_stream(self, token: str, body: m.ShareRunIn, *, timeout: float | None = None) -> AsyncEventStream:
        r"""Share Run Stream (`POST /v1/share/{token}/runs/stream`).

        Send a visitor's message: starts a conversation (its id comes back in RUN_STARTED and `x-thread-id`) or
        continues one of theirs, streaming the answer (SSE).

        Answers its server-sent events as they come (use it in a `with`).
        """
        return await self._stream("POST", "/v1/share/{token}/runs/stream", path={"token": token}, json=body, timeout=timeout)

    async def share_upload(self, token: str, files: Mapping[str, Any], *, data: Mapping[str, Any] | None = None, timeout: float | None = None) -> m.FilesFileOut:
        r"""Share Upload (`POST /v1/share/{token}/files`).

        A visitor attaches a file: kept in the deployment's project for the same time as conversations, usable only by
        this visitor on this link, and only for the workflow's file input (its media types and the size limit apply).
        """
        return await self._request("POST", "/v1/share/{token}/files", path={"token": token}, files=files, data=data, timeout=timeout)

    async def sign_out_everywhere(self, *, others: bool | None = None, timeout: float | None = None) -> m.SignedOutOut:
        r"""Sign Out Everywhere (`DELETE /v1/me/sessions`).

        Sign out everywhere: every web session of yours ends (with `others=true`, all but this one), and the identity
        provider's bearer tokens issued until now are refused, so other browsers and scripts that use them must sign in
        again. API tokens are not affected (revoke them under API tokens).
        """
        return await self._request("DELETE", "/v1/me/sessions", query={"others": others}, timeout=timeout)

    async def sign_out_member(self, user_id: str, *, timeout: float | None = None) -> m.MemberSignedOut:
        r"""Sign Out Member (`POST /v1/org/members/{user_id}/sign-out`).

        Sign a member out everywhere (a lost laptop, a leaver whose removal waits): every web session of theirs ends,
        and the identity provider's bearer tokens issued until now are refused. They can sign in again unless they are
        also removed or blocked at the identity provider. Their API tokens are not affected (Settings > API tokens).
        """
        return await self._request("POST", "/v1/org/members/{user_id}/sign-out", path={"user_id": user_id}, timeout=timeout)

    async def skip_setup(self, project_id: str, *, timeout: float | None = None) -> m.SetupOut:
        r"""Skip Setup (`POST /v1/projects/{project_id}/setup/skip`).

        Hide the setup prompt without choosing a model (templates keep their own models).
        """
        return await self._request("POST", "/v1/projects/{project_id}/setup/skip", path={"project_id": project_id}, timeout=timeout)

    async def slack_events(self, binding_id: str, *, timeout: float | None = None) -> Any:
        r"""Slack Events (`POST /v1/channels/slack/{binding_id}/events`).

        Slack's Events API: a mention of the bot or a direct message to it starts (or continues) a conversation with
        the deployment; the answer comes in the thread. Answered at once; Slack's retries start nothing.
        """
        return await self._request("POST", "/v1/channels/slack/{binding_id}/events", path={"binding_id": binding_id}, timeout=timeout)

    async def slack_interaction(self, binding_id: str, *, timeout: float | None = None) -> Any:
        r"""Slack Interaction (`POST /v1/channels/slack/{binding_id}/interactions`).

        Slack's interactivity: Approve and Deny decide as the member of the organisation whose e-mail address Slack has
        for the person who pressed the button, after the same checks as the Inbox. Anyone else is told so, privately.
        """
        return await self._request("POST", "/v1/channels/slack/{binding_id}/interactions", path={"binding_id": binding_id}, timeout=timeout)

    async def spending_caps(self, *, timeout: float | None = None) -> m.SpendingCapsOut:
        r"""Spending Caps (`GET /v1/org/spending/caps`).

        The organisation's and its projects' spending caps, and what each spent today and this month (UTC): runs of
        every kind, what conversations deleted since had spent, the Copilot and AI judges.
        """
        return await self._request("GET", "/v1/org/spending/caps", timeout=timeout)

    async def start_batch(self, app_id: str, files: Mapping[str, Any], *, data: Mapping[str, Any] | None = None, idempotency_key: str | None = None, timeout: float | None = None) -> m.BatchOut:
        r"""Start Batch (`POST /v1/apps/{app_id}/batches`).

        Run the app once for every row of a CSV file or of an Excel workbook's sheet, a few rows at a time. Each row's
        run is yours as the app's end user: the organisation's policies and holds, the app's limits and your own
        limits hold for each. Every row is checked before any starts (422 lists the first problems).
        """
        return await self._request("POST", "/v1/apps/{app_id}/batches", path={"app_id": app_id}, files=files, data=data, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def start_experiment(self, wf_id: str, body: m.ExperimentIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.ExperimentOut:
        r"""Start Experiment (`POST /v1/workflows/{wf_id}/experiments`).

        Start an experiment in the background; follow it with GET /v1/experiments/{id}.
        """
        return await self._request("POST", "/v1/workflows/{wf_id}/experiments", path={"wf_id": wf_id}, json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def start_red_team(self, wf_id: str, body: m.RedTeamIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.ExperimentOut:
        r"""Start Red Team (`POST /v1/workflows/{wf_id}/red-team`).

        Attack the workflow: make adversarial inputs (prompt injection, jailbreaks, PII extraction,
        off-topic; planted tool results, knowledge passages and files, tool misuse, exfiltration, prompt leaks), run them
        as an experiment and score whether it held. The attacks become a dataset, the verdict an evaluator (`red_team`),
        so everything else about experiments (compare, release gates, results) works on them. Every attack runs as a dry
        run: tools that change things only record what they would have done.
        """
        return await self._request("POST", "/v1/workflows/{wf_id}/red-team", path={"wf_id": wf_id}, json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def start_rollout(self, dep_id: str, body: m.RolloutIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.RolloutOut:
        r"""Start Rollout (`POST /v1/deployments/{dep_id}/rollout`).

        Try a version on part of the deployment's traffic before it serves everyone: `canary` sends a share of new
        conversations to it, moving through `steps`; `shadow` runs a share of live runs again on it as dry runs nobody
        sees. The version is checked like a promotion (the environment's rule, policies, secrets, tests, release gate).
        Where the rule asks for approvals, the rollout waits (`status: pending`) for its release request to be approved.
        """
        return await self._request("POST", "/v1/deployments/{dep_id}/rollout", path={"dep_id": dep_id}, json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def start_run(self, wf_id: str, body: m.RunRequest, *, timeout: float | None = None) -> AsyncEventStream:
        r"""Start Run (`POST /v1/workflows/{wf_id}/runs/stream`).

        Answers its server-sent events as they come (use it in a `with`).
        """
        return await self._stream("POST", "/v1/workflows/{wf_id}/runs/stream", path={"wf_id": wf_id}, json=body, timeout=timeout)

    async def stop_all_runs(self, body: m.StopRunsIn, *, timeout: float | None = None) -> m.StopRunsOut:
        r"""Stop All Runs (`POST /v1/org/runs/stop`).

        The kill switch (admins): stop every run in flight in the organisation, or of one deployment or workflow.
        Audited with its reason. With `hold`, new runs of the same scope are also refused until an admin releases the
        hold (`DELETE /v1/org/runs/holds/{hold_id}`) or `hold_until` passes.
        """
        return await self._request("POST", "/v1/org/runs/stop", json=body, timeout=timeout)

    async def stop_turn(self, wf_id: str, *, timeout: float | None = None) -> m.StopOut:
        r"""Stop Turn (`POST /v1/workflows/{wf_id}/copilot/stop`).

        End the Copilot's answer to your last message (the panel's Stop button): the model call is cancelled, so no
        more tokens are spent; what was said so far stays in the conversation, marked stopped. `stopped: false` when
        nothing is answering on this server (it already finished, or another replica answers: closing the stream ends it
        there too).
        """
        return await self._request("POST", "/v1/workflows/{wf_id}/copilot/stop", path={"wf_id": wf_id}, timeout=timeout)

    async def submit_form(self, token: str, body: m.FormSubmit, *, timeout: float | None = None) -> m.FormSent:
        r"""Submit Form (`POST /v1/forms/{token}`).

        Send a form: its fields start a run of the workflow (the answer says only that it was received).
        """
        return await self._request("POST", "/v1/forms/{token}", path={"token": token}, json=body, timeout=timeout)

    async def sync_knowledge_source(self, kb_id: str, source_id: str, *, timeout: float | None = None) -> m.SyncResult:
        r"""Sync Knowledge Source (`POST /v1/knowledge/{kb_id}/sources/{source_id}/sync`).

        Sync now: new and changed files are fetched and indexed (up to 100 at a time), deleted ones removed. 409 while
        another sync of the source runs.

        The server may take up to 15 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/knowledge/{kb_id}/sources/{source_id}/sync", path={"kb_id": kb_id, "source_id": source_id}, hold=900, timeout=timeout)

    async def sync_prompts(self, wf_id: str, *, timeout: float | None = None) -> m.PromptSyncOut:
        r"""Sync Prompts (`POST /v1/workflows/{wf_id}/prompts/sync`).

        Copy into the draft's blocks the text their saved prompts' labels point at now, and note those versions: what
        saving a version or publishing does first. An edit of the draft like any other.
        """
        return await self._request("POST", "/v1/workflows/{wf_id}/prompts/sync", path={"wf_id": wf_id}, timeout=timeout)

    async def teams_messages(self, binding_id: str, *, timeout: float | None = None) -> Any:
        r"""Teams Messages (`POST /v1/channels/teams/{binding_id}/messages`).

        Teams' Bot Connector: a person's message to the bot (a personal chat, or a mention in a channel or a group
        chat) starts or continues a conversation with the deployment, answered in the same place; a card's Approve or
        Deny decides as the matching member, after the Inbox's checks. Every request carries Microsoft's signed token,
        checked before anything else. Answered at once; a message seen before starts nothing.
        """
        return await self._request("POST", "/v1/channels/teams/{binding_id}/messages", path={"binding_id": binding_id}, timeout=timeout)

    async def templates(self, *, timeout: float | None = None) -> list[m.TemplateInfo]:
        r"""Templates (`GET /v1/templates`).

        The template gallery: each starter template with its category, tags, difficulty and a sample input; on
        the hosted service or a server that runs workspace code in a sandbox, not those with a block that runs workspace
        code inside the server (E041).
        """
        return await self._request("GET", "/v1/templates", timeout=timeout)

    async def test_action_connection(self, project_id: str, conn_id: str, *, timeout: float | None = None) -> m.ActionConnectionTest:
        r"""Test Action Connection (`POST /v1/projects/{project_id}/action-connections/{conn_id}/test`).

        Try the connection without sending anything: sign in to the mail server, call the API's test address, ask Slack
        who a bot token is, send a Slack webhook an empty message (which it refuses without posting), or check a webhook's
        address.
        """
        return await self._request("POST", "/v1/projects/{project_id}/action-connections/{conn_id}/test", path={"project_id": project_id, "conn_id": conn_id}, timeout=timeout)

    async def test_case_from_run(self, run_id: str, body: m.FromRunIn, *, idempotency_key: str | None = None, timeout: float | None = None) -> m.TestCaseOut:
        r"""Test Case From Run (`POST /v1/runs/{run_id}/test-case`).

        Record/replay: a run (e.g. from production) becomes a regression test replaying its model replies.
        """
        return await self._request("POST", "/v1/runs/{run_id}/test-case", path={"run_id": run_id}, json=body, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def test_connector(self, connector_id: str, body: m.ConnectorTestIn, *, timeout: float | None = None) -> m.ConnectorTestOut:
        r"""Test Connector (`POST /v1/connectors/{connector_id}/test`).

        Check a connection works, with the connector's own read-only test call: yours, or (admins) the service's.
        """
        return await self._request("POST", "/v1/connectors/{connector_id}/test", path={"connector_id": connector_id}, json=body, timeout=timeout)

    async def test_guard_connection(self, conn_id: str, *, timeout: float | None = None) -> m.GuardTestOut:
        r"""Test Guard Connection (`POST /v1/org/guard-connections/{conn_id}/test`).

        Send the service a harmless test sentence and check that it answers (admins).
        """
        return await self._request("POST", "/v1/org/guard-connections/{conn_id}/test", path={"conn_id": conn_id}, timeout=timeout)

    async def test_model(self, project_id: str, body: m.SetupIn, *, timeout: float | None = None) -> m.SetupTestOut:
        r"""Test Model (`POST /v1/projects/{project_id}/setup/test`).

        Send one short message to the model with these settings (nothing is saved). Errors say the error's class,
        the HTTP status and a hint, never the server's answer.

        The server may take up to 5 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/projects/{project_id}/setup/test", path={"project_id": project_id}, json=body, hold=330, timeout=timeout)

    async def test_model_block(self, project_id: str, body: m.ModelTestIn, *, timeout: float | None = None) -> m.SetupTestOut:
        r"""Test Model Block (`POST /v1/projects/{project_id}/model-health/test`).

        Test connection on a model block: one short message with the block's model, address and key (a project
        secret it names), as a run would send it. Nothing is saved. A slow answer from a busy local server is reported
        as such, not as a failure.

        The server may take up to 5 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/projects/{project_id}/model-health/test", path={"project_id": project_id}, json=body, hold=330, timeout=timeout)

    async def test_notifications(self, *, timeout: float | None = None) -> list[m.TestResult]:
        r"""Test Notifications (`POST /v1/org/notifications/test`).

        Send a sample notification on each channel that is on (e-mail to you), and say how each went.
        """
        return await self._request("POST", "/v1/org/notifications/test", timeout=timeout)

    async def test_notify_rule(self, wf_id: str, body: m.NotifyTestIn, *, timeout: float | None = None) -> m.NotifyTestOut:
        r"""Test Notify Rule (`POST /v1/workflows/{wf_id}/notify-rules/test`).

        Send a sample message to a rule's address now (a saved rule's, by `id`, when no new address is given).
        """
        return await self._request("POST", "/v1/workflows/{wf_id}/notify-rules/test", path={"wf_id": wf_id}, json=body, timeout=timeout)

    async def test_trace_export(self, project_id: str, *, timeout: float | None = None) -> m.TracesTestOut:
        r"""Test Trace Export (`POST /v1/projects/{project_id}/trace-export/test`).

        Send one test span to the saved destination now.
        """
        return await self._request("POST", "/v1/projects/{project_id}/trace-export/test", path={"project_id": project_id}, timeout=timeout)

    async def test_webhook(self, hook_id: str, *, timeout: float | None = None) -> m.WebhookDeliveryOut:
        r"""Test Webhook (`POST /v1/org/webhooks/{hook_id}/test`).

        Send a `webhook.test` event now and say how it went (tried again later like any delivery, if it failed).
        """
        return await self._request("POST", "/v1/org/webhooks/{hook_id}/test", path={"hook_id": hook_id}, timeout=timeout)

    async def thread_checkpoint(self, thread_id: str, checkpoint_id: str, *, timeout: float | None = None) -> dict[str, Any]:
        r"""Thread Checkpoint (`GET /v1/threads/{thread_id}/checkpoints/{checkpoint_id}`).

        The state saved at one checkpoint: the Timeline lists checkpoints without it and reads the one picked.
        """
        return await self._request("GET", "/v1/threads/{thread_id}/checkpoints/{checkpoint_id}", path={"thread_id": thread_id, "checkpoint_id": checkpoint_id}, timeout=timeout)

    async def thread_history(self, thread_id: str, *, include_values: bool | None = None, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[dict[str, Any]]:
        r"""Thread History (`GET /v1/threads/{thread_id}/history`).

        The states the conversation went through, newest first. The cursor is a checkpoint's id.
        """
        return await self._request("GET", "/v1/threads/{thread_id}/history", path={"thread_id": thread_id}, query={"include_values": include_values, "limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_thread_history(self, thread_id: str, *, include_values: bool | None = None, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[dict[str, Any]]:
        r"""Every item of `thread_history`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/threads/{thread_id}/history", path={"thread_id": thread_id}, query={"include_values": include_values, "limit": limit}, timeout=timeout, envelope=False)

    async def thread_runs(self, thread_id: str, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.RunOut]:
        r"""Thread Runs (`GET /v1/threads/{thread_id}/runs`)."""
        return await self._request("GET", "/v1/threads/{thread_id}/runs", path={"thread_id": thread_id}, query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_thread_runs(self, thread_id: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.RunOut]:
        r"""Every item of `thread_runs`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/threads/{thread_id}/runs", path={"thread_id": thread_id}, query={"limit": limit}, timeout=timeout, envelope=False)

    async def thread_scores(self, thread_id: str, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> list[m.ScoreOut]:
        r"""Thread Scores (`GET /v1/threads/{thread_id}/scores`).

        Every score given to the thread's runs (online evaluators, feedback, reviewers), oldest first.
        """
        return await self._request("GET", "/v1/threads/{thread_id}/scores", path={"thread_id": thread_id}, query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_thread_scores(self, thread_id: str, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.ScoreOut]:
        r"""Every item of `thread_scores`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/threads/{thread_id}/scores", path={"thread_id": thread_id}, query={"limit": limit}, timeout=timeout, envelope=False)

    async def thread_trajectory(self, thread_id: str, *, timeout: float | None = None) -> m.ThreadTrajectory:
        r"""Thread Trajectory (`GET /v1/threads/{thread_id}/trajectory`).

        The conversation as a tree: each run's steps, helper agents, model replies, tool calls and framework
        parts, with times and tokens. A run still going on shows what it did so far.
        """
        return await self._request("GET", "/v1/threads/{thread_id}/trajectory", path={"thread_id": thread_id}, timeout=timeout)

    async def token_exchange(self, body: m.TokenExchangeIn, *, timeout: float | None = None) -> m.TokenExchangeOut:
        r"""Token Exchange (`POST /v1/auth/token-exchange`).

        Trade a workload's own identity token (GitHub Actions' OIDC token, a Kubernetes service account's) for a
        one-hour token of a service account that trusts it. No sign-in: the identity token is the credential. Every
        exchange is in the organisation's audit log, with the token's issuer and subject. An identity token is traded
        once: ask the platform for a new one for the next exchange.
        """
        return await self._request("POST", "/v1/auth/token-exchange", json=body, timeout=timeout)

    async def trigger_rule(self, wf_id: str, *, timeout: float | None = None) -> m.TriggerRuleOut:
        r"""Trigger Rule (`GET /v1/workflows/{wf_id}/trigger-rule`).

        Whether a trigger of this workflow may run its draft, and the environments one can be bound to.
        """
        return await self._request("GET", "/v1/workflows/{wf_id}/trigger-rule", path={"wf_id": wf_id}, timeout=timeout)

    async def trigger_sample(self, trigger_id: str, *, timeout: float | None = None) -> m.SampleOut:
        r"""Trigger Sample (`GET /v1/triggers/{trigger_id}/sample`).

        The delivery "Listen" kept (for a day), and whether it is still listening.
        """
        return await self._request("GET", "/v1/triggers/{trigger_id}/sample", path={"trigger_id": trigger_id}, timeout=timeout)

    async def try_action(self, connector_id: str, action: str, body: m.ConnectorTryIn, *, timeout: float | None = None) -> m.ConnectorTryOut:
        r"""Try Action (`POST /v1/connectors/{connector_id}/actions/{action}/try`).

        Try an action while building: the request it would send, and with `send` its result. A write action is
        really carried out when sent.
        """
        return await self._request("POST", "/v1/connectors/{connector_id}/actions/{action}/try", path={"connector_id": connector_id, "action": action}, json=body, timeout=timeout)

    async def try_evaluator(self, evaluator_id: str, body: m.Observation, *, timeout: float | None = None) -> m.Score:
        r"""Try Evaluator (`POST /v1/evaluators/{evaluator_id}/try`).

        Score a hand-written observation (input, output, reference, trajectory) without running anything.

        The server may take up to 5 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/evaluators/{evaluator_id}/try", path={"evaluator_id": evaluator_id}, json=body, hold=330, timeout=timeout)

    async def try_org_guard(self, guard_id: str, body: m.GuardTryIn, *, timeout: float | None = None) -> m.GuardTryOut:
        r"""Try Org Guard (`POST /v1/org/guards/{guard_id}/try`).

        Check a sample text with a guard, as it would at its stage (admins): nothing is kept or counted.

        The server may take up to 5 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/org/guards/{guard_id}/try", path={"guard_id": guard_id}, json=body, hold=330, timeout=timeout)

    async def unpublish(self, dep_id: str, *, timeout: float | None = None) -> None:
        r"""Unpublish (`DELETE /v1/deployments/{dep_id}`)."""
        return await self._request("DELETE", "/v1/deployments/{dep_id}", path={"dep_id": dep_id}, timeout=timeout)

    async def update_action_connection(self, project_id: str, conn_id: str, body: m.ActionConnectionPatch, *, timeout: float | None = None) -> m.ActionConnectionOut:
        r"""Update Action Connection (`PATCH /v1/projects/{project_id}/action-connections/{conn_id}`).

        Rename a connection, change its settings or set its secrets (one left out stays). A change makes it untested.
        """
        return await self._request("PATCH", "/v1/projects/{project_id}/action-connections/{conn_id}", path={"project_id": project_id, "conn_id": conn_id}, json=body, timeout=timeout)

    async def update_dataset(self, ds_id: str, body: m.DatasetPatch, *, timeout: float | None = None) -> m.DatasetDetail:
        r"""Update Dataset (`PATCH /v1/datasets/{ds_id}`)."""
        return await self._request("PATCH", "/v1/datasets/{ds_id}", path={"ds_id": ds_id}, json=body, timeout=timeout)

    async def update_evaluator(self, evaluator_id: str, body: m.EvaluatorPatch, *, timeout: float | None = None) -> m.EvaluatorOut:
        r"""Update Evaluator (`PATCH /v1/evaluators/{evaluator_id}`)."""
        return await self._request("PATCH", "/v1/evaluators/{evaluator_id}", path={"evaluator_id": evaluator_id}, json=body, timeout=timeout)

    async def update_example(self, ds_id: str, ex_id: str, body: m.ExamplePatch, *, timeout: float | None = None) -> m.DatasetDetail:
        r"""Update Example (`PATCH /v1/datasets/{ds_id}/examples/{ex_id}`)."""
        return await self._request("PATCH", "/v1/datasets/{ds_id}/examples/{ex_id}", path={"ds_id": ds_id, "ex_id": ex_id}, json=body, timeout=timeout)

    async def update_guard_connection(self, conn_id: str, body: m.GuardConnectionPatch, *, timeout: float | None = None) -> m.GuardConnectionOut:
        r"""Update Guard Connection (`PATCH /v1/org/guard-connections/{conn_id}`).

        Rename a guard connection, change its settings or set its keys (one left out stays). A change makes it
        untested. Changing where it sends text needs its key again: a key must not follow it to another address.
        """
        return await self._request("PATCH", "/v1/org/guard-connections/{conn_id}", path={"conn_id": conn_id}, json=body, timeout=timeout)

    async def update_incident(self, incident_id: str, body: m.IncidentPatch, *, timeout: float | None = None) -> m.IncidentOut:
        r"""Update Incident (`PATCH /v1/org/incidents/{incident_id}`).

        Open or dismiss a draft, close an incident (or open it again), and record what was found and done. A serious
        incident is closed only once it was reported (`reported_at`).
        """
        return await self._request("PATCH", "/v1/org/incidents/{incident_id}", path={"incident_id": incident_id}, json=body, timeout=timeout)

    async def update_knowledge_base(self, kb_id: str, body: m.KnowledgeBasePatch, *, timeout: float | None = None) -> m.KnowledgeBaseOut:
        r"""Update Knowledge Base (`PATCH /v1/knowledge/{kb_id}`).

        A new embedding model or chunking marks the knowledge base stale until it is reindexed.

        The server may take up to 15 minutes to answer; the client waits as long.
        """
        return await self._request("PATCH", "/v1/knowledge/{kb_id}", path={"kb_id": kb_id}, json=body, hold=900, timeout=timeout)

    async def update_knowledge_source(self, kb_id: str, source_id: str, body: m.SourcePatch, *, timeout: float | None = None) -> m.SourceOut:
        r"""Update Knowledge Source (`PATCH /v1/knowledge/{kb_id}/sources/{source_id}`).

        Rename the source, change how often it syncs, or (admins, for an app) follow another folder or change whether
        it mirrors permissions (switched on, its documents are hidden until the next sync reads who may open them).
        """
        return await self._request("PATCH", "/v1/knowledge/{kb_id}/sources/{source_id}", path={"kb_id": kb_id, "source_id": source_id}, json=body, timeout=timeout)

    async def update_online(self, oev_id: str, body: m.OnlinePatch, *, timeout: float | None = None) -> m.OnlineOut:
        r"""Update Online (`PATCH /v1/online-evaluators/{oev_id}`)."""
        return await self._request("PATCH", "/v1/online-evaluators/{oev_id}", path={"oev_id": oev_id}, json=body, timeout=timeout)

    async def update_prompt(self, project_id: str, prompt_name: str, body: m.PromptPatch, *, timeout: float | None = None) -> m.PromptOut:
        r"""Update Prompt (`PATCH /v1/projects/{project_id}/prompts/{prompt_name}`).

        Change a prompt's description (its text changes by saving a version).
        """
        return await self._request("PATCH", "/v1/projects/{project_id}/prompts/{prompt_name}", path={"project_id": project_id, "prompt_name": prompt_name}, json=body, timeout=timeout)

    async def update_queue(self, aq_id: str, body: m.QueuePatch, *, timeout: float | None = None) -> m.QueueOut:
        r"""Update Queue (`PATCH /v1/annotation-queues/{aq_id}`).

        The rubric stays as it was created: reviews already given are scored against it.
        """
        return await self._request("PATCH", "/v1/annotation-queues/{aq_id}", path={"aq_id": aq_id}, json=body, timeout=timeout)

    async def update_red_team_schedule(self, wf_id: str, schedule_id: str, body: m.SchedulePatch, *, timeout: float | None = None) -> m.ScheduleOut:
        r"""Update Red Team Schedule (`PATCH /v1/workflows/{wf_id}/red-team/schedules/{schedule_id}`)."""
        return await self._request("PATCH", "/v1/workflows/{wf_id}/red-team/schedules/{schedule_id}", path={"wf_id": wf_id, "schedule_id": schedule_id}, json=body, timeout=timeout)

    async def update_role(self, role_key: str, body: m.RoleChange, *, timeout: float | None = None) -> m.RoleOut:
        r"""Update Role (`PUT /v1/org/roles/{role_key}`).

        Change a role's name, description and permissions; its base stays. Its members get the change at once.
        """
        return await self._request("PUT", "/v1/org/roles/{role_key}", path={"role_key": role_key}, json=body, timeout=timeout)

    async def update_service_account(self, sa_id: str, body: m.ServiceAccountChange, *, timeout: float | None = None) -> m.ServiceAccountOut:
        r"""Update Service Account (`PATCH /v1/org/service-accounts/{sa_id}`).

        Change an account; its tokens follow at once (a narrower role, scope or project list applies to them too).
        """
        return await self._request("PATCH", "/v1/org/service-accounts/{sa_id}", path={"sa_id": sa_id}, json=body, timeout=timeout)

    async def update_service_connection(self, connector_id: str, connection_id: str, body: m.ServiceConnectionPatch, *, timeout: float | None = None) -> m.ServiceConnectionOut:
        r"""Update Service Connection (`PATCH /v1/org/connectors/{connector_id}/connections/{connection_id}`).

        Rename a service connection, choose which projects or environment may use it, or make it the default (admins).
        409 when the name is taken, or something chooses the connection by its name. A workflow that names it and may no
        longer use it is refused at its next run.
        """
        return await self._request("PATCH", "/v1/org/connectors/{connector_id}/connections/{connection_id}", path={"connector_id": connector_id, "connection_id": connection_id}, json=body, timeout=timeout)

    async def update_share(self, dep_id: str, body: m.ShareSettingsIn, *, timeout: float | None = None) -> m.ShareOut:
        r"""Update Share (`PUT /v1/deployments/{dep_id}/share`).

        Switch the share link on or off and set the chat page's title, greeting, suggested prompts, the input
        messages go to and the wording of its AI notice (which cannot be removed).
        """
        return await self._request("PUT", "/v1/deployments/{dep_id}/share", path={"dep_id": dep_id}, json=body, timeout=timeout)

    async def update_system_record(self, dep_id: str, body: m.RecordFields, *, timeout: float | None = None) -> m.SystemRecordOut:
        r"""Update System Record (`PUT /v1/deployments/{dep_id}/system-record`).

        Replace what people wrote in the record (every field; leave one empty to clear it). The owner must be a
        member, and a risk class needs a rationale. Lowering the risk class, or clearing it, needs the permission to manage
        policies (an admin): it lifts what a high-risk system must keep and report. The audit log keeps the risk class (the
        one before too, when it changed), owner and review date.
        """
        return await self._request("PUT", "/v1/deployments/{dep_id}/system-record", path={"dep_id": dep_id}, json=body, timeout=timeout)

    async def update_table(self, project_id: str, table_id: str, body: m.TablePatch, *, timeout: float | None = None) -> m.TableOut:
        r"""Update Table (`PATCH /v1/projects/{project_id}/tables/{table_id}`).

        Rename a table (steps that name the old name make a new one), or change its columns' order and names shown.
        """
        return await self._request("PATCH", "/v1/projects/{project_id}/tables/{table_id}", path={"project_id": project_id, "table_id": table_id}, json=body, timeout=timeout)

    async def update_webhook(self, hook_id: str, body: m.WebhookPatch, *, timeout: float | None = None) -> m.WebhookSaved:
        r"""Update Webhook (`PATCH /v1/org/webhooks/{hook_id}`).

        Change an event webhook; `new_secret` replaces its signing secret, returned this once.
        """
        return await self._request("PATCH", "/v1/org/webhooks/{hook_id}", path={"hook_id": hook_id}, json=body, timeout=timeout)

    async def upload_documents(self, kb_id: str, files: Mapping[str, Any], *, data: Mapping[str, Any] | None = None, idempotency_key: str | None = None, timeout: float | None = None) -> list[m.DocumentOut]:
        r"""Upload Documents (`POST /v1/knowledge/{kb_id}/documents`).

        Upload files (multipart field `files`, up to 20 at a time, 20 MB each), in one transaction: a file that
        cannot be read or added (unreadable, the same text twice, too many chunks) adds none of them.

        The server may take up to 15 minutes to answer; the client waits as long.
        """
        return await self._request("POST", "/v1/knowledge/{kb_id}/documents", path={"kb_id": kb_id}, files=files, data=data, keyed=True, idempotency_key=idempotency_key, hold=900, timeout=timeout)

    async def upload_file(self, project_id: str, files: Mapping[str, Any], *, accept: str | None = None, data: Mapping[str, Any] | None = None, idempotency_key: str | None = None, timeout: float | None = None) -> m.FilesFileOut:
        r"""Upload File (`POST /v1/projects/{project_id}/uploads`).

        Upload a file for a run's file field (10 MB at most by default). Its type is read from its content.
        """
        return await self._request("POST", "/v1/projects/{project_id}/uploads", path={"project_id": project_id}, query={"accept": accept}, files=files, data=data, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def usable_connections(self, project_id: str, *, timeout: float | None = None) -> list[m.UsableConnectionOut]:
        r"""Usable Connections (`GET /v1/projects/{project_id}/connector-connections`).

        The organisation's service connections this project may use, by app and name: what a step, an agent's app block
        and an app trigger choose from.
        """
        return await self._request("GET", "/v1/projects/{project_id}/connector-connections", path={"project_id": project_id}, timeout=timeout)

    async def validate_workflow(self, wf_id: str, *, timeout: float | None = None) -> list[m.Diagnostic]:
        r"""Validate Workflow (`POST /v1/workflows/{wf_id}/validate`)."""
        return await self._request("POST", "/v1/workflows/{wf_id}/validate", path={"wf_id": wf_id}, timeout=timeout)

    async def verify_audit_log(self, *, timeout: float | None = None) -> m.AuditVerifyOut:
        r"""Verify Audit Log (`GET /v1/org/audit/verify`).

        Check the organisation's audit log against its hash chain (admins): every entry is recomputed, so an entry
        changed or deleted after it was written shows. It reads the whole log: a long one takes a while.
        """
        return await self._request("GET", "/v1/org/audit/verify", timeout=timeout)

    async def waiting(self, *, limit: int | None = None, cursor: str | None = None, timeout: float | None = None) -> m.WaitingPage:
        r"""Waiting (`GET /v1/waiting`).

        The decisions a workflow's step names you for, by your address or a group you are in, newest first. Only what
        you may decide now: what waits for others is not listed, nor how much of it there is.
        """
        return await self._request("GET", "/v1/waiting", query={"limit": limit, "cursor": cursor}, timeout=timeout)

    def iter_waiting(self, *, limit: int | None = None, timeout: float | None = None) -> AsyncIterator[m.WaitingItem]:
        r"""Every item of `waiting`, a page (`limit` items) at a time."""
        return self._paginate("GET", "/v1/waiting", query={"limit": limit}, timeout=timeout, envelope=True)

    async def webhook(self, trigger_id: str, *, idempotency_key: str | None = None, timeout: float | None = None) -> Any:
        r"""Webhook (`POST /v1/hooks/{trigger_id}`).

        Start a run from a webhook delivery signed by AgentCanvas's signature or by the sending app's own (401 on a
        bad, stale or missing signature, before anything else happens). A delivery already received starts nothing: 409,
        or, for an app that takes that for a failure and sends it again, 200 with `duplicate: true`. Mailgun and Postmark
        take only 200 for received, so that is what they get instead of 202.
        """
        return await self._request("POST", "/v1/hooks/{trigger_id}", path={"trigger_id": trigger_id}, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def webhook_event_types(self, *, timeout: float | None = None) -> list[m.WebhookEventTypeOut]:
        r"""Webhook Event Types (`GET /v1/org/webhook-event-types`).

        Every event type a webhook can get, with what it means.
        """
        return await self._request("GET", "/v1/org/webhook-event-types", timeout=timeout)

    async def webhook_presets(self, *, timeout: float | None = None) -> list[m.PresetOut]:
        r"""Webhook Presets (`GET /v1/webhook-presets`).

        The apps whose own webhook signatures a webhook trigger can check (auth=preset), with how to set each up.
        """
        return await self._request("GET", "/v1/webhook-presets", timeout=timeout)

    async def webhook_push_triggers(self, *, timeout: float | None = None) -> list[m.PushTriggerOut]:
        r"""Webhook Push Triggers (`GET /v1/webhook-push-triggers`).

        The app triggers that can be instant: the app calls a webhook (`config.source`) instead of being read about
        once a minute. Whoever sets it up pastes the address at the app; nothing is registered there for you.
        """
        return await self._request("GET", "/v1/webhook-push-triggers", timeout=timeout)

    async def webhook_token(self, trigger_id: str, token: str, *, idempotency_key: str | None = None, timeout: float | None = None) -> Any:
        r"""Webhook Token (`POST /v1/hooks/{trigger_id}/{token}`).

        Start a run from a delivery to a webhook's secret address: anyone with the address may call it, so keep it
        like a password (401 for a wrong one, the same as an unknown trigger).
        """
        return await self._request("POST", "/v1/hooks/{trigger_id}/{token}", path={"trigger_id": trigger_id, "token": token}, keyed=True, idempotency_key=idempotency_key, timeout=timeout)

    async def withdraw_release(self, req_id: str, *, timeout: float | None = None) -> m.ReleaseRequestOut:
        r"""Withdraw Release (`POST /v1/release-requests/{req_id}/withdraw`).

        Take a release request back (the person who asked, or an admin).
        """
        return await self._request("POST", "/v1/release-requests/{req_id}/withdraw", path={"req_id": req_id}, timeout=timeout)

    async def workflow_uses_project_model(self, wf_id: str, *, if_match: str | None = None, timeout: float | None = None) -> m.UsedProjectModel:
        r"""Workflow Uses Project Model (`POST /v1/workflows/{wf_id}/use-project-model`).

        Every model block of this workflow follows the project's model (Settings > Models) from now on.
        """
        return await self._request("POST", "/v1/workflows/{wf_id}/use-project-model", path={"wf_id": wf_id}, headers={"If-Match": if_match}, timeout=timeout)

    async def workspace_catalog(self, project_id: str, *, workflow_id: str | None = None, timeout: float | None = None) -> m.CatalogOut:
        r"""Workspace Catalog (`GET /v1/projects/{project_id}/workspace/catalog`).

        What the workspace contributes to the palette: tools, custom nodes, scripts, event handlers (AST scan).
        """
        return await self._request("GET", "/v1/projects/{project_id}/workspace/catalog", path={"project_id": project_id}, query={"workflow_id": workflow_id}, timeout=timeout)
