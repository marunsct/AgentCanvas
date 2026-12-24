# High-risk AI systems and the AI Act

The EU AI Act asks more of a **high-risk** AI system (Annex III: decisions about people's access to work, credit,
education, essential services or safety) than of others. AgentCanvas does not decide whether your use is high risk:
you do, in the deployment's [AI-system record](publish.md#ai-system-record), by setting its risk class to **high**
(with a rationale). From then on the server does four things for that deployment.

| The Act asks a deployer to | AgentCanvas |
|---|---|
| Keep the logs a high-risk system generates for at least six months (Art. 19, 26(6)) | Keeps its conversations and guard decisions at least **183 days**, whatever shorter retention the organisation set |
| Assess the impact on fundamental rights before first use (Art. 27) | Drafts a **fundamental rights impact assessment** (FRIA) from the record |
| Assess the impact on data protection (GDPR Art. 35, which Art. 26(9) points to) | Drafts a **data protection impact assessment** (DPIA) from the record |
| Report serious incidents (Art. 26(5), 73) | Keeps an **AI incident register**, and drafts an incident when something goes wrong |

These help you meet the Act; they are not a conformity assessment, and they do not replace legal advice.

## The retention floor

A high-risk deployment's conversations (with their runs and checkpoints) are deleted no sooner than 183 days after
their last activity, and its guard decisions no sooner than 183 days after they were made. A longer retention still
applies; an organisation that keeps conversations forever keeps these too. The floor also holds on a server in the
[enterprise profile](security.md#the-enterprise-profile), whose retention setting ends at 180 days. The system record shows the floor under
**Retention and data handling**.

The floor holds back only the automatic deletion. Erasing a person's data on request (Settings › Your data, or an
admin's data-subject request) still deletes theirs, and deleting a conversation by hand still works. Conversations of
the same workflow that are not the deployment's own (tries in the editor) follow the usual retention. Changing the
risk class away from high lifts the floor at the next retention round. Only an admin (whoever may manage policies) can
lower a risk class or clear it, and the audit log keeps the change with the class it had; a builder may raise it.

## Refusing incomplete records

By default an incomplete record is a reminder, never an obstacle. An admin can make it one: switch on **High-risk
releases need a complete record** in **Settings › Organisation › Limits and policies** (`complete_high_risk_records`;
for every organisation of a server, `AGENTCANVAS_COMPLETE_HIGH_RISK_RECORDS=true`). Publishing, promoting or starting a
rollout of a system marked high risk is then refused, with the list of what is missing, until its record has:

- a purpose, and an owner who is still a member;
- evaluation evidence: a release gate, an experiment, a red team or an online evaluator;
- a step that asks a person (an approval, or tool approvals on its agents);
- who its outputs affect and how they complain, and a review date that has not passed (if it has one).

The first release to another environment is judged by the record of the environment marked high risk. A rollback goes
ahead, so an incident is never made worse by paperwork.

## Impact assessments: FRIA and DPIA

The record has four more fields for the assessments; fill them in under **For the impact assessments** in the
deployment's System record:

| Field | What to write |
|---|---|
| Who its outputs affect | The people and groups its results are about: applicants, patients, customers |
| When and how often it is used | The period and frequency of use |
| How people question a result | How the people affected complain or ask for a person to look again, and to whom |
| Legal basis for personal data | The GDPR basis (Art. 6, and Art. 9 for special categories) and why the data is needed |

**Draft FRIA** and **Draft DPIA** download each assessment as an HTML page (print it to get a PDF); the API gives
Markdown too. Each follows its article point by point:

- **FRIA** (Art. 27(1) a–f): the process and purpose; when and how often it is used; the people affected and the data
  about them; the risks of harm, with the evaluation evidence (release gate, latest experiment and red-team run,
  online evaluators) and the incidents so far; human oversight (the steps that ask a person, and those that act
  without one); and what happens if the risks materialise (guardrails, policies, complaints, the incident register,
  rollback).
- **DPIA** (GDPR Art. 35(7) a–d): the processing and its purposes, with the models, the recipients (subprocessors)
  and the storage periods; necessity and proportionality, with the legal basis; the risks to people's rights and
  freedoms; and the measures that address them.

What the server cannot know is marked **To complete**: review every point, complete those, and keep the result with
the record. Generate it again after the system changes. A high-risk record without the people affected or a way to
complain gets a note saying so.

| Request | Does |
|---|---|
| `GET /v1/deployments/{id}/system-record/export?document=fria&format=html` | The FRIA draft (`format=markdown` for Markdown) |
| `GET /v1/deployments/{id}/system-record/export?document=dpia` | The DPIA draft, as Markdown |

Each download is in the audit log (`export_system_record`, with the document).

## The AI incident register

**Settings › Organisation › AI incidents** lists the organisation's incidents, newest first. Everyone in the organisation reads it;
admins write in it.

The server **drafts** an incident for a high-risk deployment when:

- it is **rolled back**: someone judged the version it served bad enough to undo;
- one of its **online evaluators' alerts** opens: its quality fell below a rule;
- its **guards block far more than usual**: at least 20 blocked decisions in an hour, and three times its hourly mean
  over the week before (checked every 5 minutes).

A draft waits for an admin: **open** it if it is an incident, **dismiss** it if not. One cause drafts one incident,
however many servers see it; a guard spike that lasts hours stays one draft while it waits or is open. Other
deployments' rollbacks and alerts draft nothing: their release history and alerts already say it.

Admins also write incidents down themselves (**Record an incident**), for any system. For each incident they record
what happened, the root cause, what was done, its severity (low, medium, high, critical) and whether it is
**serious**: harm to a person's health or safety or to their fundamental rights, serious harm to property or the
environment, or a serious disruption of critical infrastructure. A serious incident is reported to the market
surveillance authority at the latest 15 days after you became aware of it (sooner for a death or a widespread
infringement): the register shows the date to report by, and an incident marked serious is closed only once it says
when it was reported (and, if you like, the authority's reference).

Incidents are never deleted; one whose deployment was deleted keeps its workflow and environment. Each deployment's
system record lists its incidents.

| Request | Does |
|---|---|
| `GET /v1/org/incidents?status=draft&limit=50` | The register, a page at a time (`cursor`); filter by `status` or `deployment_id` |
| `POST /v1/org/incidents` with `{"title": "…", "severity": "high", "serious": true, "deployment_id": "dep_…"}` | Record an incident (admins); it is open at once |
| `GET /v1/org/incidents/{id}` | One incident |
| `PATCH /v1/org/incidents/{id}` with `{"status": "closed", "reported_at": "2027-01-10T09:00:00Z", "authority_ref": "…"}` | Open or dismiss a draft, close an incident (or open it again), record the root cause, actions and report (admins) |

Writing in the register is in the audit log (`create_incident`, `update_incident`) and is forwarded as a security
event. The metric `agentcanvas_ai_incidents_drafted_total` (by `source`) counts the drafts.

## What stays yours

Deciding whether a use is high risk; following the provider's instructions for use; making sure the people who
oversee the system are competent and have the authority to step in; informing the people a decision is about
(Art. 26(11)) and workers' representatives (Art. 26(7)); registering where Art. 49 asks; and reporting a serious
incident to the authority. See also [Security, privacy and compliance](security.md#ai-system-inventory).
