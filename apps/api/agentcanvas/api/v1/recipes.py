"""Outcome wizards and the Go-live checklist (HELP-8, services/recipes.py, services/go_live.py).

`GET /v1/recipes` lists the wizards with their questions; `POST /v1/projects/{id}/recipes/{key}/apply` makes what
the answers describe, all of it or nothing: the workflow, its trigger (switched off), its alert and result rules and
its saved test. A retry with the same `Idempotency-Key` gets the first answer and makes nothing twice.

`GET /v1/workflows/{id}/go-live` is the checklist; `POST /v1/workflows/{id}/go-live/{check}/fix` does a check's
one-click fix (turn the triggers on, send failures to me, save the last good run as a test, tell the people who
approve) and answers the new list.
"""

from __future__ import annotations

from functools import partial
from typing import Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import i18n
from agentcanvas.api.audit import note
from agentcanvas.api.confined import may_change
from agentcanvas.api.deps import CurrentUser, current_user, get_session, get_settings_dep, org_permissions
from agentcanvas.api.v1.triggers import _shown
from agentcanvas.api.v1.workflows import create_with_kit, undo_create
from agentcanvas.db.models import AppUser, Connection, DataTable, OrgNotifier, Project, new_org_notifier
from agentcanvas.errors import Conflict, Forbidden, InvalidInput, NotFound
from agentcanvas.services import app_states, approver_notices, go_live, notifier, recipe_words, recipes
from agentcanvas.services import run_notify as rn
from agentcanvas.services.approver_notices import Caller
from agentcanvas.services.knowledge import KnowledgeService
from agentcanvas.services.testcases import Expect, TestCaseService
from agentcanvas.services.triggers import TriggerIn, TriggerService
from agentcanvas.services.workflows import WorkflowService, list_templates
from agentcanvas.settings import Settings

router = APIRouter(tags=["wizards"])


def _workflows(request: Request, session: AsyncSession, settings: Settings) -> WorkflowService:
    return WorkflowService(session, settings, request.app.state.projects.registry)


# ------------------------------------------------------------------------------------------------ recipes ---
@router.get("/recipes", response_model=list[recipes.RecipeOut])
async def list_recipes(
    request: Request,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
    user: CurrentUser = Depends(current_user),
) -> list[recipes.RecipeOut]:
    """The outcome wizards: what each one does, its plain questions and what applying it makes."""
    locale = await _locale(request, session, settings, user)
    return [recipes.out(r, locale) for r in recipes.all_recipes().values()]


class ApplyIn(BaseModel):
    answers: dict[str, Any] = Field(
        default_factory=dict,
        description="question id -> answer: a choice's value, text, e-mail addresses, a connection's id, a "
        "knowledge base's name, a time (HH:MM), a time zone, or a channel or folder of an app (its id, or an object "
        "with the question's `fields`)",
    )
    name: str | None = Field(
        None, min_length=1, max_length=200, description="the workflow's name (default: the wizard's)"
    )


class AppliedTrigger(BaseModel):
    id: str
    kind: str
    enabled: bool
    form_url: str | None = Field(None, description="a form: its page (`/f/<token>`), for builders only")
    secret_url: str | None = Field(None, description="a secret address: where to POST, shown this once")
    url: str | None = Field(None, description="a webhook or mail service: where it posts")
    secret: str | None = Field(None, description="what the sending app checks with, shown this once")


class WaitingApp(BaseModel):
    connector: str
    title: str
    problem: str = Field(
        description="off (not switched on), missing (not connected), reconnect, choose "
        "(this project may use none of them, or must name one) or gone"
    )
    detail: str


class RecipeApplied(BaseModel):
    workflow_id: str
    name: str
    made: list[str] = Field(description="what was made, in plain words")
    skipped: list[str] = Field(default_factory=list, description="what could not be set up, and why")
    trigger: AppliedTrigger | None = None
    test_id: str | None = Field(None, description="the saved sample test the wizard runs")
    notes: list[str] = Field(default_factory=list)
    waiting: list[WaitingApp] = Field(
        default_factory=list, description="the apps it uses that an admin has yet to set up: the job waits for them"
    )
    ask: list[str] = Field(default_factory=list, description="admins of the organisation who can, when one must")


async def _project_facts(session: AsyncSession, project_id: str) -> recipes.Project:
    conns = (await session.scalars(select(Connection).where(Connection.project_id == project_id))).all()
    kbs = await KnowledgeService(session).list(project_id)
    tables = (await session.scalars(select(DataTable.name).where(DataTable.project_id == project_id))).all()
    return recipes.Project(
        connections=[{"id": c.id, "name": c.name, "kind": c.kind} for c in conns],
        knowledge_bases=[kb.name for kb, _, _ in kbs],
        tables=list(tables),
    )


@router.post(
    "/projects/{project_id}/recipes/{recipe_key}/apply", response_model=RecipeApplied, status_code=201,
)  # fmt: skip
async def apply_recipe(
    project_id: str,
    recipe_key: str,
    body: ApplyIn,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
    user: CurrentUser = Depends(current_user),
) -> RecipeApplied:
    """Make what the wizard's answers describe: a workflow, its trigger (switched off: the Go-live checklist turns it
    on), who hears when it fails, who gets its results, and a saved test with a sample. All of it or nothing."""
    r = recipes.recipe(recipe_key)
    svc = _workflows(request, session, settings)
    project = await svc.projects.require(project_id)
    locale = await _locale(request, session, settings, user)
    shown_as = recipes.localized(r, locale)  # what is said of an answer names its question as the person read it
    answers = recipes.check_answers(shown_as, body.answers, await _project_facts(session, project_id), locale)
    say = recipe_words.in_language(locale)  # what it makes speaks it too: the form, the labels, the e-mails
    template = list_templates(settings).get(r.template) if r.template else None
    try:
        doc = recipes.build(r, answers, template, locale)
    except ValueError as exc:  # the recipe no longer fits its template: a bug of this server, said plainly
        raise InvalidInput(i18n.said("recipe.failed", why=str(exc))) from exc
    view, added = await create_with_kit(request, svc, project_id, body.name or shown_as.name, None, user, doc=doc)
    wf_id = view.row.id
    made = [i18n.t("recipe.makes.workflow", locale, name=view.row.name)]
    skipped: list[str] = []
    rules = 0
    shown: AppliedTrigger | None = None
    test_id: str | None = None
    try:
        if added.tests:
            made.append(i18n.t("recipe.made.tests", locale, n=added.tests))
        if (t := recipes.trigger_of(r, answers, say)) is not None:
            triggers = TriggerService(session, request.app.state.keyring)
            trig, secret = await triggers.create(wf_id, TriggerIn(kind=t.kind, config=t.config), enabled=False)
            more = _shown(trig, secret)
            if trig.kind == "form" and not more.get("form_url"):
                token = await triggers.form_token(trig)
                more["form_url"] = f"/f/{token}" if token else None
            posted = trig.kind == "webhook" or (trig.kind == "email" and trig.config.get("auth"))
            url = f"/v1/hooks/{trig.id}" if posted and trig.config.get("auth") != "token" else None
            shown = AppliedTrigger(id=trig.id, kind=trig.kind, enabled=trig.enabled, url=url, **more)
            made.append(i18n.t("recipe.made.trigger", locale, what=recipes.trigger_words(t.kind, locale)))
        creator = user.id if await session.get(AppUser, user.id) else None
        for rule, what in ((shown_as.alerts, "alerts"), (shown_as.results, "results")):
            to = recipes.recipients(rule, answers)
            if rule is None or not to:
                continue
            if not notifier.smtp_ready(settings):
                skipped.append(i18n.t(f"recipe.skipped.{what}", locale))
                continue
            await rn.add_email_rule(
                session, request.app.state.keyring, settings, project.org_id, wf_id, list(rule.events), to, creator,
                fields=rule.fields, note=rule.note,
            )  # fmt: skip
            made.append(i18n.t(f"recipe.made.{what}", locale, to=", ".join(to)))
            rules += 1
        tests = TestCaseService(session)
        samples = recipes.tests_of(r, answers, say)
        if (samples or added.left_out) and "eval.manage" not in (user.permissions or frozenset()):
            samples = []
            skipped.append(i18n.t("recipe.skipped.tests", locale))
        for i, case in enumerate(samples):
            row = await tests.add(
                wf_id, name=case.name, input=case.input, expect=Expect.model_validate(case.expect),
                mocks=case.mocks, pins=case.pins, created_by=creator,
            )  # fmt: skip
            test_id = test_id or row.id
            if i == 0:
                made.append(i18n.t("recipe.makes.test", locale))
        await session.commit()
    except Exception:  # never half of it: the workflow goes, and what was made with it
        await undo_create(request, svc, project_id, wf_id, added.files_written)
        raise
    states = await app_states.states(session, project.org_id, recipes.apps_of(r, answers), project_id=project_id)
    waiting = [
        WaitingApp(connector=a.connector, title=a.title, problem=a.problem, detail=i18n.tell(a.why, locale))
        for a in states.values() if a.problem is not None
    ]  # fmt: skip
    ask = await app_states.who_to_ask(session, project.org_id) if waiting else []
    note(request, recipe=r.key, workflow_id=wf_id, trigger=shown.kind if shown else None, rules=rules)
    response.headers["Location"] = f"/v1/workflows/{wf_id}"
    return RecipeApplied(
        workflow_id=wf_id, name=view.row.name, made=made, skipped=skipped, trigger=shown, test_id=test_id,
        notes=list(shown_as.notes), waiting=waiting, ask=ask,
    )  # fmt: skip


# ----------------------------------------------------------------------------------------------- go-live ---
async def _locale(request: Request, session: AsyncSession, settings: Settings, user: CurrentUser) -> str:
    return await i18n.for_person(session, settings, user.id, user.org_id, request.headers.get("accept-language"))


async def _caller(request: Request, session: AsyncSession, settings: Settings, user: CurrentUser) -> Caller:
    """Who reads the checklist: whether they may change the organisation's notifications, and their language."""
    return Caller(
        user_id=user.id, may_set_org="org.settings" in await org_permissions(request, session, user),
        locale=await _locale(request, session, settings, user),
    )  # fmt: skip


async def _checklist(
    request: Request, session: AsyncSession, settings: Settings, wf_id: str, user: CurrentUser
) -> go_live.GoLiveOut:
    from agentcanvas.api.v1.model_choices import model_health

    view = await _workflows(request, session, settings).get(wf_id)
    project_id = view.row.project_id

    async def health(model: str, base_url: str | None, own: bool) -> Any:
        return await model_health(request, project_id, model, base_url, own_key=own)

    triggers = TriggerService(session, request.app.state.keyring)
    return await go_live.checklist(
        session, settings, view.row, view.workflow, view.diagnostics, health, await _email(session, user),
        triggers.trigger_warnings, await _caller(request, session, settings, user),
    )  # fmt: skip


async def _email(session: AsyncSession, user: CurrentUser) -> str | None:
    """Where the caller's own alerts go: the sign-in's address, else their account's."""
    if user.email:
        return user.email
    me = await session.get(AppUser, user.id)
    return me.email if me is not None and me.email else None


@router.get("/workflows/{wf_id}/go-live", response_model=go_live.GoLiveOut)
async def get_go_live(
    wf_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
    user: CurrentUser = Depends(current_user),
) -> go_live.GoLiveOut:
    """What is left before the workflow does its job on its own: each check with why and a fix."""
    return await _checklist(request, session, settings, wf_id, user)


@router.post("/workflows/{wf_id}/go-live/{check_id}/fix", response_model=go_live.GoLiveOut)
async def fix_go_live(
    wf_id: str,
    check_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
    user: CurrentUser = Depends(current_user),
) -> go_live.GoLiveOut:
    """Do a check's one-click fix: `trigger` turns the switched-off triggers on (running the published version),
    `alerts` sends failure alerts to you by e-mail, `tests` saves the last good run as a test, `approver_notices`
    e-mails the people who may decide (an admin of the organisation: everyone, for every workflow; anyone else:
    themselves). Answers the new list."""
    if check_id not in go_live.ACTIONS:
        raise NotFound(i18n.said("golive.refused.noFix", check=check_id))
    view = await _workflows(request, session, settings).get(wf_id)
    if check_id == "trigger":
        changed = await go_live.turn_on_triggers(session, wf_id, partial(may_change, user))
        note(request, check=check_id, triggers=changed)
    elif check_id == "alerts":
        email = await _email(session, user)
        if not email:
            raise InvalidInput(i18n.said("golive.refused.noAddress"))
        project = await session.get(Project, view.row.project_id)
        assert project is not None
        creator = user.id if await session.get(AppUser, user.id) else None
        await rn.add_email_rule(
            session, request.app.state.keyring, settings, project.org_id, wf_id, ["failure", "could_not_start"],
            [email], creator,
        )  # fmt: skip
        await session.commit()
        note(request, check=check_id, channel="email")
    elif check_id == approver_notices.CHECK:
        await _tell_approvers(request, session, settings, user)
    else:
        if "eval.manage" not in (user.permissions or frozenset()):
            raise Forbidden(i18n.said("golive.refused.saveTest"))
        from agentcanvas.api.v1.versions import FromRunIn, test_case_from_run

        run_id = await go_live.good_run(session, wf_id)
        await test_case_from_run(
            run_id,
            FromRunIn(name=i18n.t("golive.sampleRun", await _locale(request, session, settings, user))),
            session,
            user,
        )
        note(request, check=check_id, run_id=run_id)
    return await _checklist(request, session, settings, wf_id, user)


async def _tell_approvers(request: Request, session: AsyncSession, settings: Settings, user: CurrentUser) -> None:
    """Approval notices by e-mail: the organisation's for someone who may change its settings, else the caller's own.
    Nobody else's choice changes, and the audit log says which it was."""
    if not notifier.smtp_ready(settings):
        raise Conflict(i18n.said("golive.refused.noMail"))
    if (await _caller(request, session, settings, user)).may_set_org:
        row = await session.get(OrgNotifier, user.org_id, with_for_update=True, populate_existing=True)
        if row is None:
            row = new_org_notifier(user.org_id)
            session.add(row)
        row.email = True
        row.updated_by = user.id if await session.get(AppUser, user.id) else None
        note(request, check=approver_notices.CHECK, organisation_email=True)
    else:
        me = await session.get(AppUser, user.id)
        if me is None or not me.email:
            raise InvalidInput(i18n.said("golive.refused.askAdmin"))
        me.preferences = {**(me.preferences or {}), "approval_email": True}
        note(request, check=approver_notices.CHECK, own_email=True)
    await session.commit()
