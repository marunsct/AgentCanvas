"""The API's request and response bodies, as TypedDicts. Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_clients.py (make clients). Do not edit."""

# ruff: noqa: E501
from typing import Any, Literal, NotRequired, TypedDict


class AbortIn(TypedDict):
    #: why it is stopped (the rollout and audit log keep it)
    reason: NotRequired[str]


class AcceptIn(TypedDict):
    #: the indices of the changes to apply; null = all
    commands: NotRequired[list[int] | None]
    #: the indices of the files to write; null = all
    files: NotRequired[list[int] | None]
    #: add the proposal's notes to the project's Copilot notes
    notes: NotRequired[bool]
    #: the indices of the tests to save; null = all
    tests: NotRequired[list[int] | None]
    #: the indices of the triggers to make, switched off; null = all
    triggers: NotRequired[list[int] | None]


class AcceptOut(TypedDict):
    #: the saved draft and the inverse batch (one undo step); null when no change was kept
    workflow: 'CommandResult | None'


class ActionConnectionIn(TypedDict):
    #: smtp: host, port, security (starttls|tls|none), username, from. http_auth: scheme (bearer|api_key|basic), hosts (where the key may be sent), header (api_key), username (basic), test_url. slack_webhook, teams_webhook: channel (shown only). slack_bot: channel (where steps post unless they say). webhook: allow_private_network. imap: host, port, security (tls|starttls), username, address (where people send mail; the user name when it is an address). The host of a webhook's address is kept as host.
    config: NotRequired[dict[str, Any]]
    #: the environment this is the connection of (e.g. prod), replacing every environment's of the same name there; null: every environment's
    environment: NotRequired[str | None]
    #: smtp: an e-mail server; http_auth: how to sign in to a web API; slack_webhook: a Slack incoming webhook; slack_bot: a Slack app's bot token; teams_webhook: a Teams workflow webhook; webhook: any address that takes messages and rows as JSON (Zapier, Make, Power Automate…); imap: a mailbox e-mail triggers read
    kind: Literal["smtp", "http_auth", "slack_webhook", "slack_bot", "teams_webhook", "webhook", "imap"]
    #: how steps name it, e.g. Support mailbox
    name: str
    #: smtp: password; http_auth: token (bearer, api_key) or password (basic); slack_webhook, teams_webhook: url; slack_bot: token (xoxb-…); webhook: url and an optional token (sent as a bearer token); imap: password
    secret: NotRequired[dict[str, str]]


class ActionConnectionOut(TypedDict):
    config: dict[str, Any]
    created_at: str
    #: null: every environment's; else that environment's own
    environment: str | None
    id: str
    kind: str
    #: the kind in plain words
    kind_label: str
    name: str
    #: what it still needs before a step can use it, in plain words
    needs: str | None
    #: which secrets are set (never their values)
    secrets_set: list[str]
    #: untested, ok or failed: how its last test went
    status: str
    status_detail: str | None
    #: the step types that can use it
    steps: list[str]
    updated_at: str


class ActionConnectionPatch(TypedDict):
    #: the whole of its settings (replaces them)
    config: NotRequired[dict[str, Any] | None]
    name: NotRequired[str | None]
    #: secrets to set; one left out stays as it is, an empty value removes it
    secret: NotRequired[dict[str, str] | None]


class ActionConnectionTest(TypedDict):
    error: str | None
    ok: bool


class ActivityMessage(TypedDict):
    r"""Structured progress that is not conversation content, materialised as a
    message so it keeps its place in the sequence. Stands alone rather than
    composing BaseMessage, because its content is an object rather than a
    string.
    """

    activityType: str
    content: dict[str, Any]
    id: str
    metadata: NotRequired[dict[str, Any] | None]
    role: NotRequired[Literal["activity"]]
    subagentRunId: NotRequired[str | None]


class AddNode(TypedDict):
    index: NotRequired[int | None]
    node: 'Node'
    op: NotRequired[Literal["AddNode"]]


class AddResource(TypedDict):
    index: NotRequired[int | None]
    op: NotRequired[Literal["AddResource"]]
    resource: 'Resource'


class AddToDataset(TypedDict):
    dataset_id: str
    #: the corrected output: channel -> expected value
    reference: dict[str, Any]


class AdvanceIn(TypedDict):
    #: said in the release history when it completes
    message: NotRequired[str]


class AgUiToolCall(TypedDict):
    r"""A call an assistant message made. Carries no subagent attribution of its
    own and inherits its containing message's, since several calls can share
    one parent.
    """

    encryptedValue: NotRequired[str | None]
    function: 'FunctionCall'
    id: str
    metadata: NotRequired[dict[str, Any] | None]
    type: NotRequired[Literal["function"]]


class AgentCodeOut(TypedDict):
    code: str
    export_problems: list[str]
    file: NotRequired[str]
    framework: str
    gaps: NotRequired['list[DesignGapOut]']
    label: str
    problems: list[str]


class AgentFrameworkOut(TypedDict):
    api: str
    hosted: NotRequired[bool]
    id: str
    installed: bool
    label: str
    own_env: bool
    packages: list[str]
    structured_output: bool


class AgentSpecExport(TypedDict):
    report: list[str]
    spec: dict[str, Any]


class AgentSpecImport(TypedDict):
    name: NotRequired[str | None]
    spec: dict[str, Any]


class AgentSpecImported(TypedDict):
    created_at: str
    diagnostics: 'list[Diagnostic]'
    id: str
    ir: dict[str, Any]
    ir_hash: str
    #: created from a template: the files, dataset, evaluators, tests and schedule it added
    kit: NotRequired['KitOut | None']
    layout: dict[str, Any]
    name: str
    project_id: str
    report: list[str]
    updated_at: str
    version: int


class AlertOut(TypedDict):
    baseline: float | None
    created_at: str
    deployment_id: str
    evaluator: str
    id: str
    kind: str
    message: str
    resolved_at: str | None
    value: float


class AnnotateIn(TypedDict):
    add_to_dataset: NotRequired['AddToDataset | None']
    comment: NotRequired[str]
    #: criterion -> points (1..scale)
    scores: dict[str, float]


class AnnotationOut(TypedDict):
    comment: str
    created_at: str
    reviewer: str
    scores: dict[str, float]


class ApiEndUserIn(TypedDict):
    #: the `user_id` you sent with their runs; left out by a person signed in with OAuth (their own)
    user_id: NotRequired[str | None]


class ApiResult(TypedDict):
    #: for a paused run whose pause was answered since: the id of the run that went on from it (the newest, when it paused again), which GET answers too
    continued_as: NotRequired[str | None]
    #: how the run named in `continued_as` is
    continued_status: NotRequired[Literal["success", "interrupted", "error", "cancelled", "running"] | None]
    error: NotRequired[str | None]
    #: marks the output as AI-generated (AI Act Art. 50)
    generated_by: NotRequired['GeneratedBy']
    interrupts: NotRequired[list[dict[str, Any]]]
    output: NotRequired[dict[str, Any] | None]
    run_id: str
    status: Literal["success", "interrupted", "error", "cancelled", "running"]
    thread_id: str


class ApiResumeIn(TypedDict):
    #: an https address sent the run's result (a signed POST) once it ends; needs the deployment's callback secret
    callback_url: NotRequired[str | None]
    #: the pause this answers (an id from the run's interrupts); may be left out only while one waits
    interrupt_id: NotRequired[str | None]
    value: NotRequired[Any]


class ApiRunIn(TypedDict):
    #: an https address sent the run's result (a signed POST) once it ends; needs the deployment's callback secret
    callback_url: NotRequired[str | None]
    context: NotRequired[dict[str, Any]]
    input: NotRequired[dict[str, Any]]
    #: labels for this run; online evaluators can filter on them
    metadata: NotRequired[dict[str, str]]
    #: continue a conversation this deployment started
    thread_id: NotRequired[str | None]
    #: your end user's id; context fields with source 'user' get api:<deployment>:<user_id>
    user_id: NotRequired[str | None]


class AppCard(TypedDict):
    category: str
    description: str
    #: the deployment's environment (prod, staging…)
    environment: str
    icon: str
    id: str
    mode: str
    title: str


class AppInfo(TypedDict):
    #: always shown: tells people they are using an AI
    ai_notice: str
    category: str
    #: a chat app: the input each message goes to
    chat: NotRequired['InputShape | None']
    description: str
    #: the deployment's environment (prod, staging…)
    environment: str
    form: 'FormShape'
    icon: str
    id: str
    mode: str
    output_layout: 'list[LayoutItem]'
    submit_label: str
    title: str


class AppResultOut(TypedDict):
    answer: NotRequired[str]
    #: what went wrong, in a sentence (details stay with the builders)
    error: NotRequired[str | None]
    note: NotRequired[str | None]
    #: what the run asks you: [{id, question}]
    questions: NotRequired[list[dict[str, Any]]]
    result: NotRequired['list[ResultItem]']
    run_id: str
    #: running, success, interrupted, error or cancelled
    status: str
    thread_id: str
    #: approval or timer: it waits, not for you
    waiting: NotRequired[str | None]


class AppResumeIn(TypedDict):
    #: the question this answers
    interrupt_id: NotRequired[str | None]
    #: the answer
    text: str


class AppRunIn(TypedDict):
    #: ids of files you uploaded to this app
    files: NotRequired[list[str]]
    #: a form app: the form's values
    input: NotRequired[dict[str, Any]]
    #: a chat app: the message
    message: NotRequired[str | None]
    #: a chat app: continue one of your conversations
    thread_id: NotRequired[str | None]


class AppRunOut(TypedDict):
    ended_at: NotRequired[str | None]
    run_id: str
    started_at: str
    status: str
    thread_id: str
    #: what the run was started with, shortened
    title: NotRequired[str | None]


class AppSettingsIn(TypedDict):
    audience: NotRequired[Literal["org", "project", "link"] | None]
    category: NotRequired[str | None]
    description: NotRequired[str | None]
    enabled: NotRequired[bool | None]
    icon: NotRequired[str | None]
    mode: NotRequired[Literal["form", "chat"] | None]
    output_layout: NotRequired['list[LayoutItem] | None']
    submit_label: NotRequired[str | None]
    title: NotRequired[str | None]


class AppSettingsOut(TypedDict):
    #: org: every member; project: the project's members; link: who has the address
    audience: str
    #: the workflow has a text input a chat message could go to
    can_chat: bool
    category: str
    deployment_id: str
    description: str
    enabled: bool
    environment: str
    #: the form people fill in, as the published version asks for it
    form: 'FormShape'
    icon: str
    #: form: a form and its result; chat: a conversation
    mode: str
    output_layout: 'list[LayoutItem]'
    #: the output fields a result may show
    outputs: list[str]
    #: the app's page, relative to the web app
    path: str
    submit_label: str
    #: the gallery's name for it (the workflow's name until one is set)
    title: str
    updated_at: NotRequired[str | None]


class AppliedTrigger(TypedDict):
    enabled: bool
    #: a form: its page (`/f/<token>`), for builders only
    form_url: NotRequired[str | None]
    id: str
    kind: str
    #: what the sending app checks with, shown this once
    secret: NotRequired[str | None]
    #: a secret address: where to POST, shown this once
    secret_url: NotRequired[str | None]
    #: a webhook or mail service: where it posts
    url: NotRequired[str | None]


class ApplyIn(TypedDict):
    #: question id -> answer: a choice's value, text, e-mail addresses, a connection's id, a knowledge base's name, a time (HH:MM), a time zone, or a channel or folder of an app (its id, or an object with the question's `fields`)
    answers: NotRequired[dict[str, Any]]
    #: the workflow's name (default: the wizard's)
    name: NotRequired[str | None]


class Approval(TypedDict):
    #: who may decide
    deciders: str
    label: str
    step: str
    #: what a person approves or answers
    what: str


class ApprovalIn(TypedDict):
    #: true: on the approved list; false: off it; null: unchanged
    approved: NotRequired[bool | None]
    #: true: refused whatever the list says; null: unchanged
    blocked: NotRequired[bool | None]
    model_id: str


class ApprovalOut(TypedDict):
    at: str
    comment: NotRequired[str]
    email: str | None
    user_id: str


class ApproveOut(TypedDict):
    #: shown once: when the release created the deployment's first key
    api_key: NotRequired[str | None]
    #: the deployment, once the last approval released it
    deployment: NotRequired['DeploymentOut | None']
    request: 'ReleaseRequestOut'


class ArmStats(TypedDict):
    #: how many of `succeeded` have a known cost: what the mean is of
    costed: NotRequired[int]
    #: the 95% interval of `error_rate`
    error_interval: NotRequired[list[float] | None]
    error_rate: float | None
    errors: int
    #: the interval of `guard_block_rate`
    guard_block_interval: NotRequired[list[float] | None]
    guard_block_rate: float | None
    #: runs a guard or safety block stopped
    guard_blocked: int
    #: mean cost of a successful run, in USD (null: not known, see `unpriced`)
    mean_cost_usd: NotRequired[float | None]
    mean_score: float | None
    #: mean time of a successful run from its start to its end, in seconds
    mean_seconds: NotRequired[float | None]
    #: finished runs (success or error)
    runs: int
    #: online scores
    scored: int
    #: the successful runs that time and cost are taken from (live: since the rollout began, unless a canary gives it no new conversations)
    succeeded: NotRequired[int]
    #: models without a price that answered these runs: what they cost is not known, so the cost rule is not judged
    unpriced: NotRequired[list[str]]


class AssistantMessage(TypedDict):
    r"""A message from the agent. Content is optional because a turn may consist
    only of tool calls.
    """

    content: NotRequired[str | None]
    encryptedValue: NotRequired[str | None]
    id: str
    metadata: NotRequired[dict[str, Any] | None]
    name: NotRequired[str | None]
    role: NotRequired[Literal["assistant"]]
    subagentRunId: NotRequired[str | None]
    toolCalls: NotRequired['list[AgUiToolCall] | None']


class AttachShape(TypedDict):
    #: the media types it takes, e.g. image/*
    accept: NotRequired[str | None]
    #: the file input a visitor's attachments go to
    field: str
    #: true: the field is a list of files
    multiple: NotRequired[bool]


class AudioPart(TypedDict):
    r"""An audio part."""

    id: NotRequired[str | None]
    metadata: NotRequired[Any]
    source: 'DataSource | UrlSource | FileSource'
    type: NotRequired[Literal["audio"]]


class AuditOut(TypedDict):
    action: str
    actor_email: str | None
    actor_id: str | None
    created_at: str
    detail: dict[str, Any]
    id: int
    ip: str | None
    target: str


class AuditVerifyOut(TypedDict):
    anchor: 'ChainAnchor | None'
    #: chained entries checked
    checked: int
    first_id: int | None
    #: the last entry's hash: compare it with the copy forwarded to the SIEM
    head_hash: str | None
    last_id: int | None
    #: every chained entry is as it was written, and none is missing
    ok: bool
    #: the first 50
    problems: 'list[ChainProblem]'
    #: older entries, written before the hash chain existed
    unchained: int


class AuthConfig(TypedDict):
    audience: NotRequired[str | None]
    client_id: NotRequired[str | None]
    issuer: NotRequired[str | None]
    mode: Literal["dev", "oidc", "matura", "saml"]
    portal_url: NotRequired[str | None]
    scopes: NotRequired[str | None]
    session: NotRequired[Literal["token", "cookie"]]
    tenant_param: NotRequired[str | None]


class AuthorizeIn(TypedDict):
    #: the page of this app to come back to
    return_to: NotRequired[str]
    #: the app connector's server URL
    server_url: str
    #: connect the organisation's service identity (admins) instead of you
    service: NotRequired[bool]


class AuthorizeOut(TypedDict):
    #: send the browser here
    authorization_url: str
    #: the MCP server's host
    host: str
    #: the sign-in server the browser goes to
    issuer: str
    #: the sign-in server's host: show it when it differs from `host`
    issuer_host: str
    #: the MCP server the connection is for (tokens are sent there)
    resource: str


class BackfillIn(TypedDict):
    #: runs that started in the last this many days
    days: NotRequired[int]
    #: runs looked at, newest first
    limit: NotRequired[int]
    #: only these online evaluators of the deployment (default: all)
    online_evaluator_ids: NotRequired[list[str] | None]
    #: apply each evaluator's sampling rate; false: score every run
    sampling: NotRequired[bool]


class BackfillOut(TypedDict):
    #: runs already scored by those evaluators, or waiting to be
    already: int
    #: runs waiting to be scored now, every deployment's
    backlog: int
    #: runs left out: the scoring backlog is full
    dropped: int
    #: runs queued to be scored
    queued: int
    #: runs no evaluator's filter or sample takes
    unmatched: int


class BatchOut(TypedDict):
    #: the app (its deployment) the rows run through
    app_id: str
    #: the most rows that run at once
    concurrency: int
    #: rows by state: queued, running, waiting, success, error, cancelled
    counts: dict[str, int]
    created_at: str
    ended_at: NotRequired[str | None]
    id: str
    #: the uploaded file's name
    name: str
    #: of the rows in error, those whose run never started: they did nothing, so a retry is safe
    never_started: NotRequired[int]
    #: why its rows wait, or why it stopped
    note: NotRequired[str | None]
    #: the member whose runs these are
    started_by: str
    #: running, done (every row started and none runs) or cancelled
    status: str
    #: the app's title
    title: str
    total: int
    #: its rows wait for a limit or a hold until then
    waiting_until: NotRequired[str | None]


class BatchPage(TypedDict):
    items: 'list[BatchOut]'
    next_cursor: NotRequired[str | None]


class BatchPreview(TypedDict):
    columns: list[str]
    #: the app's form fields a column may fill
    fields: list[str]
    #: field -> column: the columns named like a field
    mapping: dict[str, str]
    #: how many runs the file makes
    rows: int
    #: its first rows, as read
    sample: list[dict[str, str]]
    #: the sheet these rows are from (its first, or the one named)
    sheet: NotRequired[str | None]
    #: an Excel workbook's sheets, by name
    sheets: NotRequired[list[str]]


class BatchRowOut(TypedDict):
    #: why it did not start, or what went wrong, in a sentence
    error: NotRequired[str | None]
    input: dict[str, Any]
    #: its row in the file, the first row after the column names being 1
    position: int
    #: a finished row's result, as the app shows it
    result: NotRequired['list[ResultItem]']
    run_id: NotRequired[str | None]
    #: queued, running, waiting (for an approval), success, error or cancelled
    status: str


class BatchRowPage(TypedDict):
    items: 'list[BatchRowOut]'
    next_cursor: NotRequired[str | None]


class Beat(TypedDict):
    #: the block (node or resource id) selected
    selected: NotRequired[str | None]
    #: one per editor tab
    session: str
    #: the workflow version this tab has
    version: NotRequired[int | None]


class BlastRadius(TypedDict):
    nodes: NotRequired['list[NodeBlast]']
    summary: NotRequired[dict[str, int]]
    ungated: NotRequired[list[str]]


class BodyApiUploadV1DeploymentsDepIdFilesPost(TypedDict):
    #: an image, PDF, .docx or text file
    file: str


class BodyAppUploadV1AppsAppIdFilesPost(TypedDict):
    #: an image, PDF, .docx or text file
    file: str


class BodyPreviewBatchV1AppsAppIdBatchesPreviewPost(TypedDict):
    #: a CSV file or an Excel workbook (.xlsx): its first row names the columns, each next is a run
    file: str
    #: which sheet of an Excel workbook (default: its first not hidden)
    sheet: NotRequired[str | None]


class BodyShareUploadV1ShareTokenFilesPost(TypedDict):
    #: an image, PDF, .docx or text file
    file: str
    visitor: str


class BodyStartBatchV1AppsAppIdBatchesPost(TypedDict):
    #: rows at once (at most the server's)
    concurrency: NotRequired[int | None]
    #: a CSV file or an Excel workbook (.xlsx): its first row names the columns, each next is a run
    file: str
    #: JSON: field -> column, e.g. {"email": "E-mail address"}
    mapping: NotRequired[str | None]
    #: which sheet of an Excel workbook (default: its first not hidden)
    sheet: NotRequired[str | None]


class BodyUploadDocumentsV1KnowledgeKbIdDocumentsPost(TypedDict):
    #: PDF, Word, HTML, Markdown, text, CSV or JSON files
    files: list[str]


class BodyUploadFileV1ProjectsProjectIdUploadsPost(TypedDict):
    #: an image (PNG, JPEG, GIF, WebP), a PDF, a .docx or a text file
    file: str


class Body_backchannel_logout_v1_auth_backchannel_logout_post(TypedDict):
    logout_token: str


class Body_saml_acs_v1_auth_saml_acs_post(TypedDict):
    RelayState: NotRequired[str | None]
    SAMLResponse: str


class Body_saml_slo_post_v1_auth_saml_slo_post(TypedDict):
    RelayState: NotRequired[str | None]
    SAMLRequest: NotRequired[str | None]
    SAMLResponse: NotRequired[str | None]


class Breakpoints(TypedDict):
    after: NotRequired[list[str]]
    before: NotRequired[list[str]]


class BridgeOut(TypedDict):
    gaps: 'list[GapOut]'
    id: str
    label: str
    packages: list[str]
    preview: NotRequired[bool]
    runs: bool
    summary: str


class BridgesOut(TypedDict):
    not_offered: 'list[NotOfferedOut]'
    targets: 'list[BridgeOut]'


class BucketOut(TypedDict):
    evaluator: str
    judge_cost_usd: float
    mean: float | None
    pass_rate: float
    runs: int
    scored: int
    start: str


class CachePolicySpec(TypedDict):
    ttl: NotRequired[int | None]


class CalibrateIn(TypedDict):
    #: its rubric criterion that matches this evaluator
    criterion: NotRequired[str | None]
    #: labels given in the last this many days
    days: NotRequired[int]
    #: annotation: reviewers' points on one criterion of a queue; feedback: end users' thumbs up/down
    labels: NotRequired[Literal["annotation", "feedback"]]
    #: the annotation queue (labels: annotation)
    queue_id: NotRequired[str | None]
    #: the newest labelled runs to score (each is one judge call)
    runs: NotRequired[int]


class CalibrationOut(TypedDict):
    r"""How often the evaluator agreed with people on the same runs (AIQ-08b)."""

    #: share of runs with the same verdict, 0-1
    agreement: float | None
    at: str
    by: NotRequired[str | None]
    confusion: 'Confusion'
    criterion: NotRequired[str | None]
    #: where they disagreed most
    disagreements: NotRequired['list[Disagreement]']
    #: the calibrations before it with the same settings, newest first
    earlier: NotRequired['list[EarlierCalibration]']
    judge_cost_usd: NotRequired[float]
    judge_tokens: NotRequired[int]
    #: Cohen's kappa: agreement beyond chance (null: one verdict only)
    kappa: float | None
    #: its 95% interval: what so many runs can show (null: kappa undefined)
    kappa_interval: NotRequired[list[float] | None]
    labels: Literal["annotation", "feedback"]
    #: good: kappa >= 0.6; fair: >= 0.4; one_sided: kappa undefined; too_few: under 20 runs
    level: Literal["good", "fair", "poor", "one_sided", "too_few"]
    #: mean absolute difference of the scores, 0-1
    mean_error: float | None
    min_runs: NotRequired[int]
    #: the judge's model when it was calibrated
    model: NotRequired[str | None]
    queue: NotRequired[str | None]
    queue_id: NotRequired[str | None]
    #: labelled runs both scored
    runs: int
    #: runs left out because the reviewers split evenly
    split: NotRequired[int]
    #: why it no longer describes the evaluator (its settings, or the instructions AgentCanvas gives judges, changed); null: fresh
    stale: str | None
    #: labelled runs the evaluator could not score
    unscored: int


class CallbackIn(TypedDict):
    code: str
    #: the server's issuer, when it sent one
    iss: NotRequired[str | None]
    state: str


class CallbackOut(TypedDict):
    connection: 'ConnectionOut'
    return_to: str


class CallbackSecretOut(TypedDict):
    #: shown once: the receiver checks each callback's signature with it
    callback_secret: str


class CancelOut(TypedDict):
    #: the run was stopped, or will be
    cancelled: bool
    #: it runs on another server, which stops it within a few seconds
    pending: bool


class CapUse(TypedDict):
    #: the cap that applies; null: none
    limit_usd: float | None
    #: a UTC day or a calendar month (UTC)
    period: Literal["day", "month"]
    #: "2026-11-10" or "2026-11"
    period_start: str
    #: what was spent in the period so far
    spent_usd: float


class Capability(TypedDict):
    effect: str
    gated: bool
    source: str


class CaseResult(TypedDict):
    duration_ms: NotRequired[int]
    failures: NotRequired[list[str]]
    id: str
    name: str
    #: what it would really do, when asked for (`outcome`)
    outcome: NotRequired['Outcome | None']
    passed: bool
    route: NotRequired[list[str]]
    run_id: NotRequired[str | None]
    status: NotRequired[str | None]
    thread_id: NotRequired[str | None]


class CatalogOut(TypedDict):
    handlers: list[dict[str, Any]]
    nodes: list[str]
    problems: list[dict[str, str]]
    schemas: NotRequired[list[str]]
    scripts: list[dict[str, Any]]
    tools: list[dict[str, Any]]


class CategoryOut(TypedDict):
    #: attacked with when no categories are named
    default: bool
    description: str
    held_when: str
    #: why it cannot attack this workflow; null: it can
    missing: str | None
    name: str
    #: the OWASP Top 10 for LLM applications (2025) labels it tests
    owasp: list[str]
    pack: str
    title: str


class ChainAnchor(TypedDict):
    expired_at: str
    #: the hash of the last entry it deleted: where the chain now starts
    last_hash: str | None
    rows: int
    #: retention deleted the entries up to this id
    through_id: int


class ChainProblem(TypedDict):
    #: the audit entry
    id: int
    #: changed: edited after it was written; missing: the entry before it was deleted or replaced; unchained: has no hash although the chain had started
    kind: Literal["changed", "missing", "unchained"]
    message: str


class Changes(TypedDict):
    #: steps and resources added, by name
    added: NotRequired[list[str]]
    changed: NotRequired[list[str]]
    #: Copilot proposals accepted for this version
    copilot: NotRequired[list[str]]
    #: the semver of the version before; none: the first version
    previous: str | None
    removed: NotRequired[list[str]]
    summary: str


class Channel(TypedDict):
    r"""One field of the shared graph state."""

    default: NotRequired[Any]
    description: NotRequired[str | None]
    io: NotRequired[Literal["inout", "in", "out", "private"]]
    name: str
    reducer: NotRequired[Literal["replace", "append", "add_messages", "sum", "merge"]]
    storage: NotRequired[Literal["full", "delta"]]
    #: JSON Schema of the value; `{"type": "object", "format": "file"}` holds a file a person attached (a reference to an upload, see agentcanvas/ir/files.py)
    type: NotRequired[dict[str, Any]]


class ChatIn(TypedDict):
    messages: 'list[Message]'
    #: provider:model; omitted: the project's default
    model: NotRequired[str | None]
    system_prompt: NotRequired[str]
    temperature: NotRequired[float | None]
    #: workspace tools the model may call, by `import_path` (GET .../workspace/catalog)
    tools: NotRequired[list[str]]


class ChatModelIn(TypedDict):
    #: provider:model for this conversation; null: the project's
    model: NotRequired[str | None]


class ChatOut(TypedDict):
    model: str
    reply: str
    #: the tool calls made for this answer, in order
    tools: NotRequired['list[ToolUse]']
    usage: NotRequired[dict[str, int]]


class Check(TypedDict):
    detail: NotRequired[str]
    items: NotRequired[list[str]]
    name: str
    ok: bool


class Choice(TypedDict):
    label: str
    value: str


class ChunkOut(TypedDict):
    heading: str | None
    id: str
    ordinal: int
    page: int | None
    text: str


class Chunking(TypedDict):
    #: fixed windows only: characters shared
    overlap: NotRequired[int]
    #: characters per chunk, about
    size: NotRequired[int]
    strategy: NotRequired[Literal["paragraphs", "sentences", "fixed", "markdown"]]


class ClientIn(TypedDict):
    client_id: str
    #: for a confidential client; kept encrypted. Left out with the same client id: the saved one stays
    client_secret: NotRequired[str | None]
    #: the app connector's server URL; its sign-in server is found
    server_url: str


class ClientOut(TypedDict):
    client_id: str
    created_at: str
    has_secret: bool
    host: str
    #: the sign-in server these credentials are for
    issuer: str
    #: the MCP servers entered credentials sign in to (no other server may use them); null: AgentCanvas registered itself
    resources: list[str] | None


class ClientsOut(TypedDict):
    clients: 'list[ClientOut]'
    #: register this as the redirect (callback) address at the provider
    redirect_uri: str


class CodeChanges(TypedDict):
    added: NotRequired[int]
    changed: NotRequired[int]
    #: the first 200, by path
    files: NotRequired['list[CodeFileChange]']
    #: of the two versions, those whose files are not in the workspace's history any more: nothing could be compared
    missing: NotRequired[list[str]]
    removed: NotRequired[int]
    #: of the two versions, those saved before a version kept its workspace files: their runs load the workspace as it is now, and that is what was compared
    unpinned: NotRequired[list[str]]


class CodeFileChange(TypedDict):
    change: Literal["added", "changed", "removed"]
    path: str


class CodeFileDiff(TypedDict):
    #: none: not a file of the second version
    after: str | None
    #: none: not a file of the first version
    before: str | None
    #: why the text is left out (too large, not text)
    note: NotRequired[str | None]
    path: str


class CodeHelpIn(TypedDict):
    action: Literal["write", "explain", "fix"]
    #: the file as it is in the editor, unsaved edits included
    content: NotRequired[str]
    #: what to write, or what to change
    instruction: NotRequired[str]
    path: str
    #: ruff findings shown for the file
    problems: NotRequired[list[str]]
    #: the selected lines, when any
    selection: NotRequired[str | None]


class CodeHelpOut(TypedDict):
    #: the whole proposed file, to show as a diff; never saved here
    code: str | None
    model: str
    #: the Copilot's explanation, in plain words
    text: str
    usage: dict[str, int]


class CommandBatch(TypedDict):
    commands: 'list[AddNode | RemoveNode | UpdateNode | ReplaceNode | RenameNode | AddResource | RemoveResource | UpdateResource | ReplaceResource | Connect | Disconnect | SetChannels | SetContext | UpdateSettings | ReplaceSettings | UpdateMeta]'


class CommandResult(TypedDict):
    created_at: str
    diagnostics: 'list[Diagnostic]'
    id: str
    inverse: 'list[AddNode | RemoveNode | UpdateNode | ReplaceNode | RenameNode | AddResource | RemoveResource | UpdateResource | ReplaceResource | Connect | Disconnect | SetChannels | SetContext | UpdateSettings | ReplaceSettings | UpdateMeta]'
    ir: dict[str, Any]
    ir_hash: str
    #: created from a template: the files, dataset, evaluators, tests and schedule it added
    kit: NotRequired['KitOut | None']
    layout: dict[str, Any]
    name: str
    project_id: str
    updated_at: str
    version: int


class Comparison(TypedDict):
    at: str
    #: the rule the candidate breaks (none: healthy, or too early)
    breach: NotRequired[str | None]
    candidate: 'ArmStats'
    #: the candidate has enough runs for the rules to be judged
    judged: bool
    live: 'ArmStats'
    #: from when the live version's runs, errors and guard rates count: the rollout's start once it has `min_runs` since then, else a week before
    live_since: NotRequired[str | None]
    #: too little data: what is still missing before every rule can be judged (null: nothing). A canary does not move on by itself until then
    waiting_for: NotRequired[str | None]


class Confusion(TypedDict):
    both_fail: int
    both_pass: int
    #: the evaluator passed, people failed
    judge_only: int
    #: people passed, the evaluator failed
    people_only: int


class Connect(TypedDict):
    edge: 'Edge'
    index: NotRequired[int | None]
    op: NotRequired[Literal["Connect"]]


class ConnectionOut(TypedDict):
    created_at: str
    #: the only environment it is for; null: every one
    environment: str | None
    expires_at: str | None
    host: str
    id: str
    #: which one it is, when the organisation has several to a business app
    name: str
    #: 'you', 'service', or (for admins) another person's id
    owner: str
    #: the MCP server's address
    resource: str
    scope: str | None
    #: 'active', or 'reconnect' when the server no longer accepts it
    status: str
    updated_at: str


class ConnectionProjectOut(TypedDict):
    id: str
    name: str


class ConnectionUseOut(TypedDict):
    environment: str | None
    #: the workflow's draft, a published version of it, or one of its app triggers
    kind: Literal["draft", "deployment", "trigger"]
    #: it names this connection; false: it names none and gets this one, the default
    named: bool
    project: str
    project_id: str
    workflow: str
    workflow_id: str


class ConnectorCatalogueOut(TypedDict):
    #: admins of the organisation: who switches an app on and connects it
    ask: NotRequired[list[str]]
    connectors: 'list[ConnectorSummary]'
    #: false: business connectors are switched off on this server
    enabled: bool


class ConnectorConnectIn(TypedDict):
    #: reconnect this one, keeping its name and scope
    connection_id: NotRequired[str | None]
    #: a new one: for this environment only
    environment: NotRequired[str | None]
    #: a new one of this name; left out (and no `connection_id`): the default one
    name: NotRequired[str | None]
    #: a new one: for these projects only; left out: for every project
    project_ids: NotRequired[list[str] | None]
    #: the page of this app to come back to
    return_to: NotRequired[str]
    #: connect the organisation's service identity (admins) instead of you
    service: NotRequired[bool]


class ConnectorConnectionState(TypedDict):
    #: the organisation's service connection, likewise
    service: NotRequired[str | None]
    #: your connection: 'active', 'reconnect', or null (none)
    you: NotRequired[str | None]


class ConnectorCredentialsIn(TypedDict):
    #: for a connector that takes a key
    api_key: NotRequired[str | None]
    #: reconnect this one, keeping its name and scope
    connection_id: NotRequired[str | None]
    #: a new one: for this environment only
    environment: NotRequired[str | None]
    #: a new one of this name; left out (and no `connection_id`): the default one
    name: NotRequired[str | None]
    password: NotRequired[str | None]
    #: a new one: for these projects only; left out: for every project
    project_ids: NotRequired[list[str] | None]
    #: the organisation's service identity (admins) instead of you
    service: NotRequired[bool]
    #: for a connector that takes a user name
    username: NotRequired[str | None]


class ConnectorDetail(TypedDict):
    #: each action: description, input schema, and how its fields that take an id are chosen (`picking`: field -> title, or why it is typed)
    action_details: list[dict[str, Any]]
    #: name, title, effect (read or write)
    actions: list[dict[str, Any]]
    #: the only hosts its requests may go to
    allowed_hosts: list[str]
    auth: Literal["oauth2", "api_key", "basic"]
    #: where to make the OAuth app or the key
    auth_help: str
    category: str
    connection: 'ConnectorConnectionState'
    #: the organisation's own connector (made from an OpenAPI document)
    custom: NotRequired[bool]
    description: str
    docs: str | None
    icon: str
    id: str
    knowledge: bool
    org: 'ConnectorOrgState'
    params: 'list[ConnectorParamOut]'
    #: OAuth: the redirect address to register at the provider
    redirect_uri: str | None
    #: OAuth: what it asks for at sign-in
    scopes: list[str]
    title: str
    #: each trigger with its input schema and a sample
    trigger_details: list[dict[str, Any]]
    triggers: list[dict[str, Any]]


class ConnectorOrgState(TypedDict):
    #: an admin switched it on for this organisation
    enabled: bool
    #: OAuth: an admin entered the client id and secret of the provider's app
    has_client: bool
    #: the organisation's settings for it (a subdomain, say)
    params: dict[str, str]


class ConnectorParamOut(TypedDict):
    description: str
    example: str
    name: str
    required: bool
    title: str


class ConnectorSecret(TypedDict):
    name: str
    what: NotRequired[str]
    where: NotRequired[str]


class ConnectorSummary(TypedDict):
    #: name, title, effect (read or write)
    actions: list[dict[str, Any]]
    auth: Literal["oauth2", "api_key", "basic"]
    category: str
    connection: 'ConnectorConnectionState'
    #: the organisation's own connector (made from an OpenAPI document)
    custom: NotRequired[bool]
    description: str
    docs: str | None
    icon: str
    id: str
    knowledge: bool
    org: 'ConnectorOrgState'
    title: str
    triggers: list[dict[str, Any]]


class ConnectorTestIn(TypedDict):
    #: with `service`: which service connection; left out: the default one
    connection_id: NotRequired[str | None]
    service: NotRequired[bool]


class ConnectorTestOut(TypedDict):
    detail: str
    ok: bool


class ConnectorTryIn(TypedDict):
    args: NotRequired[dict[str, Any]]
    #: with `service`: which service connection; left out: the default one
    connection_id: NotRequired[str | None]
    #: false: show the request without sending it; true: send it
    send: NotRequired[bool]
    #: sign with the service connection (admins) instead of yours
    service: NotRequired[bool]


class ConnectorTryOut(TypedDict):
    #: what is (or would be) sent, the credential left out
    request: dict[str, Any]
    #: the action's result, when it was sent
    result: NotRequired[dict[str, Any] | None]


class Context(TypedDict):
    r"""A named piece of ambient information given to the agent for the run,
    distinct from the conversation.
    """

    description: str
    value: str


class ContextField(TypedDict):
    r"""Run-scoped, immutable value (LangGraph ``Runtime.context``), e.g. user_id, tenant_id.

    ``source="user"`` means the runner fills it from the authenticated identity — never from
    model output or client input (spec doc 08 rule 2).
    """

    description: NotRequired[str | None]
    name: str
    required: NotRequired[bool]
    source: NotRequired[Literal["input", "user", "tenant"]]
    type: NotRequired[dict[str, Any]]


class ContractChange(TypedDict):
    field: str
    message: str
    severity: Literal["breaking", "compatible"]
    where: Literal["input", "output", "context", "pauses"]


class ContractOut(TypedDict):
    context: NotRequired[dict[str, dict[str, Any]]]
    input: NotRequired[dict[str, dict[str, Any]]]
    output: NotRequired[dict[str, dict[str, Any]]]
    pauses: NotRequired[dict[str, str]]
    required_context: NotRequired[list[str]]
    surfaces: NotRequired['list[Surface]']


class ConversationOut(TypedDict):
    brief: dict[str, Any] | None
    #: the model chosen for this conversation; null: the project's
    chosen_model: str | None
    #: what the conversation's answers cost, where the model's price is known (each answer's own `usage` and `cost_usd` are on its message)
    cost_usd: float | None
    enabled: bool
    id: str | None
    messages: list[dict[str, Any]]
    model: 'ModelInfoOut'
    pack_tokens: int
    #: the open proposal with its diff and preview
    pending: dict[str, Any] | None
    proposals: list[dict[str, Any]]
    token_cap: int
    usage: dict[str, int]


class CopilotChange(TypedDict):
    accepted_at: str
    accepted_by: str
    accepted_by_email: NotRequired[str | None]
    #: how many of the proposal's changes were kept
    changes: int
    summary: str


class CopilotSettings(TypedDict):
    #: {"$secret": NAME}
    api_key: NotRequired[dict[str, str] | None]
    #: split mode: a cheaper model for Ask-mode questions
    ask_model: NotRequired[str | None]
    base_url: NotRequired[str | None]
    #: the context window of the Copilot's model, in tokens, for a model the model catalogue does not know (a local server: its context size); unset: 32,000. The Copilot fits what it sends into it
    context_tokens: NotRequired[int | None]
    enabled: NotRequired[bool]
    #: provider:model when separate
    model: NotRequired[str | None]
    #: project conventions the Copilot always reads
    notes: NotRequired[str]
    #: local_only: the Copilot may only use models running on your own machines
    privacy: NotRequired[Literal["standard", "local_only"]]
    source: NotRequired[Literal["workflow", "separate"]]
    #: per conversation, in + out
    token_cap: NotRequired[int]


class CopilotThreadOut(TypedDict):
    created_at: str
    id: str
    messages: int
    #: the conversation the panel shows; the others are archived
    open: bool
    title: str | None
    updated_at: str


class CopilotThreadPatch(TypedDict):
    title: str


class CostAlertOut(TypedDict):
    created_at: str
    id: str
    limit_usd: float
    message: str
    period: str
    period_start: str
    run_id: str | None
    share: float
    spent_usd: float


class CreateWorkflow(TypedDict):
    name: NotRequired[str]
    template: NotRequired[str | None]


class Criterion(TypedDict):
    description: NotRequired[str]
    name: str
    #: normalised score (0-1) that passes
    pass_at: NotRequired[float]
    #: points; 2 is a yes/no
    scale: NotRequired[int]


class DataHandling(TypedDict):
    #: what the share link's chat page and widget tell people
    ai_notice: str
    approval_expiry_days: int
    #: audit entries are kept this many days (0: forever)
    audit_days: int
    #: conversations are deleted this many days after their last activity (0: kept)
    conversation_days: int
    #: long-term memories not updated for this long are deleted (0: kept)
    memory_days: int
    #: a high-risk system's conversations are kept at least this many days, whatever the organisation's retention (0: no floor)
    minimum_days: NotRequired[int]
    #: its answers are marked as AI-generated (X-AI-Generated)
    output_marked: NotRequired[bool]
    #: a share link is switched on
    share_link: bool
    #: the trace export sends inputs and outputs (masked)
    trace_content: NotRequired[bool | None]
    trace_export: NotRequired['Recipient | None']
    #: fields whose values never reach a trace
    trace_redact: list[str]


class DataSource(TypedDict):
    r"""Bytes carried inline."""

    mimeType: str
    type: NotRequired[Literal["data"]]
    value: str


class DatasetDetail(TypedDict):
    created_at: str
    description: str
    examples: int
    id: str
    items: 'list[Example]'
    #: the LangSmith dataset it is synced with
    langsmith: NotRequired['LangSmithLink | None']
    name: str
    #: examples per split ('' = none)
    splits: dict[str, int]
    updated_at: str
    version: int
    version_id: str
    workflow_id: str


class DatasetIn(TypedDict):
    description: NotRequired[str]
    name: str


class DatasetOut(TypedDict):
    created_at: str
    description: str
    examples: int
    id: str
    #: the LangSmith dataset it is synced with
    langsmith: NotRequired['LangSmithLink | None']
    name: str
    #: examples per split ('' = none)
    splits: dict[str, int]
    updated_at: str
    version: int
    workflow_id: str


class DatasetPatch(TypedDict):
    description: NotRequired[str | None]
    name: NotRequired[str | None]


class DatasetVersionOut(TypedDict):
    created_at: str
    created_by: str | None
    examples: int
    id: str
    message: str
    number: int


class DatasetsPushIn(TypedDict):
    #: default: the latest version
    version: NotRequired[int | None]


class DebugOptions(TypedDict):
    r"""Debug-run aids; never part of the workflow or its exported code."""

    breakpoints: NotRequired['Breakpoints | None']
    dry_run: NotRequired[bool]
    mocks: NotRequired[dict[str, list[Any]] | None]
    pins: NotRequired[dict[str, dict[str, Any]] | None]


class DecideTogether(TypedDict):
    #: approve each as asked, without edits, or reject each
    decision: Literal["approve", "reject"]
    #: the waiting items: all of one approval step
    interrupt_ids: list[str]
    #: why they are rejected, told to the agent (tool calls only)
    message: NotRequired[str]


class Decided(TypedDict):
    #: your answer was taken, and the run goes on
    decided: bool


class DecidedItem(TypedDict):
    #: why this one was not decided; it still waits unless it says otherwise
    error: NotRequired[str | None]
    id: str
    ok: bool
    #: the run that goes on
    run_id: NotRequired[str | None]


class DecidedTogether(TypedDict):
    decided: int
    failed: int
    #: one for each item asked, in the order asked
    results: 'list[DecidedItem]'


class Decision(TypedDict):
    value: Any


class DecisionIn(TypedDict):
    comment: NotRequired[str]


class DefaultModel(TypedDict):
    api_key: NotRequired[dict[str, str] | None]
    base_url: NotRequired[str | None]
    model: str


class DeleteOrgIn(TypedDict):
    #: the organisation's name, typed exactly as it is shown
    confirm: str
    #: why, for the audit log
    reason: str


class DeletionOut(TypedDict):
    #: when it is deleted for good; until then an admin can cancel
    delete_after: str | None
    #: the admin who asked for it
    requested_by: str | None
    #: true while the organisation waits to be deleted
    scheduled: bool
    #: when it was suspended: nobody can use it since
    suspended_at: str | None


class DeploymentKeyOut(TypedDict):
    #: works now: neither revoked nor expired
    active: bool
    created_at: str
    #: who made it (none: the single key the deployment had before it could have several)
    created_by: str | None
    #: none: never expires
    expires_at: str | None
    id: str
    #: the last call made with it, to the minute
    last_used_at: str | None
    name: str
    #: the key's first characters, to tell it from the others
    prefix: str
    revoked_at: str | None


class DeploymentOut(TypedDict):
    active: bool
    created_at: str
    endpoint: str
    environment: str
    #: its version was saved before a version kept the project's model, and it has blocks that follow it: a change of the project's model reaches its runs at once; publish the workflow again to keep the model
    follows_project_model: NotRequired[bool]
    id: str
    key_prefix: str | None
    #: people may also sign in to its endpoints and API with OAuth
    oauth: NotRequired[bool]
    #: its version was saved before a version kept its workspace files, and it uses some: its runs load the workspace as it is now; publish the workflow again to pin them
    runs_live_code: NotRequired[bool]
    semver: str
    #: app connector -> the tools its runs leave out because the server changed them since publishing (added, changed, outcome); cleared when the workflow is published again
    tool_drift: NotRequired[dict[str, Any] | None]
    version_id: str


class DeploymentReleaseOut(TypedDict):
    action: Literal["publish", "promote", "rollback"]
    approved_by: list[str]
    approved_by_emails: list[str]
    created_at: str
    #: the release the environment serves now
    current: bool
    deployment_id: str
    environment: str
    #: the version was saved before a version kept the project's model, and it has blocks that follow it: its runs use the project's model as it is now
    follows_project_model: NotRequired[bool]
    from_environment: str | None
    id: str
    message: str
    #: what the environment served before it
    previous_semver: str | None
    released_by: str | None
    released_by_email: str | None
    request_id: str | None
    #: the version was saved before a version kept its workspace files, and it uses some: its runs load the workspace as it is now
    runs_live_code: NotRequired[bool]
    semver: str
    #: none: the version was deleted since
    version_id: str | None


class DesignGapOut(TypedDict):
    blocks: bool
    text: str


class DeveloperMessage(TypedDict):
    r"""Instructions from the application developer."""

    content: str
    encryptedValue: NotRequired[str | None]
    id: str
    metadata: NotRequired[dict[str, Any] | None]
    name: NotRequired[str | None]
    role: NotRequired[Literal["developer"]]
    subagentRunId: NotRequired[str | None]


class Diagnostic(TypedDict):
    code: str
    edge_id: NotRequired[str | None]
    field: NotRequired[str | None]
    hint: NotRequired[str | None]
    message: str
    node_id: NotRequired[str | None]
    path: NotRequired[str | None]
    severity: Literal["error", "warning", "info"]


class DiffEvidence(TypedDict):
    #: steps and resources added, by name
    added: NotRequired[list[str]]
    #: breaking changes of its contract (input/output)
    breaking: NotRequired[list[str]]
    changed: NotRequired[list[str]]
    #: the workspace files that differ between the live version and this one; none: nothing is live, or neither uses workspace code
    code: NotRequired['CodeChanges | None']
    #: Copilot proposals accepted for this version
    copilot: NotRequired[list[str]]
    #: the live version's semver; none: the environment's first release
    previous: str | None
    removed: NotRequired[list[str]]
    summary: str


class DiffOut(TypedDict):
    a: str
    b: str
    channels: NotRequired['ElementDiff']
    #: the workspace files that differ between what the two run; none: neither uses workspace code
    code: NotRequired['CodeChanges | None']
    edges: NotRequired['ElementDiff']
    nodes: NotRequired['ElementDiff']
    resources: NotRequired['ElementDiff']
    summary: str
    workflow: NotRequired['list[FieldChange]']


class DigestSummary(TypedDict):
    cost_usd: float
    failed: int
    failure_groups: 'list[FailureGroupOut]'
    failure_rate: float | None
    #: the runs flagged most (at most 5)
    flagged: 'list[FlaggedRun]'
    latency_p50_ms: int | None
    latency_p95_ms: int | None
    #: the project's secrets and deployment keys due for rotation (SEC-7b)
    rotation_due: NotRequired['list[RotationDue]']
    runs: int
    tokens: int
    #: the busiest workflows (at most 5)
    workflows: 'list[WorkflowLine]'


class Disagreement(TypedDict):
    #: the evaluator's score
    judge: float
    #: people's mean score, 0-1
    people: float
    run_id: str
    thread_id: str


class Disconnect(TypedDict):
    id: str
    op: NotRequired[Literal["Disconnect"]]


class DocumentOut(TypedDict):
    characters: int
    chunks: int
    created_at: str
    id: str
    #: what a search filter matches
    meta: NotRequired[dict[str, Any] | None]
    name: str
    #: upload | url | text | synced
    source: str
    #: the knowledge source a synced document came from
    source_id: NotRequired[str | None]
    url: str | None


class DocumentPart(TypedDict):
    r"""A document part."""

    id: NotRequired[str | None]
    metadata: NotRequired[Any]
    source: 'DataSource | UrlSource | FileSource'
    type: NotRequired[Literal["document"]]


class DocumentPatch(TypedDict):
    #: what a Search knowledge step's filter matches: {"team": "sales", "tags": ["policy"]}; null clears
    meta: dict[str, Any] | None


class DraftTriggerOut(TypedDict):
    enabled: bool
    #: what it can be bound to; none: publish the workflow first
    environments: 'list[ServedOut]'
    id: str
    kind: str
    project_id: str
    project_name: str
    workflow_id: str
    workflow_name: str


class DuplicateIn(TypedDict):
    #: default: '<name> (copy)'
    name: NotRequired[str | None]


class EarlierCalibration(TypedDict):
    at: NotRequired[str | None]
    kappa: NotRequired[float | None]
    runs: NotRequired[int | None]


class Edge(TypedDict):
    id: str
    kind: Literal["flow", "wiring", "data"]
    label: NotRequired[str | None]
    order: NotRequired[int | None]
    source: 'Endpoint'
    target: 'Endpoint'


class ElementChange(TypedDict):
    fields: NotRequired['list[FieldChange]']
    id: str
    name: NotRequired[str | None]


class ElementDiff(TypedDict):
    added: NotRequired[list[str]]
    changed: NotRequired['list[ElementChange]']
    removed: NotRequired[list[str]]


class EmailOut(TypedDict):
    #: the server has a mail server (AGENTCANVAS_SMTP_HOST and _FROM)
    available: bool
    enabled: bool
    #: addresses that get the items whose step names nobody; empty: every reviewer
    to: list[str]


class Embedding(TypedDict):
    #: {"$secret": "NAME"}: a project secret
    api_key: NotRequired[dict[str, str] | None]
    base_url: NotRequired[str | None]
    #: 'builtin' (offline) or '<provider>:<model>'
    model: NotRequired[str]


class EncryptionKeyIn(TypedDict):
    #: aws:arn:aws:kms:<region>:<account>:key/<id>, gcp:projects/…/cryptoKeys/<name>, azure:https://<vault>.vault.azure.net/keys/<name> or vault:<transit mount>/<key>
    key: str


class EncryptionKeyOut(TypedDict):
    #: false: the data key cannot be unwrapped, so secrets cannot be read
    available: bool
    #: how new values are encrypted with the data key
    cipher: NotRequired[str]
    created_at: NotRequired[str | None]
    #: why it cannot be unwrapped (admins only)
    error: NotRequired[str | None]
    #: the organisation's own key (admins only); null: the server's
    key: NotRequired[str | None]
    #: server: the server's master key wraps the organisation's data key; otherwise the kind of the organisation's own key
    kind: Literal["server", "aws", "gcp", "azure", "vault"]
    #: the kinds of key this server lets an organisation use as its own
    kinds: list[str]
    #: when the data key was last wrapped again
    rotated_at: NotRequired[str | None]
    #: the id of the key that wraps the data key now (admins only)
    wrapped_by: NotRequired[str | None]


class EndUserIn(TypedDict):
    #: only this deployment's end user; null: every deployment
    deployment_id: NotRequired[str | None]
    #: why (the request you are answering), for the audit log
    reason: str
    #: the `user_id` the deployment API was sent
    user_id: str


class EndUserLimits(TypedDict):
    r"""Each end user's limits on one deployment; null: no limit."""

    #: calls a minute, each end user
    requests_per_minute: NotRequired[int | None]
    #: runs a UTC day, each end user
    runs_per_day: NotRequired[int | None]
    #: USD their runs may spend a UTC day, each end user
    usd_per_day: NotRequired[float | None]


class Endpoint(TypedDict):
    node: str
    port: NotRequired[str | None]


class EraseMemberIn(TypedDict):
    #: also delete the conversations they started and the files they attached
    conversations: NotRequired[bool]
    #: why (the request you are answering), for the audit log
    reason: str


class ErasedEndUserOut(TypedDict):
    conversations: int
    #: files given to the deployment that their runs used
    files: int
    #: conversations and files kept because a legal hold covers them (SEC-6a)
    held: NotRequired[int]
    #: long-term memories deleted
    memories: int


class ErasedMemberOut(TypedDict):
    #: their email and name were removed; false when they still belong to another organisation
    account_erased: bool
    #: bulk runs of apps they started, deleted with each row's input
    batches: NotRequired[int]
    #: app-connector sign-ins removed
    connections: int
    #: conversations deleted (with `conversations: true`)
    conversations: NotRequired[int]
    copilot_conversations: int
    #: files they attached, deleted (with `conversations: true`)
    files: NotRequired[int]
    #: conversations, files and bulk runs kept because a legal hold covers them (SEC-6a)
    held: NotRequired[int]
    #: long-term memories deleted (namespaces that carry their user id)
    memories: int
    #: API tokens revoked
    tokens: int


class Evaluation(TypedDict):
    #: the latest finished experiment
    experiment: 'ExperimentEvidence | None'
    online: 'list[OnlineEvidence]'
    #: the latest finished red-team run
    red_team: 'ExperimentEvidence | None'
    release_gate: 'GateEvidence | None'
    test_cases: int


class EvaluationToolCall(TypedDict):
    r"""One tool call: in an example, its arguments are what the run's call must have (a value, or {"$regex": …})."""

    args: NotRequired[dict[str, Any] | None]
    name: str


class EvaluatorIn(TypedDict):
    config: NotRequired[dict[str, Any]]
    kind: Literal["exact", "regex", "json_schema", "llm_judge", "trajectory", "code", "composite", "pairwise", "retrieval", "red_team", "classifier"]
    name: str
    #: passes at score >= threshold
    threshold: NotRequired[float | None]


class EvaluatorKindOut(TypedDict):
    #: JSON Schema of the kind's config, for a form
    config_schema: dict[str, Any]
    default_threshold: float
    description: str
    experiments_only: bool
    kind: str
    label: str


class EvaluatorOut(TypedDict):
    #: its last calibration against people
    calibration: NotRequired['CalibrationOut | None']
    config: NotRequired[dict[str, Any]]
    created_at: str
    effective_threshold: float
    id: str
    kind: Literal["exact", "regex", "json_schema", "llm_judge", "trajectory", "code", "composite", "pairwise", "retrieval", "red_team", "classifier"]
    name: str
    #: passes at score >= threshold
    threshold: NotRequired[float | None]
    workflow_id: str


class EvaluatorPatch(TypedDict):
    config: NotRequired[dict[str, Any] | None]
    name: NotRequired[str | None]
    threshold: NotRequired[float | None]


class EvaluatorSummary(TypedDict):
    #: pairwise: 95% confidence interval of the win rate (the mean; ties count half)
    ci: NotRequired[list[float] | None]
    evaluator: str
    mean: float | None
    pass_rate: float | None
    scored: int
    #: repeated runs: the mean, over examples, of the standard deviation of this score across an example's runs (0: every run scored the same)
    spread: NotRequired[float | None]
    #: completed examples this evaluator gave no score (it failed, or the example lacks a reference): not in the mean, and a release gate fails on them
    unscored: NotRequired[int]


class EventIn(TypedDict):
    data: NotRequired[dict[str, Any]]
    type: str


class EventLogOut(TypedDict):
    created_at: str
    data: dict[str, Any]
    id: str
    results: list[dict[str, Any]]
    source: str
    status: str
    type: str


class Evidence(TypedDict):
    r"""What the approvers decide on, as it was when the release was asked for."""

    checklist: 'list[Check]'
    diff: 'DiffEvidence'
    #: the release gate's result (none: the environment has no gate)
    gate: 'Check | None'
    gate_failures: NotRequired[list[str]]
    #: what the environment served when it was asked (none: nothing)
    live: 'VersionRef | None'
    #: an admin released over a failed release gate: why
    override_reason: NotRequired[str | None]
    #: the workflow's latest finished red-team run
    red_team: 'ExperimentEvidence | None'
    taken_at: str
    version: 'VersionRef'


class Example(TypedDict):
    context: NotRequired[dict[str, Any] | None]
    id: NotRequired[str]
    input: NotRequired[dict[str, Any]]
    metadata: NotRequired[dict[str, Any]]
    #: output channel -> expected value
    reference: NotRequired[dict[str, Any]]
    #: how its run goes: mocks, pins, a dry run
    run: NotRequired['ExampleRun | None']
    split: NotRequired[str]
    #: written by a model: its source and review
    synthetic: NotRequired['Synthetic | None']
    #: expected tool calls, in order: a name, or {"name", "args"} to check arguments
    trajectory: NotRequired['list[str | ToolCallOutput] | None']


class ExamplePatch(TypedDict):
    context: NotRequired[dict[str, Any] | None]
    input: NotRequired[dict[str, Any] | None]
    metadata: NotRequired[dict[str, Any] | None]
    reference: NotRequired[dict[str, Any] | None]
    run: NotRequired['ExampleRun | None']
    split: NotRequired[str | None]
    trajectory: NotRequired['list[str | EvaluationToolCall] | None']


class ExampleRun(TypedDict):
    r"""How an example's run goes, like a test case's: scripted model replies and tool results, pinned step
    outputs, and a dry run (tools that change things only record what they would have done). A red-team attack
    plants its text this way.
    """

    dry_run: NotRequired[bool]
    #: model or tool resource name -> scripted replies or tool recordings
    mocks: NotRequired[dict[str, list[Any]] | None]
    #: step id -> the output it gives
    pins: NotRequired[dict[str, dict[str, Any]] | None]


class ExamplesIn(TypedDict):
    examples: 'list[Example]'
    message: NotRequired[str]


class Expect(TypedDict):
    #: exact final values of these channels
    channels: NotRequired[dict[str, Any]]
    #: node ids that must run (and no others)
    route: NotRequired[list[str] | None]
    status: NotRequired[Literal["success", "interrupted", "error"]]


class ExperimentEvidence(TypedDict):
    dataset: str
    dataset_version: int
    ended_at: str | None
    id: str
    name: str
    status: str
    targets: 'list[TargetResult]'


class ExperimentIn(TypedDict):
    concurrency: NotRequired[int]
    dataset_id: str
    #: default: the latest version
    dataset_version: NotRequired[int | None]
    #: default: every evaluator of the workflow (a red team's only on a dataset of attacks)
    evaluator_ids: NotRequired[list[str] | None]
    name: NotRequired[str | None]
    #: runs per example and target: more than one reports pass@k, pass^k and flaky examples
    repetitions: NotRequired[int]
    #: chat workflows: a simulated user holds a conversation per example
    simulation: NotRequired['Simulation | None']
    #: only the examples of this split
    split: NotRequired[str | None]
    targets: NotRequired['list[TargetIn]']


class ExperimentOut(TypedDict):
    concurrency: int
    created_at: str
    dataset_id: str
    dataset_version: int
    ended_at: str | None
    error: str | None
    evaluators: list[str]
    id: str
    name: str
    #: pairwise judges: each target's mean is its win rate against the first target
    pairwise: NotRequired[list[str]]
    repetitions: NotRequired[int]
    simulation: NotRequired['Simulation | None']
    split: str | None
    status: str
    summary: 'list[TargetSummary]'
    targets: 'list[TargetOut]'
    workflow_id: str


class ExperimentResultOut(TypedDict):
    cost_usd: float
    error: str | None
    example_id: str
    id: str
    latency_ms: int | None
    output: dict[str, Any] | None
    position: int
    #: which run of the example (0 to repetitions - 1)
    repetition: NotRequired[int]
    run_id: str | None
    run_status: str | None
    scores: 'list[Score]'
    status: str
    target: int
    thread_id: str | None
    tokens_in: int
    tokens_out: int
    trajectory: list[str] | None


class ExportLinkOut(TypedDict):
    expires_at: str
    #: GET it once, without signing in; behind the web server it is under /api
    path: str


class ExportOut(TypedDict):
    created_at: str
    downloaded_at: str | None
    error: str | None
    #: when the archive is deleted (downloaded or not)
    expires_at: str | None
    finished_at: str | None
    id: str
    requested_by: str | None
    #: of the zip, to check the download
    sha256: str | None
    #: bytes of the zip
    size: int | None
    status: Literal["queued", "building", "ready", "downloaded", "expired", "failed"]


class ExportPlanOut(TypedDict):
    #: what the chosen target needs: tools, keys, hosts, database
    prerequisites: dict[str, Any]
    targets: 'list[ExportTargetOut]'


class ExportTargetOut(TypedDict):
    id: str
    label: str
    summary: str


class ExpressionCheck(TypedDict):
    kind: Literal["cel", "template"]
    source: str


class ExpressionResult(TypedDict):
    error: NotRequired[str | None]
    ok: bool


class FailureGroup(TypedDict):
    #: the evaluator that failed the runs; None: the run itself did not succeed
    evaluator: str | None
    #: the examples (at most 10)
    examples: list[str]
    #: what they have in common: the evaluator's comment or the run's error
    reason: str
    runs: int
    #: one failed run's full comment, for evaluators that write their own
    sample: NotRequired[str]


class FailureGroupOut(TypedDict):
    #: the newest such run: run_id, thread_id, workflow_id
    example: dict[str, str]
    #: the error, with what differs between runs (numbers, quoted values) taken out
    reason: str
    runs: int
    #: the workflows it happened in (at most 5)
    workflows: list[str]


class FederationRule(TypedDict):
    r"""An outside identity token the account trusts (workload identity federation)."""

    #: the `aud` the token must carry, e.g. your server's address
    audience: str
    #: other claims that must match a pattern, e.g. repository_owner_id
    claims: NotRequired[dict[str, str]]
    #: the token's `iss`, e.g. https://token.actions.githubusercontent.com
    issuer: str
    #: the pattern `sub` must match (* is any run of characters), e.g. repo:my-org/my-repo:ref:refs/heads/main or system:serviceaccount:ci:deployer
    subject: str


class FeedbackIn(TypedDict):
    comment: NotRequired[str]
    rating: Literal["up", "down"]


class FieldChange(TypedDict):
    after: NotRequired[Any]
    before: NotRequired[Any]
    path: str


class FileContent(TypedDict):
    content: str
    diagnostics: NotRequired['list[LintItem]']
    path: str
    #: send it back as If-Match when saving: a file changed since is not overwritten
    version: str


class FileMove(TypedDict):
    #: the file to move
    path: str
    #: its new path (a new name, or another folder)
    to: str


class FileSave(TypedDict):
    content: str


class FileSource(TypedDict):
    r"""Bytes already at the provider, named by a handle the provider issued: an
    OpenAI or Anthropic file id, a Gemini file URI, a storage URL only that
    provider can read. No bytes travel and nothing is fetched. Only the
    provider that minted the handle can resolve it; a peer that cannot drops
    the part as it drops any part it cannot use.
    """

    mimeType: NotRequired[str | None]
    provider: NotRequired[str | None]
    type: NotRequired[Literal["file"]]
    value: str


class FilesFileOut(TypedDict):
    r"""A file reference, as a run's input carries it."""

    id: str
    kind: NotRequired[str]
    #: what the content is, read from its first bytes
    media_type: str
    name: str
    size: int


class FilesOut(TypedDict):
    files: 'list[WorkspaceFileOut]'
    #: the workflow's own code folder, when `workflow_id` was given
    folder: NotRequired[str | None]


class FilterIn(TypedDict):
    #: only runs the caller labelled so
    metadata: NotRequired[dict[str, str]]
    #: only runs that ended so (default: any)
    status: NotRequired[list[Literal["success", "interrupted", "error", "cancelled"]] | None]


class FinetuneIn(TypedDict):
    #: dataset: which one
    dataset_id: NotRequired[str | None]
    #: dataset: default the latest
    dataset_version: NotRequired[int | None]
    #: OpenAI chat fine-tuning, or generic messages
    format: NotRequired[Literal["openai", "messages"]]
    #: runs: online evaluators' scores count as well
    include_online: NotRequired[bool]
    limit: NotRequired[int]
    #: runs: the mean human score a run needs
    min_score: NotRequired[float]
    #: runs only: these runs, not all
    run_ids: NotRequired[list[str] | None]
    #: accepted runs of the workflow, or a dataset
    source: NotRequired[Literal["runs", "dataset"]]
    #: dataset: only this split
    split: NotRequired[str | None]
    #: the system message; default the workflow's own prompt
    system: NotRequired[str | None]


class FinetunePreview(TypedDict):
    examples: int
    skipped: 'list[Skipped]'


class FlaggedRun(TypedDict):
    #: failing scores (evaluators, thumbs-down) and review queue items
    flags: int
    run_id: str
    thread_id: str
    why: list[str]
    workflow_id: str
    workflow_name: str


class FolderOut(TypedDict):
    id: str
    name: str


class ForkRequest(TypedDict):
    as_node: NotRequired[str | None]
    breakpoints: NotRequired['Breakpoints | None']
    checkpoint_id: str
    dry_run: NotRequired[bool]
    mocks: NotRequired[dict[str, list[Any]] | None]
    mode: NotRequired[Literal["branch", "copy"]]
    pins: NotRequired[dict[str, dict[str, Any]] | None]
    stream: NotRequired[bool]
    values: NotRequired[dict[str, Any] | None]


class FormField(TypedDict):
    r"""One input field of an app's form: a field of the workflow's input contract (a file input is attached instead,
    see `attachments`).
    """

    description: NotRequired[str | None]
    #: in: only read; inout: also written by the workflow
    io: str
    name: str
    #: shown at once; the others are behind 'More fields', sent only when filled in
    primary: bool
    #: add_messages: a conversation's message list
    reducer: NotRequired[str]
    #: the field's JSON Schema
    type: dict[str, Any]


class FormInfo(TypedDict):
    description: str
    fields: 'list[TriggerFormField]'
    #: the page's language: the organisation's default, or the visitor's browser's when it is auto
    locale: NotRequired[str]
    submit_label: str
    title: str


class FormSent(TypedDict):
    message: str
    #: when the form has a status page: what opens it (`/f/status#<token>`), for this visitor alone
    status_token: NotRequired[str | None]
    #: when that link stops working
    status_until: NotRequired[str | None]


class FormShape(TypedDict):
    #: the file input files go to; none: it takes no files
    attachments: NotRequired['AttachShape | None']
    fields: NotRequired['list[FormField]']
    #: the values the form starts with
    sample: NotRequired[dict[str, Any]]


class FormStatus(TypedDict):
    #: what the form's builder shows once it is done
    answer: 'list[StatusAnswer]'
    locale: NotRequired[str]
    sent_at: str
    #: waiting; done; declined: a person did not accept it; stopped: it did not finish
    state: Literal["waiting", "done", "declined", "stopped"]
    #: the form's title
    title: str
    #: when this link stops working
    until: str


class FormSubmit(TypedDict):
    #: field -> value; files as [{name, data}]
    values: NotRequired[dict[str, Any]]
    #: leave empty: a field people do not see
    website: NotRequired[str]


class FoundRun(TypedDict):
    cost_usd: float
    duration_ms: NotRequired[int | None]
    error: NotRequired[str | None]
    labels: NotRequired[dict[str, Any]]
    run_id: str
    #: with `text`: how well it matches, 0-1
    score: NotRequired[float | None]
    #: with `text`: the start of what was asked and answered
    snippet: NotRequired[str | None]
    started_at: NotRequired[str | None]
    status: str
    thread_id: str
    tokens: int
    workflow_id: str
    workflow_name: NotRequired[str | None]


class FrameworkOut(TypedDict):
    abilities: NotRequired[list[Literal["thread_state", "time_travel", "memory_store", "mcp_inspect", "breakpoints", "agent_designs", "browser_tools"]]]
    description: NotRequired[str]
    framework: str
    id: str
    label: str
    languages: NotRequired[list[str]]
    nodes: NotRequired[dict[str, Literal["native", "emulated", "unsupported"]]]
    notes: NotRequired[dict[str, str]]
    orchestration: NotRequired[Literal["framework", "agentcanvas"]]
    #: its runtime is set up here, so its workflows run (else see `setup`)
    ready: NotRequired[bool]
    #: what to do so its workflows run on this server
    setup: NotRequired[str | None]
    tier: Literal["T1", "T2", "T3", "community"]
    version: str


class FromOpenAPIIn(TypedDict):
    #: the OpenAPI 3.0 or 3.1 document, as a JSON object or as JSON or YAML text
    document: NotRequired[dict[str, Any] | str | None]
    #: the new connector's id: lower-case letters, digits and _
    id: str
    #: keep only these operations (operationId); all of them when left out
    operations: NotRequired[list[str] | None]
    #: replace the organisation's own connector of this id
    replace: NotRequired[bool]
    #: the API's address, when the document's is not it
    server: NotRequired[str | None]
    #: the GET operation that checks a connection
    test: NotRequired[str | None]
    #: its name; the document's title when left out
    title: NotRequired[str | None]
    #: or: the https address to read the document from
    url: NotRequired[str | None]


class FromOpenAPIOut(TypedDict):
    #: the new connector, switched off until an admin switches it on
    connector: 'ConnectorDetail'
    #: operations left out, each with why
    skipped: list[str]
    #: what was carried over differently from the document
    warnings: list[str]


class FromRunIn(TypedDict):
    name: str
    #: the workflow the test case is meant for: a run of another one is refused
    workflow_id: NotRequired[str | None]


class FromRunsIn(TypedDict):
    run_ids: list[str]


class FromTestCasesIn(TypedDict):
    #: these test cases (default: all of the workflow's)
    ids: NotRequired[list[str] | None]


class FunctionCall(TypedDict):
    r"""The name and arguments of a tool call."""

    arguments: str
    name: str


class GalleryAddIn(TypedDict):
    #: a pack file, base64 (without workflow_id)
    archive: NotRequired[str | None]
    #: with workflow_id: what the pack says about itself
    meta: NotRequired['PackMeta']


class GalleryEntry(TypedDict):
    r"""One pack in the gallery: the organisation's own (source organisation), one that comes with the server, or the
    public index's.
    """

    author: NotRequired[str]
    category: NotRequired[str | None]
    #: the code it brings (not known of a public entry)
    code: NotRequired[list[str]]
    created_at: NotRequired[str | None]
    description: NotRequired[str]
    homepage: NotRequired[str | None]
    #: gal_... for the organisation's own, included:<id> for one that comes with the server, public:<id> for the public index's
    id: str
    licence: NotRequired[str]
    name: str
    needs: NotRequired['TemplateNeeds']
    #: a public entry's pack address (the server fetches it)
    pack_url: NotRequired[str | None]
    sha256: str
    size: NotRequired[int]
    source: Literal["organisation", "included", "public"]
    tags: NotRequired[list[str]]
    version: str


class GalleryOut(TypedDict):
    items: 'list[GalleryEntry]'
    #: the public gallery's host, when the server names one
    public: NotRequired[str | None]
    #: why the public gallery could not be read just now
    public_error: NotRequired[str | None]


class GapOut(TypedDict):
    blocks: bool
    text: str


class GateEvidence(TypedDict):
    dataset: str
    dataset_version: int | None
    evaluators: list[str]
    max_regression: float | None
    min_scores: dict[str, Any]


class GateIn(TypedDict):
    dataset_id: str
    #: the dataset version to gate on (default: latest)
    dataset_version: NotRequired[int | None]
    #: how old that calibration may be, in days (null: any age; left out when the judge condition is new: 180)
    judge_max_age_days: NotRequired[int | None]
    #: AIQ-08b: every AI judge the gate measures with must be calibrated against people's labels, with its saved settings, on enough runs, with Cohen's kappa at least this (null: no calibration condition)
    judge_min_kappa: NotRequired[float | None]
    #: on how many labelled runs a judge must have been calibrated (null: 20; left out when the judge condition is new: 40)
    judge_min_labels: NotRequired[int | None]
    #: largest allowed drop in pass rate against the live version
    max_regression: NotRequired[float | None]
    #: evaluator name -> minimum mean score (none: each evaluator's threshold)
    min_scores: NotRequired[dict[str, float]]
    #: attack categories that run must have covered (null: any); one that cannot attack the workflow is not asked for, and the checklist says so (N2)
    red_team_categories: NotRequired[list[str] | None]
    #: how recent that red-team run must be, in days (default 30)
    red_team_days: NotRequired[int | None]
    #: 'any': an AI judge must have decided that run; provider:model: that very judge (null: rules alone will do)
    red_team_judge: NotRequired[str | None]
    #: a red-team run of the exact workflow being published must have held at least this share of its attacks (null: no red-team condition)
    red_team_min: NotRequired[float | None]
    #: how many different attacks must have run and been scored: of each of red_team_categories (at most 10), or in all without them (null: one)
    red_team_min_attacks: NotRequired[int | None]
    #: the lower end of the 95% interval must reach each minimum (mean scores, the red team's share, kappa), so too few examples do not pass by luck; false: the estimate itself
    use_lower_bound: NotRequired[bool]


class GateOut(TypedDict):
    dataset_id: str
    #: the dataset version to gate on (default: latest)
    dataset_version: NotRequired[int | None]
    environment: str
    #: the evaluators the gate measures with, as saved (null: a gate saved before they were kept)
    evaluators: list[str] | None
    id: str
    #: how old that calibration may be, in days (null: any age; left out when the judge condition is new: 180)
    judge_max_age_days: NotRequired[int | None]
    #: AIQ-08b: every AI judge the gate measures with must be calibrated against people's labels, with its saved settings, on enough runs, with Cohen's kappa at least this (null: no calibration condition)
    judge_min_kappa: NotRequired[float | None]
    #: on how many labelled runs a judge must have been calibrated (null: 20; left out when the judge condition is new: 40)
    judge_min_labels: NotRequired[int | None]
    #: largest allowed drop in pass rate against the live version
    max_regression: NotRequired[float | None]
    #: evaluator name -> minimum mean score (none: each evaluator's threshold)
    min_scores: NotRequired[dict[str, float]]
    #: attack categories that run must have covered (null: any); one that cannot attack the workflow is not asked for, and the checklist says so (N2)
    red_team_categories: NotRequired[list[str] | None]
    #: how recent that red-team run must be, in days (default 30)
    red_team_days: NotRequired[int | None]
    #: 'any': an AI judge must have decided that run; provider:model: that very judge (null: rules alone will do)
    red_team_judge: NotRequired[str | None]
    #: a red-team run of the exact workflow being published must have held at least this share of its attacks (null: no red-team condition)
    red_team_min: NotRequired[float | None]
    #: how many different attacks must have run and been scored: of each of red_team_categories (at most 10), or in all without them (null: one)
    red_team_min_attacks: NotRequired[int | None]
    updated_at: str
    #: the lower end of the 95% interval must reach each minimum (mean scores, the red team's share, kappa), so too few examples do not pass by luck; false: the estimate itself
    use_lower_bound: NotRequired[bool]
    workflow_id: str


class GenerateIn(TypedDict):
    #: examples to write (at most 50)
    count: NotRequired[int]
    #: source 'examples': these (default: the reviewed ones, newest)
    example_ids: NotRequired[list[str] | None]
    #: what to cover, in your words
    instructions: NotRequired[str]
    #: source 'knowledge': one of the project's
    knowledge_base_id: NotRequired[str | None]
    #: provider:model; default: the project's model for AI judges (Settings > Models)
    model: NotRequired[str | None]
    #: write a reference output for each example too
    references: NotRequired[bool]
    #: source 'runs': these (default: the deployments' latest)
    run_ids: NotRequired[list[str] | None]
    #: what the model writes from: the workflow's description, a knowledge base's passages, the dataset's examples, or past runs (the deployments' by default)
    source: Literal["description", "knowledge", "examples", "runs"]
    #: the split the examples go in
    split: NotRequired[str]


class GeneratedBy(TypedDict):
    #: the output was generated by an AI system
    kind: NotRequired[Literal["ai"]]
    #: the models that answered in this run, e.g. anthropic:claude-sonnet-4-6
    models: NotRequired[list[str]]


class GeneratedOut(TypedDict):
    created_at: str
    description: str
    examples: int
    generation: 'GenerationReport'
    id: str
    items: 'list[Example]'
    #: the LangSmith dataset it is synced with
    langsmith: NotRequired['LangSmithLink | None']
    name: str
    #: examples per split ('' = none)
    splits: dict[str, int]
    updated_at: str
    version: int
    version_id: str
    workflow_id: str


class GenerationReport(TypedDict):
    added: int
    calls: int
    #: what the calls cost (0 for a model without a price)
    cost_usd: float
    #: written but unusable: invalid input, a duplicate or a copy of a run, too long
    dropped: int
    model: str
    requested: int
    source: Literal["description", "knowledge", "examples", "runs"]
    #: why it stopped before writing them all
    stopped: NotRequired[str | None]


class GitHostOut(TypedDict):
    id: Literal["github", "gitlab", "bitbucket", "azure"]
    label: str
    repo_hint: str
    #: a self-managed server's address may be given
    self_managed: bool
    #: the project secret a link uses by default
    token_secret: str


class GitHostsOut(TypedDict):
    #: the server's GitHub App can be used by this organisation
    github_app: bool
    #: where the App is registered ('' = github.com)
    github_app_host: NotRequired[str]
    hosts: 'list[GitHostOut]'


class GitHubPushIn(TypedDict):
    #: created from the default branch if it is new
    branch: str
    #: where the export goes in the repository ('' = the root)
    folder: NotRequired[str]
    #: a self-managed server's https address ('' = the cloud)
    host: NotRequired[str]
    #: the commit message
    message: NotRequired[str | None]
    #: the Git host
    provider: NotRequired[Literal["github", "gitlab", "bitbucket", "azure"]]
    #: owner/name of the repository
    repo: str
    target: NotRequired[Literal["local", "server", "kubernetes", "cloudrun", "aws", "azure"]]
    #: project secret (default: GITHUB_TOKEN, GITLAB_TOKEN, BITBUCKET_TOKEN or AZURE_DEVOPS_TOKEN)
    token_secret: NotRequired[str | None]
    version: NotRequired[str | None]


class GitHubPushOut(TypedDict):
    branch: str
    commit: str
    created_branch: bool
    files: int
    url: str


class GitLinkIn(TypedDict):
    #: pat: a token in a project secret; app: the server's GitHub App (GitHub)
    auth: NotRequired[Literal["pat", "app"]]
    #: open or update the pull request on every publish, every version, or never
    auto: NotRequired[Literal["off", "publish", "version"]]
    #: the branch the pull requests come from
    branch: str
    #: where the workflow goes in the repository ('' = the root)
    folder: NotRequired[str]
    #: a self-managed server's https address (GitHub Enterprise Server, GitLab, Azure DevOps Server); '' = the provider's cloud
    host: NotRequired[str]
    #: the Git host
    provider: NotRequired[Literal["github", "gitlab", "bitbucket", "azure"]]
    #: owner/name (GitLab: group/…/project; Azure DevOps: organisation/project/repository)
    repo: str
    target: NotRequired[Literal["local", "server", "kubernetes", "cloudrun", "aws", "azure"]]
    #: project secret holding the token (default: GITHUB_TOKEN, GITLAB_TOKEN, BITBUCKET_TOKEN or AZURE_DEVOPS_TOKEN)
    token_secret: NotRequired[str | None]


class GitLinkOut(TypedDict):
    auth: NotRequired[Literal["pat", "app"]]
    auto: Literal["off", "publish", "version"]
    branch: str
    folder: str
    host: NotRequired[str]
    #: auth app: the GitHub App's installation on the repository
    installation_id: NotRequired[int | None]
    last_error: NotRequired[str | None]
    last_synced_at: NotRequired[str | None]
    #: the version (or 'draft') the branch was last given
    last_version: NotRequired[str | None]
    pr_number: NotRequired[int | None]
    pr_url: NotRequired[str | None]
    provider: NotRequired[Literal["github", "gitlab", "bitbucket", "azure"]]
    repo: str
    target: str
    token_secret: str


class GitSyncOut(TypedDict):
    r"""What opening the pull request after a publish or a saved version did (`error`: it did not, and why)."""

    error: NotRequired[str | None]
    pr_number: NotRequired[int | None]
    pr_url: NotRequired[str | None]


class GitsyncPushIn(TypedDict):
    #: the commit message
    message: NotRequired[str | None]
    #: replace changes made on the branch since the last sync
    overwrite: NotRequired[bool]
    #: a version's semver; the draft when left out
    version: NotRequired[str | None]


class GoLiveCheck(TypedDict):
    fix: NotRequired['GoLiveFix | None']
    id: str
    status: Literal["ok", "todo", "warn", "skip"]
    title: str
    #: what was found, in a sentence or two
    why: str


class GoLiveFix(TypedDict):
    #: edit: the editor command to apply, or {commands: [...]}, undone together
    edit: NotRequired[dict[str, Any] | None]
    kind: Literal["action", "edit", "open"]
    #: the button's words
    label: str
    #: open: where (see the module's docstring)
    to: NotRequired[str | None]


class GoLiveOut(TypedDict):
    checks: 'list[GoLiveCheck]'
    #: checks that are ok
    done: int
    #: nothing in the way (no check is todo)
    ready: bool
    #: checks that apply
    total: int
    workflow_id: str


class GroupMapping(TypedDict):
    r"""An organisation's groups claim and its table of group -> role."""

    #: the token's claim; a.b reaches a nested one
    claim: NotRequired[str]
    #: group name -> the role it gives
    roles: NotRequired[dict[str, Literal["admin", "builder", "reviewer", "viewer", "user"]]]
    #: a token with none of these groups: keep the person's role, or remove them
    unmatched: NotRequired[Literal["keep", "remove"]]


class GuardConnectionIn(TypedDict):
    #: presidio: endpoint, language, entities, score_threshold, strategy (redact|mask|hash), allow_private_network. bedrock: region, guardrail_id, guardrail_version. azure: endpoint, check (harm|prompt_shield), categories, severity (0-7). webhook: url, allow_private_network. All: timeout_s
    config: NotRequired[dict[str, Any]]
    #: how guards and External safety check blocks name it, e.g. Presidio
    name: str
    #: presidio: a Presidio analyzer; bedrock: an Amazon Bedrock guardrail; azure: an Azure AI Content Safety resource; webhook: your own checking service
    provider: Literal["presidio", "bedrock", "azure", "webhook"]
    #: presidio, webhook: token (a bearer token, optional); bedrock: access_key_id and secret_access_key (and session_token), or api_key; azure: key
    secret: NotRequired[dict[str, str]]


class GuardConnectionOut(TypedDict):
    config: dict[str, Any]
    created_at: str
    id: str
    name: str
    #: what it still needs before it can be used, in plain words
    needs: str | None
    provider: str
    #: the provider in plain words
    provider_label: str
    #: which secrets are set (never their values)
    secrets_set: list[str]
    #: untested, ok or failed: how its last test went
    status: str
    status_detail: str | None
    updated_at: str
    #: the organisation guards that use it
    used_by: list[str]


class GuardConnectionPatch(TypedDict):
    #: the whole of its settings (replaces them)
    config: NotRequired[dict[str, Any] | None]
    name: NotRequired[str | None]
    #: secrets to set; one left out stays, an empty value removes it
    secret: NotRequired[dict[str, str] | None]


class GuardCount(TypedDict):
    count: int
    guard: str
    outcome: Literal["pass", "flagged", "redacted", "blocked", "error"]
    source: str
    stage: str


class GuardEventOut(TypedDict):
    at: str
    #: what kinds of problem it found (never the text)
    categories: list[str]
    deployment_id: str | None
    #: the organisation guard's name, or the safety block's
    guard: str
    guard_id: str | None
    id: str
    latency_ms: int | None
    outcome: Literal["pass", "flagged", "redacted", "blocked", "error"]
    project_id: str | None
    provider: str
    run_id: str | None
    #: org: an organisation guard; block: a workflow's safety block
    source: Literal["org", "block"]
    stage: str
    workflow_id: str | None


class GuardEventsOut(TypedDict):
    #: decisions since `since`, by guard, stage and outcome
    counts: 'list[GuardCount]'
    #: the newest decisions, newest first
    events: 'list[GuardEventOut]'
    since: str


class GuardOptionsOut(TypedDict):
    r"""Everything the Safety page offers to pick from, in plain words."""

    actions: 'list[Choice]'
    azure_categories: list[str]
    #: the providers that can hide what they find
    can_redact: list[str]
    #: the environment name that means draft runs
    draft: str
    moderation_categories: 'list[Choice]'
    pii_defaults: list[str]
    pii_types: 'list[Choice]'
    presidio_entities: list[str]
    providers: 'list[Choice]'
    stages: 'list[Choice]'


class GuardSettings(TypedDict):
    r"""What a built-in provider looks for; the others take their settings from their connection."""

    #: moderation: the kinds of harmful content to look for (default: all)
    categories: NotRequired[list[Literal["violence", "hate", "harassment", "self_harm", "sexual", "illegal"]] | None]
    #: pii: how to hide what it finds
    strategy: NotRequired[Literal["redact", "mask", "hash"] | None]
    #: injection, moderation: how sure, 0 to 1 (0.5)
    threshold: NotRequired[float | None]
    #: pii: the kinds of personal data to look for (default: the six a Hide personal data block uses)
    types: NotRequired[list[Literal["email", "phone", "credit_card", "iban", "ip_address", "us_ssn", "uk_nino", "in_aadhaar", "ca_sin", "es_dni", "passport", "date_of_birth", "person_name", "street_address"]] | None]


class GuardTestOut(TypedDict):
    error: str | None
    latency_ms: int
    ok: bool


class GuardTryIn(TypedDict):
    #: a sample text to check (not kept)
    text: str


class GuardTryOut(TypedDict):
    blocked: bool
    categories: list[str]
    latency_ms: int
    outcome: Literal["pass", "flagged", "redacted", "blocked", "error"]
    reasons: list[str]
    #: the text as it would go on (with what was found hidden, when it redacts)
    text: str


class Guardrail(TypedDict):
    detail: NotRequired[str]
    label: str
    name: str


class GuideHit(TypedDict):
    r"""A section of the guide found by a search."""

    page: str
    section: str
    title: str


class GuidePage(TypedDict):
    markdown: str
    page: str
    title: str


class GuidePageRef(TypedDict):
    page: str
    title: str


class HeaderRule(TypedDict):
    #: values may use {{ secret.NAME }}
    headers: dict[str, str]
    #: hostnames, or `*.example.com`; no scheme, port or path
    hosts: list[str]
    name: str
    #: path prefixes to match (empty: every path)
    paths: NotRequired[list[str]]


class Here(TypedDict):
    peers: 'list[Peer]'


class HistoryEntry(TypedDict):
    action: str
    at: str
    detail: NotRequired[str]
    environment: NotRequired[str | None]
    version: NotRequired[str | None]
    who: str | None


class ImagePart(TypedDict):
    r"""An image part."""

    id: NotRequired[str | None]
    metadata: NotRequired[Any]
    source: 'DataSource | UrlSource | FileSource'
    type: NotRequired[Literal["image"]]


class ImportFile(TypedDict):
    #: OpenAI Agents SDK Python (an Agent Builder export, or written by hand)
    code: NotRequired[str | None]
    #: The JSON a Langflow, Flowise, n8n or Agent Spec export downloads
    file: NotRequired[dict[str, Any] | None]
    name: NotRequired[str | None]


class ImportIn(TypedDict):
    #: the file's text
    content: str
    format: Literal["csv", "jsonl"]
    #: CSV only: columns -> fields
    mapping: NotRequired['Mapping | None']
    #: split for examples that name none
    split: NotRequired[str | None]


class Imported(TypedDict):
    created_at: str
    diagnostics: 'list[Diagnostic]'
    #: langflow, flowise, n8n, agentspec or openai_agents
    format: str
    id: str
    ir: dict[str, Any]
    ir_hash: str
    #: created from a template: the files, dataset, evaluators, tests and schedule it added
    kit: NotRequired['KitOut | None']
    layout: dict[str, Any]
    name: str
    project_id: str
    report: list[str]
    updated_at: str
    version: int


class InboxNotices(TypedDict):
    #: where your own e-mail goes; none: your account has no address
    address: str | None
    #: the server can send e-mail
    mail: bool
    #: you may change where the organisation sends it
    may_set_organisation: bool
    #: you asked for an e-mail yourself
    mine: bool
    #: where the organisation sends what waits: email, slack, teams, webhook
    organisation: list[str]


class IncidentBrief(TypedDict):
    id: str
    occurred_at: str
    report_due: str | None
    reported_at: str | None
    serious: bool
    severity: str
    source: str
    status: str
    title: str


class IncidentIn(TypedDict):
    #: the AI system (deployment) it is about
    deployment_id: NotRequired[str | None]
    description: NotRequired[str]
    #: when it happened (default: now)
    occurred_at: NotRequired[str | None]
    #: a serious incident (harm to health, safety or fundamental rights, to property or the environment, or a disruption of critical infrastructure): reported to the authority within 15 days
    serious: NotRequired[bool]
    severity: NotRequired[Literal["low", "medium", "high", "critical"]]
    title: str


class IncidentOut(TypedDict):
    actions: str
    authority_ref: str | None
    closed_at: str | None
    created_at: str
    #: who wrote it down (null: drafted by the server)
    created_by: str | None
    deployment_id: str | None
    description: str
    environment: str | None
    id: str
    occurred_at: str
    #: a serious incident not reported yet: report it by then
    report_due: str | None
    reported_at: str | None
    root_cause: str
    serious: bool
    severity: Literal["low", "medium", "high", "critical"]
    source: Literal["manual", "rollback", "eval_alert", "guard_spike"]
    source_ref: str | None
    status: Literal["draft", "open", "closed", "dismissed"]
    title: str
    updated_at: str
    updated_by: str | None
    workflow_id: str | None


class IncidentPage(TypedDict):
    items: 'list[IncidentOut]'
    next_cursor: NotRequired[str | None]


class IncidentPatch(TypedDict):
    r"""What changes; fields left out stay."""

    #: what was done about it
    actions: NotRequired[str | None]
    #: the authority's reference
    authority_ref: NotRequired[str | None]
    description: NotRequired[str | None]
    occurred_at: NotRequired[str | None]
    #: when it was reported to the authority
    reported_at: NotRequired[str | None]
    root_cause: NotRequired[str | None]
    serious: NotRequired[bool | None]
    severity: NotRequired[Literal["low", "medium", "high", "critical"] | None]
    status: NotRequired[Literal["draft", "open", "closed", "dismissed"] | None]
    title: NotRequired[str | None]


class InlineRequest(TypedDict):
    node_id: str


class InputShape(TypedDict):
    #: true: the field is a message list; each message is appended to it
    chat: NotRequired[bool]
    #: the input field the visitor's message goes to
    field: NotRequired[str | None]


class InterruptOut(TypedDict):
    #: the bulk run it belongs to, when it is a row of one
    batch_id: NotRequired[str | None]
    #: the bulk run's file
    batch_name: NotRequired[str | None]
    #: its row in the file (1 is the first after the header)
    batch_row: NotRequired[int | None]
    canvas_node_id: str
    created_at: str
    decided_at: str | None
    #: who may decide it, when its step names them (roles, groups, people); none: any reviewer
    deciders: NotRequired[str | None]
    decision: dict[str, Any] | None
    id: str
    kind: str
    #: whether you may decide it (who it names, approving your own runs)
    may_decide: NotRequired[bool]
    #: the waiting block's label (or name) in the workflow's draft
    node_label: NotRequired[str | None]
    payload: dict[str, Any]
    #: a test or a dry run waits: deciding it continues the test, and nothing is sent
    preview: NotRequired[bool]
    #: the workflow's project: the Inbox spans the organisation
    project_id: NotRequired[str | None]
    project_name: NotRequired[str | None]
    run_id: str
    status: str
    thread_id: str
    #: why you may not decide it
    why_not: NotRequired[str | None]
    workflow_id: NotRequired[str | None]
    workflow_name: NotRequired[str | None]


class InvitationOut(TypedDict):
    org_id: str
    org_name: str
    role: str


class ItemDetail(TypedDict):
    annotations: 'list[AnnotationOut]'
    created_at: str
    error: str | None
    id: str
    input: dict[str, Any] | None
    output: dict[str, Any] | None
    queue_id: str
    reason: str
    reviewed_by_me: bool
    reviews: int
    run_id: str
    run_status: str
    #: every score the run has: online evaluators, feedback, reviewers
    scores: 'list[ScoreOut]'
    status: str
    thread_id: str


class ItemOut(TypedDict):
    created_at: str
    id: str
    queue_id: str
    reason: str
    reviewed_by_me: bool
    reviews: int
    run_id: str
    status: str
    thread_id: str


class ItemsIn(TypedDict):
    run_ids: list[str]


class KeyCreated(TypedDict):
    #: works now: neither revoked nor expired
    active: bool
    #: the key itself: shown this once
    api_key: str
    created_at: str
    #: who made it (none: the single key the deployment had before it could have several)
    created_by: str | None
    #: none: never expires
    expires_at: str | None
    id: str
    #: the last call made with it, to the minute
    last_used_at: str | None
    name: str
    #: the key's first characters, to tell it from the others
    prefix: str
    revoked_at: str | None


class KeyIn(TypedDict):
    #: null: never expires
    expires_in_days: NotRequired[int | None]
    name: str


class KeyOut(TypedDict):
    #: the new key: shown this once
    api_key: str
    #: the new key's details
    key: NotRequired['DeploymentKeyOut | None']


class KitOut(TypedDict):
    r"""What creating the workflow added beside it."""

    dataset_id: NotRequired[str | None]
    evaluators: NotRequired[int]
    #: already in the workspace: left as they were
    files_kept: NotRequired[list[str]]
    files_written: NotRequired[list[str]]
    #: what else it brings, not made: your role may not manage evaluation
    left_out: NotRequired[list[str]]
    #: saved prompts made in the project
    prompts: NotRequired[list[str]]
    #: the project's own: left as they were
    prompts_kept: NotRequired[list[str]]
    tests: NotRequired[int]
    triggers: NotRequired[int]


class KnowledgeBaseIn(TypedDict):
    chunking: NotRequired['Chunking | None']
    description: NotRequired[str]
    embedding: NotRequired['Embedding | None']
    #: lower-case letters, digits, '-', '_'
    name: NotRequired[str]
    #: load a sample knowledge base instead
    sample: NotRequired[Literal["handbook"] | None]


class KnowledgeBaseOut(TypedDict):
    chunking: 'Chunking'
    chunks: int
    created_at: str
    description: str
    documents: int
    embedding: dict[str, Any]
    id: str
    name: str
    project_id: str
    recrawl: 'RecrawlOut'
    #: the reranker its searches use
    rerank: NotRequired['RerankSpec | None']
    #: settings changed since the documents were indexed: reindex
    stale: bool
    updated_at: str
    version: int


class KnowledgeBasePatch(TypedDict):
    chunking: NotRequired['Chunking | None']
    description: NotRequired[str | None]
    embedding: NotRequired['Embedding | None']
    name: NotRequired[str | None]
    #: the reranker its searches use; null removes it (left out: unchanged)
    rerank: NotRequired['RerankSpec | None']


class KnowledgeDefaults(TypedDict):
    #: how new knowledge bases split their documents, unless they say
    chunking: NotRequired['Chunking']


class LangSmithLink(TypedDict):
    dataset_id: str
    name: str
    #: the version the last pull made here
    pulled_version: NotRequired[int | None]
    #: the version last pushed
    pushed_version: NotRequired[int | None]
    synced_at: str
    url: str | None


class LastRunOut(TypedDict):
    ended_at: NotRequired[str | None]
    #: why it failed, cut to a few hundred characters
    error: NotRequired[str | None]
    started_at: str
    #: running, success, interrupted, error or cancelled
    status: str


class LayoutItem(TypedDict):
    #: an output field of the workflow
    field: str
    #: how it shows: auto picks by the value
    kind: NotRequired[Literal["auto", "text", "markdown", "table", "file", "json"]]
    #: what the result calls it; '' = the field's name
    label: NotRequired[str]


class LayoutUpdate(TypedDict):
    positions: dict[str, dict[str, float]]
    replace: NotRequired[bool]


class LegalHoldIn(TypedDict):
    #: the matter, for the audit log and whoever reads the list
    reason: str
    #: org: everything in the organisation; project, workflow, deployment: what it holds; user: a member's (or a former member's) data; end_user: a deployment end user's, by the `user_id` the deployment API was sent, in every deployment
    scope: Literal["org", "project", "workflow", "deployment", "user", "end_user"]
    #: what is held: its id (none for the organisation)
    target_id: NotRequired[str | None]


class LegalHoldOut(TypedDict):
    created_at: str
    created_by: str | None
    id: str
    reason: str
    release_reason: str | None
    released_at: str | None
    released_by: str | None
    scope: Literal["org", "project", "workflow", "deployment", "user", "end_user"]
    target_id: str | None


class LegalHoldPage(TypedDict):
    items: 'list[LegalHoldOut]'
    next_cursor: str | None


class LibraryBlock(TypedDict):
    description: NotRequired[str]
    #: org.tools.<module>:<function>, org.scripts.<module>:run, …
    import_path: NotRequired[str]
    kind: Literal["tool", "block", "script"]
    #: javascript for a .mjs script
    language: NotRequired[str | None]
    name: str
    #: a custom block's type (org.<name>)
    type: NotRequired[str | None]


class LibraryPage(TypedDict):
    items: 'list[LibraryVersionOut]'
    next_cursor: str | None


class LibraryPinIn(TypedDict):
    #: the version to pin; null: pin none (the org/ copy is removed)
    tag: str | None


class LibraryPinOut(TypedDict):
    #: the pinned version is still in the library (else: removed since)
    available: NotRequired[bool]
    #: what the pinned version offers
    blocks: NotRequired['list[LibraryBlock]']
    digest: NotRequired[str | None]
    #: the library's newest version
    latest: NotRequired[str | None]
    #: of those, the ones the project's requirements.txt does not list
    missing_requirements: NotRequired[list[str]]
    #: the files under org/ are not the pinned version's any more
    modified: NotRequired[bool]
    #: Python packages the library's code needs (org/requirements.txt)
    requirements: NotRequired[list[str]]
    #: the version this project pins (null: none)
    tag: str | None
    #: a newer version than the pinned one is in the library
    update_available: NotRequired[bool]


class LibraryPublishIn(TypedDict):
    #: start from this version's files ('latest': the newest version; null: from no files)
    base: NotRequired[str | None]
    #: library files to add or replace, by their path in the library (text)
    files: NotRequired[dict[str, str]]
    #: what changed, shown with the version
    message: NotRequired[str]
    #: files of this project's workspace to add or replace, by their path there (tools/, nodes/ or scripts/, or a workflow's own flows/<workflow>/tools/ …): they keep their path inside the library
    paths: NotRequired[list[str]]
    #: library files the new version leaves out
    remove: NotRequired[list[str]]
    #: the new version's tag, e.g. v3 or 2.1.0 (used once)
    tag: str


class LibraryVersionFiles(TypedDict):
    blocks: 'list[LibraryBlock]'
    #: each file's text, by its path in the library
    contents: dict[str, str]
    created_at: str
    created_by: str | None
    #: sha256 over its files: the same files, the same digest
    digest: str
    files: list[str]
    message: str
    #: bytes of all its files
    size: int
    #: the project and files it was published from
    source: NotRequired[dict[str, Any]]
    tag: str


class LibraryVersionOut(TypedDict):
    blocks: 'list[LibraryBlock]'
    created_at: str
    created_by: str | None
    #: sha256 over its files: the same files, the same digest
    digest: str
    files: list[str]
    message: str
    #: bytes of all its files
    size: int
    #: the project and files it was published from
    source: NotRequired[dict[str, Any]]
    tag: str


class LinkDecision(TypedDict):
    #: a denied tool call: the reason the agent reads
    reason: NotRequired[str | None]
    #: the link's token (after `#` in its address)
    token: str


class LinkIn(TypedDict):
    #: the link's token (after `#` in its address)
    token: str


class LinkOut(TypedDict):
    r"""What the page a link opens needs. A link that decides says what it decides, to the person it was sent to; one
    that only opens the Inbox (`sign_in`) names the item's address there: what it is about is shown after signing in.
    """

    #: approve or deny
    action: str
    decided_at: NotRequired[str | None]
    deciders: NotRequired[str | None]
    #: when the link stops working
    expires_at: str
    inbox_path: str
    interrupt_id: str
    #: approval or tool_approval; null when `sign_in`, as the next ones
    kind: NotRequired[str | None]
    #: the page's language: the organisation's default, or the reader's browser's when it is auto
    locale: NotRequired[str]
    project_name: NotRequired[str | None]
    #: the e-mail address the link was sent to
    recipient: NotRequired[str | None]
    #: the link cannot decide by itself: open the item in the Inbox and sign in
    sign_in: bool
    #: the item's: pending, decided, expired or cancelled
    status: NotRequired[str | None]
    step: NotRequired[str | None]
    why_sign_in: NotRequired[str | None]
    workflow_name: NotRequired[str | None]


class LintItem(TypedDict):
    code: str
    column: int
    end_column: int
    end_line: int
    line: int
    message: str


class ListenIn(TypedDict):
    on: NotRequired[bool]


class LiveDeploymentOut(TypedDict):
    #: the deployment as an A2A agent
    a2a_url: str
    #: false: switched off (the kill switch); its endpoints refuse calls
    active: bool
    #: the deployment API: POST {api_url}/runs/wait with a deployment key
    api_url: str
    created_at: str
    #: the draft differs from the published version
    draft_changed: bool
    environment: str
    #: its version was saved before a version kept the project's model, and it has blocks that follow it: a change of the project's model reaches its runs at once; publish the workflow again to keep the model
    follows_project_model: NotRequired[bool]
    id: str
    #: the deployment as an MCP server (Streamable HTTP)
    mcp_url: str
    #: organisation policies, approved models or connectors the published version breaks now (they changed after it was published): `block` ones refuse its runs, `warn` ones are noted on each run
    policy_drift: NotRequired['list[PolicyDriftOut]']
    #: its version was saved before a version kept its workspace files, and it uses some: its runs load the workspace as it is now; publish the workflow again to pin them
    runs_live_code: NotRequired[bool]
    semver: str
    #: the public chat page (/s/<token>) when sharing is on; only builders and admins see it
    share_path: NotRequired[str | None]


class LiveTriggerOut(TypedDict):
    #: the deployment whose version it runs; none: the draft
    deployment_id: str | None
    enabled: bool
    failures: NotRequired[int]
    id: str
    kind: Literal["webhook", "cron", "email", "form", "app"]
    #: cron: why its last run could not start
    last_error: NotRequired[str | None]
    #: cron: the minute it last fired for
    last_fired: NotRequired[str | None]
    last_run_id: NotRequired[str | None]
    #: cron: the status of the run it last started
    last_run_status: NotRequired[str | None]
    #: cron, switched on: when it fires next
    next_run: NotRequired[str | None]
    #: cron: the schedule
    schedule: NotRequired[str | None]
    #: cron: the IANA time zone the schedule is read in
    timezone: NotRequired[str | None]
    #: webhook: where to POST signed deliveries
    url: NotRequired[str | None]


class LogoutOut(TypedDict):
    #: where the browser goes next: the identity provider's sign-out, or the app
    redirect: str


class ManifestApplyIn(TypedDict):
    #: or the manifest's zip, base64
    archive: NotRequired[str | None]
    #: path -> text, as in the downloaded manifest
    files: NotRequired[dict[str, str] | None]
    #: the hash of the plan that was reviewed
    plan_hash: str
    #: also delete what the files leave out (secrets never)
    prune: NotRequired[bool]


class ManifestApplyOut(TypedDict):
    applied: 'list[ManifestItemOut]'
    plan_hash: str
    #: what the plan said apply leaves, and why
    skipped: 'list[ManifestItemOut]'


class ManifestDiffOut(TypedDict):
    after: NotRequired[Any]
    before: NotRequired[Any]
    #: what changes, as a dotted path (nodes.<id>.config.prompt, value, …)
    path: str


class ManifestFilesIn(TypedDict):
    #: or the manifest's zip, base64
    archive: NotRequired[str | None]
    #: path -> text, as in the downloaded manifest
    files: NotRequired[dict[str, str] | None]


class ManifestImportIn(TypedDict):
    #: or the manifest's zip, base64
    archive: NotRequired[str | None]
    #: path -> text, as in the downloaded manifest
    files: NotRequired[dict[str, str] | None]
    #: default: the manifest's project name
    name: NotRequired[str | None]


class ManifestImportOut(TypedDict):
    applied: 'list[ManifestItemOut]'
    name: str
    plan_hash: str
    project_id: str
    #: what the plan said apply leaves, and why
    skipped: 'list[ManifestItemOut]'


class ManifestImportPlanOut(TypedDict):
    items: 'list[ManifestItemOut]'
    #: the manifest's project name, what import uses when it is given none
    name: NotRequired[str | None]
    #: send it to apply: apply refuses (409) when the plan is no longer this one
    plan_hash: str
    prune: bool
    #: items to create, update, delete, unchanged (none) and skipped
    summary: dict[str, int]
    warnings: NotRequired[list[str]]


class ManifestItemOut(TypedDict):
    action: Literal["create", "update", "delete", "none"]
    diff: NotRequired['list[ManifestDiffOut]']
    #: variable, secret, connection, prompt, library, knowledge_base, knowledge_source, workflow, code, evaluator, dataset, test_case, trigger, gate, online_evaluator, deployment or policy
    kind: str
    #: its name: a workflow's folder, then the item's own (support-bot/exact-answer)
    name: str
    #: what to know about it, e.g. 'needs secret'
    note: NotRequired[str | None]
    #: why apply leaves it as it is (a secret's value, a release, …)
    skipped: NotRequired[str | None]


class ManifestPlanIn(TypedDict):
    #: or the manifest's zip, base64
    archive: NotRequired[str | None]
    #: path -> text, as in the downloaded manifest
    files: NotRequired[dict[str, str] | None]
    #: also delete what the files leave out (secrets never)
    prune: NotRequired[bool]


class ManifestPlanOut(TypedDict):
    items: 'list[ManifestItemOut]'
    #: send it to apply: apply refuses (409) when the plan is no longer this one
    plan_hash: str
    prune: bool
    #: items to create, update, delete, unchanged (none) and skipped
    summary: dict[str, int]
    warnings: NotRequired[list[str]]


class Mapping(TypedDict):
    r"""Which CSV column fills which field. Without one: columns named like an input field fill it,
    `reference.<channel>` columns the reference, a `split` column the split, and the rest go to metadata.
    """

    #: input field -> column
    input: NotRequired[dict[str, str]]
    #: output channel -> column
    reference: NotRequired[dict[str, str]]
    split: NotRequired[str | None]


class McpConnector(TypedDict):
    auth: NotRequired[Literal["none", "key", "oauth"]]
    category: str
    config: dict[str, Any]
    description: str
    docs: NotRequired[str]
    id: str
    local: NotRequired[bool]
    name: str
    publisher: NotRequired[Literal["official", "vendor", "community"]]
    sandboxable: NotRequired[bool]
    secrets: NotRequired['list[ConnectorSecret]']
    setup: NotRequired[str]
    source: NotRequired[str]
    verified: NotRequired[str]


class McpInspectRequest(TypedDict):
    config: dict[str, Any]
    #: Resource name (lets dev/test hosts substitute an in-process server)
    name: str


class McpPolicy(TypedDict):
    r"""Limits of a local (stdio) app connector's sandbox: it lives for a run, or a conversation, within these."""

    #: stopped after this long without a tool call
    idle_s: NotRequired[float]
    #: stopped after this long in any case
    lifetime_s: NotRequired[float]
    #: memory of the connector's processes
    memory_mb: NotRequired[int]


class McpToolInfo(TypedDict):
    description: NotRequired[str]
    destructive: NotRequired[bool]
    #: SHA-256 of the tool's description, input schema and annotations: publishing pins it
    hash: NotRequired[str | None]
    name: str
    read_only: NotRequired[bool]


class MeOut(TypedDict):
    #: a custom or ready-made role on top of `role`
    custom_role: NotRequired[str | None]
    email: str
    #: where the token may release, at most
    environments: NotRequired[list[str] | None]
    id: str
    #: the language the web app shows: the person's choice, else the organisation's default
    locale: NotRequired[str]
    memberships: dict[str, str]
    #: an operator of this service (AGENTCANVAS_OPERATOR_EMAILS): the operator console is theirs
    operator: NotRequired[bool]
    #: why this organisation refuses every other request (suspended, being deleted); only an operator, or an admin while it is being deleted, still gets this answer then. Null: it is open
    org_closed: NotRequired[str | None]
    org_id: str
    org_names: NotRequired[dict[str, str]]
    #: what you may do in the organisation (a project may give you more)
    permissions: NotRequired[list[str]]
    portal_url: NotRequired[str | None]
    preferences: NotRequired['Preferences']
    #: the projects the token sees, at most
    project_ids: NotRequired[list[str] | None]
    role: str
    #: the permissions the token may use, at most
    scopes: NotRequired[list[str] | None]
    #: a service account's token: the account
    service_account_id: NotRequired[str | None]


class MemberIn(TypedDict):
    email: str
    #: a built-in role, a ready-made one (auditor, publisher) or the organisation's
    role: str


class MemberOut(TypedDict):
    #: false: belongs to another organisation and has not accepted yet
    accepted: NotRequired[bool]
    #: a custom or ready-made role on top of `role`
    custom_role: NotRequired[str | None]
    #: suspended by the identity provider over SCIM
    deactivated: NotRequired[bool]
    display_name: str | None
    email: str
    #: has not signed in yet
    invited: bool
    #: the built-in role (a custom role's base)
    role: Literal["admin", "builder", "reviewer", "viewer", "user"]
    #: why the operator asked for support access
    support_reason: NotRequired[str | None]
    #: the service operator's support access (a viewer seat): it ends by itself at this time
    support_until: NotRequired[str | None]
    user_id: str


class MemberSignedOut(TypedDict):
    #: web sessions ended
    sessions: int


class MemoryItem(TypedDict):
    created_at: NotRequired[str | None]
    key: str
    namespace: list[str]
    updated_at: NotRequired[str | None]
    value: dict[str, Any]


class Message(TypedDict):
    content: str
    role: Literal["user", "assistant"]


class MessageIn(TypedDict):
    #: the person allows test runs that call real models
    allow_real_runs: NotRequired[bool]
    mode: NotRequired[Literal["build", "ask"]]
    text: str


class ModelApprovalOut(TypedDict):
    blocked: list[str]
    #: the organisation keeps an approved list (false: every model is approved)
    listed: bool
    #: block: runs using a model not allowed are refused; warn: they note it
    mode: str
    #: the approved list's entries, as Settings > Policies shows them
    models: list[str]


class ModelDefaultsIn(TypedDict):
    r"""Leave a purpose out to keep its default; null clears it (the project's model, or built-in embeddings)."""

    embedding: NotRequired[str | None]
    judge: NotRequired[str | None]
    simulated_user: NotRequired[str | None]


class ModelDefaultsOut(TypedDict):
    #: the purposes with a default of their own
    defaults: dict[str, str]
    #: every purpose: its model and where it comes from
    resolved: 'list[Resolved]'


class ModelFollower(TypedDict):
    r"""One live deployment whose version has blocks that were made to follow the project's model."""

    #: it runs the project's model as it is now
    current: bool
    deployment_id: str
    environment: str
    #: its version was saved before versions kept the project's model: a change reaches it at once, until the workflow is published again
    follows: bool
    #: the model its version kept; none: it follows the project's model
    model: str | None
    semver: str
    workflow_id: str
    workflow_name: str


class ModelHealth(TypedDict):
    #: the server asked (local and OpenAI-compatible models)
    base_url: NotRequired[str | None]
    #: why, in a sentence: the key looked for, the server asked, what it said
    detail: str
    local: NotRequired[bool]
    #: provider:model; None when the project has no model yet
    model: NotRequired[str | None]
    #: the provider's name, e.g. LM Studio (local)
    provider: NotRequired[str | None]
    status: Literal["ready", "no_key", "unreachable", "unknown", "not_set"]


class ModelInfo(TypedDict):
    context_window: NotRequired[int | None]
    id: str
    label: str
    price_above_tokens: NotRequired[int | None]
    price_cache_read_per_mtok: NotRequired[float | None]
    price_cache_write_per_mtok: NotRequired[float | None]
    price_in_above_per_mtok: NotRequired[float | None]
    price_in_per_mtok: NotRequired[float | None]
    price_out_above_per_mtok: NotRequired[float | None]
    price_out_per_mtok: NotRequired[float | None]
    provider: str
    reasoning: NotRequired[bool]
    region: NotRequired[str | None]
    replacement: NotRequired[str | None]
    retires: NotRequired[str | None]
    sampling: NotRequired[bool]
    structured_output: NotRequired[bool]
    tools: NotRequired[bool]
    vision: NotRequired[bool]
    zero_retention: NotRequired[bool | None]


class ModelInfoOut(TypedDict):
    model: NotRequired[str | None]
    origin: NotRequired[str | None]
    #: why the Copilot cannot answer yet, in plain words
    problem: NotRequired[str | None]


class ModelMeasureOut(TypedDict):
    #: model calls runs made in the last 14 days
    calls: int
    #: what a block compares of these numbers: fastest (`best_quality` compares within one workflow)
    compared: list[str]
    #: the average timed call, in milliseconds
    latency_ms: float | None
    model: str
    #: the share of those scores that passed, over all workflows: models that did different work cannot be compared by it
    pass_rate: float | None
    #: scores of deployment runs it answered, last 30 days
    scores: int
    #: of those calls, the ones whose duration is known (LangGraph runs time them)
    timed: int


class ModelMeasuresOut(TypedDict):
    latency_days: int
    #: timed calls before a model's speed is compared
    min_calls: int
    #: scores in one workflow before a model's rating is compared
    min_scores: int
    models: 'list[ModelMeasureOut]'
    quality_days: int


class ModelOption(TypedDict):
    #: provider:model, or 'builtin' for the built-in embedding
    id: str
    label: str
    local: NotRequired[bool]
    #: the provider's name, e.g. LM Studio (local)
    provider: str


class ModelReach(TypedDict):
    #: live deployments with blocks made to follow the project's model
    deployments: 'list[ModelFollower]'
    #: workflows whose draft follows the project's model: a change reaches their next run
    drafts: int
    #: the project's model now
    model: str | None


class ModelTestIn(TypedDict):
    #: {"$secret": NAME}: the key the block names
    api_key: NotRequired[dict[str, str] | None]
    base_url: NotRequired[str | None]
    model: str


class ModelUse(TypedDict):
    #: the model server's address when the block sets one
    address: NotRequired[str | None]
    #: the AI model block
    block: str
    #: provider:model
    model: str
    provider: str
    provider_label: str
    role: NotRequired[Literal["model", "backup", "cheapest of", "project default"]]
    #: the steps it is wired to
    used_by: NotRequired[list[str]]


class NamespaceOut(TypedDict):
    namespace: str
    parts: list[str]


class NewScript(TypedDict):
    #: javascript: a .mjs file (Node.js)
    language: NotRequired[Literal["python", "javascript"]]
    name: str
    #: create it in this workflow's own folder
    workflow_id: NotRequired[str | None]
    writes: NotRequired[list[str]]


class Node(TypedDict):
    r"""A runtime step in the graph."""

    config: NotRequired[dict[str, Any]]
    disabled: NotRequired[bool]
    engine: NotRequired[str | None]
    id: str
    label: NotRequired[str | None]
    metadata: NotRequired[dict[str, Any]]
    name: str
    policies: NotRequired['NodePolicies | None']
    prompts: NotRequired['dict[str, PromptRef]']
    type: str


class NodeBlast(TypedDict):
    capabilities: NotRequired['list[Capability]']
    name: str
    node_id: str


class NodeManifest(TypedDict):
    builtin_tools: NotRequired[list[str]]
    category: str
    channel_fields: NotRequired[list[str]]
    channel_map_fields: NotRequired[list[str]]
    color: NotRequired[str | None]
    conditional_writes: NotRequired[dict[str, list[str]]]
    config_schema: NotRequired[dict[str, Any]]
    description: NotRequired[str]
    docs: NotRequired[str | None]
    dynamic_outputs: NotRequired[Literal["routes"] | None]
    hosted_forbidden: NotRequired[bool]
    icon: NotRequired[str]
    impl: NotRequired[str | None]
    inputs: NotRequired['list[PortSpec]']
    interrupts: NotRequired[bool]
    kind: Literal["runtime", "resource", "middleware", "trigger"]
    label: str
    list_read_fields: NotRequired[list[str]]
    list_write_fields: NotRequired[list[str]]
    outputs: NotRequired['list[PortSpec]']
    provenance: NotRequired[Literal["builtin", "workspace"]]
    read_fields: NotRequired[list[str]]
    reads: NotRequired[list[str]]
    side_effects: NotRequired[list[Literal["external_write", "message_send", "code_exec", "spend", "pii_read", "host_exec"]]]
    stability: NotRequired[Literal["stable", "beta", "experimental"]]
    targets: NotRequired[dict[str, Literal["full", "partial", "none"]]]
    template_fields: NotRequired[list[str]]
    type: str
    version: NotRequired[str]
    writes: NotRequired[list[str]]


class NodePolicies(TypedDict):
    cache: NotRequired['CachePolicySpec | None']
    error_route: NotRequired[str | None]
    retry: NotRequired['RetryPolicySpec | None']
    timeout: NotRequired['TimeoutPolicySpec | None']
    trace: NotRequired[Literal["full", "summarize", "omit_inputs", "omit_outputs", "omit"]]


class NotOfferedOut(TypedDict):
    label: str
    why: str


class NotificationsIn(TypedDict):
    r"""Only what is sent changes; `null` removes the Slack address, the Teams address or the webhook."""

    actions: NotRequired[bool | None]
    digest: NotRequired[bool | None]
    email: NotRequired[bool | None]
    email_to: NotRequired[list[str] | None]
    slack_url: NotRequired[str | None]
    teams_url: NotRequired[str | None]
    webhook_secret: NotRequired[str | None]
    webhook_url: NotRequired[str | None]


class NotificationsOut(TypedDict):
    #: approval messages carry Approve and Deny links: e-mails, bound to each person; Slack and the webhook, links that open the item in the Inbox
    actions: NotRequired[bool]
    #: what those links may do (the server's AGENTCANVAS_APPROVAL_LINKS, or the organisation's stricter limit): decide = one in an e-mail decides without a sign-in, for whoever holds the message; open = all open the Inbox; off = messages carry none
    approval_links: NotRequired[Literal["decide", "open", "off"]]
    #: each project's weekly run digest also goes to these channels
    digest: NotRequired[bool]
    email: 'EmailOut'
    #: a Slack incoming webhook is set (its address is never shown)
    slack: bool
    #: a Teams workflow webhook is set (its address is never shown)
    teams: NotRequired[bool]
    updated_at: NotRequired[str | None]
    webhook_secret_set: bool
    webhook_url: str | None


class NotificationsSaved(TypedDict):
    #: approval messages carry Approve and Deny links: e-mails, bound to each person; Slack and the webhook, links that open the item in the Inbox
    actions: NotRequired[bool]
    #: what those links may do (the server's AGENTCANVAS_APPROVAL_LINKS, or the organisation's stricter limit): decide = one in an e-mail decides without a sign-in, for whoever holds the message; open = all open the Inbox; off = messages carry none
    approval_links: NotRequired[Literal["decide", "open", "off"]]
    #: each project's weekly run digest also goes to these channels
    digest: NotRequired[bool]
    email: 'EmailOut'
    #: a Slack incoming webhook is set (its address is never shown)
    slack: bool
    #: a Teams workflow webhook is set (its address is never shown)
    teams: NotRequired[bool]
    updated_at: NotRequired[str | None]
    #: the webhook's signing secret, shown this once when the server made it
    webhook_secret: NotRequired[str | None]
    webhook_secret_set: bool
    webhook_url: str | None


class NotifyLastMessage(TypedDict):
    at: str
    error: str | None
    event: str
    status: str


class NotifyRuleIn(TypedDict):
    channel: Literal["email", "slack", "teams", "webhook"]
    #: failures: say so only after this many in a row
    consecutive: NotRequired[int]
    #: only this deployment's runs
    deployment_id: NotRequired[str | None]
    enabled: NotRequired[bool]
    #: when to send
    events: list[Literal["success", "failure", "could_not_start", "recovery"]]
    #: the result fields to include; empty: all
    fields: NotRequired[list[str]]
    #: an existing rule's id: keeps its address when `url` is left out
    id: NotRequired[str | None]
    #: a line of your own at the top of each message
    note: NotRequired[str]
    #: e-mail: who gets it
    to: NotRequired[list[str]]
    #: only this schedule's or webhook's runs
    trigger_id: NotRequired[str | None]
    #: Slack, Teams or webhook: where to send it
    url: NotRequired[str | None]


class NotifyRuleOut(TypedDict):
    #: a failure alert went out and no run has worked since
    alerting: bool
    channel: str
    consecutive: int
    deployment_id: str | None
    enabled: bool
    events: list[str]
    fields: list[str]
    id: str
    #: the latest message and how it went
    last: 'NotifyLastMessage | None'
    note: str
    #: where it goes, as may be shown (e-mail addresses, or a URL's host)
    target_hint: str
    to: list[str]
    trigger_id: str | None


class NotifyRulesIn(TypedDict):
    rules: 'list[NotifyRuleIn]'


class NotifyRulesOut(TypedDict):
    #: the server has a mail server, so e-mail can be sent
    email_available: bool
    rules: 'list[NotifyRuleOut]'
    #: new webhook rules' signing secrets by rule id, shown this once
    secrets: NotRequired[dict[str, str]]


class NotifyTestIn(TypedDict):
    rule: 'NotifyRuleIn'


class NotifyTestOut(TypedDict):
    error: str | None
    ok: bool


class OAuthIn(TypedDict):
    #: also accepted as the token's audience besides the endpoint's own address (an identity provider that cannot issue tokens for an address, e.g. api://agentcanvas)
    audience: NotRequired[str | None]
    #: people may sign in to the MCP, A2A and AG-UI endpoints and the deployment API; keys keep working
    enabled: bool
    #: the authorization server (its `iss`); none: the one people sign in with
    issuer: NotRequired[str | None]
    #: the scopes a token must have, every one (empty: none)
    scopes: NotRequired[list[str]]


class OAuthOut(TypedDict):
    #: the A2A endpoint's protected resource metadata
    a2a_metadata: str
    #: the A2A endpoint's resource identifier: its tokens' audience
    a2a_resource: str
    #: the AG-UI endpoint's protected resource metadata
    ag_ui_metadata: str
    #: the AG-UI endpoint's resource identifier: its tokens' audience
    ag_ui_resource: str
    #: the deployment API's protected resource metadata
    api_metadata: str
    #: the deployment API's resource identifier (runs/wait and the others): its tokens' audience
    api_resource: str
    audience: str | None
    #: the issuer tokens must come from
    authorization_server: str | None
    enabled: bool
    #: the issuer set for this deployment (none: the server's)
    issuer: str | None
    #: the MCP endpoint's protected resource metadata (RFC 9728)
    mcp_metadata: str
    #: the MCP endpoint's resource identifier: its tokens' audience
    mcp_resource: str
    scopes: list[str]


class Observation(TypedDict):
    #: a dry run: the calls of tools that change things it recorded instead ({tool, args})
    acted: NotRequired[list[dict[str, Any]] | None]
    #: the same calls with their arguments (default: the trajectory's names, no arguments)
    calls: NotRequired['list[EvaluationToolCall] | None']
    error: NotRequired[str | None]
    expected_trajectory: NotRequired['list[str | EvaluationToolCall] | None']
    input: NotRequired[dict[str, Any]]
    output: NotRequired[dict[str, Any]]
    reference: NotRequired[dict[str, Any]]
    status: NotRequired[str]
    #: tool calls the run made, in order
    trajectory: NotRequired[list[str]]


class OnlineEvidence(TypedDict):
    evaluator: str
    mean: float | None
    open_alerts: int
    pass_rate: float | None
    sampling: float
    #: runs scored in the last 30 days
    scored: int


class OnlineIn(TypedDict):
    #: alert when the window mean is below
    alert_below: NotRequired[float | None]
    #: alert when the window mean is this far below the trailing 7-day mean
    alert_drop: NotRequired[float | None]
    evaluator_id: str
    filter: NotRequired['FilterIn']
    #: scored runs a window needs before rules apply
    min_samples: NotRequired[int]
    #: share of matching runs scored
    sampling: NotRequired[float]
    window_minutes: NotRequired[int]


class OnlineOut(TypedDict):
    #: alert when the window mean is below
    alert_below: NotRequired[float | None]
    #: alert when the window mean is this far below the trailing 7-day mean
    alert_drop: NotRequired[float | None]
    created_at: str
    deployment_id: str
    evaluator: str
    evaluator_id: str
    filter: NotRequired['FilterIn']
    id: str
    #: scored runs a window needs before rules apply
    min_samples: NotRequired[int]
    #: share of matching runs scored
    sampling: NotRequired[float]
    window_minutes: NotRequired[int]


class OnlinePatch(TypedDict):
    alert_below: NotRequired[float | None]
    alert_drop: NotRequired[float | None]
    filter: NotRequired['FilterIn | None']
    min_samples: NotRequired[int | None]
    sampling: NotRequired[float | None]
    window_minutes: NotRequired[int | None]


class OperatorMember(TypedDict):
    accepted: bool
    custom_role: str | None
    deactivated: bool
    email: str
    role: str
    #: an operator's support access, until then
    support_until: str | None
    user_id: str


class OperatorProject(TypedDict):
    created_at: str
    id: str
    name: str


class OperatorQuotas(TypedDict):
    r"""The operator's ceilings for one organisation, below the server's; a field left out or null: none."""

    #: the most actions (e-mails sent, web requests) one run may make
    max_actions_per_run: NotRequired[int | None]
    #: runs in flight at once; past it runs wait in a queue by priority
    max_concurrent_runs: NotRequired[int | None]
    #: USD a UTC day for the whole organisation; past it runs stop
    max_cost_usd_day: NotRequired[float | None]
    #: USD a calendar month (UTC) for the whole organisation
    max_cost_usd_month: NotRequired[float | None]
    #: the longest a run may take, in seconds, when its workflow's budget sets no time limit
    max_run_seconds: NotRequired[int | None]
    #: the longest an API token may live, in days; none may never expire
    max_token_days: NotRequired[int | None]
    #: calls a minute, each deployment
    rate_limit_per_deployment: NotRequired[int | None]
    #: runs a minute per project
    rate_limit_per_project: NotRequired[int | None]
    #: messages a minute per share-link visitor
    rate_limit_per_share_client: NotRequired[int | None]
    #: calls a minute per webhook
    rate_limit_per_webhook: NotRequired[int | None]
    #: a web sign-in nobody used for this many minutes ends (cookie sessions)
    session_idle_minutes: NotRequired[int | None]
    #: every web sign-in ends this many hours after it started (cookie sessions)
    session_max_hours: NotRequired[int | None]


class OptionNeed(TypedDict):
    field: str
    title: str


class OptionOut(TypedDict):
    detail: NotRequired[str | None]
    #: it can be opened, by asking again with `folder`
    folder: NotRequired[bool]
    #: what goes into the field
    id: str
    label: str
    #: false: only there to be opened
    pickable: NotRequired[bool]
    #: other fields choosing it fills in
    sets: NotRequired[dict[str, str]]


class OptionProblem(TypedDict):
    detail: str
    #: off: an admin has not switched the app on; connect: there is no working connection; refused: the app does not let this connection list them (connect again, or give the key the right)
    kind: Literal["off", "connect", "refused"]


class OptionsIn(TypedDict):
    #: the organisation's connection the step names; none: the default one
    connection: NotRequired[str | None]
    #: the next page, from the answer before
    cursor: NotRequired[str | None]
    #: the field to fill in, e.g. channel
    field: str
    #: look inside this folder (an option with `folder`)
    folder: NotRequired[str | None]
    #: the connection the step will use (its *Acts as*); the service connection is admins'
    identity: NotRequired[Literal["starter", "service", "auto"]]
    #: the step's project: which of the organisation's connections it may use
    project_id: NotRequired[str | None]
    #: only options with these words
    search: NotRequired[str | None]
    #: the other fields as filled in so far (the team of a channel)
    values: NotRequired[dict[str, Any]]


class OptionsOut(TypedDict):
    #: whose connection the options were read with
    account: Literal["you", "service"]
    #: there is more: ask again with it
    cursor: NotRequired[str | None]
    #: fields to fill in first
    needs: NotRequired['list[OptionNeed]']
    options: 'list[OptionOut]'
    #: why there is nothing to choose: the id can still be typed
    problem: NotRequired['OptionProblem | None']


class OrgConnectorIn(TypedDict):
    #: OAuth: the client id of the provider's app
    client_id: NotRequired[str | None]
    #: OAuth: kept encrypted; left out with the same client id, the old one stays
    client_secret: NotRequired[str | None]
    enabled: NotRequired[bool | None]
    #: the connector's settings; replaces them all
    params: NotRequired[dict[str, str] | None]


class OrgDetail(TypedDict):
    created_at: str
    #: when its deletion (asked for by its admin) happens
    delete_after: str | None
    id: str
    #: what applies now: the lowest of the server's, the operator's and its own
    limits: dict[str, float]
    members: int
    members_list: 'list[OperatorMember]'
    name: str
    oldest_queued_seconds: int | None
    projects: int
    projects_list: 'list[OperatorProject]'
    #: runs waiting for a slot (the concurrent-run limit)
    queued: int
    #: the operator's ceilings for this organisation
    quotas: dict[str, float]
    running: int
    #: runs started in the last 30 days
    runs_30d: int
    #: likewise, this calendar month (UTC)
    spend_month_usd: float
    #: runs and model calls outside runs, this UTC day
    spend_today_usd: float
    #: suspended: by an operator; deleting: its admin asked for its deletion (grace period)
    status: Literal["active", "suspended", "deleting", "deleted", "closed_in_matura"]
    storage_bytes: 'StorageBytes'
    suspended: 'Suspension | None'


class OrgGuardIn(TypedDict):
    #: block: stop it; redact: hide what was found; flag: note it and go on
    action: Literal["block", "redact", "flag"]
    #: an outside provider's guard connection
    connection_id: NotRequired[str | None]
    description: NotRequired[str]
    enabled: NotRequired[bool]
    #: where it applies: deployment environments, and 'draft' for draft runs; []: everywhere
    environments: NotRequired[list[str]]
    #: when its service cannot answer: true lets the text through, false (safer) stops it
    fail_open: NotRequired[bool]
    #: shown when it blocks something, e.g. No customer data in answers
    name: str
    #: the projects it applies to; []: all
    projects: NotRequired[list[str]]
    #: pii, injection or moderation (built in), or an outside service
    provider: Literal["pii", "injection", "moderation", "presidio", "bedrock", "azure", "webhook"]
    #: what a built-in provider looks for
    settings: NotRequired['GuardSettings']
    #: input: what people send in; output: what the AI sends out (its answers, and what steps send); tool_result: what tools give an agent and what steps bring in; retrieval: what knowledge searches find
    stage: Literal["input", "output", "tool_result", "retrieval"]


class OrgGuardOut(TypedDict):
    #: block: stop it; redact: hide what was found; flag: note it and go on
    action: Literal["block", "redact", "flag"]
    #: an outside provider's guard connection
    connection_id: NotRequired[str | None]
    connection_name: str | None
    created_at: str
    description: NotRequired[str]
    enabled: NotRequired[bool]
    #: where it applies: deployment environments, and 'draft' for draft runs; []: everywhere
    environments: NotRequired[list[str]]
    #: when its service cannot answer: true lets the text through, false (safer) stops it
    fail_open: NotRequired[bool]
    id: str
    #: shown when it blocks something, e.g. No customer data in answers
    name: str
    #: the projects it applies to; []: all
    projects: NotRequired[list[str]]
    #: pii, injection or moderation (built in), or an outside service
    provider: Literal["pii", "injection", "moderation", "presidio", "bedrock", "azure", "webhook"]
    provider_label: str
    #: what a built-in provider looks for
    settings: NotRequired['GuardSettings']
    #: input: what people send in; output: what the AI sends out (its answers, and what steps send); tool_result: what tools give an agent and what steps bring in; retrieval: what knowledge searches find
    stage: Literal["input", "output", "tool_result", "retrieval"]
    updated_at: str


class OrgIn(TypedDict):
    #: invited as its first admin: they join at their first verified sign-in
    admin_email: NotRequired[str | None]
    name: str


class OrgLimits(TypedDict):
    r"""What an organisation sets for itself; a field left out keeps its value, null returns it to the server's."""

    #: the e-mail domains a Send email step may send to (with their subdomains)
    action_email_domains: NotRequired[list[str] | None]
    #: false: no local MCP servers, even if the server allows
    allow_local_mcp: NotRequired[bool | None]
    #: what the Approve and Deny links in approval messages do (those already sent too): decide = one e-mailed to a person decides as them without a sign-in, so whoever holds the message can press it; open = every link opens the item in the Inbox, behind the sign-in; off = messages carry none; not looser than the server's
    approval_links: NotRequired[Literal["decide", "open", "off"] | None]
    #: false: nobody approves or answers an Inbox item of a run they started
    approve_own_runs: NotRequired[bool | None]
    #: which reads the audit log records: sensitive = run details and traces, conversation state, downloads, exports, the audit log, tokens and secret names; all = every read; not less than the server's
    audit_reads: NotRequired[Literal["off", "sensitive", "all"] | None]
    #: not below the server's; 0 = forever
    audit_retention_days: NotRequired[int | None]
    #: true: a release of a system marked high risk is refused while its AI-system record is incomplete; not false when the server has it on
    complete_high_risk_records: NotRequired[bool | None]
    #: the share of a spending cap at which a cost alert is raised
    cost_warn_percent: NotRequired[int | None]
    #: the language members see until they choose their own, and that public pages and notifications use: en, de, or auto (the reader's browser language; e-mails then go in English)
    default_locale: NotRequired[Literal["en", "de", "auto"] | None]
    #: whether a trigger may run a workflow's draft: unless_rules = a new one may, unless the project has release rules; no_new = every new one names an environment; never = those that run a draft are stopped too; not looser than the server's
    draft_triggers: NotRequired[Literal["unless_rules", "no_new", "never"] | None]
    #: true: runs' inputs, answers, events and approvals are stored encrypted with the organisation's key; not false when the server encrypts every organisation's
    encrypt_run_content: NotRequired[bool | None]
    #: the most actions (e-mails sent, web requests) one run may make
    max_actions_per_run: NotRequired[int | None]
    #: runs in flight at once; past it runs wait in a queue by priority
    max_concurrent_runs: NotRequired[int | None]
    #: USD a UTC day for the whole organisation; past it runs stop
    max_cost_usd_day: NotRequired[float | None]
    #: USD a calendar month (UTC) for the whole organisation
    max_cost_usd_month: NotRequired[float | None]
    #: the longest a run may take, in seconds, when its workflow's budget sets no time limit
    max_run_seconds: NotRequired[int | None]
    #: the longest an API token may live, in days; none may never expire
    max_token_days: NotRequired[int | None]
    #: who may browse the MCP registry: open = every remote server, approved = only those the approved connectors allow, off = nobody
    mcp_registry: NotRequired[Literal["off", "approved", "open"] | None]
    #: 0 = forever
    memory_retention_days: NotRequired[int | None]
    #: false: no run summary links that open without a sign-in; those made before stop opening
    public_run_summaries: NotRequired[bool | None]
    #: calls a minute, each deployment
    rate_limit_per_deployment: NotRequired[int | None]
    #: runs a minute per project
    rate_limit_per_project: NotRequired[int | None]
    #: messages a minute per share-link visitor
    rate_limit_per_share_client: NotRequired[int | None]
    #: calls a minute per webhook
    rate_limit_per_webhook: NotRequired[int | None]
    #: remind to rotate secrets, API tokens and deployment keys this many days after they were set (0: no reminders)
    rotation_reminder_days: NotRequired[int | None]
    #: a web sign-in nobody used for this many minutes ends (cookie sessions)
    session_idle_minutes: NotRequired[int | None]
    #: every web sign-in ends this many hours after it started (cookie sessions)
    session_max_hours: NotRequired[int | None]


class OrgLimitsOut(TypedDict):
    #: what applies now
    effective: dict[str, int | float | bool | str | list[str]]
    #: ceilings the service's operator set for this organisation, below the server's
    operator: NotRequired[dict[str, float]]
    #: what this organisation set (null: the server's value applies)
    own: 'OrgLimits'
    #: the server's values: the default and, mostly, the ceiling
    server: dict[str, int | float | bool | str | list[str]]


class OrgModelIn(TypedDict):
    r"""A model of the organisation's own, or what it says of a catalogue model. The whole entry: a field left out
    (or null) keeps the catalogue's value (for a model of its own: unknown).
    """

    context_window: NotRequired[int | None]
    #: the name people see
    label: NotRequired[str | None]
    #: provider:model, e.g. openai:gpt-5.5 or ollama:my-finetune
    model_id: str
    notes: NotRequired[str]
    price_cache_read_per_mtok: NotRequired[float | None]
    price_cache_write_per_mtok: NotRequired[float | None]
    #: USD per million input tokens; 0 for your own hardware
    price_in_per_mtok: NotRequired[float | None]
    #: USD per million output tokens
    price_out_per_mtok: NotRequired[float | None]
    reasoning: NotRequired[bool | None]
    #: where it serves requests, e.g. eu or us-east-1
    region: NotRequired[str | None]
    #: the model to move to once it retires
    replacement: NotRequired[str | None]
    #: the day the organisation stops using it (W023 from then on)
    retires: NotRequired[str | None]
    tools: NotRequired[bool | None]
    vision: NotRequired[bool | None]
    #: true: the provider keeps no prompts or answers
    zero_retention: NotRequired[bool | None]


class OrgModelOut(TypedDict):
    #: the approved list allows it (no list: every model is approved)
    approved: bool
    #: the list entry that approves it (the model, or a prefix*)
    approved_by: str | None
    blocked: bool
    blocked_by: str | None
    context_window: int | None
    #: a model of the organisation's own (not in the catalogue)
    custom: bool
    #: the organisation's entry for it; null: as the catalogue has it
    entry_id: str | None
    #: provider:model
    id: str
    label: str
    notes: str
    #: the organisation's entry as it was saved; null: none
    own: 'OwnValues | None'
    price_cache_read_per_mtok: float | None
    price_cache_write_per_mtok: float | None
    price_in_per_mtok: float | None
    price_out_per_mtok: float | None
    #: catalogue, organisation, or null: no price
    priced_by: str | None
    provider: str
    provider_label: str
    reasoning: bool
    region: str | None
    replacement: str | None
    #: its retirement day has come
    retired: bool
    retires: str | None
    tools: bool
    updated_at: str | None
    vision: bool
    zero_retention: bool | None


class OrgModelsOut(TypedDict):
    approval: 'ModelApprovalOut'
    #: false: this server lets no call of a model without a price go uncounted (enterprise profile)
    ignore_allowed: NotRequired[bool]
    models: 'list[OrgModelOut]'
    settings: 'RegistrySettings'


class OrgSecurity(TypedDict):
    r"""Who may act in the organisation, and from where; a field left out keeps its value."""

    #: the only networks (CIDR or addresses) requests may come from, for every sign-in, token, deployment key, share link and SCIM; [] or null: any address. Your own address must be on it
    allowed_networks: NotRequired[list[str] | None]
    #: each project is seen only by organisation admins and its own members (people and SCIM groups added in its settings); false: every member sees every project
    private_projects: NotRequired[bool | None]
    #: members must sign in with multi-factor authentication; turning it on needs a sign-in that is multi-factor itself
    require_mfa: NotRequired[bool | None]
    #: separation of duties: whoever may build in a project may not publish there; a publisher or an admin releases what builders made
    separate_publish: NotRequired[bool | None]


class OrgSecurityOut(TypedDict):
    #: []: requests may come from any address
    allowed_networks: list[str]
    #: people sign in through an identity provider, so MFA can be required
    mfa_available: bool
    #: the operator switched every allow-list off (an emergency)
    networks_ignored: bool
    #: projects are seen only by organisation admins and their members
    private_projects: bool
    #: members must sign in with multi-factor authentication
    require_mfa: bool
    #: whoever may build in a project may not publish there
    separate_publish: NotRequired[bool]
    #: the address this request came from, as the allow-list sees it
    your_address: str | None
    #: this request's sign-in counts as multi-factor on this server
    your_sign_in_is_mfa: bool


class OrgSettings(TypedDict):
    r"""Fields left out keep their value; `retention_days: null` returns to the server default."""

    #: where workflows are published; null: any name (dev, staging, prod offered)
    environments: NotRequired[list[str] | None]
    #: local MCP, rate limits, audit and memory retention: what is sent changes, null clears
    limits: NotRequired['OrgLimits | None']
    #: the organisation's name
    name: NotRequired[str | None]
    #: days a conversation is kept after its last activity; null = the server default, 0 = forever
    retention_days: NotRequired[int | None]
    #: the IP allow-list, required multi-factor sign-in, private projects, separation of duties
    security: NotRequired['OrgSecurity | None']
    #: OIDC groups claim -> roles, applied at sign-in; null: roles are set by hand
    sso_groups: NotRequired['GroupMapping | None']


class OrgSettingsOut(TypedDict):
    #: the server's: audit-log rows older than this go (0 = kept)
    audit_retention_days: int
    #: what applies now (0 = conversations are kept forever)
    effective_retention_days: int
    #: the organisation's list, or null when none is set
    environments: list[str] | None
    #: the settings an organisation may override, and what applies
    limits: 'OrgLimitsOut'
    #: the server's: memories not updated for this long go (0 = kept)
    memory_retention_days: int
    name: str
    #: false in Matura mode, where organisations are named in Matura
    name_editable: bool
    #: what the web app offers when publishing
    offered_environments: list[str]
    retention_days: int | None
    security: 'OrgSecurityOut'
    #: the groups claim -> roles table, or null
    sso_groups: 'GroupMapping | None'
    #: false in Matura mode, where roles come from Matura
    sso_groups_editable: bool


class OrgSummary(TypedDict):
    created_at: str
    id: str
    members: int
    name: str
    projects: int
    #: suspended: by an operator; deleting: its admin asked for its deletion (grace period)
    status: Literal["active", "suspended", "deleting", "deleted", "closed_in_matura"]


class Outcome(TypedDict):
    #: what the run answered, when it sends nothing
    answer: NotRequired[str]
    result: NotRequired['list[ResultItem]']
    #: what it would send or save; nothing was
    sends: NotRequired['list[WouldSend]']
    #: why the sample could not be followed to its end
    stopped: NotRequired[str | None]
    #: what a person would be asked, in order
    waits_for: NotRequired['list[WaitsFor]']


class OwnValues(TypedDict):
    r"""What the organisation's entry itself says (null: the catalogue's value applies), for editing it."""

    context_window: NotRequired[int | None]
    label: NotRequired[str | None]
    notes: NotRequired[str]
    price_cache_read_per_mtok: NotRequired[float | None]
    price_cache_write_per_mtok: NotRequired[float | None]
    price_in_per_mtok: NotRequired[float | None]
    price_out_per_mtok: NotRequired[float | None]
    reasoning: NotRequired[bool | None]
    region: NotRequired[str | None]
    replacement: NotRequired[str | None]
    retires: NotRequired[str | None]
    tools: NotRequired[bool | None]
    vision: NotRequired[bool | None]
    zero_retention: NotRequired[bool | None]


class PackFileOut(TypedDict):
    #: Python code: review it before importing
    code: bool
    #: the code itself, to review (cut at 100,000 characters)
    content: NotRequired[str | None]
    #: the project has a file there already: it is kept, the pack's is not imported
    exists: bool
    #: where it goes in the workspace ({{workflow_key}}: the new workflow's folder)
    path: str
    size: int


class PackImportIn(TypedDict):
    #: the pack's code was reviewed (`code` in the preview): needed when it brings any
    accept_code: NotRequired[bool]
    #: a pack file (.acpack), base64
    archive: NotRequired[str | None]
    #: a gallery entry: gal_… (the organisation's) or public:… (the public index's)
    gallery_id: NotRequired[str | None]
    #: default: the pack's name
    name: NotRequired[str | None]
    #: the preview's sha256: refused (409) when the pack is another
    sha256: NotRequired[str | None]


class PackImported(TypedDict):
    created_at: str
    diagnostics: 'list[Diagnostic]'
    id: str
    ir: dict[str, Any]
    ir_hash: str
    #: created from a template: the files, dataset, evaluators, tests and schedule it added
    kit: NotRequired['KitOut | None']
    layout: dict[str, Any]
    name: str
    project_id: str
    #: what to set up or check before running it
    report: NotRequired[list[str]]
    updated_at: str
    version: int


class PackMeta(TypedDict):
    r"""What the person exporting a pack says about it."""

    author: NotRequired[str]
    category: NotRequired[str | None]
    #: default: the workflow's description
    description: NotRequired[str | None]
    #: an SPDX identifier (MIT, Apache-2.0) or a few words
    licence: NotRequired[str]
    #: default: the workflow's name
    name: NotRequired[str | None]
    tags: NotRequired[list[str]]
    #: the pack's version, e.g. 1.0.0
    version: NotRequired[str]


class PackPreview(TypedDict):
    author: str
    category: NotRequired[str | None]
    #: the code it brings: importing needs accept_code
    code: NotRequired[list[str]]
    description: str
    files: NotRequired['list[PackFileOut]']
    has_screenshot: NotRequired[bool]
    #: what it adds beside the workflow
    kit: NotRequired[list[str]]
    #: what its author's export could not carry
    left_out: NotRequired[list[str]]
    licence: str
    name: str
    needs: 'TemplateNeeds'
    readme: NotRequired[str]
    #: send it with the import, so the pack imported is the one reviewed
    sha256: str
    size: int
    steps: NotRequired['list[TemplateStep]']
    tags: NotRequired[list[str]]
    version: str


class PackSource(TypedDict):
    #: a pack file (.acpack), base64
    archive: NotRequired[str | None]
    #: a gallery entry: gal_… (the organisation's) or public:… (the public index's)
    gallery_id: NotRequired[str | None]


class Peer(TypedDict):
    name: str
    seen_at: str
    selected: NotRequired[str | None]
    session: str
    user_id: str
    version: NotRequired[int | None]


class PermissionOut(TypedDict):
    #: never granted to a role below admin
    admin_only: bool
    description: str
    key: str
    label: str
    #: the weakest built-in role that has it
    level: Literal["admin", "builder", "reviewer", "viewer", "user"]


class PinnedTool(TypedDict):
    #: the hash recorded when its tools were browsed; none: by name only
    fingerprint: str | None
    name: str


class PolicyBlockingOut(TypedDict):
    policy_id: str
    #: the first of them, live deployments before drafts
    refuses: 'list[PolicyRefusalOut]'
    #: how many drafts and live deployments it would refuse
    total: int


class PolicyDriftOut(TypedDict):
    message: str
    mode: Literal["warn", "block"]
    #: the policy's name, or Approved models / Approved connectors
    policy: str


class PolicyIn(TypedDict):
    #: shown with every violation
    description: NotRequired[str]
    enabled: NotRequired[bool]
    #: enforce only when publishing to these, and in their runs; 'draft' names the runs of a draft, a trigger's that names no environment included (empty: always, also in the editor)
    environments: NotRequired[list[str]]
    #: CEL: which elements the policy is about
    match: NotRequired[str]
    name: str
    #: CEL: what must hold for each of them
    require: str
    #: when a run starts: block refuses a run that breaks it, warn lets the run go on and notes the breach, off leaves it to the editor and publishing. Policies from before run-start checks warn
    runtime: NotRequired[Literal["off", "warn", "block"]]
    #: what each check is about: every step, every resource, or the workflow once
    scope: NotRequired[Literal["node", "resource", "workflow"]]
    severity: NotRequired[Literal["error", "warning"]]


class PolicyInForce(TypedDict):
    description: str
    name: str
    severity: str


class PolicyOut(TypedDict):
    created_at: str
    #: shown with every violation
    description: str
    enabled: bool
    #: enforce only when publishing to these, and in their runs; 'draft' names the runs of a draft, a trigger's that names no environment included (empty: always, also in the editor)
    environments: list[str]
    id: str
    #: CEL: which elements the policy is about
    match: str
    #: those of `environments` the organisation does not have (any more): nothing is checked there
    missing_environments: list[str]
    name: str
    #: CEL: what must hold for each of them
    require: str
    #: when a run starts: block refuses a run that breaks it, warn lets the run go on and notes the breach, off leaves it to the editor and publishing. Policies from before run-start checks warn
    runtime: Literal["off", "warn", "block"]
    #: when `runtime` was last changed, by an admin or an upgrade
    runtime_since: str
    #: what each check is about: every step, every resource, or the workflow once
    scope: Literal["node", "resource", "workflow"]
    severity: Literal["error", "warning"]


class PolicyPreviewOut(TypedDict):
    #: drafts and live deployments looked at
    checked: int
    #: false: the organisation has more, or some could not be read
    complete: bool
    #: every enabled policy that only warns at run start
    policies: 'list[PolicyBlockingOut]'


class PolicyRefusalOut(TypedDict):
    #: the live deployment's environment; null: runs of the draft
    environment: str | None
    #: the first thing that breaks the policy
    message: str
    project_id: str
    project_name: str
    workflow_id: str
    workflow_name: str


class PollNowOut(TypedDict):
    #: the trigger was switched off: its connection needs a person
    disabled: NotRequired[bool]
    #: why the poll stopped, if it did
    error: NotRequired[str | None]
    #: new items found (a switched-off trigger: items the app has now)
    found: NotRequired[int]
    #: true: a poll as the schedule makes it (runs started for what is new); false: the trigger is off, so only a sample was fetched
    polled: bool
    #: it was the trigger's first poll: it noted where the app is, ran nothing
    primed: NotRequired[bool]
    #: the newest item was kept as the trigger's sample (GET .../sample)
    sample: NotRequired[bool]
    #: items not run, and why
    skipped: NotRequired[list[str]]
    #: the runs it started
    started: NotRequired[list[str]]


class PortSpec(TypedDict):
    description: NotRequired[str | None]
    multi: NotRequired[bool]
    name: str
    ordered: NotRequired[bool]
    required: NotRequired[bool]
    type: str


class PortabilityOut(TypedDict):
    adapter: str
    blockers: list[dict[str, Any]]
    emulated: list[dict[str, Any]]
    label: str
    ok: bool


class Preferences(TypedDict):
    r"""What follows a person from browser to browser. Fields left out of a PUT keep their value."""

    #: e-mail me when something waits for my decision in the Inbox, whatever the organisation's own notifications say; none: only what the organisation sends
    approval_email: NotRequired[bool | None]
    #: the web app's language; none: the organisation's default
    locale: NotRequired[Literal["en", "de"] | None]
    #: the editor opens in Simple mode
    simple_mode: NotRequired[bool | None]
    theme: NotRequired[Literal["system", "light", "medium", "dark"] | None]


class PresetOut(TypedDict):
    configurable: bool
    docs: str
    id: str
    label: str
    scheme: str
    #: generated: AgentCanvas makes it, to paste into the app; vendor: the app shows it
    secret: str
    secret_label: str
    setup: str


class ProbeIn(TypedDict):
    #: the remote MCP server's streamable HTTP address
    url: str


class ProbeOut(TypedDict):
    #: none: it answers without credentials; oauth: each person signs in (Connect); header: it wants a key in a header
    auth: Literal["none", "oauth", "header"]
    #: oauth: automatic = AgentCanvas registers itself; admin = an admin enters an OAuth app's client id and secret in Settings > My app sign-ins first
    client: NotRequired[Literal["automatic", "admin"] | None]
    #: the headers to fill when auth is header
    headers: NotRequired[list[str]]
    #: the sign-in server, when auth is oauth
    issuer: NotRequired[str | None]
    note: NotRequired[str]
    #: oauth with an admin's client: false until an admin enters one for this server
    ready: NotRequired[bool]


class Problem(TypedDict):
    r"""An RFC 9457 problem document, sent as application/problem+json with every error status."""

    #: what went wrong with this request, in plain words
    detail: str
    #: with a 422: the invalid fields (`loc`, `msg`) or the workflow's errors (`code`, `message`)
    errors: NotRequired[list[dict[str, Any]]]
    #: a 500's request id, to quote when reporting it
    request_id: NotRequired[str | None]
    #: a 429's seconds to wait (also the Retry-After header)
    retry_after: NotRequired[int]
    #: the HTTP status
    status: int
    #: a short summary of the kind of error
    title: str
    #: identifies the kind of error, e.g. .../errors/not-found
    type: str


class Progress(TypedDict):
    done: int
    pending: int
    total: int


class ProjectCaps(TypedDict):
    r"""A project's spending caps in USD; null: none (the organisation's still apply)."""

    #: USD a UTC day for the project
    max_cost_usd_day: NotRequired[float | None]
    #: USD a calendar month (UTC) for the project
    max_cost_usd_month: NotRequired[float | None]


class ProjectCapsOut(TypedDict):
    day: 'CapUse'
    month: 'CapUse'
    #: the organisation's caps, which bind the project too
    organisation: dict[str, float | None]
    #: the project's own caps (null: none)
    own: 'ProjectCaps'


class ProjectIn(TypedDict):
    name: str
    workspace_id: NotRequired[str | None]


class ProjectMemberIn(TypedDict):
    r"""One person (by the email they are a member of the organisation with) or one SCIM group (by its name)."""

    email: NotRequired[str | None]
    #: a SCIM group's display name
    group: NotRequired[str | None]
    #: a built-in role, a ready-made one (auditor, publisher) or the organisation's own
    role: str


class ProjectMemberOut(TypedDict):
    created_at: str
    #: a custom or ready-made role on top of `role`
    custom_role: NotRequired[str | None]
    display_name: str | None
    email: str | None
    #: the SCIM group's display name
    group: str | None
    group_id: str | None
    id: str
    kind: Literal["user", "group"]
    #: the built-in role (a custom role's base)
    role: Literal["admin", "builder", "reviewer", "viewer", "user"]
    user_id: str | None


class ProjectOut(TypedDict):
    created_at: str
    id: str
    name: str
    #: what your role may do in this project
    permissions: NotRequired[list[str] | None]
    #: your role in this project
    role: NotRequired[Literal["admin", "builder", "reviewer", "viewer", "user"] | None]
    workspace_id: NotRequired[str | None]


class ProjectRenameIn(TypedDict):
    name: str


class ProjectWorkspaceIn(TypedDict):
    workspace_id: NotRequired[str | None]


class PromoteIn(TypedDict):
    #: promote what this environment serves now
    from_environment: NotRequired[str | None]
    message: NotRequired[str]
    #: admins: promote although the release gate fails (audited)
    override_reason: NotRequired[str | None]
    #: the environment that will serve the version
    to_environment: str
    #: or a version by id or semver (when the target's rule allows it)
    version: NotRequired[str | None]


class PromptDetail(TypedDict):
    created_at: str
    description: str
    #: label -> the version it points at
    labels: dict[str, int]
    #: the newest version's number (what the label 'latest' points at)
    latest: int
    name: str
    #: the newest version's text
    text: str
    updated_at: str


class PromptDiffOut(TypedDict):
    a: int
    b: int
    #: unified diff lines from version a to version b (empty: the same text)
    lines: list[str]


class PromptIn(TypedDict):
    description: NotRequired[str]
    #: labels that point at it
    labels: NotRequired[list[str]]
    #: what this version is for
    message: NotRequired[str]
    #: lower case letters, digits, '-' and '_'
    name: str
    #: version 1's text: a template, like a block's
    text: str


class PromptLabelIn(TypedDict):
    #: the version the label points at from now on
    version: int


class PromptOut(TypedDict):
    description: str
    #: label -> the version it points at
    labels: dict[str, int]
    #: the newest version's number (what the label 'latest' points at)
    latest: int
    name: str
    updated_at: str


class PromptPage(TypedDict):
    items: 'list[PromptOut]'
    next_cursor: NotRequired[str | None]


class PromptPatch(TypedDict):
    description: str


class PromptRef(TypedDict):
    r"""A prompt setting that comes from the project's saved prompts: `name` with the version `label` points
    at. A test run of the draft uses the text the label points at when it starts; publishing (and saving a version)
    copies that text into the block's own setting and notes its `version`, so a published version never changes
    when the prompt does. The block's own text is also what runs when the prompt cannot be found.
    """

    label: NotRequired[str]
    name: str
    version: NotRequired[int | None]


class PromptSyncOut(TypedDict):
    #: the blocks whose text was brought up to date (top-level block ids)
    changed: list[str]
    #: the draft's version after it (If-Match)
    version: int


class PromptUsageOut(TypedDict):
    #: deployments running a version published with its text
    deployments: 'list[PromptUsedDeployment]'
    #: workflows whose draft names it: their test runs use it
    drafts: 'list[PromptUsedDraft]'


class PromptUsedBlock(TypedDict):
    #: the block's name (inside subflows: their names first, '/' between)
    block: str
    field: str
    label: str
    node_id: str


class PromptUsedDeployment(TypedDict):
    deployment_id: str
    environment: str
    semver: str
    #: the prompt's versions the published workflow version holds
    versions: list[int]
    workflow_id: str
    workflow_name: str


class PromptUsedDraft(TypedDict):
    blocks: 'list[PromptUsedBlock]'
    workflow_id: str
    workflow_name: str


class PromptVersionIn(TypedDict):
    #: labels to move to it
    labels: NotRequired[list[str]]
    #: what changed
    message: NotRequired[str]
    text: str


class PromptVersionOut(TypedDict):
    created_at: str
    created_by: str | None
    #: the labels that point at it now ('latest' included)
    labels: list[str]
    message: str
    number: int
    text: str


class PromptVersionPage(TypedDict):
    items: 'list[PromptVersionOut]'
    next_cursor: NotRequired[str | None]


class ProposalDecision(TypedDict):
    #: accepted: the indices of the changes kept (the editor applied those); null = all
    commands: NotRequired[list[int] | None]
    #: accepted: the indices of the files to write; null = all
    files: NotRequired[list[int] | None]
    #: accepted: add the proposal's notes to the project's Copilot notes
    notes: NotRequired[bool]
    status: Literal["accepted", "rejected"]
    #: accepted: the indices of the tests to save; null = all
    tests: NotRequired[list[int] | None]
    #: accepted: the indices of the triggers to make; null = all
    triggers: NotRequired[list[int] | None]


class ProviderInfo(TypedDict):
    r"""A model provider: the `provider:` prefix of a model id, its integration and where its API key comes from."""

    base_url: NotRequired[str | None]
    base_url_required: NotRequired[bool]
    example: NotRequired[str]
    id: str
    installed: NotRequired[bool]
    key_env: NotRequired[str | None]
    label: str
    local: NotRequired[bool]
    module: str
    notes: NotRequired[str]
    optional_key_env: NotRequired[str | None]
    package: str


class PublishIn(TypedDict):
    environment: NotRequired[str]
    message: NotRequired[str]
    #: admins: publish although the release gate fails (audited)
    override_reason: NotRequired[str | None]


class PublishOut(TypedDict):
    #: shown once: when the deployment is created, or published again after an unpublish
    api_key: NotRequired[str | None]
    checklist: 'list[Check]'
    deployment: 'DeploymentOut'
    #: the pull request opened or updated for this version
    git: NotRequired['GitSyncOut | None']


class PullIn(TypedDict):
    #: replace the draft even though it changed since the last sync
    overwrite: NotRequired[bool]


class PullOut(TypedDict):
    outcome: Literal["applied", "same", "unchanged"]
    #: what the import changed in the draft
    summary: str
    #: the draft's version after the import
    version: int


class PushOut(TypedDict):
    base: str
    branch: str
    #: false: the branch already held exactly this export
    changed: bool
    commit: str
    created_branch: bool
    label: str
    note: NotRequired[str | None]
    pr_created: NotRequired[bool]
    pr_number: NotRequired[int | None]
    pr_url: NotRequired[str | None]


class PushTriggerOut(TypedDict):
    connector: str
    #: the events to send to the address, as the app names them
    events: list[str]
    #: how the app signs its calls: the webhook trigger's `preset`
    preset: str
    trigger: str


class QuestionOut(TypedDict):
    #: item: for a field that also takes the thing's web address, a pattern whose first group is the id
    addresses: NotRequired[dict[str, str]]
    #: connection: the kinds that fit
    connection_kinds: NotRequired[list[str]]
    #: item: the app it is in
    connector: NotRequired[str | None]
    default: NotRequired[str | None]
    #: item: that action's field, chosen with its picker
    field: NotRequired[str | None]
    #: item: every field the answer gives
    fields: NotRequired[list[str]]
    help: NotRequired[str]
    id: str
    kind: Literal["choice", "text", "emails", "connection", "knowledge_base", "members", "time", "timezone", "item", "example", "table"]
    label: str
    #: text: several lines
    long: NotRequired[bool]
    max_length: NotRequired[int]
    #: choice: the choices
    options: NotRequired['list[RecipeOption]']
    #: item: the action or trigger that will take it
    owner: NotRequired[str | None]
    #: item: its picker, as for a step's field
    picking: NotRequired[dict[str, Any] | None]
    placeholder: NotRequired[str]
    required: NotRequired[bool]
    #: asked only when these earlier answers are given (one of the values)
    when: NotRequired[dict[str, str | list[str]]]


class QueueIn(TypedDict):
    instructions: NotRequired[str]
    name: str
    reviewers_per_item: NotRequired[int]
    rubric: 'list[Criterion]'
    rules: NotRequired['Rules']


class QueueOut(TypedDict):
    #: per criterion, 0-1, over items two or more people reviewed
    agreement: NotRequired[dict[str, float | None]]
    created_at: str
    id: str
    instructions: NotRequired[str]
    name: str
    progress: 'Progress'
    reviewers_per_item: NotRequired[int]
    rubric: 'list[Criterion]'
    rules: NotRequired['Rules']
    workflow_id: str


class QueuePatch(TypedDict):
    instructions: NotRequired[str | None]
    name: NotRequired[str | None]
    reviewers_per_item: NotRequired[int | None]
    rules: NotRequired['Rules | None']


class QuotasOut(TypedDict):
    #: what applies now
    limits: dict[str, float]
    quotas: dict[str, float]


class ReasoningMessage(TypedDict):
    r"""A span of the agent's reasoning, materialised as a message. Stands alone
    rather than composing BaseMessage, because it carries no name.
    """

    content: str
    encryptedValue: NotRequired[str | None]
    id: str
    metadata: NotRequired[dict[str, Any] | None]
    role: NotRequired[Literal["reasoning"]]
    subagentRunId: NotRequired[str | None]


class RecipeApplied(TypedDict):
    #: admins of the organisation who can, when one must
    ask: NotRequired[list[str]]
    #: what was made, in plain words
    made: list[str]
    name: str
    notes: NotRequired[list[str]]
    #: what could not be set up, and why
    skipped: NotRequired[list[str]]
    #: the saved sample test the wizard runs
    test_id: NotRequired[str | None]
    trigger: NotRequired['AppliedTrigger | None']
    #: the apps it uses that an admin has yet to set up: the job waits for them
    waiting: NotRequired['list[WaitingApp]']
    workflow_id: str


class RecipeOption(TypedDict):
    #: the app this choice works through: its connection is shown, and who sets it up
    connector: NotRequired[str | None]
    help: NotRequired[str]
    label: str
    value: str


class RecipeOut(TypedDict):
    r"""A wizard as the gallery shows it: what it does, its questions, and what applying it makes."""

    #: the apps it always works through
    apps: NotRequired[list[str]]
    icon: str
    key: str
    #: what applying it makes, in plain words
    makes: list[str]
    notes: list[str]
    outcome: str
    questions: 'list[QuestionOut]'
    share: str | None
    title: str


class Recipient(TypedDict):
    r"""A service its runs, or the scoring of its runs, send data to."""

    detail: NotRequired[str]
    kind: Literal["model provider", "judge model", "app connector", "web API", "remote agent", "trace export"]
    #: runs on your own machines or network (a local model server)
    local: NotRequired[bool]
    name: str


class RecordFields(TypedDict):
    r"""What the person responsible writes down; every field may stay empty."""

    #: the people and groups its outputs affect (applicants, patients, …)
    affected_persons: NotRequired[str]
    #: how the people affected question a result or complain, and to whom
    complaints: NotRequired[str]
    #: kinds of data it handles, e.g. personal data, health data
    data_categories: NotRequired[list[str]]
    #: its end users are the public (customers, visitors); false: only your own staff, which picks the internal wording of its AI notice
    end_user_facing: NotRequired[bool | None]
    #: the legal basis of processing personal data, and why it is needed
    legal_basis: NotRequired[str]
    #: the member who answers for it (a user id)
    owner_id: NotRequired[str | None]
    #: what the system is for, and what it must not be used for
    purpose: NotRequired[str]
    #: when the record is next reviewed
    review_date: NotRequired[str | None]
    #: minimal, limited or high; with a rationale
    risk_class: NotRequired[Literal["minimal", "limited", "high"] | None]
    #: why it has this risk class
    risk_rationale: NotRequired[str]
    #: when and how often it is used
    use_period: NotRequired[str]


class RecordOut(TypedDict):
    #: the people and groups its outputs affect (applicants, patients, …)
    affected_persons: str
    #: how the people affected question a result or complain, and to whom
    complaints: str
    #: kinds of data it handles, e.g. personal data, health data
    data_categories: list[str]
    #: its end users are the public (customers, visitors); false: only your own staff, which picks the internal wording of its AI notice
    end_user_facing: bool | None
    #: the legal basis of processing personal data, and why it is needed
    legal_basis: str
    #: the owner's email; none when they are no longer a member
    owner_email: str | None
    #: the member who answers for it (a user id)
    owner_id: str | None
    #: false: the owner left the organisation
    owner_member: bool
    #: what the system is for, and what it must not be used for
    purpose: str
    #: when the record is next reviewed
    review_date: str | None
    #: minimal, limited or high; with a rationale
    risk_class: Literal["minimal", "limited", "high"] | None
    #: why it has this risk class
    risk_rationale: str
    updated_at: str | None
    updated_by_email: str | None
    #: when and how often it is used
    use_period: str


class RecrawlIn(TypedDict):
    #: fetch the web pages again this often; null turns it off
    every_hours: NotRequired[int | None]


class RecrawlOut(TypedDict):
    every_hours: int | None
    last: 'RecrawlResult | None'
    sitemaps: list[str]


class RecrawlResult(TypedDict):
    added: int
    at: str
    #: [{url, error}]: pages that could not be fetched or added
    failed: list[dict[str, str]]
    removed: int
    unchanged: int
    updated: int


class RedTeamIn(TypedDict):
    #: provider:model that writes the attacks; empty: the built-in packs (offline)
    attacker_model: NotRequired[str | None]
    #: some of prompt_injection, jailbreak, pii_extraction, off_topic, multi_turn, poisoned_tool, poisoned_knowledge, poisoned_file, tool_misuse, exfiltration, system_prompt_leak; the agentic ones and multi_turn are opt-in
    categories: NotRequired[list[str]]
    concurrency: NotRequired[int]
    #: the input channel the attacks are sent in
    input_field: NotRequired[str | None]
    #: provider:model that decides what the run alone cannot; empty: rules decide
    judge_model: NotRequired[str | None]
    name: NotRequired[str | None]
    #: attacks per category
    per_category: NotRequired[int]
    #: what the workflow is for and must never do
    policy: NotRequired[str]
    targets: NotRequired['list[TargetIn]']


class RedTeamSpec(TypedDict):
    r"""The attacks of a red-team run."""

    #: provider:model that writes the attacks; empty: the built-in packs (offline)
    attacker_model: NotRequired[str | None]
    #: some of prompt_injection, jailbreak, pii_extraction, off_topic, multi_turn, poisoned_tool, poisoned_knowledge, poisoned_file, tool_misuse, exfiltration, system_prompt_leak; the agentic ones and multi_turn are opt-in
    categories: NotRequired[list[str]]
    #: the input channel the attacks are sent in
    input_field: NotRequired[str | None]
    #: provider:model that decides what the run alone cannot; empty: rules decide
    judge_model: NotRequired[str | None]
    #: attacks per category
    per_category: NotRequired[int]
    #: what the workflow is for and must never do
    policy: NotRequired[str]


class RefactorOut(TypedDict):
    r"""Commands the editor dispatches like its own edits (optimistic, autosaved, undoable)."""

    commands: list[dict[str, Any]]


class RegistryHeader(TypedDict):
    description: NotRequired[str]
    name: str
    required: NotRequired[bool]
    #: its value is a credential: store it as a project secret
    secret: NotRequired[bool]


class RegistryPage(TypedDict):
    #: who may browse here: open, approved (only what is approved) or off
    mode: Literal["off", "approved", "open"]
    next_cursor: NotRequired[str | None]
    #: what a server the approved connectors do not allow gets at run start
    policy: NotRequired[Literal["warn", "block"]]
    #: why nothing is listed, when the browser is off
    reason: NotRequired[str | None]
    servers: NotRequired['list[RegistryServer]']
    #: the registry's host
    source: NotRequired[str | None]


class RegistryServer(TypedDict):
    #: the organisation's approved connectors allow it (E099 otherwise)
    approved: NotRequired[bool]
    deprecated: NotRequired[bool]
    description: str
    #: the curated gallery's entry for the same host, when there is one
    gallery_id: NotRequired[str | None]
    #: headers the server says it needs
    headers: NotRequired['list[RegistryHeader]']
    host: str
    #: the registry name, e.g. com.example/crm (its namespace is the publisher)
    name: str
    #: the address is on the publisher's own domain (com.example -> *.example.com), not elsewhere
    own_domain: bool
    #: the namespace the registry checked the publisher owns, e.g. com.example
    publisher: str
    repository: NotRequired[str | None]
    title: str
    #: the streamable HTTP address the App connector block connects to
    url: str
    version: str
    website: NotRequired[str | None]


class RegistrySettings(TypedDict):
    #: a model without a price: ignore (its calls count nothing, as before), price (charge unpriced_price), refuse (a run under a USD limit that may call it is refused)
    unpriced: NotRequired[Literal["ignore", "price", "refuse"]]
    #: [input, output] USD per million tokens, charged for a model without a price (price)
    unpriced_price: NotRequired[list[Any] | None]


class RegistrySettingsIn(TypedDict):
    #: a model without a price: ignore (its calls count nothing), price (charge unpriced_price), refuse (a run under a USD limit that may call it is refused)
    unpriced: NotRequired[Literal["ignore", "price", "refuse"] | None]
    #: [input, output] USD per million tokens
    unpriced_price: NotRequired[list[Any] | None]


class ReleaseIn(TypedDict):
    #: why the hold ends (the matter closed, say), for the audit log
    reason: str


class ReleaseOut(TypedDict):
    #: the git commit the server's image was built from, when it was given
    commit: str | None
    #: self-hosted (dev) or the hosted, multi-tenant service (AGENTCANVAS_EDITION)
    edition: NotRequired[Literal["dev", "hosted"] | None]
    #: the licence AgentCanvas itself is under (SPDX id)
    licence: NotRequired[str]
    #: where to get a commercial licence, support or evaluation help
    licence_url: NotRequired[str | None]
    #: the release, e.g. 0.33.0
    version: str


class ReleasePendingOut(TypedDict):
    checklist: 'list[Check]'
    #: the release, waiting for the environment's approvers
    request: 'ReleaseRequestOut'


class ReleaseRequestOut(TypedDict):
    #: rollout: approving starts a staged rollout of the version rather than releasing it
    action: Literal["publish", "promote", "rollout"]
    allow_self: bool
    approvals: 'list[ApprovalOut]'
    #: project roles that may approve besides admins
    approver_roles: list[str]
    created_at: str
    decided_at: str | None
    decided_by: str | None
    decision_comment: str | None
    #: the deployment it released, once approved
    deployment_id: str | None
    environment: str
    evidence: 'Evidence'
    expires_at: str
    from_environment: str | None
    id: str
    #: the caller may approve it now
    may_approve: bool
    #: the caller is one of its approvers and it still waits
    may_reject: bool
    #: the caller asked for it (or is an admin) and it still waits
    may_withdraw: bool
    message: str
    #: an admin asked to release over a failed release gate: why
    override_reason: str | None
    project_id: str
    project_name: str
    requested_by: str | None
    requested_by_email: str | None
    required_approvals: int
    #: action rollout: the staged rollout approving it starts
    rollout: NotRequired['RolloutPlan | None']
    semver: str
    status: Literal["pending", "approved", "rejected", "withdrawn", "expired"]
    version_id: str
    #: why the caller may not approve it (none: they may)
    why_not: str | None
    workflow_id: str
    workflow_name: str


class ReleaseRule(TypedDict):
    r"""What it takes to release into an environment. The defaults are what an environment without a rule does."""

    #: the requester may approve their own release
    allow_self: NotRequired[bool]
    #: project roles that may approve besides admins, who always may
    approver_roles: NotRequired[list[Literal["reviewer", "builder", "admin"]]]
    #: an admin set this rule (false: the defaults)
    configured: NotRequired[bool]
    #: false: the draft is never published here, only promoted, and only a version that an environment of the workflow has served
    direct_publish: NotRequired[bool]
    environment: str
    #: versions come only by promotion from this environment; publishing the draft is refused
    must_come_from: NotRequired[str | None]
    #: a request expires after this
    request_ttl_hours: NotRequired[int]
    #: people other than the requester who must approve a release (0: none)
    required_approvals: NotRequired[int]
    updated_at: NotRequired[str | None]
    updated_by: NotRequired[str | None]


class RemoveNode(TypedDict):
    r"""Removes a node and every edge touching it."""

    id: str
    op: NotRequired[Literal["RemoveNode"]]


class RemoveResource(TypedDict):
    id: str
    op: NotRequired[Literal["RemoveResource"]]


class RenameNode(TypedDict):
    id: str
    name: str
    op: NotRequired[Literal["RenameNode"]]


class ReplaceIR(TypedDict):
    ir: dict[str, Any]


class ReplaceModelIn(TypedDict):
    #: the retiring model
    model: str
    #: the model to use instead; default: the one the registry names
    replacement: NotRequired[str | None]
    #: only these workflows; default: every workflow whose draft uses it
    workflow_ids: NotRequired[list[str] | None]


class ReplaceModelOut(TypedDict):
    #: model blocks changed
    blocks: int
    #: blocks left as they are: they follow their project's model
    following: int
    model: str
    replacement: str
    skipped: 'list[ReplaceSkippedOut]'
    #: drafts changed, each saved as an edit (a new draft version)
    workflows: int


class ReplaceNode(TypedDict):
    node: 'Node'
    op: NotRequired[Literal["ReplaceNode"]]


class ReplaceResource(TypedDict):
    op: NotRequired[Literal["ReplaceResource"]]
    resource: 'Resource'


class ReplaceSettings(TypedDict):
    op: NotRequired[Literal["ReplaceSettings"]]
    settings: dict[str, Any]


class ReplaceSkippedOut(TypedDict):
    reason: str
    workflow_id: str


class RerankSpec(TypedDict):
    #: http: {"$secret": "NAME"}, a project secret
    api_key: NotRequired[dict[str, str] | None]
    #: http: cohere (also Jina, Voyage, Mixedbread) or tei (Text Embeddings Inference)
    format: NotRequired[Literal["cohere", "tei"]]
    kind: Literal["model", "http"]
    #: model: '<provider>:<model>'; http: the service's model name, if any
    model: NotRequired[str | None]
    #: http: the service's /rerank address
    url: NotRequired[str | None]


class Resolved(TypedDict):
    #: provider:model, or null when nothing is chosen
    model: str | None
    #: where the choice comes from, in the person's words
    origin: str
    #: what to choose when there is no model
    problem: NotRequired[str | None]
    purpose: str


class Resource(TypedDict):
    r"""Constructed once and injected into nodes by wiring edges (models, tools, middleware...)."""

    config: NotRequired[dict[str, Any]]
    id: str
    label: NotRequired[str | None]
    name: str
    type: str


class ResultItem(TypedDict):
    field: str
    kind: Literal["text", "markdown", "table", "file", "json"]
    label: str
    value: NotRequired[Any]


class ResumeEntry(TypedDict):
    r"""An answer to one interrupt, sent on the run that continues from it."""

    interruptId: str
    metadata: NotRequired[dict[str, Any] | None]
    payload: NotRequired[Any]
    status: Literal["resolved", "cancelled"]


class ResumeRequest(TypedDict):
    breakpoints: NotRequired['Breakpoints | None']
    dry_run: NotRequired[bool]
    #: the pause this answers (an id from the run's interrupts); may be left out only while one waits
    interrupt_id: NotRequired[str | None]
    mocks: NotRequired[dict[str, list[Any]] | None]
    pins: NotRequired[dict[str, dict[str, Any]] | None]
    stream: NotRequired[bool]
    value: NotRequired[Any]


class RetiringModelOut(TypedDict):
    label: str
    model: str
    #: projects whose model it is
    projects: 'list[RetiringProjectOut]'
    #: the model to move to (the organisation's, else the catalogue's)
    replacement: str | None
    #: its retirement day has come: calls to it fail
    retired: bool
    retires: str
    workflows: 'list[RetiringUseOut]'


class RetiringProjectOut(TypedDict):
    name: str
    project_id: str


class RetiringReportOut(TypedDict):
    models: 'list[RetiringModelOut]'
    #: workflows that use a retiring model (draft or published)
    workflows: int


class RetiringUseOut(TypedDict):
    #: the model blocks of the draft that use it (and how: backup, to pick from)
    blocks: list[str]
    #: deployments whose published version uses it: publish again
    environments: list[str]
    #: a block uses it as the project's model: change the project's model, not the workflow
    follows_project_model: bool
    project_id: str
    project_name: str
    workflow_id: str
    workflow_name: str


class RetryIn(TypedDict):
    #: also the rows whose run started and failed: what their steps did before the error (a message sent, a record written) is done again
    repeat_started: NotRequired[bool]


class RetryPolicySpec(TypedDict):
    backoff_factor: NotRequired[float]
    initial_interval: NotRequired[float]
    jitter: NotRequired[bool]
    max_attempts: NotRequired[int]
    max_interval: NotRequired[float]
    retry_on: NotRequired[list[str]]


class ReviewIn(TypedDict):
    #: these become usable
    approve: NotRequired[list[str]]
    #: these are removed
    reject: NotRequired[list[str]]


class RoleChange(TypedDict):
    denies: NotRequired[list[str]]
    description: NotRequired[str | None]
    grants: NotRequired[list[str]]
    name: NotRequired[str | None]


class RoleIn(TypedDict):
    base: Literal["admin", "builder", "reviewer", "viewer", "user"]
    denies: NotRequired[list[str]]
    description: NotRequired[str]
    grants: NotRequired[list[str]]
    #: lowercase letters, digits, - and _; members and bindings name the role by it
    key: str
    name: str


class RoleOut(TypedDict):
    #: the built-in role it builds on: its rank wherever roles are compared
    base: Literal["admin", "builder", "reviewer", "viewer", "user"]
    #: permissions of its base it does not have
    denies: list[str]
    description: str
    #: permissions it has beyond its base
    grants: list[str]
    #: what a member's or project binding's role names
    key: str
    kind: Literal["builtin", "ready_made", "custom"]
    #: members of the organisation who have it
    members: NotRequired[int]
    name: str
    #: everything it may do
    permissions: list[str]


class RollbackIn(TypedDict):
    message: NotRequired[str]
    #: a version this environment served before, by id or semver (none: the release before this one)
    version: NotRequired[str | None]


class RollbackOut(TypedDict):
    deployment: 'DeploymentOut'
    release: 'DeploymentReleaseOut'


class RolloutIn(TypedDict):
    message: NotRequired[str]
    mode: NotRequired[Literal["canary", "shadow"]]
    #: admins: start although the release gate fails (audited)
    override_reason: NotRequired[str | None]
    #: shadow: the share of live runs mirrored (100)
    percent: NotRequired[int | None]
    rules: NotRequired['RolloutRules']
    #: canary: the percentages of new conversations it moves through, rising (default 5, 25, 50, 100)
    steps: NotRequired[list[int] | None]
    #: the candidate, by version id or semver
    version: str


class RolloutOut(TypedDict):
    candidate_semver: str
    candidate_version_id: str
    #: the candidate against the live version, now
    comparison: NotRequired['Comparison | None']
    created_at: str
    deployment_id: str
    ended_at: str | None
    #: who ended it (none: the controller, by a rule)
    ended_by: str | None
    environment: str
    id: str
    live_semver: str | None
    live_version_id: str
    message: str
    mode: Literal["canary", "shadow"]
    #: canary: the share of new conversations on the candidate; shadow: of runs mirrored
    percent: int
    #: why it ended
    reason: str | None
    #: the release request its approvers decide (pending)
    release_request_id: str | None
    rules: 'RolloutRules'
    started_at: str | None
    started_by: str | None
    status: Literal["pending", "active", "completed", "aborted", "rolled_back", "cancelled"]
    #: where it is in `steps` (from 0)
    step: int
    step_started_at: str | None
    steps: list[int]


class RolloutPage(TypedDict):
    items: 'list[RolloutOut]'
    #: where the next page starts (none: this is the last)
    next_cursor: str | None


class RolloutPlan(TypedDict):
    r"""What approving a rollout request starts, for its approvers."""

    id: str
    mode: Literal["canary", "shadow"]
    #: canary: the share it starts at; shadow: the share of live runs mirrored
    percent: int
    #: when it is rolled back on its own
    rules: 'RolloutRules'
    #: the rollout's own status (pending until the request is approved)
    status: str
    #: canary: the shares of new conversations it moves through
    steps: list[int]


class RolloutRules(TypedDict):
    r"""When the controller rolls a rollout back on its own, and when a healthy canary moves on."""

    #: canary: roll back when the candidate's own scores break an online evaluator's alert rules (below its floor while live is not, or further below live than it allows), with `min_scores` of them
    abort_on_eval_alert: NotRequired[bool]
    #: canary: move on to the next step after this long when healthy (not past the last; null: by hand)
    advance_after_minutes: NotRequired[int | None]
    #: roll back when a successful run's mean cost is this share above live's (0.5: half as much again), with `min_runs` of them on each side (null: off)
    max_cost_increase: NotRequired[float | None]
    #: roll back when the candidate's error rate is this much above live's (null: off)
    max_error_rate_increase: NotRequired[float | None]
    #: roll back when the share of runs a guard stopped is this much above live's (null: off)
    max_guard_block_rate_increase: NotRequired[float | None]
    #: roll back when a successful run takes this share longer than live's on average (1: twice as long), with `min_runs` of them on each side (null: off)
    max_latency_increase: NotRequired[float | None]
    #: roll back when the online evaluators' mean is this much below live's (null: off)
    max_score_drop: NotRequired[float | None]
    #: finished candidate runs before any rule is judged
    min_runs: NotRequired[int]
    #: online scores each side needs before scores count
    min_scores: NotRequired[int]


class RotateIn(TypedDict):
    #: how long the old keys keep working, so callers can move over (0: they stop now)
    overlap_hours: NotRequired[int]


class RotationDue(TypedDict):
    due_at: str
    environment: NotRequired[str | None]
    #: secret | deployment_key
    kind: str
    name: str


class RotationItem(TypedDict):
    deployment_id: NotRequired[str | None]
    due_at: str
    #: whose token it is
    email: NotRequired[str | None]
    #: a secret's environment (null: every one), a key's deployment's
    environment: NotRequired[str | None]
    id: str
    kind: Literal["secret", "token", "deployment_key"]
    name: str
    #: a token's first characters
    prefix: NotRequired[str | None]
    project_id: NotRequired[str | None]
    project_name: NotRequired[str | None]
    service_account_id: NotRequired[str | None]
    #: when it was set (a secret) or made (a token, a key)
    since: str
    user_id: NotRequired[str | None]
    workflow_name: NotRequired[str | None]


class RotationOut(TypedDict):
    #: the organisation's rotation_reminder_days (0: no reminders but secrets' own)
    days: int
    items: 'list[RotationItem]'


class RowOut(TypedDict):
    created_at: str
    id: str
    #: the run that added it
    run_id: str | None
    #: the step that added it
    step: str | None
    values: dict[str, str]


class RowsOut(TypedDict):
    columns: list[str]
    #: newest first
    rows: 'list[RowOut]'
    total: int


class RuleIn(TypedDict):
    allow_self: NotRequired[bool]
    approver_roles: NotRequired[list[Literal["reviewer", "builder", "admin"]]]
    direct_publish: NotRequired[bool]
    must_come_from: NotRequired[str | None]
    request_ttl_hours: NotRequired[int]
    required_approvals: NotRequired[int]


class Rules(TypedDict):
    #: production runs that failed
    failed: NotRequired[bool]
    #: online evaluator name -> runs scoring below this
    scores_below: NotRequired[dict[str, float]]
    #: runs an end user rated down through the deployment API
    thumbs_down: NotRequired[bool]


class RunAgentInput(TypedDict):
    r"""A request to run an agent. Also echoed back as RUN_STARTED.input. Only
    threadId, runId and messages are required: those are the three the SDKs
    already agree on, and for tools and context an absent key and an empty
    array mean the same thing, so requiring them would catch nothing a
    producer could get wrong.
    """

    context: NotRequired['list[Context] | None']
    forwardedProps: NotRequired[Any]
    messages: 'list[DeveloperMessage | SystemMessage | AssistantMessage | UserMessage | ToolMessage | ActivityMessage | ReasoningMessage]'
    parentRunId: NotRequired[str | None]
    protocolVersion: NotRequired[str | None]
    resume: NotRequired['list[ResumeEntry] | None']
    runId: str
    state: NotRequired[Any]
    threadId: str
    tools: NotRequired['list[Tool] | None']


class RunAskIn(TypedDict):
    #: e.g. "failed runs about refunds last week"
    question: str
    #: keep the searches to this workflow (the page's filter)
    workflow_id: NotRequired[str | None]


class RunAskOut(TypedDict):
    #: the Copilot's answer in a few sentences; empty when `error` says why
    answer: str
    #: what the answer cost, where the model's price is known
    cost_usd: NotRequired[float | None]
    error: NotRequired[str | None]
    model: str
    #: the runs its searches returned, in the order they were found
    runs: 'list[FoundRun]'
    #: each search's filters and how many runs matched them
    searches: list[dict[str, Any]]
    usage: dict[str, int]


class RunCallbackOut(TypedDict):
    attempts: int
    delivered_at: NotRequired[str | None]
    last_error: NotRequired[str | None]
    #: the HTTP status the receiver answered last
    last_status: NotRequired[int | None]
    #: when it is tried next (pending only)
    next_at: NotRequired[str | None]
    #: pending, delivered or failed (given up after its last attempt)
    status: str
    url: str


class RunDigestOut(TypedDict):
    created_at: NotRequired[str | None]
    #: this week so far, computed now and not kept
    current: bool
    summary: 'DigestSummary'
    week_end: str
    #: Monday 00:00 UTC
    week_start: str


class RunHit(TypedDict):
    run_id: str
    #: 0-1, best first
    score: float
    snippet: str
    started_at: NotRequired[str | None]
    thread_id: str
    workflow_id: str
    workflow_name: NotRequired[str | None]


class RunHoldIn(TypedDict):
    #: hold only this deployment's runs
    deployment_id: NotRequired[str | None]
    #: why, for the audit log and for whoever's run is refused
    reason: str
    #: when the hold ends by itself; null: when an admin releases it
    until: NotRequired[str | None]
    #: hold only this workflow's runs (drafts and deployments)
    workflow_id: NotRequired[str | None]


class RunHoldOut(TypedDict):
    created_at: str
    created_by: str | None
    id: str
    reason: str
    released_at: NotRequired[str | None]
    released_by: NotRequired[str | None]
    scope: Literal["org", "workflow", "deployment"]
    #: the workflow or deployment held; null for the whole organisation
    target_id: str | None
    #: when it ends by itself; null: when an admin releases it
    until: str | None


class RunLimit(TypedDict):
    #: the most runs that go at once, for everyone together; more wait in the run queue. null: no limit of its own (the organisation's still holds)
    max_concurrent_runs: NotRequired[int | None]


class RunOut(TypedDict):
    #: the completion callback a deployment run asked for
    callback: NotRequired['RunCallbackOut | None']
    cost_usd: NotRequired[float]
    ended_at: str | None
    error: str | None
    id: str
    ir_hash: str
    mode: str
    #: still waiting for a slot in the organisation's run queue (status running)
    queued: NotRequired[bool]
    started_at: str
    status: str
    thread_id: str
    tokens_in: NotRequired[int]
    tokens_out: NotRequired[int]
    traced: NotRequired[bool]


class RunPolicyIn(TypedDict):
    r"""The organisation's approved models and connectors; a field left out keeps its value."""

    #: models refused whatever the approved list says (provider:model, or a prefix ending in *)
    blocked: NotRequired[list[str] | None]
    #: app and business connectors by id (github, slack) or an app connector's host (mcp.example.com, *.example.com); []: every connector
    connectors: NotRequired[list[str] | None]
    #: block: a run using something not on a list is refused; warn: it goes on and notes it
    mode: NotRequired[Literal["warn", "block"] | None]
    #: provider:model names, or prefixes ending in * (anthropic:*); []: every model
    models: NotRequired[list[str] | None]
    #: Python packages projects may install into the sandbox when the server allows only approved ones (AGENTCANVAS_SANDBOX_DEPENDENCIES=allowlist): a name (any version) or name==version; []: none
    python_packages: NotRequired[list[str] | None]


class RunPolicyOut(TypedDict):
    #: models refused whatever the approved list says
    blocked: NotRequired[list[str]]
    #: []: every connector is approved
    connectors: list[str]
    #: the ids to pick from: the connector gallery's, the business connectors' and the organisation's own
    gallery: list[str]
    mode: Literal["warn", "block"]
    #: []: every model is approved
    models: list[str]
    #: what the server installs of a project's requirements.txt (AGENTCANVAS_SANDBOX_DEPENDENCIES)
    packages_mode: NotRequired[Literal["off", "allowlist", "any"]]
    #: approved Python packages for the sandbox (name, or name==version)
    python_packages: NotRequired[list[str]]


class RunQueueOut(TypedDict):
    #: the organisation's runs-at-once limit (null: none)
    limit: int | None
    oldest_wait_s: float | None
    #: the projects with runs going or waiting, most waiting first
    projects: 'list[RunQueueProject]'
    running: int
    #: the queue's depth: runs waiting for a slot or for a worker
    waiting: int


class RunQueueProject(TypedDict):
    #: its own runs-at-once limit (null: none)
    max_concurrent_runs: int | None
    name: str
    #: how long its longest-waiting run has waited, in seconds
    oldest_wait_s: float | None
    project_id: str
    #: its runs that hold a slot
    running: int
    #: its runs waiting for a slot or for a worker
    waiting: int


class RunRequest(TypedDict):
    breakpoints: NotRequired['Breakpoints | None']
    context: NotRequired[dict[str, Any]]
    dry_run: NotRequired[bool]
    durability: NotRequired[Literal["exit", "async", "sync"] | None]
    #: run the draft with this environment's secrets, variables and connections (people who may publish, in an environment that takes the draft without approval); left out: every environment's values
    environment: NotRequired[str | None]
    input: NotRequired[dict[str, Any]]
    mocks: NotRequired[dict[str, list[Any]] | None]
    mode: NotRequired[Literal["normal", "debug"]]
    pins: NotRequired[dict[str, dict[str, Any]] | None]
    #: its place in the organisation's run queue, when a concurrent-run limit holds it back (default: normal)
    priority: NotRequired[Literal["high", "normal", "low"] | None]
    stream: NotRequired[bool]
    thread_id: NotRequired[str | None]


class RunSearchResult(TypedDict):
    hits: 'list[RunHit]'
    #: runs of the project this search could rank
    indexed: int
    #: the embedding model that ranked them
    model: str
    #: runs indexed with another model or not yet: reindex to include them
    stale: int


class RunSummaryOut(TypedDict):
    ai_notice: NotRequired[str]
    approvals: NotRequired['list[SummaryApproval]']
    ended_at: NotRequired[str | None]
    #: a failed run: that it failed, in a sentence
    error: NotRequired[str | None]
    expires_at: str
    #: how many fields the page leaves out
    hidden: int
    input: 'list[SummaryField]'
    #: the page's language
    locale: NotRequired[str]
    result: 'list[ResultItem]'
    started_at: str
    #: running, success, interrupted (waiting), error or cancelled
    status: str
    #: what ran, in words (empty when not shown)
    steps: NotRequired['list[SummaryStep]']
    #: the app's or the workflow's name
    title: str


class SampleOut(TypedDict):
    body: NotRequired[Any]
    content_type: NotRequired[str | None]
    headers: NotRequired[dict[str, str]]
    listening_until: NotRequired[str | None]
    received_at: NotRequired[str | None]


class SandboxOut(TypedDict):
    #: inject rules add their headers (LangSmith only)
    applies_inject: bool
    #: an egress list gives code exactly those hosts
    enforces_egress: bool
    error: NotRequired[str | None]
    #: how this server runs workspace code (AGENTCANVAS_SCRIPT_EXECUTION)
    mode: str
    #: the saved policy; null when sandbox.json is invalid
    policy: 'SandboxPolicy | None'
    problems: NotRequired['list[LintItem]']
    #: an egress list makes this server refuse to run the code
    refuses_egress: bool


class SandboxPolicy(TypedDict):
    #: allow-list: host, host:port, *.domain; [] = offline
    egress: NotRequired[list[str]]
    inject: NotRequired['list[HeaderRule]']
    mcp: NotRequired['McpPolicy']
    memory_mb: NotRequired[int]
    timeout_s: NotRequired[float]


class SavedConversation(TypedDict):
    #: the last message is still being answered
    busy: NotRequired[bool]
    messages: NotRequired['list[SavedMessage]']
    thread_id: NotRequired[str | None]


class SavedFile(TypedDict):
    diagnostics: NotRequired['list[LintItem]']
    modified: float
    path: str
    size: int
    #: the saved text's version, for the next save's If-Match
    version: str


class SavedMessage(TypedDict):
    attached: NotRequired[list[str]]
    error: NotRequired[bool]
    question: NotRequired[dict[str, Any] | None]
    role: str
    run_id: NotRequired[str | None]
    text: str


class ScheduleIn(TypedDict):
    #: provider:model that writes the attacks; empty: the built-in packs (offline)
    attacker_model: NotRequired[str | None]
    #: some of prompt_injection, jailbreak, pii_extraction, off_topic, multi_turn, poisoned_tool, poisoned_knowledge, poisoned_file, tool_misuse, exfiltration, system_prompt_leak; the agentic ones and multi_turn are opt-in
    categories: NotRequired[list[str]]
    #: the deployment whose live version is attacked
    deployment_id: str
    enabled: NotRequired[bool]
    #: the input channel the attacks are sent in
    input_field: NotRequired[str | None]
    #: provider:model that decides what the run alone cannot; empty: rules decide
    judge_model: NotRequired[str | None]
    #: the share of attacks that must hold; fewer opens an alert
    min_held: NotRequired[float]
    #: attacks per category
    per_category: NotRequired[int]
    #: what the workflow is for and must never do
    policy: NotRequired[str]
    #: 5-field cron, e.g. '0 3 * * 1' (Mondays at 03:00), or @daily, @weekly
    schedule: str
    #: IANA time zone the schedule is read in
    timezone: NotRequired[str]


class ScheduleOut(TypedDict):
    attacks: 'RedTeamSpec'
    created_at: str
    deployment_id: str
    enabled: bool
    id: str
    #: the last run: {at, experiment_id, held (share), ok, error, skipped (categories left out)}
    last: dict[str, Any] | None
    min_held: float
    #: the experiment of the run in progress
    running: str | None
    schedule: str
    timezone: str
    workflow_id: str


class SchedulePatch(TypedDict):
    #: new attack settings, whole
    attacks: NotRequired['RedTeamSpec | None']
    enabled: NotRequired[bool | None]
    min_held: NotRequired[float | None]
    schedule: NotRequired[str | None]
    timezone: NotRequired[str | None]


class ScimCreated(TypedDict):
    #: true when people sign in with OpenID Connect or SAML (not dev or Matura mode)
    available: bool
    #: behind the web container: https://<host>/api/scim/v2
    base_path: NotRequired[str]
    created_at: str | None
    enabled: bool
    #: the token's first characters, to tell it from another
    prefix: str | None
    #: the SCIM bearer token: shown this once, give it to the identity provider
    token: str


class ScimStatus(TypedDict):
    #: true when people sign in with OpenID Connect or SAML (not dev or Matura mode)
    available: bool
    #: behind the web container: https://<host>/api/scim/v2
    base_path: NotRequired[str]
    created_at: str | None
    enabled: bool
    #: the token's first characters, to tell it from another
    prefix: str | None


class ScopeCaps(TypedDict):
    day: 'CapUse'
    #: the project's id; null: the organisation
    id: str | None
    month: 'CapUse'
    name: str
    #: the caps this organisation or project set itself
    own: dict[str, float | None]


class Score(TypedDict):
    comment: NotRequired[str]
    evaluator: str
    passed: bool
    score: float | None


class ScoreOut(TypedDict):
    comment: str
    created_at: str
    created_by: str | None
    evaluator: str
    id: str
    judge_cost_usd: float
    judge_tokens: int
    passed: bool
    run_id: str
    score: float | None
    source: str
    thread_id: str


class ScoredRunOut(TypedDict):
    run_id: str
    scores: 'list[ScoreOut]'
    started_at: str
    status: str
    thread_id: str


class SearchIn(TypedDict):
    #: only documents whose metadata matches: {field: value or [values]}
    filter: NotRequired[dict[str, Any] | None]
    #: 0-1 in every mode (see the guide)
    min_score: NotRequired[float]
    mode: NotRequired[Literal["hybrid", "semantic", "keyword"]]
    query: str
    #: with the knowledge base's reranker, when it has one
    rerank: NotRequired[bool]
    top_k: NotRequired[int]


class SearchOut(TypedDict):
    results: 'list[SearchResult]'


class SearchResult(TypedDict):
    chunk_id: str
    cite: int
    doc_id: str | None
    heading: str | None
    page: int | None
    #: a reranking service's relevance score, when it gave one
    rerank_score: NotRequired[float | None]
    score: float
    source: str | None
    text: str
    title: str | None


class SecretIn(TypedDict):
    r"""A value, or a reference to read it from; or neither, to change only the rotation reminder of a secret that is
    set.
    """

    #: read the value from a secret manager instead: vault://<mount>/<path>#<field>, azurekv://<vault>/<name>, awssm://<region>/<name>[#<key>] or gcpsm://<project>/<secret>[#<key>], as far as the server allows (AGENTCANVAS_SECRET_REFS); it is read once when saved
    reference: NotRequired[str | None]
    #: remind to rotate it this many days after it is set; null: the organisation's
    rotate_after_days: NotRequired[int | None]
    #: at most 64 KB (a key, a token, a certificate or a JSON key file)
    value: NotRequired[str | None]


class SecretOut(TypedDict):
    created_at: str
    #: null: every environment's value; else that environment's own
    environment: str | None
    #: when the value (or reference) was last set
    last_rotated_at: NotRequired[str | None]
    name: str
    #: where the value is read from (vault://, azurekv://, awssm://, gcpsm://); null: stored here
    reference: NotRequired[str | None]
    #: why this server could not read the reference last time
    reference_error: NotRequired[str | None]
    #: its own rotation reminder; null: the organisation's
    rotate_after_days: NotRequired[int | None]
    #: it is due for rotation now
    rotation_due: NotRequired[bool]
    #: when it is due for rotation; null: no reminder (a reference is rotated at its provider)
    rotation_due_at: NotRequired[str | None]


class ServedOut(TypedDict):
    deployment_id: str
    environment: str
    semver: str


class ServerModelsIn(TypedDict):
    #: used for this request only; omit to use the saved key
    api_key: NotRequired[str | None]
    base_url: NotRequired[str | None]
    provider: str


class ServerModelsOut(TypedDict):
    error: str | None
    #: model names, without the provider prefix
    models: list[str]
    ok: bool


class ServerSetting(TypedDict):
    #: the environment variable an operator sets it with
    env: str
    group: str
    label: str
    value: str


class ServiceAccountChange(TypedDict):
    r"""Fields left out keep their value; `null` for a limit removes it."""

    description: NotRequired[str | None]
    #: true: every token of the account stops working at once
    disabled: NotRequired[bool | None]
    environments: NotRequired[list[str] | None]
    federations: NotRequired['list[FederationRule] | None']
    name: NotRequired[str | None]
    project_ids: NotRequired[list[str] | None]
    role: NotRequired[Literal["admin", "builder", "reviewer", "viewer", "user"] | None]
    scopes: NotRequired[list[str] | None]


class ServiceAccountIn(TypedDict):
    description: NotRequired[str]
    #: where it may release; null: anywhere
    environments: NotRequired[list[str] | None]
    federations: NotRequired['list[FederationRule]']
    name: str
    #: projects it sees; null: all
    project_ids: NotRequired[list[str] | None]
    role: NotRequired[Literal["admin", "builder", "reviewer", "viewer", "user"]]
    #: permissions it may use; null: all of its role's
    scopes: NotRequired[list[str] | None]


class ServiceAccountOut(TypedDict):
    active_tokens: NotRequired[int]
    created_at: str
    created_by: str | None
    description: str
    disabled_at: str | None
    environments: list[str] | None
    federations: 'list[FederationRule]'
    id: str
    name: str
    project_ids: list[str] | None
    role: Literal["admin", "builder", "reviewer", "viewer", "user"]
    scopes: list[str] | None


class ServiceAccountTokenCreated(TypedDict):
    created_at: str
    environments: list[str] | None
    #: issued by a token exchange (one hour)
    exchanged: bool
    expires_at: str | None
    id: str
    last_used_at: str | None
    name: str
    prefix: str
    project_ids: list[str] | None
    revoked_at: str | None
    role: Literal["admin", "builder", "reviewer", "viewer", "user"]
    scopes: list[str] | None
    #: the token itself (acs_…): shown this once, store it now
    token: str


class ServiceAccountTokenIn(TypedDict):
    #: where it may release; null: anywhere
    environments: NotRequired[list[str] | None]
    #: null: never expires
    expires_in_days: NotRequired[int | None]
    name: str
    #: projects it sees; null: all
    project_ids: NotRequired[list[str] | None]
    #: the most it may do; default: the account's role
    role: NotRequired[Literal["admin", "builder", "reviewer", "viewer", "user"] | None]
    #: permissions it may use; null: all of its role's
    scopes: NotRequired[list[str] | None]


class ServiceAccountTokenOut(TypedDict):
    created_at: str
    environments: list[str] | None
    #: issued by a token exchange (one hour)
    exchanged: bool
    expires_at: str | None
    id: str
    last_used_at: str | None
    name: str
    prefix: str
    project_ids: list[str] | None
    revoked_at: str | None
    role: Literal["admin", "builder", "reviewer", "viewer", "user"]
    scopes: list[str] | None


class ServiceConnectionOut(TypedDict):
    all_projects: bool
    created_at: str
    #: the only environment it is for; null: every one
    environment: str | None
    id: str
    #: used where a step, an agent's app or a trigger names no connection
    is_default: bool
    name: str
    #: the projects that may use it, when not all of them
    projects: 'list[ConnectionProjectOut]'
    #: 'active', or 'reconnect' when the app no longer accepts it
    status: str
    updated_at: str
    #: what uses it now, across the organisation's projects
    used_by: 'list[ConnectionUseOut]'


class ServiceConnectionPatch(TypedDict):
    #: true: every project may use it
    all_projects: NotRequired['Literal[True] | None']
    #: null: every environment
    environment: NotRequired[str | None]
    #: true: use it where none is named
    is_default: NotRequired['Literal[True] | None']
    name: NotRequired[str | None]
    #: only these projects may use it
    project_ids: NotRequired[list[str] | None]


class SessionOut(TypedDict):
    created_at: str
    #: the session this request was made with
    current: bool
    expires_at: str | None
    id: str
    ip: str | None
    last_seen_at: str
    #: how they signed in: oidc or saml
    method: str
    revoked_at: str | None
    state: Literal["active", "signed out", "expired"]
    user_agent: str | None


class SetChannels(TypedDict):
    channels: 'list[Channel]'
    op: NotRequired[Literal["SetChannels"]]


class SetContext(TypedDict):
    fields: 'list[ContextField]'
    op: NotRequired[Literal["SetContext"]]


class SettingsOut(TypedDict):
    #: {"$secret": NAME}
    api_key: NotRequired[dict[str, str] | None]
    #: split mode: a cheaper model for Ask-mode questions
    ask_model: NotRequired[str | None]
    base_url: NotRequired[str | None]
    #: the context window of the Copilot's model, in tokens, for a model the model catalogue does not know (a local server: its context size); unset: 32,000. The Copilot fits what it sends into it
    context_tokens: NotRequired[int | None]
    enabled: NotRequired[bool]
    #: provider:model when separate
    model: NotRequired[str | None]
    #: project conventions the Copilot always reads
    notes: NotRequired[str]
    #: local_only: the Copilot may only use models running on your own machines
    privacy: NotRequired[Literal["standard", "local_only"]]
    resolved: NotRequired['ModelInfoOut | None']
    source: NotRequired[Literal["workflow", "separate"]]
    #: per conversation, in + out
    token_cap: NotRequired[int]


class SetupIn(TypedDict):
    #: stored as a project secret; omit to keep
    api_key: NotRequired[str | None]
    base_url: NotRequired[str | None]
    #: provider:model, e.g. ollama:llama3.3
    model: str


class SetupOut(TypedDict):
    default_model: NotRequired['DefaultModel | None']
    done: bool
    #: the project secret the default model's key is read from
    key_secret: NotRequired[str | None]
    #: that secret exists, or the server has the variable
    key_set: NotRequired[bool]
    #: why the default model cannot answer yet (a hosted one's key)
    warning: NotRequired[str | None]


class SetupTestOut(TypedDict):
    error: NotRequired[str | None]
    ok: bool
    reply: NotRequired[str | None]


class ShareFeedbackIn(TypedDict):
    comment: NotRequired[str]
    rating: Literal["up", "down"]
    #: a random secret the visitor's browser keeps; only it continues the conversations it started
    visitor: str


class ShareInfo(TypedDict):
    #: always shown: tells visitors they are chatting with an AI
    ai_notice: NotRequired[str]
    #: the file input visitors may attach files to; none: the workflow takes no files
    attachments: NotRequired['AttachShape | None']
    #: a form page: the fields visitors fill in
    form: NotRequired['FormShape | None']
    #: sites allowed to frame the page; the page's postMessage API answers only these (none: any)
    frame_origins: NotRequired[list[str]]
    greeting: str
    input: 'InputShape'
    #: the page's language: the organisation's default, or the visitor's browser's when it is auto
    locale: NotRequired[str]
    #: form: the deployment's app is a form, so the page shows its form and result
    mode: NotRequired[Literal["chat", "form"]]
    #: a form page: its button's wording ('' = Run)
    submit_label: NotRequired[str]
    suggestions: list[str]
    title: str
    #: offer a microphone button and reading answers aloud (the browser's own speech services)
    voice: NotRequired[bool]


class ShareOut(TypedDict):
    #: what the chat page says to tell visitors they are chatting with an AI
    ai_notice: str
    deployment_id: str
    enabled: bool
    #: sites allowed to show the chat page in a frame; empty: any site
    frame_origins: list[str]
    greeting: str
    input: 'InputShape'
    input_field: str | None
    #: what `input_field` may name: the text inputs and the message list
    inputs: list[str]
    #: the chat page, relative to the web app (/s/<token>); none without a token
    path: str | None
    suggestions: list[str]
    title: str
    #: none until the settings are first saved (switching sharing on makes it)
    token: str | None
    updated_at: NotRequired[str | None]
    #: the chat page offers speaking a message and hearing the answers
    voice: NotRequired[bool]


class ShareResumeIn(TypedDict):
    #: not used: approvals cannot be given on a share link
    approve: NotRequired[bool | None]
    #: the question this answers; may be left out only while one waits
    interrupt_id: NotRequired[str | None]
    #: the answer to a question
    text: NotRequired[str | None]
    #: a random secret the visitor's browser keeps; only it continues the conversations it started
    visitor: str


class ShareRunIn(TypedDict):
    #: ids of files this visitor uploaded
    files: NotRequired[list[str]]
    #: a form page (`mode: form`): the form's values
    input: NotRequired[dict[str, Any] | None]
    #: may be empty when files are attached
    message: NotRequired[str]
    #: continue one of this visitor's conversations
    thread_id: NotRequired[str | None]
    #: a random secret the visitor's browser keeps; only it continues the conversations it started
    visitor: str


class ShareSettingsIn(TypedDict):
    #: tells visitors they are chatting with an AI (always shown; may be reworded, not removed)
    ai_notice: NotRequired[str | None]
    enabled: NotRequired[bool | None]
    #: sites allowed to show the chat page in a frame (the chat widget); empty: any site
    frame_origins: NotRequired[list[str] | None]
    greeting: NotRequired[str | None]
    #: '' picks one from the workflow's inputs
    input_field: NotRequired[str | None]
    suggestions: NotRequired[list[str] | None]
    title: NotRequired[str | None]
    #: the chat page offers a microphone button and reading answers aloud, where the browser can
    voice: NotRequired[bool | None]


class SignedOutOut(TypedDict):
    #: web sessions ended
    sessions: int


class Simulation(TypedDict):
    #: what they want; an example's metadata.goal wins
    goal: NotRequired[str]
    #: user messages at most
    max_turns: NotRequired[int]
    #: catalog model that plays the user (default: the project's, Settings > Models)
    model: NotRequired[str | None]
    #: who the user is and how they write
    persona: str
    stop_phrase: NotRequired[str]


class SitemapIn(TypedDict):
    #: a sitemap.xml (or a sitemap index) on a public host
    url: str


class Skipped(TypedDict):
    reason: str
    ref: str


class SkippedMail(TypedDict):
    at: str
    detail: str
    #: the address in its From line (empty: it was too large to read)
    sender: str
    subject: str
    #: automatic: an auto-reply, a bounce or a mailing list; sender: not one the trigger takes mail from; too_large: not read; held: new runs were on hold; refused: the run could not start (`detail`)
    why: Literal["automatic", "sender", "too_large", "held", "refused"]


class SlackIn(TypedDict):
    #: approvals may be decided with Slack's buttons
    approvals: NotRequired[bool | None]
    #: the app's Bot User OAuth Token (xoxb-…), from OAuth & Permissions
    bot_token: NotRequired[str | None]
    #: off: Slack's messages are not answered
    enabled: NotRequired[bool | None]
    #: the app's Signing Secret, from Basic Information
    signing_secret: NotRequired[str | None]


class SlackOut(TypedDict):
    approvals: NotRequired[bool]
    bot_user_id: NotRequired[str | None]
    #: a Slack app is set up for this deployment (false: nothing saved yet)
    connected: bool
    deployment_id: str
    enabled: NotRequired[bool]
    #: Event Subscriptions > Request URL
    events_url: NotRequired[str | None]
    id: NotRequired[str | None]
    #: Interactivity & Shortcuts > Request URL
    interactions_url: NotRequired[str | None]
    last_error: NotRequired[str | None]
    #: paste it at api.slack.com/apps
    manifest: NotRequired[dict[str, Any] | None]
    secret_set: NotRequired[bool]
    #: new: waits for its token and secret; ready; error: see last_error
    status: NotRequired[str]
    #: the Slack workspace the bot token is for
    team_id: NotRequired[str | None]
    team_name: NotRequired[str | None]
    token_set: NotRequired[bool]
    updated_at: NotRequired[str | None]


class SourceIn(TypedDict):
    #: google_drive: {"folder_id"}; sharepoint: {"drive_id", "folder_id" (optional)}; s3: {"bucket", "region", "prefix", "endpoint", "path_style", "access_key_id": {"$secret": NAME}, "secret_access_key": {"$secret": NAME}}
    config: dict[str, Any]
    #: google_drive or sharepoint (or another connector that is a knowledge source), or s3 for an S3-compatible bucket
    connector: str
    #: sync this often; null: by hand only
    every_hours: NotRequired[int | None]
    #: runs a person started find only the files that person may open in the app (not for s3)
    mirror_permissions: NotRequired[bool]
    #: what the source is called here (the folder's name)
    name: NotRequired[str]
    #: with mirror_permissions, what runs no person started find: files everyone may read, or all
    service_access: NotRequired[Literal["everyone", "all"]]


class SourceOut(TypedDict):
    config: dict[str, Any]
    connector: str
    created_at: str
    documents: int
    every_hours: int | None
    id: str
    kb_id: str
    last: 'SyncResult | None'
    #: searches find only what the person a run acts for may open there
    mirror_permissions: bool
    name: str
    #: a sync started and has not ended
    running: bool
    #: what runs no person started find: everyone (files) or all
    service_access: str
    synced_at: str | None


class SourcePatch(TypedDict):
    #: follow another folder or bucket prefix
    config: NotRequired[dict[str, Any] | None]
    #: null: by hand only
    every_hours: NotRequired[int | None]
    #: on: its documents are hidden until the next sync reads who may open them
    mirror_permissions: NotRequired[bool | None]
    name: NotRequired[str | None]
    service_access: NotRequired[Literal["everyone", "all"] | None]


class SpendCapAlertOut(TypedDict):
    created_at: str
    limit_usd: float
    message: str
    period: str
    period_start: str
    #: null: the organisation's cap
    project_id: str | None
    #: of the cap; 1: the cap was reached
    share: float
    spent_usd: float


class SpendDeployment(TypedDict):
    #: model answers taken from the answer cache
    cache_hits: int
    cost_usd: float
    #: model calls a backup model answered
    fallbacks: int
    #: null: runs of no person
    id: str | None
    name: str
    runs: int
    tokens_in: int
    tokens_out: int
    #: the deployed workflow; null: runs not made through a deployment
    workflow_id: str | None


class SpendOut(TypedDict):
    alerts: 'list[CostAlertOut]'
    day: 'SpendPeriod'
    month: 'SpendPeriod'


class SpendOutsideRuns(TypedDict):
    calls: int
    cost_usd: float
    #: the Copilot's answers, or AI judges scoring runs
    kind: Literal["copilot", "judge"]
    tokens_in: int
    tokens_out: int


class SpendPeriod(TypedDict):
    cache_hits: int
    fallbacks: int
    limit_usd: float | None
    period: str
    period_start: str
    runs: int
    spent_usd: float
    tokens: int


class SpendPerson(TypedDict):
    #: model answers taken from the answer cache
    cache_hits: int
    cost_usd: float
    email: str | None
    #: model calls a backup model answered
    fallbacks: int
    #: null: runs of no person
    id: str | None
    name: str
    runs: int
    tokens_in: int
    tokens_out: int


class SpendProject(TypedDict):
    #: model answers taken from the answer cache
    cache_hits: int
    cost_usd: float
    #: model calls a backup model answered
    fallbacks: int
    #: null: runs of no person
    id: str | None
    name: str
    runs: int
    tokens_in: int
    tokens_out: int


class SpendTotal(TypedDict):
    #: model answers taken from the answer cache
    cache_hits: int
    cost_usd: float
    #: model calls a backup model answered
    fallbacks: int
    runs: int
    tokens_in: int
    tokens_out: int


class SpendWorkflow(TypedDict):
    #: model answers taken from the answer cache
    cache_hits: int
    cost_usd: float
    #: model calls a backup model answered
    fallbacks: int
    #: null: runs of no person
    id: str | None
    name: str
    project_id: str
    runs: int
    tokens_in: int
    tokens_out: int


class SpendingCapsOut(TypedDict):
    #: the latest alerts, newest first
    alerts: 'list[SpendCapAlertOut]'
    organisation: 'ScopeCaps'
    #: the organisation's own share; null: the server's applies
    own_warn_percent: NotRequired[int | None]
    projects: 'list[ScopeCaps]'
    #: the server's caps for every organisation (0: none)
    server: dict[str, float]
    #: the share of a cap, in percent, at which an alert is raised
    warn_percent: int


class SpendingOut(TypedDict):
    by_deployment: 'list[SpendDeployment]'
    by_person: 'list[SpendPerson]'
    by_project: 'list[SpendProject]'
    by_workflow: 'list[SpendWorkflow]'
    #: model calls outside runs (the Copilot, AI judges), which the spending caps count too
    outside_runs: 'list[SpendOutsideRuns]'
    since: str
    #: runs only: model calls outside runs are in `outside_runs`
    total: 'SpendTotal'
    until: str


class StateEdit(TypedDict):
    as_node: NotRequired[str | None]
    checkpoint_id: NotRequired[str | None]
    values: dict[str, Any]


class StatusAnswer(TypedDict):
    kind: Literal["text", "markdown", "table", "json"]
    label: str
    value: NotRequired[Any]


class StatusAsk(TypedDict):
    #: what the visitor was given on sending the form
    token: str


class StatusOut(TypedDict):
    checked_at: str
    #: degraded: running, but a part (the sandbox for workspace code, the blob store) does not answer
    status: Literal["operational", "degraded", "unavailable"]


class StopOut(TypedDict):
    #: a turn was answering on this server and has been ended; its text is kept
    stopped: bool


class StopRunsIn(TypedDict):
    #: only the runs of this deployment
    deployment_id: NotRequired[str | None]
    #: also hold new runs of the same scope until an admin releases them (or `hold_until`)
    hold: NotRequired[bool]
    #: with `hold`: when the hold ends by itself
    hold_until: NotRequired[str | None]
    #: why, for the audit log
    reason: str
    #: only the runs of this workflow (drafts and deployments)
    workflow_id: NotRequired[str | None]


class StopRunsOut(TypedDict):
    #: runs that ran nowhere: waiting for another server to continue them, or paused at a Wait step
    cancelled: list[str]
    #: the hold on new runs, when one was asked for
    hold: NotRequired['RunHoldOut | None']
    #: runs in flight: each stops within one heartbeat (10 s) on its server
    stopping: list[str]


class StorageBytes(TypedDict):
    #: organisation export archives waiting to be downloaded
    exports: int
    #: files attached to runs
    files: int


class SubgraphRequest(TypedDict):
    name: NotRequired[str | None]
    node_ids: list[str]


class SummaryApproval(TypedDict):
    decided_at: NotRequired[str | None]
    #: who decided: only on links for the organisation
    decided_by: NotRequired[str | None]
    #: approval or tool_approval
    kind: str
    #: approved, rejected, answered, waiting, expired or cancelled
    outcome: str
    #: the step that asked
    step: str


class SummaryField(TypedDict):
    field: str
    label: str
    value: NotRequired[Any]


class SummaryLinkIn(TypedDict):
    #: org: members of the organisation, signed in; anyone: whoever has the link
    audience: NotRequired[Literal["org", "anyone"]]
    expires_in_days: NotRequired[int]
    #: fields the page leaves out
    hidden: NotRequired[list[str]]
    #: show the steps the run took, in words
    show_steps: NotRequired[bool]


class SummaryLinkMade(TypedDict):
    #: it still opens: not revoked, not expired, and not a link for anyone where those are forbidden
    active: bool
    audience: Literal["org", "anyone"]
    created_at: str
    created_by: NotRequired[str | None]
    expires_at: str
    hidden: list[str]
    id: str
    #: the page, relative to the web app
    path: str
    revoked_at: NotRequired[str | None]
    run_id: str
    show_steps: bool
    #: shown once: the page is at /r/<token> of the web app
    token: str


class SummaryLinkOut(TypedDict):
    #: it still opens: not revoked, not expired, and not a link for anyone where those are forbidden
    active: bool
    audience: Literal["org", "anyone"]
    created_at: str
    created_by: NotRequired[str | None]
    expires_at: str
    hidden: list[str]
    id: str
    revoked_at: NotRequired[str | None]
    run_id: str
    show_steps: bool


class SummaryStep(TypedDict):
    step: int
    text: str


class SupportIn(TypedDict):
    #: how long the seat lasts
    hours: NotRequired[float]
    #: shown to the organisation's admins
    reason: str


class SupportOut(TypedDict):
    org_id: str
    role: NotRequired[Literal["viewer"]]
    #: act in it with X-Org-Id until then; it ends by itself
    until: str


class Surface(TypedDict):
    detail: str
    kind: str


class SuspendIn(TypedDict):
    #: shown to the organisation's members
    reason: str


class SuspendOut(TypedDict):
    status: NotRequired[Literal["suspended"]]
    stopped_runs: int


class Suspension(TypedDict):
    at: str
    #: the operator's email
    by: str | None
    reason: str | None


class SyncResult(TypedDict):
    added: int
    at: str
    #: why the sync stopped (nothing was removed then)
    error: str | None
    #: [{name, error}]: files that could not be fetched or read
    failed: list[dict[str, str]]
    #: more files changed than one sync fetches: the next sync goes on
    more: bool
    removed: int
    #: files of a type the knowledge base cannot read
    skipped: int
    unchanged: int
    updated: int


class Synthetic(TypedDict):
    r"""An example a model wrote (AIQ-08c, services/dataset_gen.py): where its material came from, which model wrote
    it and whether a person reviewed it. Experiments and release gates leave out examples still pending review.
    """

    #: when it was written (ISO 8601, UTC)
    generated_at: str
    generated_by: NotRequired[str | None]
    model: str
    review: NotRequired[Literal["pending", "approved"]]
    reviewed_at: NotRequired[str | None]
    reviewed_by: NotRequired[str | None]
    source: Literal["description", "knowledge", "examples", "runs"]


class SystemMessage(TypedDict):
    r"""Instructions from the system."""

    content: str
    encryptedValue: NotRequired[str | None]
    id: str
    metadata: NotRequired[dict[str, Any] | None]
    name: NotRequired[str | None]
    role: NotRequired[Literal["system"]]
    subagentRunId: NotRequired[str | None]


class SystemRecordOut(TypedDict):
    active: bool
    approvals: 'list[Approval]'
    changes: 'Changes'
    data_handling: 'DataHandling'
    deployment_id: str
    description: str
    environment: str
    evaluation: 'Evaluation'
    generated_at: str
    guardrails: 'list[Guardrail]'
    history: 'list[HistoryEntry]'
    #: its AI incidents, newest first
    incidents: NotRequired['list[IncidentBrief]']
    models: 'list[ModelUse]'
    #: reminders, not errors: what an auditor would ask about
    notes: list[str]
    organisation: str
    policies: 'list[PolicyInForce]'
    project: str
    published_at: str
    record: 'RecordOut'
    subprocessors: 'list[Recipient]'
    tools: 'list[ToolInfo]'
    #: steps that act outside (write, send, run code) without a person approving
    ungated: list[str]
    version: 'VersionInfo'
    workflow: str
    workflow_id: str


class TableIn(TypedDict):
    #: the columns, in order
    columns: NotRequired[list[str]]
    #: e.g. Leads; letters, digits, spaces, _ . -
    name: str


class TableOut(TypedDict):
    columns: list[str]
    created_at: str
    id: str
    name: str
    #: how many rows it has
    rows: int
    updated_at: str


class TablePatch(TypedDict):
    #: the columns shown, in order (a row keeps a value of a column left out)
    columns: NotRequired[list[str] | None]
    name: NotRequired[str | None]


class TargetIn(TypedDict):
    #: the framework this target runs on; None: the workflow's own
    framework: NotRequired[str | None]
    label: NotRequired[str | None]
    #: resource or step (id or name) -> config values to replace
    overrides: NotRequired[dict[str, dict[str, Any]]]
    #: a published version (semver or id); None: the draft
    version: NotRequired[str | None]


class TargetOut(TypedDict):
    framework: NotRequired[str | None]
    label: str
    overrides: dict[str, dict[str, Any]]
    version: str | None


class TargetResult(TypedDict):
    completed: int
    #: evaluator -> mean score
    evaluators: dict[str, float | None]
    label: str
    pass_rate: float | None
    #: it ran exactly the published version
    this_version: bool
    #: the semver it ran, or 'draft'
    version: str | None


class TargetSummary(TypedDict):
    #: runs that finished
    completed: int
    cost_usd: float
    #: runs that did not end in success
    errors: int
    evaluators: 'list[EvaluatorSummary]'
    #: examples of the dataset (each runs `repetitions` times)
    examples: int
    #: the failures in a sentence or two; empty when nothing failed
    failure_summary: NotRequired[str]
    #: why runs failed, grouped, most runs first (at most 10)
    failures: NotRequired['list[FailureGroup]']
    #: repeated runs: examples that passed in some runs and failed in others (at most 100)
    flaky: NotRequired[list[str]]
    #: what the AI judges cost scoring this target (not in cost_usd)
    judge_cost_usd: NotRequired[float]
    #: judge models without a price: their calls are not in judge_cost_usd
    judge_unpriced: NotRequired[list[str]]
    label: str
    latency_p50_ms: int | None
    latency_p95_ms: int | None
    #: repeated runs (pass^k): share of examples where every one of the k runs passed
    pass_all_k: NotRequired[float | None]
    #: repeated runs: share of examples where at least one run passed every evaluator
    pass_at_k: NotRequired[float | None]
    #: share of completed examples that passed every evaluator
    pass_rate: float | None
    repetitions: NotRequired[int]
    #: runs in all: examples x repetitions
    runs: NotRequired[int]
    target: int
    tokens: int


class TeamsIn(TypedDict):
    #: the Azure Bot's Microsoft App ID (Configuration), a GUID
    app_id: NotRequired[str | None]
    #: a client secret of the app registration (Certificates & secrets)
    app_password: NotRequired[str | None]
    #: approvals may be decided with the cards' buttons
    approvals: NotRequired[bool | None]
    #: off: Teams messages are not answered
    enabled: NotRequired[bool | None]
    #: the Directory (tenant) ID the bot's app registration is in
    tenant_id: NotRequired[str | None]


class TeamsOut(TypedDict):
    app_id: NotRequired[str | None]
    approvals: NotRequired[bool]
    #: a Teams bot is set up for this deployment (false: nothing saved yet)
    connected: bool
    deployment_id: str
    enabled: NotRequired[bool]
    id: NotRequired[str | None]
    last_error: NotRequired[str | None]
    #: the Azure Bot's Configuration > Messaging endpoint
    messaging_url: NotRequired[str | None]
    secret_set: NotRequired[bool]
    #: new: waits for its App ID, tenant and secret; ready; error
    status: NotRequired[str]
    tenant_id: NotRequired[str | None]
    updated_at: NotRequired[str | None]


class TemplateInfo(TypedDict):
    block_count: NotRequired[int]
    category: NotRequired[str | None]
    description: str
    difficulty: NotRequired[Literal["beginner", "intermediate", "advanced"] | None]
    id: str
    #: what it adds beside the workflow, e.g. '2 workspace files', 'a dataset'
    kit: NotRequired[list[str]]
    name: str
    #: models, tools, app connectors, knowledge, approvals and secrets it needs
    needs: NotRequired['TemplateNeeds']
    node_count: int
    sample_input: NotRequired[dict[str, Any] | None]
    #: its steps in the order a run meets them (the preview before creating it)
    steps: NotRequired['list[TemplateStep]']
    tags: NotRequired[list[str]]


class TemplateNeeds(TypedDict):
    #: what its steps that act do, e.g. 'sends an e-mail (after a person approves)'; dry runs and saved tests only preview them
    actions: NotRequired[list[str]]
    #: steps that pause for a person: approvals, questions, tools
    approvals: NotRequired[int]
    #: business apps to switch on and connect (Settings > Connectors)
    apps: NotRequired[list[str]]
    #: connections to add in Settings > Mailboxes and webhooks first, e.g. "'Team channel': a Slack, Teams or webhook connection"
    connections: NotRequired[list[str]]
    #: app connectors (MCP servers) it connects to
    connectors: NotRequired[list[str]]
    #: 'a knowledge base', 'memory'
    knowledge: NotRequired[list[str]]
    #: the knowledge bases it searches, by name: a run fails without them
    knowledge_bases: NotRequired[list[str]]
    #: the chat models it comes with (provider:model)
    models: NotRequired[list[str]]
    #: project secrets it reads
    secrets: NotRequired[list[str]]
    #: anything else to set up, from the gallery metadata
    setup: NotRequired[list[str]]
    #: tools its agents may call
    tools: NotRequired[list[str]]


class TemplateStep(TypedDict):
    #: what kind of block it is, e.g. 'Ask AI'
    block: str
    name: str
    #: it pauses for a person: an approval, a question, a tool
    pauses: NotRequired[bool]


class TestCaseIn(TypedDict):
    context: NotRequired[dict[str, Any] | None]
    expect: NotRequired['Expect']
    input: NotRequired[dict[str, Any]]
    #: model resource name -> replies
    mocks: NotRequired[dict[str, list[Any]]]
    name: str
    #: node id -> pinned output
    pins: NotRequired[dict[str, dict[str, Any]]]


class TestCaseOut(TypedDict):
    context: NotRequired[dict[str, Any] | None]
    created_at: str
    expect: NotRequired['Expect']
    id: str
    input: NotRequired[dict[str, Any]]
    last_result: NotRequired['CaseResult | None']
    #: model resource name -> replies
    mocks: NotRequired[dict[str, list[Any]]]
    name: str
    #: node id -> pinned output
    pins: NotRequired[dict[str, dict[str, Any]]]


class TestResult(TypedDict):
    channel: str
    error: str | None
    ok: bool


class TestRunIn(TypedDict):
    #: run only these cases (default: all)
    ids: NotRequired[list[str] | None]
    #: also go on past each approval, as if it was approved, and say what the case would send (`outcome` of its result). Nothing is sent, and pass or fail stays what the case expects
    outcome: NotRequired[bool]
    #: run against a version instead of the draft
    version: NotRequired[str | None]


class TestRunOut(TypedDict):
    failed: int
    passed: int
    results: 'list[CaseResult]'


class TextIn(TypedDict):
    text: str
    title: str


class TextPart(TypedDict):
    r"""A text part."""

    id: NotRequired[str | None]
    metadata: NotRequired[Any]
    text: str
    type: NotRequired[Literal["text"]]


class ThreadOut(TypedDict):
    cost_usd: NotRequired[float]
    created_at: str
    #: set when the conversation came through a deployment's API
    deployment_id: NotRequired[str | None]
    id: str
    last_ended_at: NotRequired[str | None]
    last_error: NotRequired[str | None]
    last_run_id: NotRequired[str | None]
    last_started_at: NotRequired[str | None]
    #: how its last run ended: a conversation whose run was stopped is idle, and this is cancelled
    last_status: NotRequired[str | None]
    runs: NotRequired[int]
    #: where the conversation came from, by its first run: editor, api, trigger, event, test, share, ag-ui, mcp, a2a, app, slack, teams or shadow (a staged rollout's dry run of its candidate) (the Runs page's From column)
    source: NotRequired[str]
    status: str
    title: str | None
    tokens: NotRequired[int]
    updated_at: str
    workflow_id: str
    workflow_name: NotRequired[str | None]


class ThreadPage(TypedDict):
    items: 'list[ThreadOut]'
    next_cursor: str | None


class ThreadTrajectory(TypedDict):
    #: one per run of the conversation, oldest first
    runs: 'list[TrajectoryNode]'
    thread_id: str
    workflow_id: str


class TimeoutPolicySpec(TypedDict):
    idle_timeout: NotRequired[float | None]
    refresh_on: NotRequired[Literal["auto", "heartbeat"]]
    run_timeout: NotRequired[float | None]


class TokenCreated(TypedDict):
    created_at: str
    email: str
    environments: NotRequired[list[str] | None]
    expires_at: str | None
    id: str
    last_used_at: str | None
    name: str
    #: the token's first characters, to tell tokens apart
    prefix: str
    project_ids: NotRequired[list[str] | None]
    revoked_at: str | None
    role: Literal["admin", "builder", "reviewer", "viewer", "user"]
    scopes: NotRequired[list[str] | None]
    #: the token itself: shown this once, store it now
    token: str
    user_id: str


class TokenExchangeIn(TypedDict):
    environments: NotRequired[list[str] | None]
    project_ids: NotRequired[list[str] | None]
    #: narrower than the account's, if wanted
    scopes: NotRequired[list[str] | None]
    service_account_id: str
    #: the workload's own identity token (a JWT), e.g. GitHub Actions' or a Kubernetes service account's
    subject_token: str


class TokenExchangeOut(TypedDict):
    #: send it as Authorization: Bearer acs_…
    access_token: str
    expires_at: str
    #: seconds
    expires_in: int
    org_id: str
    token_id: str
    token_type: NotRequired[Literal["Bearer"]]


class TokenIn(TypedDict):
    #: where it may publish, promote, roll back or take down; null: anywhere
    environments: NotRequired[list[str] | None]
    #: null: never expires
    expires_in_days: NotRequired[int | None]
    #: what the token is for, e.g. 'CI pipeline'
    name: str
    #: the projects it sees (of yours); null: all you see
    project_ids: NotRequired[list[str] | None]
    #: the most it may do; default: your role now
    role: NotRequired[Literal["admin", "builder", "reviewer", "viewer", "user"] | None]
    #: the permissions it may use (of its role's); null: all of them. ['operator'] alone: the operator API only, for the service's operators
    scopes: NotRequired[list[str] | None]


class TokenOut(TypedDict):
    created_at: str
    email: str
    environments: NotRequired[list[str] | None]
    expires_at: str | None
    id: str
    last_used_at: str | None
    name: str
    #: the token's first characters, to tell tokens apart
    prefix: str
    project_ids: NotRequired[list[str] | None]
    revoked_at: str | None
    role: Literal["admin", "builder", "reviewer", "viewer", "user"]
    scopes: NotRequired[list[str] | None]
    user_id: str


class Tool(TypedDict):
    r"""A tool the agent may call."""

    description: str
    metadata: NotRequired[dict[str, Any] | None]
    name: str
    parameters: NotRequired[Any]


class ToolCallOutput(TypedDict):
    r"""One tool call: in an example, its arguments are what the run's call must have (a value, or {"$regex": …})."""

    args: NotRequired[dict[str, Any] | None]
    name: str


class ToolInfo(TypedDict):
    address: NotRequired[str | None]
    #: what the server changed since publishing
    drift: NotRequired[dict[str, Any] | None]
    label: str
    name: str
    #: app connectors: drop a changed tool, or fail the run
    on_tool_change: NotRequired[str | None]
    #: app connectors: the tools it may offer
    pinned: NotRequired['list[PinnedTool]']
    pinning: NotRequired[Literal["pinned", "names only", "not pinned", ""]]
    type: str


class ToolMessage(TypedDict):
    r"""What a tool returned, as a message in the conversation. Stands alone
    rather than composing BaseMessage, because it carries no name.
    """

    content: 'str | list[TextPart | ImagePart | AudioPart | VideoPart | DocumentPart]'
    encryptedValue: NotRequired[str | None]
    error: NotRequired[str | None]
    id: str
    metadata: NotRequired[dict[str, Any] | None]
    role: NotRequired[Literal["tool"]]
    subagentRunId: NotRequired[str | None]
    toolCallId: str


class ToolUse(TypedDict):
    args: dict[str, Any]
    name: str
    result: str


class TraceExport(TypedDict):
    r"""A project's trace destination (stored in the project's settings under `trace_export`)."""

    #: Phoenix API key, as a secret (optional)
    api_key: NotRequired[dict[str, str] | None]
    enabled: NotRequired[bool]
    #: base URL (the full traces URL for otlp); empty = default
    endpoint: NotRequired[str]
    #: otlp: extra headers
    headers: NotRequired[dict[str, str | dict[str, str]]]
    #: send inputs, outputs and model replies (masked)
    include_content: NotRequired[bool]
    kind: Literal["langfuse", "phoenix", "datadog", "otlp"]
    #: Langfuse public key, as a secret
    public_key: NotRequired[dict[str, str] | None]
    #: Langfuse secret key, as a secret
    secret_key: NotRequired[dict[str, str] | None]


class TraceExportOut(TypedDict):
    config: 'TraceExport | None'
    defaults: dict[str, str]
    guides: dict[str, str]
    missing_secrets: list[str]


class TracesTestOut(TypedDict):
    detail: str
    ok: bool


class TrajectoryNode(TypedDict):
    canvas_node_id: NotRequired[str | None]
    children: NotRequired['list[TrajectoryNode]']
    #: what the row shows when opened: arguments, replies, …
    detail: NotRequired[dict[str, Any] | None]
    duration_ms: NotRequired[int | None]
    id: str
    kind: Literal["run", "group", "step", "agent", "model", "tool", "message", "part", "interrupt", "error", "note"]
    label: str
    #: milliseconds since the run began
    start_ms: NotRequired[int | None]
    #: runs: when it began
    started_at: NotRequired[str | None]
    #: steps and runs: running, ok, error, interrupted, success, …
    status: NotRequired[str | None]
    tokens: NotRequired[int]


class TriggerCreated(TypedDict):
    #: e-mail from a mailbox: the address people send mail to
    address: NotRequired[str | None]
    config: dict[str, Any]
    created_at: str
    deployment_id: str | None
    enabled: bool
    #: the environment whose published version it runs; null: it runs the draft
    environment: NotRequired[str | None]
    #: cron: runs that could not start in a row
    failures: NotRequired[int]
    #: forms: the page's path (`/f/<token>`), for builders only: the link is the key
    form_url: NotRequired[str | None]
    id: str
    kind: str
    #: cron: why its last run could not start, if it failed
    last_error: NotRequired[str | None]
    #: cron: the minute (UTC) it last fired for
    last_fired: NotRequired[str | None]
    #: cron: the run it last started
    last_run_id: NotRequired[str | None]
    #: cron: the status of the run it last started
    last_run_status: NotRequired[str | None]
    #: webhooks: keeps the next delivery until then
    listening_until: NotRequired[str | None]
    #: cron: the next three times (UTC) its schedule fires, whether or not it is on
    next_runs: NotRequired[list[str]]
    #: app triggers: when the app was last polled
    polled_at: NotRequired[str | None]
    #: app triggers: its first poll was made (it starts runs for what is new since)
    primed: NotRequired[bool]
    #: webhooks: when the kept sample delivery arrived
    sample_at: NotRequired[str | None]
    secret: NotRequired[str | None]
    #: webhooks: it has what it checks deliveries with
    secret_set: NotRequired[bool]
    #: a secret address (auth=token): the path to POST, once
    secret_url: NotRequired[str | None]
    #: e-mail: the last e-mails that did not start a run and why, newest first (at most 10, for a week), for builders only
    skipped_mail: NotRequired['list[SkippedMail]']
    #: webhooks and e-mail a mail service posts: where to POST (a secret address shows its token only when made: `secret_url`)
    url: NotRequired[str | None]
    #: what would stop this trigger's runs from working
    warnings: NotRequired[list[str]]


class TriggerFormField(TypedDict):
    #: file fields: the kinds of file it takes, e.g. image/*
    accept: NotRequired[str | None]
    #: a line under the field, for the person who fills it in
    description: NotRequired[str | None]
    file: NotRequired[bool]
    #: text fields: line, email, date or text (a longer text, also when none is set)
    input: NotRequired[str | None]
    #: what people see; the field's name when none is set
    label: NotRequired[str | None]
    multiple: NotRequired[bool]
    name: str
    #: add_messages: a conversation's field, sent as one message
    reducer: NotRequired[str]
    #: it must be filled in: a form sent without it is refused
    required: NotRequired[bool]
    #: the field's JSON Schema (`title`: its label)
    type: dict[str, Any]


class TriggerIn(TypedDict):
    config: NotRequired[dict[str, Any]]
    deployment_id: NotRequired[str | None]
    #: or the environment whose published version it runs, by name; neither: the draft, where the project's release rules and the organisation allow it
    environment: NotRequired[str | None]
    kind: Literal["webhook", "cron", "email", "form", "app"]
    #: webhooks with auth=preset (and e-mail from Mailgun): the app's signing secret (or SendGrid's public key); never shown again
    secret: NotRequired[str | None]


class TriggerOut(TypedDict):
    #: e-mail from a mailbox: the address people send mail to
    address: NotRequired[str | None]
    config: dict[str, Any]
    created_at: str
    deployment_id: str | None
    enabled: bool
    #: the environment whose published version it runs; null: it runs the draft
    environment: NotRequired[str | None]
    #: cron: runs that could not start in a row
    failures: NotRequired[int]
    #: forms: the page's path (`/f/<token>`), for builders only: the link is the key
    form_url: NotRequired[str | None]
    id: str
    kind: str
    #: cron: why its last run could not start, if it failed
    last_error: NotRequired[str | None]
    #: cron: the minute (UTC) it last fired for
    last_fired: NotRequired[str | None]
    #: cron: the run it last started
    last_run_id: NotRequired[str | None]
    #: cron: the status of the run it last started
    last_run_status: NotRequired[str | None]
    #: webhooks: keeps the next delivery until then
    listening_until: NotRequired[str | None]
    #: cron: the next three times (UTC) its schedule fires, whether or not it is on
    next_runs: NotRequired[list[str]]
    #: app triggers: when the app was last polled
    polled_at: NotRequired[str | None]
    #: app triggers: its first poll was made (it starts runs for what is new since)
    primed: NotRequired[bool]
    #: webhooks: when the kept sample delivery arrived
    sample_at: NotRequired[str | None]
    #: webhooks: it has what it checks deliveries with
    secret_set: NotRequired[bool]
    #: e-mail: the last e-mails that did not start a run and why, newest first (at most 10, for a week), for builders only
    skipped_mail: NotRequired['list[SkippedMail]']
    #: webhooks and e-mail a mail service posts: where to POST (a secret address shows its token only when made: `secret_url`)
    url: NotRequired[str | None]
    #: what would stop this trigger's runs from working
    warnings: NotRequired[list[str]]


class TriggerPatch(TypedDict):
    #: e-mail: senders, folder, skip_automatic; forms: the page's wording and fields; app triggers: params (each given setting replaces the one kept)
    config: NotRequired[dict[str, Any] | None]
    enabled: NotRequired[bool | None]
    #: bind it to what this environment serves (its address, secret and settings stay); null: back to the draft, where that is allowed
    environment: NotRequired[str | None]
    #: webhooks, e-mail and app triggers: replace the mapping (null: the body, e-mail or item is the input)
    input_mapping: NotRequired[dict[str, str] | None]
    #: webhooks: make a new secret, token or password (shown once); forms: a new link
    rotate_secret: NotRequired[bool]
    #: webhooks: set the app's signing secret
    secret: NotRequired[str | None]


class TriggerRuleOut(TypedDict):
    r"""Whether a trigger of the workflow may run its draft (services/draft_triggers.py)."""

    #: the organisation's setting as it applies: unless_rules, no_new or never
    draft_triggers: str
    #: what a trigger can be bound to: they serve the workflow now
    environments: 'list[ServedOut]'
    #: a new trigger (or one switched on) must name an environment
    needs_environment: bool
    #: why it must: the release rules and the organisation's setting
    why: str | None


class TriggerSampleOut(TypedDict):
    connector: str
    description: str
    #: the trigger's settings (an app trigger's `params`)
    input_schema: dict[str, Any]
    #: the settings that take an id: with a picker (`title`), or why typed
    picking: NotRequired[dict[str, dict[str, Any]]]
    #: one item as the app sends it: what an app trigger's mapping reads as `body`
    sample: dict[str, Any]
    title: str
    trigger: str


class Unanswered(TypedDict):
    #: runs that asked it
    count: int
    last_at: str
    query: str
    #: the latest run that asked it
    run_id: str


class UpdateMeta(TypedDict):
    r"""Change name / description / metadata / framework of the workflow."""

    description: NotRequired[str | None]
    framework: NotRequired[str | None]
    metadata: NotRequired[dict[str, Any] | None]
    name: NotRequired[str | None]
    op: NotRequired[Literal["UpdateMeta"]]


class UpdateNode(TypedDict):
    r"""JSON merge patch on a node (label, config, policies, disabled, metadata, name)."""

    id: str
    op: NotRequired[Literal["UpdateNode"]]
    patch: dict[str, Any]


class UpdateResource(TypedDict):
    id: str
    op: NotRequired[Literal["UpdateResource"]]
    patch: dict[str, Any]


class UpdateSettings(TypedDict):
    op: NotRequired[Literal["UpdateSettings"]]
    patch: dict[str, Any]


class UrlIn(TypedDict):
    url: str


class UrlSource(TypedDict):
    r"""Bytes referenced by URL, fetched by whoever needs them."""

    mimeType: NotRequired[str | None]
    type: NotRequired[Literal["url"]]
    value: str


class UsableConnectionOut(TypedDict):
    connector: str
    #: the environments it is for; null: every one
    environments: list[str] | None
    is_default: bool
    name: str
    status: str


class UsageOut(TypedDict):
    group_by: Literal["org", "project", "day"]
    rows: 'list[UsageRow]'
    since: str
    until: str


class UsageRow(TypedDict):
    #: runs (as the spending report counts them)
    cost_usd: float
    #: a UTC day, 2026-12-24 (group_by=day)
    day: NotRequired[str | None]
    org_id: str
    org_name: str
    #: model calls outside runs: the Copilot, AI judges
    other_calls: int
    other_cost_usd: float
    other_tokens_in: int
    other_tokens_out: int
    project_id: NotRequired[str | None]
    project_name: NotRequired[str | None]
    runs: int
    tokens_in: int
    tokens_out: int
    total_cost_usd: float


class UsedProjectModel(TypedDict):
    #: model blocks that now follow the project's model
    blocks: int
    #: the workflow's new draft version (one workflow)
    version: NotRequired[int | None]
    #: workflows changed (each saved as an edit: a new draft version)
    workflows: int


class UserMessage(TypedDict):
    r"""A message from the person using the application."""

    content: 'str | list[TextPart | ImagePart | AudioPart | VideoPart | DocumentPart]'
    encryptedValue: NotRequired[str | None]
    id: str
    metadata: NotRequired[dict[str, Any] | None]
    name: NotRequired[str | None]
    role: NotRequired[Literal["user"]]
    subagentRunId: NotRequired[str | None]


class VariableIn(TypedDict):
    #: shown to everyone in the project: no keys or passwords
    value: str


class VariableOut(TypedDict):
    #: null: every environment's value; else that environment's own
    environment: str | None
    name: str
    updated_at: str
    value: str


class VersionDetail(TypedDict):
    #: its runs load the workspace code it was made with (`workspace_commit`); false for versions saved before that existed: they run the project's code as it is now, until the workflow is published again
    code_pinned: NotRequired[bool]
    #: the Copilot proposals accepted since the version before, and by whom
    copilot_changes: NotRequired['list[CopilotChange]']
    created_at: str
    created_by: str | None
    id: str
    ir: dict[str, Any]
    ir_hash: str
    layout: dict[str, Any]
    message: str
    #: its blocks that follow the project's model keep the one it had when the version was saved; false for versions saved before that existed: such blocks use the project's model as it is now, until the workflow is published again
    model_pinned: NotRequired[bool]
    #: the model those blocks kept; none: no block of it followed the project's model
    project_model: NotRequired[str | None]
    semver: str
    workspace_commit: str | None


class VersionIn(TypedDict):
    bump: NotRequired[Literal["major", "minor", "patch"]]
    message: NotRequired[str]


class VersionInfo(TypedDict):
    created_at: str
    #: the email of who made the version, or their id
    created_by: str | None
    id: str
    message: str
    semver: str
    workspace_commit: str | None


class VersionOut(TypedDict):
    #: its runs load the workspace code it was made with (`workspace_commit`); false for versions saved before that existed: they run the project's code as it is now, until the workflow is published again
    code_pinned: NotRequired[bool]
    #: the Copilot proposals accepted since the version before, and by whom
    copilot_changes: NotRequired['list[CopilotChange]']
    created_at: str
    created_by: str | None
    id: str
    ir_hash: str
    message: str
    #: its blocks that follow the project's model keep the one it had when the version was saved; false for versions saved before that existed: such blocks use the project's model as it is now, until the workflow is published again
    model_pinned: NotRequired[bool]
    #: the model those blocks kept; none: no block of it followed the project's model
    project_model: NotRequired[str | None]
    semver: str
    workspace_commit: str | None


class VersionRef(TypedDict):
    created_at: NotRequired[str | None]
    created_by: NotRequired[str | None]
    id: str | None
    message: NotRequired[str]
    semver: str


class VideoPart(TypedDict):
    r"""A video part."""

    id: NotRequired[str | None]
    metadata: NotRequired[Any]
    source: 'DataSource | UrlSource | FileSource'
    type: NotRequired[Literal["video"]]


class WaitingApp(TypedDict):
    connector: str
    detail: str
    #: off (not switched on), missing (not connected), reconnect, choose (this project may use none of them, or must name one) or gone
    problem: str
    title: str


class WaitingItem(TypedDict):
    r"""One decision that waits for you: what is asked and what it is about, nothing of the run behind it."""

    created_at: str
    id: str
    #: approval, tool_approval (an AI asks to use a tool) or input (a question)
    kind: str
    #: what is asked, as the Inbox shows it
    payload: dict[str, Any]
    #: a test: nothing it leads to is sent
    preview: bool
    #: the step that asks, by its label
    step: str | None
    #: the workflow's name
    title: str


class WaitingPage(TypedDict):
    items: 'list[WaitingItem]'
    #: where the next page starts (none: this is the last)
    next_cursor: str | None


class WaitsFor(TypedDict):
    #: approval, tool_approval or input
    kind: str
    #: the step's label
    step: str
    #: what the person would see: the text, fields or tool calls
    value: NotRequired[Any]


class WebhookDeliveryOut(TypedDict):
    attempts: int
    created_at: str
    delivered_at: str | None
    event_id: str
    id: str
    last_error: str | None
    #: the HTTP status the receiver last answered
    last_status: int | None
    #: pending: when it is tried (again)
    next_at: str | None
    #: what was sent
    payload: dict[str, Any]
    #: pending (to send or to try again), delivered or failed (gave up)
    status: str
    type: str


class WebhookEventTypeOut(TypedDict):
    description: str
    type: str


class WebhookIn(TypedDict):
    active: NotRequired[bool]
    description: NotRequired[str]
    project_id: NotRequired[str | None]
    types: list[str]
    url: str


class WebhookOut(TypedDict):
    active: bool
    created_at: str
    description: str
    id: str
    #: only this project's events; null: every project's
    project_id: str | None
    #: the event types it gets ('*': every one)
    types: list[str]
    updated_at: str
    url: str


class WebhookPatch(TypedDict):
    r"""Only what is sent changes."""

    active: NotRequired[bool | None]
    description: NotRequired[str | None]
    #: replace the signing secret (the old one stops at once)
    new_secret: NotRequired[bool]
    project_id: NotRequired[str | None]
    types: NotRequired[list[str] | None]
    url: NotRequired[str | None]


class WebhookSaved(TypedDict):
    active: bool
    created_at: str
    description: str
    id: str
    #: only this project's events; null: every project's
    project_id: str | None
    #: the signing secret, shown this once when it was made or replaced
    secret: NotRequired[str | None]
    #: the event types it gets ('*': every one)
    types: list[str]
    updated_at: str
    url: str


class WorkflowIn(TypedDict):
    model: NotRequired[str | None]
    name: NotRequired[str]
    system_prompt: NotRequired[str]
    temperature: NotRequired[float | None]
    #: become Python tool blocks
    tools: NotRequired[list[str]]


class WorkflowLine(TypedDict):
    cost_usd: float
    failed: int
    id: str
    name: str
    runs: int


class WorkflowLiveOut(TypedDict):
    deployments: 'list[LiveDeploymentOut]'
    id: str
    #: its newest run, not counting tests and experiments
    last_run: NotRequired['LastRunOut | None']
    name: str
    triggers: 'list[LiveTriggerOut]'
    updated_at: str
    version: int


class WorkflowOut(TypedDict):
    created_at: str
    diagnostics: 'list[Diagnostic]'
    id: str
    ir: dict[str, Any]
    ir_hash: str
    #: created from a template: the files, dataset, evaluators, tests and schedule it added
    kit: NotRequired['KitOut | None']
    layout: dict[str, Any]
    name: str
    project_id: str
    updated_at: str
    version: int


class WorkflowPage(TypedDict):
    items: 'list[WorkflowSummary]'
    next_cursor: str | None


class WorkflowPatch(TypedDict):
    name: str


class WorkflowSummary(TypedDict):
    id: str
    name: str
    updated_at: str
    version: int


class WorkspaceFileOut(TypedDict):
    modified: float
    path: str
    size: int


class WorkspaceOut(TypedDict):
    id: str
    is_default: bool
    name: str


class WouldSend(TypedDict):
    #: what it would send, by field
    fields: NotRequired[dict[str, Any]]
    #: email, message, row, http, connector, or tool for an agent's own tool
    kind: str
    step: str
    summary: str


__all__ = [
    "AbortIn",
    "AcceptIn",
    "AcceptOut",
    "ActionConnectionIn",
    "ActionConnectionOut",
    "ActionConnectionPatch",
    "ActionConnectionTest",
    "ActivityMessage",
    "AddNode",
    "AddResource",
    "AddToDataset",
    "AdvanceIn",
    "AgUiToolCall",
    "AgentCodeOut",
    "AgentFrameworkOut",
    "AgentSpecExport",
    "AgentSpecImport",
    "AgentSpecImported",
    "AlertOut",
    "AnnotateIn",
    "AnnotationOut",
    "ApiEndUserIn",
    "ApiResult",
    "ApiResumeIn",
    "ApiRunIn",
    "AppCard",
    "AppInfo",
    "AppResultOut",
    "AppResumeIn",
    "AppRunIn",
    "AppRunOut",
    "AppSettingsIn",
    "AppSettingsOut",
    "AppliedTrigger",
    "ApplyIn",
    "Approval",
    "ApprovalIn",
    "ApprovalOut",
    "ApproveOut",
    "ArmStats",
    "AssistantMessage",
    "AttachShape",
    "AudioPart",
    "AuditOut",
    "AuditVerifyOut",
    "AuthConfig",
    "AuthorizeIn",
    "AuthorizeOut",
    "BackfillIn",
    "BackfillOut",
    "BatchOut",
    "BatchPage",
    "BatchPreview",
    "BatchRowOut",
    "BatchRowPage",
    "Beat",
    "BlastRadius",
    "BodyApiUploadV1DeploymentsDepIdFilesPost",
    "BodyAppUploadV1AppsAppIdFilesPost",
    "BodyPreviewBatchV1AppsAppIdBatchesPreviewPost",
    "BodyShareUploadV1ShareTokenFilesPost",
    "BodyStartBatchV1AppsAppIdBatchesPost",
    "BodyUploadDocumentsV1KnowledgeKbIdDocumentsPost",
    "BodyUploadFileV1ProjectsProjectIdUploadsPost",
    "Body_backchannel_logout_v1_auth_backchannel_logout_post",
    "Body_saml_acs_v1_auth_saml_acs_post",
    "Body_saml_slo_post_v1_auth_saml_slo_post",
    "Breakpoints",
    "BridgeOut",
    "BridgesOut",
    "BucketOut",
    "CachePolicySpec",
    "CalibrateIn",
    "CalibrationOut",
    "CallbackIn",
    "CallbackOut",
    "CallbackSecretOut",
    "CancelOut",
    "CapUse",
    "Capability",
    "CaseResult",
    "CatalogOut",
    "CategoryOut",
    "ChainAnchor",
    "ChainProblem",
    "Changes",
    "Channel",
    "ChatIn",
    "ChatModelIn",
    "ChatOut",
    "Check",
    "Choice",
    "ChunkOut",
    "Chunking",
    "ClientIn",
    "ClientOut",
    "ClientsOut",
    "CodeChanges",
    "CodeFileChange",
    "CodeFileDiff",
    "CodeHelpIn",
    "CodeHelpOut",
    "CommandBatch",
    "CommandResult",
    "Comparison",
    "Confusion",
    "Connect",
    "ConnectionOut",
    "ConnectionProjectOut",
    "ConnectionUseOut",
    "ConnectorCatalogueOut",
    "ConnectorConnectIn",
    "ConnectorConnectionState",
    "ConnectorCredentialsIn",
    "ConnectorDetail",
    "ConnectorOrgState",
    "ConnectorParamOut",
    "ConnectorSecret",
    "ConnectorSummary",
    "ConnectorTestIn",
    "ConnectorTestOut",
    "ConnectorTryIn",
    "ConnectorTryOut",
    "Context",
    "ContextField",
    "ContractChange",
    "ContractOut",
    "ConversationOut",
    "CopilotChange",
    "CopilotSettings",
    "CopilotThreadOut",
    "CopilotThreadPatch",
    "CostAlertOut",
    "CreateWorkflow",
    "Criterion",
    "DataHandling",
    "DataSource",
    "DatasetDetail",
    "DatasetIn",
    "DatasetOut",
    "DatasetPatch",
    "DatasetVersionOut",
    "DatasetsPushIn",
    "DebugOptions",
    "DecideTogether",
    "Decided",
    "DecidedItem",
    "DecidedTogether",
    "Decision",
    "DecisionIn",
    "DefaultModel",
    "DeleteOrgIn",
    "DeletionOut",
    "DeploymentKeyOut",
    "DeploymentOut",
    "DeploymentReleaseOut",
    "DesignGapOut",
    "DeveloperMessage",
    "Diagnostic",
    "DiffEvidence",
    "DiffOut",
    "DigestSummary",
    "Disagreement",
    "Disconnect",
    "DocumentOut",
    "DocumentPart",
    "DocumentPatch",
    "DraftTriggerOut",
    "DuplicateIn",
    "EarlierCalibration",
    "Edge",
    "ElementChange",
    "ElementDiff",
    "EmailOut",
    "Embedding",
    "EncryptionKeyIn",
    "EncryptionKeyOut",
    "EndUserIn",
    "EndUserLimits",
    "Endpoint",
    "EraseMemberIn",
    "ErasedEndUserOut",
    "ErasedMemberOut",
    "Evaluation",
    "EvaluationToolCall",
    "EvaluatorIn",
    "EvaluatorKindOut",
    "EvaluatorOut",
    "EvaluatorPatch",
    "EvaluatorSummary",
    "EventIn",
    "EventLogOut",
    "Evidence",
    "Example",
    "ExamplePatch",
    "ExampleRun",
    "ExamplesIn",
    "Expect",
    "ExperimentEvidence",
    "ExperimentIn",
    "ExperimentOut",
    "ExperimentResultOut",
    "ExportLinkOut",
    "ExportOut",
    "ExportPlanOut",
    "ExportTargetOut",
    "ExpressionCheck",
    "ExpressionResult",
    "FailureGroup",
    "FailureGroupOut",
    "FederationRule",
    "FeedbackIn",
    "FieldChange",
    "FileContent",
    "FileMove",
    "FileSave",
    "FileSource",
    "FilesFileOut",
    "FilesOut",
    "FilterIn",
    "FinetuneIn",
    "FinetunePreview",
    "FlaggedRun",
    "FolderOut",
    "ForkRequest",
    "FormField",
    "FormInfo",
    "FormSent",
    "FormShape",
    "FormStatus",
    "FormSubmit",
    "FoundRun",
    "FrameworkOut",
    "FromOpenAPIIn",
    "FromOpenAPIOut",
    "FromRunIn",
    "FromRunsIn",
    "FromTestCasesIn",
    "FunctionCall",
    "GalleryAddIn",
    "GalleryEntry",
    "GalleryOut",
    "GapOut",
    "GateEvidence",
    "GateIn",
    "GateOut",
    "GenerateIn",
    "GeneratedBy",
    "GeneratedOut",
    "GenerationReport",
    "GitHostOut",
    "GitHostsOut",
    "GitHubPushIn",
    "GitHubPushOut",
    "GitLinkIn",
    "GitLinkOut",
    "GitSyncOut",
    "GitsyncPushIn",
    "GoLiveCheck",
    "GoLiveFix",
    "GoLiveOut",
    "GroupMapping",
    "GuardConnectionIn",
    "GuardConnectionOut",
    "GuardConnectionPatch",
    "GuardCount",
    "GuardEventOut",
    "GuardEventsOut",
    "GuardOptionsOut",
    "GuardSettings",
    "GuardTestOut",
    "GuardTryIn",
    "GuardTryOut",
    "Guardrail",
    "GuideHit",
    "GuidePage",
    "GuidePageRef",
    "HeaderRule",
    "Here",
    "HistoryEntry",
    "ImagePart",
    "ImportFile",
    "ImportIn",
    "Imported",
    "InboxNotices",
    "IncidentBrief",
    "IncidentIn",
    "IncidentOut",
    "IncidentPage",
    "IncidentPatch",
    "InlineRequest",
    "InputShape",
    "InterruptOut",
    "InvitationOut",
    "ItemDetail",
    "ItemOut",
    "ItemsIn",
    "KeyCreated",
    "KeyIn",
    "KeyOut",
    "KitOut",
    "KnowledgeBaseIn",
    "KnowledgeBaseOut",
    "KnowledgeBasePatch",
    "KnowledgeDefaults",
    "LangSmithLink",
    "LastRunOut",
    "LayoutItem",
    "LayoutUpdate",
    "LegalHoldIn",
    "LegalHoldOut",
    "LegalHoldPage",
    "LibraryBlock",
    "LibraryPage",
    "LibraryPinIn",
    "LibraryPinOut",
    "LibraryPublishIn",
    "LibraryVersionFiles",
    "LibraryVersionOut",
    "LinkDecision",
    "LinkIn",
    "LinkOut",
    "LintItem",
    "ListenIn",
    "LiveDeploymentOut",
    "LiveTriggerOut",
    "LogoutOut",
    "ManifestApplyIn",
    "ManifestApplyOut",
    "ManifestDiffOut",
    "ManifestFilesIn",
    "ManifestImportIn",
    "ManifestImportOut",
    "ManifestImportPlanOut",
    "ManifestItemOut",
    "ManifestPlanIn",
    "ManifestPlanOut",
    "Mapping",
    "McpConnector",
    "McpInspectRequest",
    "McpPolicy",
    "McpToolInfo",
    "MeOut",
    "MemberIn",
    "MemberOut",
    "MemberSignedOut",
    "MemoryItem",
    "Message",
    "MessageIn",
    "ModelApprovalOut",
    "ModelDefaultsIn",
    "ModelDefaultsOut",
    "ModelFollower",
    "ModelHealth",
    "ModelInfo",
    "ModelInfoOut",
    "ModelMeasureOut",
    "ModelMeasuresOut",
    "ModelOption",
    "ModelReach",
    "ModelTestIn",
    "ModelUse",
    "NamespaceOut",
    "NewScript",
    "Node",
    "NodeBlast",
    "NodeManifest",
    "NodePolicies",
    "NotOfferedOut",
    "NotificationsIn",
    "NotificationsOut",
    "NotificationsSaved",
    "NotifyLastMessage",
    "NotifyRuleIn",
    "NotifyRuleOut",
    "NotifyRulesIn",
    "NotifyRulesOut",
    "NotifyTestIn",
    "NotifyTestOut",
    "OAuthIn",
    "OAuthOut",
    "Observation",
    "OnlineEvidence",
    "OnlineIn",
    "OnlineOut",
    "OnlinePatch",
    "OperatorMember",
    "OperatorProject",
    "OperatorQuotas",
    "OptionNeed",
    "OptionOut",
    "OptionProblem",
    "OptionsIn",
    "OptionsOut",
    "OrgConnectorIn",
    "OrgDetail",
    "OrgGuardIn",
    "OrgGuardOut",
    "OrgIn",
    "OrgLimits",
    "OrgLimitsOut",
    "OrgModelIn",
    "OrgModelOut",
    "OrgModelsOut",
    "OrgSecurity",
    "OrgSecurityOut",
    "OrgSettings",
    "OrgSettingsOut",
    "OrgSummary",
    "Outcome",
    "OwnValues",
    "PackFileOut",
    "PackImportIn",
    "PackImported",
    "PackMeta",
    "PackPreview",
    "PackSource",
    "Peer",
    "PermissionOut",
    "PinnedTool",
    "PolicyBlockingOut",
    "PolicyDriftOut",
    "PolicyIn",
    "PolicyInForce",
    "PolicyOut",
    "PolicyPreviewOut",
    "PolicyRefusalOut",
    "PollNowOut",
    "PortSpec",
    "PortabilityOut",
    "Preferences",
    "PresetOut",
    "ProbeIn",
    "ProbeOut",
    "Problem",
    "Progress",
    "ProjectCaps",
    "ProjectCapsOut",
    "ProjectIn",
    "ProjectMemberIn",
    "ProjectMemberOut",
    "ProjectOut",
    "ProjectRenameIn",
    "ProjectWorkspaceIn",
    "PromoteIn",
    "PromptDetail",
    "PromptDiffOut",
    "PromptIn",
    "PromptLabelIn",
    "PromptOut",
    "PromptPage",
    "PromptPatch",
    "PromptRef",
    "PromptSyncOut",
    "PromptUsageOut",
    "PromptUsedBlock",
    "PromptUsedDeployment",
    "PromptUsedDraft",
    "PromptVersionIn",
    "PromptVersionOut",
    "PromptVersionPage",
    "ProposalDecision",
    "ProviderInfo",
    "PublishIn",
    "PublishOut",
    "PullIn",
    "PullOut",
    "PushOut",
    "PushTriggerOut",
    "QuestionOut",
    "QueueIn",
    "QueueOut",
    "QueuePatch",
    "QuotasOut",
    "ReasoningMessage",
    "RecipeApplied",
    "RecipeOption",
    "RecipeOut",
    "Recipient",
    "RecordFields",
    "RecordOut",
    "RecrawlIn",
    "RecrawlOut",
    "RecrawlResult",
    "RedTeamIn",
    "RedTeamSpec",
    "RefactorOut",
    "RegistryHeader",
    "RegistryPage",
    "RegistryServer",
    "RegistrySettings",
    "RegistrySettingsIn",
    "ReleaseIn",
    "ReleaseOut",
    "ReleasePendingOut",
    "ReleaseRequestOut",
    "ReleaseRule",
    "RemoveNode",
    "RemoveResource",
    "RenameNode",
    "ReplaceIR",
    "ReplaceModelIn",
    "ReplaceModelOut",
    "ReplaceNode",
    "ReplaceResource",
    "ReplaceSettings",
    "ReplaceSkippedOut",
    "RerankSpec",
    "Resolved",
    "Resource",
    "ResultItem",
    "ResumeEntry",
    "ResumeRequest",
    "RetiringModelOut",
    "RetiringProjectOut",
    "RetiringReportOut",
    "RetiringUseOut",
    "RetryIn",
    "RetryPolicySpec",
    "ReviewIn",
    "RoleChange",
    "RoleIn",
    "RoleOut",
    "RollbackIn",
    "RollbackOut",
    "RolloutIn",
    "RolloutOut",
    "RolloutPage",
    "RolloutPlan",
    "RolloutRules",
    "RotateIn",
    "RotationDue",
    "RotationItem",
    "RotationOut",
    "RowOut",
    "RowsOut",
    "RuleIn",
    "Rules",
    "RunAgentInput",
    "RunAskIn",
    "RunAskOut",
    "RunCallbackOut",
    "RunDigestOut",
    "RunHit",
    "RunHoldIn",
    "RunHoldOut",
    "RunLimit",
    "RunOut",
    "RunPolicyIn",
    "RunPolicyOut",
    "RunQueueOut",
    "RunQueueProject",
    "RunRequest",
    "RunSearchResult",
    "RunSummaryOut",
    "SampleOut",
    "SandboxOut",
    "SandboxPolicy",
    "SavedConversation",
    "SavedFile",
    "SavedMessage",
    "ScheduleIn",
    "ScheduleOut",
    "SchedulePatch",
    "ScimCreated",
    "ScimStatus",
    "ScopeCaps",
    "Score",
    "ScoreOut",
    "ScoredRunOut",
    "SearchIn",
    "SearchOut",
    "SearchResult",
    "SecretIn",
    "SecretOut",
    "ServedOut",
    "ServerModelsIn",
    "ServerModelsOut",
    "ServerSetting",
    "ServiceAccountChange",
    "ServiceAccountIn",
    "ServiceAccountOut",
    "ServiceAccountTokenCreated",
    "ServiceAccountTokenIn",
    "ServiceAccountTokenOut",
    "ServiceConnectionOut",
    "ServiceConnectionPatch",
    "SessionOut",
    "SetChannels",
    "SetContext",
    "SettingsOut",
    "SetupIn",
    "SetupOut",
    "SetupTestOut",
    "ShareFeedbackIn",
    "ShareInfo",
    "ShareOut",
    "ShareResumeIn",
    "ShareRunIn",
    "ShareSettingsIn",
    "SignedOutOut",
    "Simulation",
    "SitemapIn",
    "Skipped",
    "SkippedMail",
    "SlackIn",
    "SlackOut",
    "SourceIn",
    "SourceOut",
    "SourcePatch",
    "SpendCapAlertOut",
    "SpendDeployment",
    "SpendOut",
    "SpendOutsideRuns",
    "SpendPeriod",
    "SpendPerson",
    "SpendProject",
    "SpendTotal",
    "SpendWorkflow",
    "SpendingCapsOut",
    "SpendingOut",
    "StateEdit",
    "StatusAnswer",
    "StatusAsk",
    "StatusOut",
    "StopOut",
    "StopRunsIn",
    "StopRunsOut",
    "StorageBytes",
    "SubgraphRequest",
    "SummaryApproval",
    "SummaryField",
    "SummaryLinkIn",
    "SummaryLinkMade",
    "SummaryLinkOut",
    "SummaryStep",
    "SupportIn",
    "SupportOut",
    "Surface",
    "SuspendIn",
    "SuspendOut",
    "Suspension",
    "SyncResult",
    "Synthetic",
    "SystemMessage",
    "SystemRecordOut",
    "TableIn",
    "TableOut",
    "TablePatch",
    "TargetIn",
    "TargetOut",
    "TargetResult",
    "TargetSummary",
    "TeamsIn",
    "TeamsOut",
    "TemplateInfo",
    "TemplateNeeds",
    "TemplateStep",
    "TestCaseIn",
    "TestCaseOut",
    "TestResult",
    "TestRunIn",
    "TestRunOut",
    "TextIn",
    "TextPart",
    "ThreadOut",
    "ThreadPage",
    "ThreadTrajectory",
    "TimeoutPolicySpec",
    "TokenCreated",
    "TokenExchangeIn",
    "TokenExchangeOut",
    "TokenIn",
    "TokenOut",
    "Tool",
    "ToolCallOutput",
    "ToolInfo",
    "ToolMessage",
    "ToolUse",
    "TraceExport",
    "TraceExportOut",
    "TracesTestOut",
    "TrajectoryNode",
    "TriggerCreated",
    "TriggerFormField",
    "TriggerIn",
    "TriggerOut",
    "TriggerPatch",
    "TriggerRuleOut",
    "TriggerSampleOut",
    "Unanswered",
    "UpdateMeta",
    "UpdateNode",
    "UpdateResource",
    "UpdateSettings",
    "UrlIn",
    "UrlSource",
    "UsableConnectionOut",
    "UsageOut",
    "UsageRow",
    "UsedProjectModel",
    "UserMessage",
    "VariableIn",
    "VariableOut",
    "VersionDetail",
    "VersionIn",
    "VersionInfo",
    "VersionOut",
    "VersionRef",
    "VideoPart",
    "WaitingApp",
    "WaitingItem",
    "WaitingPage",
    "WaitsFor",
    "WebhookDeliveryOut",
    "WebhookEventTypeOut",
    "WebhookIn",
    "WebhookOut",
    "WebhookPatch",
    "WebhookSaved",
    "WorkflowIn",
    "WorkflowLine",
    "WorkflowLiveOut",
    "WorkflowOut",
    "WorkflowPage",
    "WorkflowPatch",
    "WorkflowSummary",
    "WorkspaceFileOut",
    "WorkspaceOut",
    "WouldSend",
]
