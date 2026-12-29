# Organisations, roles and policies

## Signing in

In production AgentCanvas signs people in through your identity provider: any OpenID Connect provider that issues
signed JWT access tokens for the AgentCanvas API (Keycloak, Okta, Entra ID, Auth0, Dex…). Google's own sign-in issues
opaque access tokens and cannot be used directly: put a broker in front (Keycloak, Auth0 or Dex with Google as its
upstream). A SAML 2.0 provider (ADFS, Okta, Entra ID, Shibboleth…) works too: see
[Sign-in with SAML 2.0](deploy.md#sign-in-with-saml-20). The administrator configures it once (see
[Deploy and operate](deploy.md#sign-in));
people then click through to their usual login page. Sessions renew silently. The top bar shows who you are and
your role, with **Sign out** (sign in again to use a different account). Signing out, switching account or switching
organisation also clears what the app kept in that browser tab, such as the Playground conversation, so the next
person or organisation does not see it (and it is not sent to their model).

In local mode (`make dev-fake` / `make dev-api` without OIDC) there is no sign-in: you are the built-in admin
`dev@localhost`.

## Sessions

**Settings > You > Sessions** lists where you are signed in to the web app: the browser, the address, when you signed
in and when each session was last used. **End** signs one out (a computer you no longer use); **Sign out
everywhere** ends all of them, this one too, and **Sign out other sessions** all but this one. Signing out everywhere
also refuses the identity provider's tokens issued before it, so other browsers and scripts that use them must sign
in again. Your API tokens keep working: revoke them under API tokens.

The list is filled when the server keeps sessions itself ([cookie sessions](deploy.md#cookie-sessions)). Then a
session also ends after a while without use and at a maximum age, which the server sets and an organisation admin
may shorten (**Settings > Organisation > General > Limits**: *Sign-in idle time* and *Longest sign-in*), and when
you sign out at the identity provider, if it tells AgentCanvas. In token sessions (the default) the provider's own
session decides how long you stay signed in.

An admin signs a member out from **Settings > Organisation > Members** (**Sign out** on their row), say for a lost
laptop: every web session of theirs ends at once and their tokens issued before are refused. They can sign in again
unless they are also removed here or blocked at the identity provider. It is in the audit log
(`sign_out_member`), as is every web sign-in (`sign_in`).

## Organisations

Everything (projects, workflows, runs, secrets, memory, deployments, policies, audit log) belongs to an
organisation, and nobody can see another organisation's data. A person can belong to several organisations:
invitations to someone who already belongs to another organisation wait for them to accept (Home shows a banner),
accepting switches to the new organisation, and AgentCanvas opens the one used last.

## Roles

| Role | Can |
|---|---|
| **user** | run the [apps](apps.md) shared with them, and decide what a step [asks them by name](apps.md#waiting-for-me); nothing else: no workflows, runs or settings |
| **viewer** | see workflows and runs |
| **reviewer** | also answer approvals and human-input requests in the Inbox, and approve releases |
| **builder** | also build, run, test and publish workflows |
| **admin** | also manage members, policies, release gates and read the audit log |

Buttons for actions your role can't take are hidden.

### Permissions and custom roles

Each role is a set of **permissions** (Settings › Organisation › Roles lists them all): Read, Decide inbox items,
Approve releases, Build, Run, Publish, Manage deployments, Manage secrets, Edit code, Publish to the library,
Manage connections, Manage knowledge, Manage evaluation, Manage members, Read the audit log, Read spending, Manage
spending caps, Manage policies, Stop all runs, Export data, Manage projects, Manage API and SCIM tokens, Organisation
settings, and Delete the organisation. The five roles above have exactly the permissions they always had.

Two ready-made roles are there in every organisation:

| Role | Based on | Can |
|---|---|---|
| **auditor** | viewer | also read the audit log and spending; changes nothing |
| **publisher** | reviewer | also publish, promote and roll back, and manage deployments' keys and share links; does not build |

An organisation may define its own roles under **Settings › Organisation › Roles › New role**: a key (what members'
roles name, such as `operator`), a name, the built-in role it is **based on**, and the permissions it has. Ticking a
permission its base lacks grants it; unticking one the base has denies it. Some examples:

- an **operator**: a viewer who may also run workflows, but not change them;
- a **builder without secrets**: a builder who may not set or delete a project's secrets;
- a **people manager**: a viewer who may also invite and remove members.

Give a role to someone in Settings › Organisation › Members, or in a project's own members, like a built-in one.
Changing a role's permissions applies to its members at once. A role still given to someone cannot be deleted: give
them another role first.

A custom role counts as its base role wherever roles are compared: an API token's role, the strongest of someone's
project roles, the roles from your identity provider's groups and from SCIM. If one of those changes someone's base
role, their custom role no longer applies and they have the new built-in role.

**Nobody hands out more than they have.** Defining or changing a role, or giving one to someone, needs every
permission that role has and a base no higher than your own; nor can you change, remove or sign out a member whose
role can do more than yours. Admins have every permission, so nothing changes for them. Three permissions are never
given to a role below admin: Manage API and SCIM tokens, Organisation settings (which includes security and the
groups that give roles) and Delete the organisation.

### Separation of duties

With **Settings › Organisation › Security › Those who build may not publish** on, whoever may change workflows in a
project may not publish, promote or roll them back there, nor take a deployment down: a **publisher** (or a custom
role that publishes but does not build), or an admin, releases what builders made. Builders keep everything else. It
adds to the environments' [release rules](releases.md) (approvals, four eyes) and to forbidding approving your own
runs; admins may still publish, as they can switch it off.

Everyone has a role in the organisation, and may have a different one in some projects (see
[Projects and their members](#projects-and-their-members)). The organisation role decides the organisation's own
pages; the project role decides everything inside the project:

| What | Decided by | Needs |
|---|---|---|
| Seeing a project's workflows, runs, conversations, datasets, files and deployments | project role | viewer |
| Answering its Inbox items and review queues | project role | reviewer |
| Building, running, testing and publishing its workflows; its secrets, files, sandbox and models | project role | builder |
| Its release gates, publishing over a failed gate, its members and its [spending caps](settings.md#spending-caps) | project role | admin |
| Renaming or deleting a project, moving it to another workspace, sending its traces elsewhere | organisation role | admin |
| Creating a project | organisation role | builder |
| Members, policies, security, notifications, spending, audit log, SCIM, single sign-on groups, the organisation's data | organisation role | admin |
| Making API tokens | organisation role | any (a token's role is at most yours) |

A custom role's permissions apply the same way: a project role named in a project's members decides that project, the
organisation role the organisation's pages.

## Projects and their members

By default every member of the organisation sees every project, with their organisation role. A project can also have
**members** of its own: people of the organisation, or groups your identity provider pushes over
[SCIM](#provisioning-from-your-directory-scim), each with a role in that project. Its admins (and the organisation's) manage them in
**Settings › Project › Members**: type an email (someone already in the organisation) or a SCIM group's name, pick a
role and click **Add**; change a role in the list, or **Remove** someone. On the API,
`PUT /v1/projects/{id}/members {"email": "ana@example.com", "role": "builder"}` adds someone already in the
organisation, or changes their role (`{"group": "Support", "role": "reviewer"}` for a SCIM group, by its name);
`GET /v1/projects/{id}/members` lists them and `DELETE /v1/projects/{id}/members/{member id}` removes one.

What a membership gives depends on the organisation's setting **Projects are private** (Settings › Organisation ›
Security, or `security.private_projects` of `PUT /v1/org/settings`):

- **Off** (the default; existing installations stay as they were): everyone sees every project with their
  organisation role, and a project membership can only **raise** it there. An organisation viewer who is a builder of
  one project builds there and only reads the others.
- **On**: organisation admins see every project, as admins. Anyone else sees only the projects they are a member of,
  directly or through a SCIM group, with the **highest** of those memberships as their role there. Every other
  project, and everything in it (workflows, runs, conversations, deployments, secrets, files, datasets, Inbox items),
  answers as if it did not exist, in the app and on the API. The project picker, the Runs page and the Inbox list only
  what they see, and [approval notifications](settings.md#approval-notifications) e-mailed to the people who may decide
  go only to those who see the project, by their role there (the organisation's team address, Slack channel and
  webhook still get every project's, as their admin chose).

A project role may be **above** the person's organisation role: an organisation viewer can be the admin of one
project. It applies to that project only; the organisation's pages keep the organisation role, and so does the
organisation's [service connection](agents-and-connectors.md) for app connectors (only organisation admins' runs use
it). A personal API token
never does more than the role it was made with, in any project.

- Whoever creates a project while projects are private becomes its admin; otherwise they could not see it.
- Before switching it on, add each team to its projects: people who belong to no project then see none (the app says
  so) until an admin adds them.
- Someone removed from the organisation leaves its projects too: inviting them back gives them none of their old
  project memberships. A SCIM group removed by the provider takes its memberships with it, and leaving a group takes
  what it gave. Invitations can be added to projects before the person first signs in.
- Adding, changing and removing members are in the audit log (`put_project_member`, `delete_project_member`) and
  forwarded with the other security events; so is switching the setting (`put_org_settings`). Changing project
  members and opening every project again need a real sign-in (an API token cannot).
- Groups are SCIM groups: groups that only appear in the sign-in token's claim (see [Roles from groups](#roles-from-groups))
  cannot be added to a project.
- In Matura mode, who sees what comes from Matura: project members and private projects are not offered.

## Members

![Members page](img/members.png)

Admins open **Settings › Members**, enter an email, pick a role and click **Invite**. The invitation takes effect at the person's
first sign-in with that (verified) email. AgentCanvas sends them no e-mail: the page shows the address to pass on. Until then they are asked for no approval, by e-mail or in a chat, and no approval link
decides in their name. Admins can change roles or remove people. An organisation can never be left without an admin who
has signed in.

Removing someone keeps their account (name and email) and what they made. To **erase** a person instead (a request
under GDPR Art. 17), an admin clicks **Erase…** next to them, gives the request as the reason and says whether
their conversations go too (`POST /v1/org/members/{user_id}/erase`, signed in: an API token cannot). A custom role
needs both **Manage members** and **Export data** for it, and nobody erases someone whose role can do more than theirs.
They are removed, their API tokens and app-connector sign-ins go, and so do their
long-term memories (every memory namespace that carries their user id), Copilot chats and the bulk runs they started
on apps, with each row's input (one in a deployment a legal hold covers stays). With
`"conversations": true` the conversations they started and the files they attached go too; otherwise those stay
with the project. When they belong to no other organisation their account is pseudonymised: email, name and
preferences are removed and their next sign-in makes a new account. The audit log keeps their user id, which then
leads to no one. The answer and the audit entry give the counts. Someone already removed can be erased the same
way, as long as they belong to no other organisation. You cannot erase yourself; with Matura, people are removed
in Matura.

Everyone can download their own data as JSON under **Settings › Your data** (`GET /v1/me/export`), and an admin
can download a member's with **Export data** next to them (`GET /v1/org/members/{user_id}/export`) (see [Your data](security.md#your-data)); both are recorded in the audit log.

To bootstrap a new install, list the first admins' emails in `AGENTCANVAS_BOOTSTRAP_ADMIN_EMAILS`; they become
admins of the default organisation on first sign-in.

## API tokens

For scripts and CI, anyone can make **personal API tokens** under **Settings › You › API tokens**: give it a name,
pick a role (at most your own) and an expiry (30 days, 90 days, a year or never), then **Create token**. The token
(`act_…`) is shown once: copy it then. Send it as `Authorization: Bearer act_…` to the API, exactly where a signed-in
browser sends its sign-in token:

```bash
curl -H "Authorization: Bearer act_…" https://<your AgentCanvas>/api/v1/projects
```

- A token acts as you, in the organisation you made it in only (`X-Org-Id` naming another one is refused), and with
  the lower of its role and your role now: demoting you demotes your tokens, removing you from the organisation
  stops them. With a custom role, a token made with your base role acts with your custom role's permissions; one made
  with a lower role has only that built-in role's.
- Only a fingerprint (SHA-256) of the token is stored. Revoke a token there and it stops working at once; admins see
  everyone's tokens in the same place and can revoke any of them.
- A token cannot make another token, the organisation's SCIM token, invite or remove members, or change which groups
  give which roles: those need a real sign-in, so a leaked token cannot leave access behind that outlives revoking
  it.
- An admin can cap how long tokens live (**Settings › Organisation › General › Limits and policies › Longest API
  token lifetime**), and the operator can set a ceiling for every organisation (`AGENTCANVAS_MAX_TOKEN_DAYS`). With a
  cap, a new token must expire within it (**Never** is not offered); tokens made before keep their expiry, so revoke
  any that live longer.
- Every change made with a token is in the audit log under your name, with the token's id (`personal token tok_…`);
  making and revoking tokens are recorded too.
- **Limit what it can do** narrows a token further: **Only these permissions** (some of what its role may, by
  [permission](#permissions-and-custom-roles)), **Only these projects** (it sees no other: they answer 404, as for someone not in them; it
  may still read the organisation's pages, but changes nothing outside its projects) and **Only these
  environments** (it changes only what those run, see [below](#tokens-for-some-environments)). The API takes the
  same as `scopes`, `project_ids` and `environments` on `POST /v1/me/tokens`; `GET /v1/me` with the token shows them.

### Tokens for some environments

A token or service account limited to `staging` can change what staging runs, as far as its role allows, and nothing
that reaches another environment, whatever its role:

| It may, for its own environments | It may not (`403`) |
|---|---|
| publish, promote, roll back, take down, run a staged rollout, turn down or withdraw a release request | the same for another environment |
| change a deployment's keys, callback secret, sign-in, limits, share link, app, channels and online evaluators | the same for another environment's deployment |
| set and delete the environment's own secrets, variables and connections | another environment's, or the value for **every environment**: it reaches the others too |
| add and change triggers that run what the environment serves (or a draft), release gates, the environment's release rule (with an admin's role) | another environment's; move a trigger or connection to another environment |
| run a draft with the environment's values | with another environment's |

It also may not change a setting that all environments of a project share (default models, spending caps, run limit,
model setup, code limits, the library version, trace export) or of the organisation (settings, policies, guards,
models, connectors, encryption key, stopping runs), nor delete a workflow or project that serves another environment.
[Applying files](projects-as-code.md) follows the same rules: one item it may not change refuses the whole apply,
before anything is changed.

It can read what its role can read, and change what belongs to no environment: drafts, files, knowledge bases, tables,
datasets and saved prompts. Knowledge and tables are shared with what is live: use **Only these permissions** to take
those away.

Before this rule, such a token was limited for releases only. A pipeline that sets a value for every environment, or
another environment's, now needs a token for all the environments it changes, or one without that limit.

### Service accounts

A pipeline, a build server or a workload should not use a person's token: when the person leaves, it stops. Admins
make **service accounts** under **Settings › Organisation › Service accounts** (`/v1/org/service-accounts`), signed
in. An account has a role, may be limited to some permissions, projects and environments like a token, and is never a
member or a seat; nobody can sign in as it.

- **Create token** on an account gives a token (`acs_…`, shown once) that acts as the account, within its role and
  limits; a token may be limited further, never beyond its account. Changing the account (a lower role, fewer
  permissions or projects) applies to its tokens at once; **Disable** stops them all, **Delete** removes them.
- What the account does is in the audit log under its name, as `service account sa_… token tok_…`.
- An admin who makes one cannot give it more than they have themselves.

**Without a stored secret (workload identity).** GitHub Actions and Kubernetes give each job or pod a signed identity
token. Under the account, **Trust GitHub Actions** (or **Trust Kubernetes**) and fill in who may use it:

| Field | GitHub Actions | Kubernetes |
|---|---|---|
| Issuer | `https://token.actions.githubusercontent.com` | your cluster's issuer (`kubectl get --raw /.well-known/openid-configuration`), on https |
| Audience | what the job asks for, e.g. your AgentCanvas address | the projected token's `audience` |
| Subject (`*`: any run of characters) | `repo:my-org/my-repo:ref:refs/heads/main`, or `repo:my-org/my-repo:environment:production` | `system:serviceaccount:<namespace>:<name>` |

A pattern must start with a fixed part (`*` alone would trust every repository on GitHub). Through the API a rule can
also require other claims, e.g. `{"repository_owner_id": "123456"}`. The workload then sends its identity token to
`POST /v1/auth/token-exchange` (no sign-in) with `{"service_account_id": "sa_…", "subject_token": "<its token>"}`
and gets a token of the account that lasts one hour (`access_token`); it may ask for less with `scopes`,
`project_ids` or `environments`. In GitHub Actions:

```yaml
permissions:
  id-token: write
steps:
  - run: |
      ID_TOKEN=$(curl -sH "Authorization: bearer $ACTIONS_ID_TOKEN_REQUEST_TOKEN" \
        "$ACTIONS_ID_TOKEN_REQUEST_URL&audience=https://agentcanvas.example.com" | jq -r .value)
      TOKEN=$(curl -s https://agentcanvas.example.com/api/v1/auth/token-exchange -H 'Content-Type: application/json' \
        -d "{\"service_account_id\": \"sa_…\", \"subject_token\": \"$ID_TOKEN\"}" | jq -r .access_token)
      curl -H "Authorization: Bearer $TOKEN" https://agentcanvas.example.com/api/v1/projects
```

The server checks the token's signature against the keys its issuer publishes (fetched over https, never from a
private address on the hosted edition), its issuer, audience, expiry and subject. A token it does not trust gets
`401` with the same answer whatever did not match. Each exchange is in the audit log (`token_exchange`, with the
issuer and subject). Each account may exchange at most 60 times a minute, and one client network may try 120 times,
whatever accounts it names.

**An identity token is traded once.** The server remembers a hash of it until it ends, on every replica, so a token
someone finds later in a job's log is worth nothing. For the next exchange ask the platform for a new one: GitHub
Actions gives a new token each time it is asked, and Kubernetes renews a projected token when four fifths of its
`expirationSeconds` have passed (a pod whose container restarts sooner waits for that, so keep it short: 600 is the
least). GitLab and Bitbucket give a job one token: trade it once and use the answer for the whole job, as the
[command line](cli.md#in-ci-without-a-stored-secret) does. Such a job has access for one hour: split a longer one. An operator whose pipelines trade one token several times can allow it again with
`AGENTCANVAS_WORKLOAD_TOKENS_ONCE=false` (not in the [enterprise profile](security.md#the-enterprise-profile)). A
token that would last longer than 7 days is refused.

Deployment keys are different: they belong to a published workflow and can only run it (see
[Publish](publish.md)).

## Roles from groups

Where people sign in with OpenID Connect or SAML, an admin can let the identity provider decide roles. Under
**Settings › Organisation › General › Single sign-on groups** name the claim that carries the groups (`groups` by
default; a dotted name such as `realm_access.roles` reaches a nested claim; with SAML, `groups` holds the attribute the
operator named in `AGENTCANVAS_SAML_GROUPS_ATTR`, and any attribute can be named by its own name), and list which role
each group gives. At every sign-in:

- the strongest role among the person's mapped groups is their role, replacing one set by hand under Members;
- someone in a mapped group who was invited joins at once, with no invitation to accept;
- someone in a mapped group who is not a member or an invitee joins only on a server with a single organisation, or
  when the operator sets `AGENTCANVAS_SSO_GROUPS_ADD_MEMBERS=true`. With several organisations one organisation's table
  must not enrol people another organisation brought (an admin could map a claim every token carries);
- a token with none of the mapped groups **keeps** the person's role (the default), or **removes** them from the
  organisation if you choose that;
- a change that would leave the organisation without an admin who has signed in is skipped, so the provider can
  never lock you out of your own organisation.

Each change is in the audit log (`sso_role_sync`, `sso_member_removed`). Clear the table to manage roles under Members
again. In Matura mode roles come from Matura and this setting is not offered.

## Provisioning from your directory (SCIM)

Where people sign in with OpenID Connect or SAML, an admin can let the identity provider keep the member list in step
with the directory over **SCIM 2.0** (Okta, Entra ID, OneLogin and others). Under **Settings › Organisation › General ›
Provisioning**, **Create token**, copy it (it is shown once) and give it to the provider as a bearer token, with the base
URL shown there (`https://<your AgentCanvas>/api/scim/v2`). **Replace token** stops the old one at once; **Switch off**
turns SCIM off.

What the provider can do:

| In the directory | In AgentCanvas |
|---|---|
| Assign a user to the app | Adds the person (matched by email, `userName`) as a member with the `viewer` role. Someone who already belongs to another organisation still has to accept, as with an invitation. |
| Deactivate a user (`active: false`) | Suspends the membership: no access and their API tokens stop, but nothing is deleted. Reactivating restores it. |
| Change a user's address (`userName`) | Someone invited who has not signed in yet gets the new address. For someone who has, it is refused (`409`), and the rest of the change is applied: their address follows their sign-in, and changes here when they next sign in with the new one. |
| Remove a user | Removes the membership (the account stays: they may belong to other organisations). |
| Push a group with members | Members get the role the group's **name** has in the groups table (see above); a person in several groups gets the strongest, and `viewer` when none gives one. |
| Remove a group | Its members lose the role it gave. |

Everything is limited to this organisation: the token cannot see or change another one's people. A person nobody
pushes, such as the first admin, keeps their role. Changes the provider asks for that would leave the organisation without
an admin who has signed in are refused for users (the provider shows an error) and skipped for group-driven roles.
Every change is in the audit log without a person, marked `scim`. Supported: `Users` and `Groups` with `GET` (filter
`attribute eq "value"`, `startIndex`, `count`), `POST`, `PUT`, `PATCH` and `DELETE`, and the `ServiceProviderConfig`,
`ResourceTypes` and `Schemas` documents; bulk, sorting and ETags are not. In Matura mode members come from Matura and
SCIM is off.

## Allowed networks

An admin can limit where the organisation can be used from: **Settings › Organisation › Security › Allowed
networks** takes one address (`203.0.113.7`) or network (`203.0.113.0/24`, IPv6 too) per line, up to 100. With a list,
every request that acts in the organisation must come from one of them, whatever it carries: a person's sign-in, a
personal API token, a workload's identity token traded for one, a deployment key (also over MCP and A2A, whose public
cards and sign-in metadata follow the list too), a share link, a form, a run summary link, an approval e-mail's Approve
or Deny link or the SCIM token. Anything else gets
`403` with the address it came from (problem type `…/errors/network-not-allowed`). An empty list, the default,
accepts any address. Webhook triggers are not covered: the services that send them do not have fixed addresses, and
their signature already proves who sent them.

- The page shows **your address** as the server sees it, and saving a list that leaves it out is refused, so an
  admin cannot lock themselves out by mistake.
- A request outside the list is refused before its key or token is checked, so keys cannot be tried from outside.
- Other organisations on the same server are not affected; a person in several organisations is limited only while
  acting in the one with the list.
- The address is the one the audit log records. With a load balancer in front of AgentCanvas, the operator lists it
  in `TRUSTED_PROXIES`, or every request seems to come from it ([Operations](operations.md)).
- Locked out anyway (your address changed)? The operator sets `AGENTCANVAS_IGNORE_ORG_NETWORKS=true` and restarts,
  which switches every organisation's list off (the page says so) until you fix yours; then they unset it.
- Changes are in the audit log (`put_org_settings`).

## Multi-factor sign-in

An admin can require that the organisation's members sign in with a second factor: **Settings › Organisation ›
Security › Members must sign in with a second factor**. While they act in the organisation, a sign-in that does not
count as multi-factor is sent back to the identity provider to sign in again with one; other organisations a person
belongs to are not affected. What counts is the operator's choice (by default, the provider says `mfa` in the token's
`amr`; see [Multi-factor sign-in](deploy.md#multi-factor-sign-in)), and the operator can require it for the whole
server instead.

- To switch it on, sign in with a second factor first: the page refuses (and the box stays off) when your own sign-in
  does not count, so an admin cannot lock the organisation out. An API token cannot switch it on or off.
- Personal API tokens are not affected: they never pass through the identity provider, and they are made from a
  sign-in. Cap their lifetime too (see [API tokens](#api-tokens)) if that matters to you.
- Changes are in the audit log (`put_org_settings`).
- Needs sign-in through an identity provider (OpenID Connect or Matura); in local mode there is none.

## Audit log

**Settings › Audit log** (admins) records every change: who did it, what it touched, when and from where. Approvals record a
hash of exactly what was approved; publishing past a failed release gate records the reason given. Rows are kept
for 400 days by default. The entries are linked by a hash chain, so a changed or deleted entry can be found:
**Check integrity** on the page (or `GET /v1/org/audit/verify`) recomputes the whole log and lists any entry that
does not match ([Audit log](security.md#audit-log)). Sign-ins are in it too, and refused ones; reads are when the
organisation asks for them (**Reads in the audit log**: sensitive reads, or every read).

## Policies

![Policies page](img/policies.png)

Policies are organisation rules the editor and publishing enforce. Each policy has:

- a **scope**: *each step*, *each resource*, or *the workflow*;
- a **match** (CEL): which steps or resources it applies to, e.g. `resource.type == "model.chat"`;
- a **require** (CEL): what must hold, e.g. `resource.config.model in ["anthropic:claude-sonnet-5-5"]`;
- a **severity**: *error* or *warning*;
- optional **environments**, ticked from the organisation's own and `draft`: limit the rule to publishing to, e.g.,
  `prod`. A name the organisation does not have is refused; when an environment is removed later, the policies that
  name it say so in the list, because they no longer check anything there.

Two presets get you started:

| Preset | Rule |
|---|---|
| **Writes need approval** | every step's external writes are gated by a human: `node.effects.all(e, e.effect != "external_write" \|\| e.gated)` |
| **Approved models in prod** | in `prod`, chat models must come from an approved list |

Another rule worth having when builders are not admins: no tool or remote agent may reach your private network (the
database, internal services) unless an admin adds it. Scope *each resource*, match
`resource.type in ["tool.http", "agent.a2a"]`, require
`!has(resource.config.allow_private_network) || !resource.config.allow_private_network`
(and the same with scope *each step* and `node.type == "agent.a2a"` for remote-agent steps).

Names you can use: `node` (`type`, `config`, `effects`, `ungated`, `models`, `tools`), `resource`, `workflow`,
`env`.

Admins can **Switch off** a policy without deleting it. Broken policies show in the editor's Problems dock (`E095`; `W095` for environment-only rules), steps inside
subgraphs included, and **publishing** is refused until every applicable policy holds.

### Policies when a run starts

Policies are also checked every time a run starts, whatever starts it: the editor, a test, a schedule, a webhook, an
event, a deployment's API, MCP, A2A or AG-UI endpoint, or a share link. The check uses the workflow as that run
executes it and the run's environment (a deployment's own, such as `prod`; drafts meet the policies without
environments and those that name `draft`: a policy for `prod` and `draft` also covers a
[trigger that runs the draft](publish.md#what-a-trigger-runs)). So a policy added after a version was published applies to that version's next run too. Each policy
says what happens, under **At run start**:

| Setting | What a run that breaks the policy does |
|---|---|
| **block** (the default for a new policy) | It does not start. The answer is `422` with the problem type `policy-refused`, naming the policies (`policies`) and what breaks them (`errors`); a caller outside the organisation (an API key, a share page, a form, a webhook) gets the same status without the names. Schedules note it on the trigger and count it as a failure. A policy at *warning* severity only warns. A rule that cannot be checked blocks (fail closed). |
| **warn** | It runs. Its first events include one `ac.policy` event listing each breach (policy, code, message, step). |
| **off** | Nothing at run start: the editor and publishing only. |

Policies made before this check existed were set to **warn** on upgrade, so no run that worked before is refused, and
they go on warning until an admin decides otherwise. Under each policy that only warns, the page tells admins since when,
and what blocking would refuse as things are now: the live deployments and drafts whose next run breaks it, with what
breaks it. **Block from now on** makes it block (`GET /v1/org/policies/blocking-preview` gives the same list; it reads up
to 1,000 live deployments and 1,000 drafts, and says when there are more). The **Live** page marks a deployment whose
published version breaks a policy as it is now (**Policy drift**). Each server reads changed policies within a few
seconds (the one you saved on at once). A run continued on another server after a restart is not checked again.
Refused runs also send the `run.refused` [event](events.md).

### Approved models and connectors

Under the policies, **Approved models and connectors** keeps two lists, and a list of blocked models. An empty list approves everything of its kind. [Settings › Models](models.md#approving-and-blocking-models) approves and blocks one model at a time on the same lists.

- **Models**: `provider:model` names, or a prefix ending in `*` (`anthropic:*`). Every model a block may call counts:
  its model, its backup models and the models it may pick the cheapest of.
- **Connectors**: app connectors and business connectors by their gallery or connector id (`github`, `slack`), or
  an app connector by the host of its address (`mcp.example.com`, or `*.example.com` for every subdomain). A local
  (stdio) app connector is approved only by the id of the gallery entry it starts.
- **Blocked models**: refused whatever the models list says (an exception to `anthropic:*`), or while no list is
  kept. Same patterns.
- **Python packages** (shown when the server installs only approved packages,
  `AGENTCANVAS_SANDBOX_DEPENDENCIES=allowlist`): what a project's `requirements.txt` may install into the sandbox, a
  name (any version) or `name==1.2.3`. Here an empty list approves **none**, and the mode below does not apply: a
  package not on the list is never installed ([Python packages](workspace.md#python-packages)).

With **Refuse the run**, anything not on a list shows in the editor as an error (`E098` for a model, `E099` for a
connector or a business app's step), stops publishing, and is refused at run start; a business connector that is off
the list is also refused wherever else it is called (a trigger, a knowledge source, a test in Settings). With **Let it
run and note it**, the editor shows a warning (`W098`, `W099`), publishing goes on, and the run notes it in its
`ac.policy` event. It is the same for a workflow from a template, a wizard, a pack or an imported file. **Browse the MCP registry** says of each server whether the list allows it, and with the organisation's
*MCP registry* limit set to *approved connectors only* it lists no other
([Browse the MCP registry](agents-and-connectors.md#browse-the-mcp-registry)). `GET` and `PUT /v1/org/run-policy` read and change the lists (admins change them). Policies check what a workflow is, not what it spends: to limit spending for every run, draft and debug runs
included, set [spending caps](settings.md#spending-caps) for the organisation or a project.

## Organisation guards

**Settings › Safety** puts safety checks on every run they cover, whatever the workflow says: a builder cannot leave
them out. Each guard checks one thing at one stage:

| Stage | What it checks | When it blocks |
|---|---|---|
| **What people send in** (`input`) | Everything a request brings, before the run is saved: what a run starts with, the answer that continues a paused run, the context a run is given, and the tools and tool answers an application sends over AG-UI | The run does not start: `422` `policy-refused`, naming the guard in `policies` (code `E140` in `errors`), like a policy. Refused runs send the `run.refused` [event](events.md). |
| **What the AI sends out** (`output`) | The run's answer before it leaves, what a paused run shows the person it asks, and what a step is about to send: an e-mail, a message, a row, a web request | The run ends with an error (`guard_blocked`) that names the guard; a share link's visitor sees a polite message. A step is not sent and its run stops, naming the guard. |
| **What tools, app connectors and outside steps bring in** (`tool_result`) | Each tool's or app connector's answer, and its error, before the agent reads it, in every framework. Also what a step of the flow brings in: a business app's or MCP server's answer, a remote agent's (A2A), an agent's in your own code, and a web request's. A tool is checked inside its call, with its structured content: the run's events, traces, stored messages and tracing services get only what the guards let through | The agent is told the answer was withheld, and carries on. A step's field holds that note instead of the answer, and the flow goes on. |
| **What knowledge searches find** (`retrieval`) | Each passage a knowledge search finds, with its title and details | The passage is left out. |

**Checks with** the built-in checks (personal data, prompt injection, harmful content: the same as the safety
blocks), or an outside service through a **guard connection**: Microsoft Presidio, Amazon Bedrock Guardrails, Azure
AI Content Safety, or your own service (it receives `{"text", "stage"}` by `POST` and answers `{"flagged",
"categories", "reasons", "text"}`). **When it finds something** it stops it (*block*), hides what it found and lets
the rest through (*redact*: personal data, Presidio, Bedrock and your own service), or notes it and lets it through
(*flag*). A guard applies to the environments ticked (*Draft runs* for the editor's runs; none ticked: everywhere)
and the projects ticked (none: all). When an outside service does not answer in time, the guard stops the text
(safer) unless **Let the text through when the service cannot answer** is on. **Try** checks a sample text without
keeping it.

While a guard on answers covers a run, the deployment's API stream, share links and AG-UI show the run's steps and
then the checked answer, never text written before the check (as with a safety block in the workflow). Runs on
MCP and A2A answer with the checked result. What a pause asks its caller is checked too, wherever it is read; the
people who decide it in the Inbox see it as the step wrote it.

**What a guard reads.** Every text in the value, however deep: field names as well as their values, every message of a
conversation with its tool calls and other fields, the text of attached files (plain text, PDF, Word), and files sent
inside a value as `data:` URLs. Only what is plainly not text is left out: a message's role and type, and ids that look
like ids. Some limits:

- A text is checked to its end, in pieces for a service that takes only short texts. A value with more than two million
  characters, a single text with more than one million, or one nested more than 100 levels deep cannot be checked. It
  is treated like a service that does not answer: stopped, unless the guard lets texts through then.
- Pictures, audio, video and other binary files are not read. Use an outside service that reads them in front of the
  model.
- What a guard finds in a PDF, a Word file or an attached file cannot be hidden there, so *redact* stops it.
- A conversation's answer holds its earlier turns too. The new answer is stopped when it breaks a rule. What an earlier
  turn said is hidden or withheld in its place, so one bad turn does not stop the conversation. What the person has just
  sent comes back to them as they sent it.

**What tool checks do not cover.** They check answers where they come into the run. A remote agent (A2A), or an agent in
your own code, keeps its own tools to itself: only what it answers is checked. What a Script step or a custom block
returns is not checked here, since it is your project's own code; it is checked when it leaves, as part of the run's
answer. An exported app has none of these guards.

**What the guards decided** lists each decision of the last week (guard, stage, outcome, what kind of problem it found,
how long it took), never the text it checked, and counts them; the server also counts them as
`agentcanvas_guard_checks_total{stage, provider, outcome}`. Decisions are kept as long as conversations.
Everyone in the organisation sees the guards and their decisions; admins add, change, try and delete them, and every
change is in the audit log. A connection's keys are stored encrypted with the organisation's data key and never
shown again; to point a connection at another address, enter its key again. A connection a guard uses cannot be
deleted. The API is `/v1/org/guards` (`GET`, `POST`, `PUT /{id}`, `DELETE /{id}`, `POST /{id}/try`,
`GET /events`, `GET /options`) and `/v1/org/guard-connections` (`GET`, `POST`, `PATCH /{id}`, `DELETE /{id}`,
`POST /{id}/test`).
