"""Prefixed, time-sortable identifiers (ADR 0009): wf_01J9…, n_01J9…, th_…, run_…"""

from __future__ import annotations

from ulid import ULID

PREFIXES = {
    "org",
    "usr",
    "prj",
    "wf",
    "ver",
    "dep",
    "ds",
    "dsv",
    "ex",
    "evl",
    "exp",
    "exr",
    "rs",
    "gate",
    "th",
    "run",
    "n",
    "r",
    "e",
    "sec",
    "con",
    "trg",
    "req",
    "evt",
    "dd",
    "tc",
    "pol",
    "oev",  # online evaluator (S13)
    "rsc",  # run score
    "alr",  # evaluation alert
    "aq",  # annotation queue
    "cpc",  # Copilot conversation (S14)
    "prop",  # Copilot proposal
    "aqi",  # annotation queue item
    "ann",  # a reviewer's annotation of a queue item
    "kb",  # knowledge base (S24)
    "kdoc",  # knowledge document
    "ksrc",  # knowledge source (a Drive folder, an S3 bucket)
    "cal",  # cost alert (S26)
    "sca",  # spending cap alert (an organisation's or a project's)
    "fil",  # a file a person attached to a run (G-5)
    "tok",  # a person's API token (G-13)
    "sgr",  # a SCIM group (G-13)
    "oac",  # an OAuth connection (G-7)
    "dky",  # a deployment's API key (E-8)
    "ntc",  # a notification about an Inbox item (E-6)
    "oex",  # an organisation export (E-7)
    "rdg",  # a weekly run digest (F-11)
    "dgn",  # a weekly run digest to send on one channel (F-11)
    "pmb",  # a person or group bound to a project (E-10)
    "orl",  # an organisation's own role (SEC-4)
    "sa",  # a service account: an organisation's non-person identity for CI and workloads (SEC-5)
    "rel",  # a deployment's release: a publish, promotion or rollback (DEV-1)
    "rrq",  # a release waiting for approval (DEV-1, AIQ-04)
    "rol",  # a staged rollout of a deployment: canary or shadow (AIQ-03)
    "pvr",  # a project variable's value, every environment's or one environment's own (DEV-2)
    "ewh",  # an organisation's event webhook (DEV-4)
    "dlv",  # one event to send to one event webhook (DEV-4)
    "rnr",  # where a workflow's results and failure alerts go (HELP-2)
    "rnt",  # one result message or failure alert to send (HELP-2)
    "acn",  # a project's action connection: where its Send email and HTTP request steps send from (HELP-1a)
    "rhd",  # a hold on new runs (SEC-10)
    "lgh",  # a legal hold (SEC-6a)
    "tbl",  # a project's table, which Add row steps fill (HELP-1b)
    "trw",  # a row of a project's table (HELP-1b)
    "gcn",  # a guard connection: an outside safety-checking service the organisation uses (AIQ-02)
    "ogd",  # an organisation guard: a safety check on every run it covers (AIQ-02)
    "omd",  # an organisation's entry in its model registry: a model of its own, or its prices and dates (AIQ-06a)
    "gev",  # one guard decision, without the text it checked (AIQ-02)
    "ojb",  # a finished run waiting to be scored by online evaluators (AIQ-08a)
    "inc",  # an entry of the AI incident register (AIQ-11)
    "idk",  # an Idempotency-Key a caller sent, and the answer kept for its retries (DEV-3)
    "chb",  # a deployment's Slack app or Teams bot (HELP-5a/5b): in the addresses they call
    "cht",  # a Slack thread or Teams conversation as one of a deployment's conversations (HELP-5a/5b)
    "chr",  # one reply to post to Slack or Teams (HELP-5a/5b)
    "rts",  # a red-team schedule: a deployment attacked on a cron schedule (AIQ-05)
    "kmq",  # a question a knowledge search found nothing for (AIQ-07)
    "bat",  # a bulk run: a CSV of inputs run through an app, a run a row (HELP-7)
    "rsl",  # a link to one run's summary page (HELP-7)
    "gal",  # a pack in an organisation's own gallery (COMP-10)
    "pmt",  # a project's saved prompt (AIQ-10)
    "pmv",  # one version of a saved prompt (AIQ-10)
    "lib",  # a version of an organisation's block library (DEV-9b)
}


def new_id(prefix: str) -> str:
    if prefix not in PREFIXES:
        raise ValueError(f"unknown id prefix '{prefix}'")
    return f"{prefix}_{ULID()}"
