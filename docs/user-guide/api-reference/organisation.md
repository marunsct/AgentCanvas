<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: organisation

The 60 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/exports/{token}`](#download_org_export) | `download_org_export` |
| [`DELETE /v1/org`](#delete_organization) | `delete_organization` |
| [`GET /v1/org/audit`](#audit_log) | `audit_log` |
| [`GET /v1/org/audit/verify`](#verify_audit_log) | `verify_audit_log` |
| [`GET /v1/org/deletion`](#organization_deletion) | `organization_deletion` |
| [`DELETE /v1/org/deletion`](#cancel_organization_deletion) | `cancel_organization_deletion` |
| [`GET /v1/org/encryption-key`](#get_encryption_key) | `get_encryption_key` |
| [`PUT /v1/org/encryption-key`](#put_encryption_key) | `put_encryption_key` |
| [`DELETE /v1/org/encryption-key`](#delete_encryption_key) | `delete_encryption_key` |
| [`POST /v1/org/encryption-key/rewrap`](#rewrap_encryption_key) | `rewrap_encryption_key` |
| [`POST /v1/org/end-users/erase`](#erase_end_user) | `erase_end_user` |
| [`POST /v1/org/end-users/export`](#export_end_user) | `export_end_user` |
| [`GET /v1/org/export`](#list_org_exports) | `list_org_exports` |
| [`POST /v1/org/export`](#create_org_export) | `create_org_export` |
| [`GET /v1/org/export/{export_id}`](#get_org_export) | `get_org_export` |
| [`POST /v1/org/export/{export_id}/link`](#create_org_export_link) | `create_org_export_link` |
| [`GET /v1/org/legal-holds`](#list_legal_holds) | `list_legal_holds` |
| [`POST /v1/org/legal-holds`](#create_legal_hold) | `create_legal_hold` |
| [`POST /v1/org/legal-holds/{legal_hold_id}/release`](#release_legal_hold) | `release_legal_hold` |
| [`GET /v1/org/members`](#list_members) | `list_members` |
| [`PUT /v1/org/members`](#set_member) | `set_member` |
| [`DELETE /v1/org/members/{user_id}`](#remove_member) | `remove_member` |
| [`POST /v1/org/members/{user_id}/erase`](#erase_member) | `erase_member` |
| [`GET /v1/org/members/{user_id}/export`](#export_member) | `export_member` |
| [`POST /v1/org/members/{user_id}/sign-out`](#sign_out_member) | `sign_out_member` |
| [`GET /v1/org/notifications`](#get_notifications) | `get_notifications` |
| [`PUT /v1/org/notifications`](#put_notifications) | `put_notifications` |
| [`POST /v1/org/notifications/test`](#test_notifications) | `test_notifications` |
| [`GET /v1/org/permissions`](#list_permissions) | `list_permissions` |
| [`GET /v1/org/policies`](#list_policies) | `list_policies` |
| [`POST /v1/org/policies`](#create_policy) | `create_policy` |
| [`GET /v1/org/policies/blocking-preview`](#preview_blocking_policies) | `preview_blocking_policies` |
| [`PUT /v1/org/policies/{policy_id}`](#replace_policy) | `replace_policy` |
| [`DELETE /v1/org/policies/{policy_id}`](#delete_policy) | `delete_policy` |
| [`GET /v1/org/roles`](#list_roles) | `list_roles` |
| [`POST /v1/org/roles`](#create_role) | `create_role` |
| [`PUT /v1/org/roles/{role_key}`](#update_role) | `update_role` |
| [`DELETE /v1/org/roles/{role_key}`](#delete_role) | `delete_role` |
| [`GET /v1/org/rotation`](#rotation_due) | `rotation_due` |
| [`GET /v1/org/run-policy`](#get_run_policy) | `get_run_policy` |
| [`PUT /v1/org/run-policy`](#put_run_policy) | `put_run_policy` |
| [`GET /v1/org/runs/holds`](#run_holds) | `run_holds` |
| [`POST /v1/org/runs/holds`](#hold_runs) | `hold_runs` |
| [`DELETE /v1/org/runs/holds/{hold_id}`](#release_run_hold) | `release_run_hold` |
| [`POST /v1/org/runs/stop`](#stop_all_runs) | `stop_all_runs` |
| [`GET /v1/org/scim`](#scim_status) | `scim_status` |
| [`POST /v1/org/scim/token`](#create_scim_token) | `create_scim_token` |
| [`DELETE /v1/org/scim/token`](#delete_scim_token) | `delete_scim_token` |
| [`GET /v1/org/settings`](#get_org_settings) | `get_org_settings` |
| [`PUT /v1/org/settings`](#put_org_settings) | `put_org_settings` |
| [`GET /v1/org/spending`](#org_spending) | `org_spending` |
| [`GET /v1/org/spending/caps`](#spending_caps) | `spending_caps` |
| [`GET /v1/org/webhook-event-types`](#webhook_event_types) | `webhook_event_types` |
| [`GET /v1/org/webhooks`](#list_webhooks) | `list_webhooks` |
| [`POST /v1/org/webhooks`](#create_webhook) | `create_webhook` |
| [`PATCH /v1/org/webhooks/{hook_id}`](#update_webhook) | `update_webhook` |
| [`DELETE /v1/org/webhooks/{hook_id}`](#delete_webhook) | `delete_webhook` |
| [`GET /v1/org/webhooks/{hook_id}/deliveries`](#list_deliveries) | `list_deliveries` |
| [`POST /v1/org/webhooks/{hook_id}/deliveries/{delivery_id}/redeliver`](#redeliver) | `redeliver` |
| [`POST /v1/org/webhooks/{hook_id}/test`](#test_webhook) | `test_webhook` |

## `GET /v1/exports/{token}` { #download_org_export }

Download an organisation export through its link, once.

- **Sign-in:** the link's token, in the address
- **Clients:** Python `download_org_export`, TypeScript `downloadOrgExport`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `token` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | any; any (`application/zip`) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/org` { #delete_organization }

Delete the organisation with everything in it (admins, with a real sign-in). It is suspended at once: every
sign-in, API token, deployment key, share link and run is refused, and the runs in flight stop. After the grace
period (`AGENTCANVAS_ORG_DELETION_GRACE_DAYS`, 7 days by default) a background job deletes its data for good;
until then an admin can take it back (`DELETE /v1/org/deletion`) and export the data.

- **Sign-in:** permission `org.delete` (built-in roles from admin up)
- **Clients:** Python `delete_organization`, TypeScript `deleteOrganization`

**Body** (`application/json`, required): [`DeleteOrgIn`](schemas.md#deleteorgin)

| Field | Type | Required | Description |
|---|---|---|---|
| `confirm` | string | yes | the organisation's name, typed exactly as it is shown |
| `reason` | string | yes | why, for the audit log |

| Answer | Meaning | Body |
|---|---|---|
| `202` | Successful Response | [`DeletionOut`](schemas.md#deletionout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/audit` { #audit_log }

The organisation's audit log, newest first, a page at a time (the next page's cursor: `X-Next-Cursor`,
`Link`).

- **Sign-in:** permission `audit.read` (built-in roles from admin up)
- **Clients:** Python `audit_log` (every page: `iter_audit_log`), TypeScript `auditLog`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `action` | query | string or null |  | e.g. publish, decide, put_secret |
| `actor_id` | query | string or null |  |  |
| `target` | query | string or null |  | matches part of the target, e.g. a workflow id |
| `before` | query | integer or null |  | **Deprecated.** page: entries older than this id; use `cursor` |
| `since` | query | string (date-time) or null |  | entries at or after this time |
| `until` | query | string (date-time) or null |  | entries before this time |
| `limit` | query | integer |  |  |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`AuditOut`](schemas.md#auditout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/audit/verify` { #verify_audit_log }

Check the organisation's audit log against its hash chain (admins): every entry is recomputed, so an entry
changed or deleted after it was written shows. It reads the whole log: a long one takes a while.

- **Sign-in:** permission `audit.read` (built-in roles from admin up)
- **Clients:** Python `verify_audit_log`, TypeScript `verifyAuditLog`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`AuditVerifyOut`](schemas.md#auditverifyout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/deletion` { #organization_deletion }

Whether the organisation is waiting to be deleted, and when that happens (admins).

- **Sign-in:** permission `org.delete` (built-in roles from admin up)
- **Clients:** Python `organization_deletion`, TypeScript `organizationDeletion`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`DeletionOut`](schemas.md#deletionout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/org/deletion` { #cancel_organization_deletion }

Take the deletion back during its grace period: the organisation opens again as it was. Runs the deletion
stopped stay stopped.

- **Sign-in:** permission `org.delete` (built-in roles from admin up)
- **Clients:** Python `cancel_organization_deletion`, TypeScript `cancelOrganizationDeletion`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`DeletionOut`](schemas.md#deletionout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/encryption-key` { #get_encryption_key }

Which key wraps the organisation's data key, and whether it can be unwrapped now.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_encryption_key`, TypeScript `getEncryptionKey`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`EncryptionKeyOut`](schemas.md#encryptionkeyout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/org/encryption-key` { #put_encryption_key }

Use the organisation's own key: it wraps and unwraps a test value first, then wraps the data key (nothing
else is re-encrypted). 422 saying why when the key cannot be used; nothing changes then.

- **Sign-in:** permission `org.settings` (built-in roles from admin up)
- **Clients:** Python `put_encryption_key`, TypeScript `putEncryptionKey`

**Body** (`application/json`, required): [`EncryptionKeyIn`](schemas.md#encryptionkeyin)

| Field | Type | Required | Description |
|---|---|---|---|
| `key` | string | yes | aws:arn:aws:kms:&lt;region&gt;:&lt;account&gt;:key/&lt;id&gt;, gcp:projects/…/cryptoKeys/&lt;name&gt;, azure:https://&lt;vault&gt;.vault.azure.net/keys/&lt;name&gt; or vault:&lt;transit mount&gt;/&lt;key&gt; |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`EncryptionKeyOut`](schemas.md#encryptionkeyout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/org/encryption-key` { #delete_encryption_key }

Go back to the server's master key (the organisation's own key must still work to unwrap the data key).

- **Sign-in:** permission `org.settings` (built-in roles from admin up)
- **Clients:** Python `delete_encryption_key`, TypeScript `deleteEncryptionKey`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`EncryptionKeyOut`](schemas.md#encryptionkeyout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/org/encryption-key/rewrap` { #rewrap_encryption_key }

Wrap the data key again with the key in use: after rotating the organisation's own key, so the newest
version wraps it (the old version may then be disabled).

- **Sign-in:** permission `org.settings` (built-in roles from admin up)
- **Clients:** Python `rewrap_encryption_key`, TypeScript `rewrapEncryptionKey`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`EncryptionKeyOut`](schemas.md#encryptionkeyout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/org/end-users/erase` { #erase_end_user }

Erase an end user of the organisation's deployments (GDPR Art. 17), by the `user_id` the deployment API was
sent: their conversations (with checkpoints, feedback and search index), long-term memories and the files their
runs used. Of one deployment, or of every one. Admins; a deployment's key can do the same for its own end users
(`POST /v1/deployments/{id}/end-users/erase`).

- **Sign-in:** permission `data.export` (built-in roles from admin up)
- **Clients:** Python `erase_end_user`, TypeScript `eraseEndUser`

**Body** (`application/json`, required): [`EndUserIn`](schemas.md#enduserin)

| Field | Type | Required | Description |
|---|---|---|---|
| `deployment_id` | string or null |  | only this deployment's end user; null: every deployment |
| `reason` | string | yes | why (the request you are answering), for the audit log |
| `user_id` | string | yes | the `user_id` the deployment API was sent |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ErasedEndUserOut`](schemas.md#erasedenduserout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/org/end-users/export` { #export_end_user }

An end user's data as JSON (GDPR Art. 15 and 20), by the `user_id` the deployment API was sent: their
conversations with each run's input, answer and steps, long-term memories and the files their runs used (names
and sizes). Admins; audited (the log names them by a hash).

- **Sign-in:** permission `data.export` (built-in roles from admin up)
- **Clients:** Python `export_end_user`, TypeScript `exportEndUser`

**Body** (`application/json`, required): [`EndUserIn`](schemas.md#enduserin)

| Field | Type | Required | Description |
|---|---|---|---|
| `deployment_id` | string or null |  | only this deployment's end user; null: every deployment |
| `reason` | string | yes | why (the request you are answering), for the audit log |
| `user_id` | string | yes | the `user_id` the deployment API was sent |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | any |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/export` { #list_org_exports }

The organisation's exports, newest first.

- **Sign-in:** permission `data.export` (built-in roles from admin up)
- **Clients:** Python `list_org_exports` (every page: `iter_list_org_exports`), TypeScript `listOrgExports`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `limit` | query | integer |  | at most this many |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`ExportOut`](schemas.md#exportout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/org/export` { #create_org_export }

Export everything the organisation holds (admins, with a real sign-in): a zip of NDJSON files (projects,
workflows and versions, deployments without keys, conversations with their runs and events, memories, files,
datasets, evaluations, the audit log...), the attached files and the workspaces. A background job builds it;
poll `GET /v1/org/export/{id}` until it is `ready`, then make a download link. Also during a deletion's grace
period.

- **Sign-in:** permission `data.export` (built-in roles from admin up)
- **Clients:** Python `create_org_export`, TypeScript `createOrgExport`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

| Answer | Meaning | Body |
|---|---|---|
| `202` | Successful Response Headers: `Idempotency-Replayed`. | [`ExportOut`](schemas.md#exportout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/export/{export_id}` { #get_org_export }

Get Org Export

- **Sign-in:** permission `data.export` (built-in roles from admin up)
- **Clients:** Python `get_org_export`, TypeScript `getOrgExport`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `export_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ExportOut`](schemas.md#exportout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/org/export/{export_id}/link` { #create_org_export_link }

A link that downloads the built export once, within 15 minutes, without signing in (so a browser or `curl`
can fetch it). A new link replaces the one before. After the download the archive is deleted.

- **Sign-in:** permission `data.export` (built-in roles from admin up)
- **Clients:** Python `create_org_export_link`, TypeScript `createOrgExportLink`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `export_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ExportLinkOut`](schemas.md#exportlinkout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/legal-holds` { #list_legal_holds }

The organisation's legal holds in force (with `released`, those released before too), newest first.

- **Sign-in:** permission `legal.hold` (built-in roles from admin up)
- **Clients:** Python `list_legal_holds` (every page: `iter_list_legal_holds`), TypeScript `listLegalHolds`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `next_cursor` in the body

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `released` | query | boolean |  | also the holds released before |
| `limit` | query | integer |  |  |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`LegalHoldPage`](schemas.md#legalholdpage) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/org/legal-holds` { #create_legal_hold }

Place a legal hold: from now on retention, data-subject erasure and deletions leave what it covers alone, until
it is released. Holding the organisation (or anything in it) also keeps the organisation from being deleted, and
stops a deletion already scheduled. Audited with its reason.

- **Sign-in:** permission `legal.hold` (built-in roles from admin up)
- **Clients:** Python `create_legal_hold`, TypeScript `createLegalHold`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`LegalHoldIn`](schemas.md#legalholdin)

| Field | Type | Required | Description |
|---|---|---|---|
| `reason` | string | yes | the matter, for the audit log and whoever reads the list |
| `scope` | one of `"org"`, `"project"`, `"workflow"`, `"deployment"`, `"user"`, `"end_user"` | yes | org: everything in the organisation; project, workflow, deployment: what it holds; user: a member's (or a former member's) data; end_user: a deployment end user's, by the `user_id` the deployment API was sent, in every deployment |
| `target_id` | string or null |  | what is held: its id (none for the organisation) |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`LegalHoldOut`](schemas.md#legalholdout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/org/legal-holds/{legal_hold_id}/release` { #release_legal_hold }

Release a legal hold: what only it kept follows retention again, and may be erased or deleted. Releasing one
already released changes nothing. Audited with its reason.

- **Sign-in:** permission `legal.hold` (built-in roles from admin up)
- **Clients:** Python `release_legal_hold`, TypeScript `releaseLegalHold`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `legal_hold_id` | path | string | yes |  |

**Body** (`application/json`, required): [`ReleaseIn`](schemas.md#releasein)

| Field | Type | Required | Description |
|---|---|---|---|
| `reason` | string | yes | why the hold ends (the matter closed, say), for the audit log |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`LegalHoldOut`](schemas.md#legalholdout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/members` { #list_members }

The organisation's members; a page at a time with `limit` and `cursor` (`X-Next-Cursor`, `Link`).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_members` (every page: `iter_list_members`), TypeScript `listMembers`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `limit` | query | integer or null |  | at most this many (default: every member) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`MemberOut`](schemas.md#memberout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/org/members` { #set_member }

Invite someone by email or change their role. Invitations take effect at their first verified sign-in.

- **Sign-in:** permission `members.manage` (built-in roles from admin up)
- **Clients:** Python `set_member`, TypeScript `setMember`

**Body** (`application/json`, required): [`MemberIn`](schemas.md#memberin)

| Field | Type | Required | Description |
|---|---|---|---|
| `email` | string | yes |  |
| `role` | string | yes | a built-in role, a ready-made one (auditor, publisher) or the organisation's |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`MemberOut`](schemas.md#memberout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/org/members/{user_id}` { #remove_member }

Remove Member

- **Sign-in:** permission `members.manage` (built-in roles from admin up)
- **Clients:** Python `remove_member`, TypeScript `removeMember`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `user_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/org/members/{user_id}/erase` { #erase_member }

Erase a member (GDPR Art. 17): remove them, revoke their API tokens and app-connector sign-ins, delete their
long-term memories, Copilot chats and bulk runs (with each row's input), and, when asked, the conversations they
started. Their account's email and name are removed when they belong to no other organisation; audit entries keep
their id. Also for someone already removed who belongs nowhere else. Needs the permission `data.export` too, and, as
for removing, a role that can do no less than theirs. With a real sign-in.

- **Sign-in:** permission `members.manage` (built-in roles from admin up)
- **Clients:** Python `erase_member`, TypeScript `eraseMember`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `user_id` | path | string | yes |  |

**Body** (`application/json`, required): [`EraseMemberIn`](schemas.md#erasememberin)

| Field | Type | Required | Description |
|---|---|---|---|
| `conversations` | boolean |  | also delete the conversations they started and the files they attached Default `false`. |
| `reason` | string | yes | why (the request you are answering), for the audit log |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ErasedMemberOut`](schemas.md#erasedmemberout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/members/{user_id}/export` { #export_member }

A member's data in this organisation as JSON (GDPR Art. 15 and 20): their account, membership, API tokens
(never the secret), app-connector sign-ins, Copilot chats, the conversations they started with each run's input,
answer and steps, their decisions, long-term memories, files, bulk runs with each row's input and audit entries.
Admins; audited. Also for someone already removed who belongs nowhere else.

- **Sign-in:** permission `data.export` (built-in roles from admin up)
- **Clients:** Python `export_member`, TypeScript `exportMember`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `user_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | any |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/org/members/{user_id}/sign-out` { #sign_out_member }

Sign a member out everywhere (a lost laptop, a leaver whose removal waits): every web session of theirs ends,
and the identity provider's bearer tokens issued until now are refused. They can sign in again unless they are
also removed or blocked at the identity provider. Their API tokens are not affected (Settings &gt; API tokens).

- **Sign-in:** permission `members.manage` (built-in roles from admin up)
- **Clients:** Python `sign_out_member`, TypeScript `signOutMember`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `user_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`MemberSignedOut`](schemas.md#membersignedout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/notifications` { #get_notifications }

Where approval notifications go.

- **Sign-in:** permission `org.settings` (built-in roles from admin up)
- **Clients:** Python `get_notifications`, TypeScript `getNotifications`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`NotificationsOut`](schemas.md#notificationsout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/org/notifications` { #put_notifications }

Change where approval notifications go. Setting a webhook without a secret makes one, returned this once.

- **Sign-in:** permission `org.settings` (built-in roles from admin up)
- **Clients:** Python `put_notifications`, TypeScript `putNotifications`

**Body** (`application/json`, required): [`NotificationsIn`](schemas.md#notificationsin)

| Field | Type | Required | Description |
|---|---|---|---|
| `actions` | boolean or null |  |  |
| `digest` | boolean or null |  |  |
| `email` | boolean or null |  |  |
| `email_to` | array of string or null |  |  |
| `slack_url` | string or null |  |  |
| `teams_url` | string or null |  |  |
| `webhook_secret` | string or null |  |  |
| `webhook_url` | string or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`NotificationsSaved`](schemas.md#notificationssaved) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/org/notifications/test` { #test_notifications }

Send a sample notification on each channel that is on (e-mail to you), and say how each went.

- **Sign-in:** permission `org.settings` (built-in roles from admin up)
- **Clients:** Python `test_notifications`, TypeScript `testNotifications`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`TestResult`](schemas.md#testresult) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/permissions` { #list_permissions }

Every permission a role may have, weakest level first.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_permissions`, TypeScript `listPermissions`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`PermissionOut`](schemas.md#permissionout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/policies` { #list_policies }

The organisation's workflow policies, checked by the validator and when publishing.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_policies` (every page: `iter_list_policies`), TypeScript `listPolicies`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `limit` | query | integer or null |  | at most this many (default: all of them) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`PolicyOut`](schemas.md#policyout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/org/policies` { #create_policy }

Create Policy

- **Sign-in:** permission `policies.manage` (built-in roles from admin up)
- **Clients:** Python `create_policy`, TypeScript `createPolicy`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`PolicyIn`](schemas.md#policyin)

| Field | Type | Required | Description |
|---|---|---|---|
| `description` | string |  | shown with every violation Default `""`. |
| `enabled` | boolean |  | Default `true`. |
| `environments` | array of string |  | enforce only when publishing to these, and in their runs; 'draft' names the runs of a draft, a trigger's that names no environment included (empty: always, also in the editor) |
| `match` | string |  | CEL: which elements the policy is about Default `"true"`. |
| `name` | string | yes |  |
| `require` | string | yes | CEL: what must hold for each of them |
| `runtime` | one of `"off"`, `"warn"`, `"block"` |  | when a run starts: block refuses a run that breaks it, warn lets the run go on and notes the breach, off leaves it to the editor and publishing. Policies from before run-start checks warn Default `"block"`. |
| `scope` | one of `"node"`, `"resource"`, `"workflow"` |  | what each check is about: every step, every resource, or the workflow once Default `"node"`. |
| `severity` | one of `"error"`, `"warning"` |  | Default `"error"`. |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`PolicyOut`](schemas.md#policyout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/policies/blocking-preview` { #preview_blocking_policies }

What each policy that only warns at run start would refuse if it blocked, as the organisation's drafts and live
deployments are now (admins). Nothing changes: setting `runtime` to `block` is up to an admin.

- **Sign-in:** permission `policies.manage` (built-in roles from admin up)
- **Clients:** Python `preview_blocking_policies`, TypeScript `previewBlockingPolicies`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`PolicyPreviewOut`](schemas.md#policypreviewout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/org/policies/{policy_id}` { #replace_policy }

Replace Policy

- **Sign-in:** permission `policies.manage` (built-in roles from admin up)
- **Clients:** Python `replace_policy`, TypeScript `replacePolicy`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `policy_id` | path | string | yes |  |

**Body** (`application/json`, required): [`PolicyIn`](schemas.md#policyin)

| Field | Type | Required | Description |
|---|---|---|---|
| `description` | string |  | shown with every violation Default `""`. |
| `enabled` | boolean |  | Default `true`. |
| `environments` | array of string |  | enforce only when publishing to these, and in their runs; 'draft' names the runs of a draft, a trigger's that names no environment included (empty: always, also in the editor) |
| `match` | string |  | CEL: which elements the policy is about Default `"true"`. |
| `name` | string | yes |  |
| `require` | string | yes | CEL: what must hold for each of them |
| `runtime` | one of `"off"`, `"warn"`, `"block"` |  | when a run starts: block refuses a run that breaks it, warn lets the run go on and notes the breach, off leaves it to the editor and publishing. Policies from before run-start checks warn Default `"block"`. |
| `scope` | one of `"node"`, `"resource"`, `"workflow"` |  | what each check is about: every step, every resource, or the workflow once Default `"node"`. |
| `severity` | one of `"error"`, `"warning"` |  | Default `"error"`. |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`PolicyOut`](schemas.md#policyout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/org/policies/{policy_id}` { #delete_policy }

Delete Policy

- **Sign-in:** permission `policies.manage` (built-in roles from admin up)
- **Clients:** Python `delete_policy`, TypeScript `deletePolicy`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `policy_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/roles` { #list_roles }

The roles a member or project binding may have: the five built-in ones, the ready-made auditor and
publisher, then the organisation's own.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_roles`, TypeScript `listRoles`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`RoleOut`](schemas.md#roleout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/org/roles` { #create_role }

Define a role: a built-in base, plus the permissions it grants, minus those it denies. Nobody defines a role
that can do more than they can.

- **Sign-in:** permission `members.manage` (built-in roles from admin up)
- **Clients:** Python `create_role`, TypeScript `createRole`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`RoleIn`](schemas.md#rolein)

| Field | Type | Required | Description |
|---|---|---|---|
| `base` | one of `"admin"`, `"builder"`, `"reviewer"`, `"viewer"`, `"user"` | yes |  |
| `denies` | array of string |  |  |
| `description` | string |  | Default `""`. |
| `grants` | array of string |  |  |
| `key` | string | yes | lowercase letters, digits, - and _; members and bindings name the role by it |
| `name` | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`RoleOut`](schemas.md#roleout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/org/roles/{role_key}` { #update_role }

Change a role's name, description and permissions; its base stays. Its members get the change at once.

- **Sign-in:** permission `members.manage` (built-in roles from admin up)
- **Clients:** Python `update_role`, TypeScript `updateRole`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `role_key` | path | string | yes |  |

**Body** (`application/json`, required): [`RoleChange`](schemas.md#rolechange)

| Field | Type | Required | Description |
|---|---|---|---|
| `denies` | array of string |  |  |
| `description` | string or null |  |  |
| `grants` | array of string |  |  |
| `name` | string or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`RoleOut`](schemas.md#roleout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/org/roles/{role_key}` { #delete_role }

Delete a role nobody has (409 while a member or a project binding has it).

- **Sign-in:** permission `members.manage` (built-in roles from admin up)
- **Clients:** Python `delete_role`, TypeScript `deleteRole`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `role_key` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/rotation` { #rotation_due }

Rotation Due

- **Sign-in:** permission `tokens.manage` (built-in roles from admin up)
- **Clients:** Python `rotation_due`, TypeScript `rotationDue`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`RotationOut`](schemas.md#rotationout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/run-policy` { #get_run_policy }

The models and connectors the organisation approves: the editor flags others, publishing refuses them and a
run that uses one is refused (or, in warn mode, notes it) when it starts.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_run_policy`, TypeScript `getRunPolicy`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`RunPolicyOut`](schemas.md#runpolicyout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/org/run-policy` { #put_run_policy }

Change the approved models and connectors (admins). Checked at the next run start on this server, within a
few seconds on the others.

- **Sign-in:** permission `policies.manage` (built-in roles from admin up)
- **Clients:** Python `put_run_policy`, TypeScript `putRunPolicy`

**Body** (`application/json`, required): [`RunPolicyIn`](schemas.md#runpolicyin)

| Field | Type | Required | Description |
|---|---|---|---|
| `blocked` | array of string or null |  | models refused whatever the approved list says (provider:model, or a prefix ending in *) |
| `connectors` | array of string or null |  | app and business connectors by id (github, slack) or an app connector's host (mcp.example.com, *.example.com); []: every connector |
| `mode` | one of `"warn"`, `"block"` or null |  | block: a run using something not on a list is refused; warn: it goes on and notes it |
| `models` | array of string or null |  | provider:model names, or prefixes ending in * (anthropic:*); []: every model |
| `python_packages` | array of string or null |  | Python packages projects may install into the sandbox when the server allows only approved ones (AGENTCANVAS_SANDBOX_DEPENDENCIES=allowlist): a name (any version) or name==version; []: none |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`RunPolicyOut`](schemas.md#runpolicyout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/runs/holds` { #run_holds }

The holds on new runs in force now: while one is on, the runs it covers are refused when they start (409
`runs-held`), and schedules and webhooks skip.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `run_holds` (every page: `iter_run_holds`), TypeScript `runHolds`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `limit` | query | integer or null |  | at most this many (default: all of them) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`RunHoldOut`](schemas.md#runholdout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/org/runs/holds` { #hold_runs }

Hold new runs (admins) without stopping the ones in flight: of the organisation, or of one workflow or
deployment. Every server refuses them within 15 seconds (this one at once). Audited with its reason.

- **Sign-in:** permission `policies.manage` (built-in roles from admin up)
- **Clients:** Python `hold_runs`, TypeScript `holdRuns`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`RunHoldIn`](schemas.md#runholdin)

| Field | Type | Required | Description |
|---|---|---|---|
| `deployment_id` | string or null |  | hold only this deployment's runs |
| `reason` | string | yes | why, for the audit log and for whoever's run is refused |
| `until` | string (date-time) or null |  | when the hold ends by itself; null: when an admin releases it |
| `workflow_id` | string or null |  | hold only this workflow's runs (drafts and deployments) |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`RunHoldOut`](schemas.md#runholdout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/org/runs/holds/{hold_id}` { #release_run_hold }

Release a hold (admins): the runs it held back may start again (on other servers within 15 seconds).
Schedules catch up only on minutes they have not skipped.

- **Sign-in:** permission `policies.manage` (built-in roles from admin up)
- **Clients:** Python `release_run_hold`, TypeScript `releaseRunHold`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `hold_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`RunHoldOut`](schemas.md#runholdout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/org/runs/stop` { #stop_all_runs }

The kill switch (admins): stop every run in flight in the organisation, or of one deployment or workflow.
Audited with its reason. With `hold`, new runs of the same scope are also refused until an admin releases the
hold (`DELETE /v1/org/runs/holds/{hold_id}`) or `hold_until` passes.

- **Sign-in:** permission `runs.stop` (built-in roles from admin up)
- **Clients:** Python `stop_all_runs`, TypeScript `stopAllRuns`

**Body** (`application/json`, required): [`StopRunsIn`](schemas.md#stoprunsin)

| Field | Type | Required | Description |
|---|---|---|---|
| `deployment_id` | string or null |  | only the runs of this deployment |
| `hold` | boolean |  | also hold new runs of the same scope until an admin releases them (or `hold_until`) Default `false`. |
| `hold_until` | string (date-time) or null |  | with `hold`: when the hold ends by itself |
| `reason` | string | yes | why, for the audit log |
| `workflow_id` | string or null |  | only the runs of this workflow (drafts and deployments) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`StopRunsOut`](schemas.md#stoprunsout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/scim` { #scim_status }

Whether the identity provider may provision this organisation's members over SCIM 2.0 (admins).

- **Sign-in:** permission `tokens.manage` (built-in roles from admin up)
- **Clients:** Python `scim_status`, TypeScript `scimStatus`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ScimStatus`](schemas.md#scimstatus) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/org/scim/token` { #create_scim_token }

Make (or replace) the organisation's SCIM token. The old one stops working at once. Needs a real sign-in: the
SCIM token belongs to the organisation and would outlive a revoked API token.

- **Sign-in:** permission `tokens.manage` (built-in roles from admin up)
- **Clients:** Python `create_scim_token`, TypeScript `createScimToken`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`ScimCreated`](schemas.md#scimcreated) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/org/scim/token` { #delete_scim_token }

Switch SCIM off: the token stops working.

- **Sign-in:** permission `tokens.manage` (built-in roles from admin up)
- **Clients:** Python `delete_scim_token`, TypeScript `deleteScimToken`

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/settings` { #get_org_settings }

Organisation settings: its name, how long conversations are kept, and the server's other retentions.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_org_settings`, TypeScript `getOrgSettings`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`OrgSettingsOut`](schemas.md#orgsettingsout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/org/settings` { #put_org_settings }

Put Org Settings

- **Sign-in:** permission `org.settings` (built-in roles from admin up)
- **Clients:** Python `put_org_settings`, TypeScript `putOrgSettings`

**Body** (`application/json`, required): [`OrgSettings`](schemas.md#orgsettings)

| Field | Type | Required | Description |
|---|---|---|---|
| `environments` | array of string or null |  | where workflows are published; null: any name (dev, staging, prod offered) |
| `limits` | [`OrgLimits`](schemas.md#orglimits) or null |  | local MCP, rate limits, audit and memory retention: what is sent changes, null clears |
| `name` | string or null |  | the organisation's name |
| `retention_days` | integer or null |  | days a conversation is kept after its last activity; null = the server default, 0 = forever |
| `security` | [`OrgSecurity`](schemas.md#orgsecurity) or null |  | the IP allow-list, required multi-factor sign-in, private projects, separation of duties |
| `sso_groups` | [`GroupMapping`](schemas.md#groupmapping) or null |  | OIDC groups claim -&gt; roles, applied at sign-in; null: roles are set by hand |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`OrgSettingsOut`](schemas.md#orgsettingsout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/spending` { #org_spending }

What the organisation's runs spent in a period (UTC; a time without an offset is UTC): in total and per
project, workflow, person (who started the conversation) and deployment, with tokens and cache hits. Read
from the database's read-only copy when there is one (AGENTCANVAS_DATABASE_READ_URL).

- **Sign-in:** permission `spending.read` (built-in roles from admin up)
- **Clients:** Python `org_spending`, TypeScript `orgSpending`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `since` | query | string (date-time) or null |  | runs started at or after this time (default: 30 days ago) |
| `until` | query | string (date-time) or null |  | runs started before this time (default: now) |
| `limit` | query | integer |  | entries in each list, biggest spenders first |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`SpendingOut`](schemas.md#spendingout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/spending/caps` { #spending_caps }

The organisation's and its projects' spending caps, and what each spent today and this month (UTC): runs of
every kind, what conversations deleted since had spent, the Copilot and AI judges.

- **Sign-in:** permission `spending.read` (built-in roles from admin up)
- **Clients:** Python `spending_caps`, TypeScript `spendingCaps`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`SpendingCapsOut`](schemas.md#spendingcapsout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/webhook-event-types` { #webhook_event_types }

Every event type a webhook can get, with what it means.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `webhook_event_types`, TypeScript `webhookEventTypes`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`WebhookEventTypeOut`](schemas.md#webhookeventtypeout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/webhooks` { #list_webhooks }

The organisation's event webhooks.

- **Sign-in:** permission `org.settings` (built-in roles from admin up)
- **Clients:** Python `list_webhooks`, TypeScript `listWebhooks`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`WebhookOut`](schemas.md#webhookout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/org/webhooks` { #create_webhook }

Add an event webhook; its signing secret is returned this once.

- **Sign-in:** permission `org.settings` (built-in roles from admin up)
- **Clients:** Python `create_webhook`, TypeScript `createWebhook`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`WebhookIn`](schemas.md#webhookin)

| Field | Type | Required | Description |
|---|---|---|---|
| `active` | boolean |  | Default `true`. |
| `description` | string |  | Default `""`. |
| `project_id` | string or null |  |  |
| `types` | array of string | yes |  |
| `url` | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`WebhookSaved`](schemas.md#webhooksaved) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PATCH /v1/org/webhooks/{hook_id}` { #update_webhook }

Change an event webhook; `new_secret` replaces its signing secret, returned this once.

- **Sign-in:** permission `org.settings` (built-in roles from admin up)
- **Clients:** Python `update_webhook`, TypeScript `updateWebhook`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `hook_id` | path | string | yes |  |

**Body** (`application/json`, required): [`WebhookPatch`](schemas.md#webhookpatch)

| Field | Type | Required | Description |
|---|---|---|---|
| `active` | boolean or null |  |  |
| `description` | string or null |  |  |
| `new_secret` | boolean |  | replace the signing secret (the old one stops at once) Default `false`. |
| `project_id` | string or null |  |  |
| `types` | array of string or null |  |  |
| `url` | string or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`WebhookSaved`](schemas.md#webhooksaved) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/org/webhooks/{hook_id}` { #delete_webhook }

Delete an event webhook and its delivery log.

- **Sign-in:** permission `org.settings` (built-in roles from admin up)
- **Clients:** Python `delete_webhook`, TypeScript `deleteWebhook`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `hook_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/webhooks/{hook_id}/deliveries` { #list_deliveries }

The webhook's deliveries, newest first (kept 30 days), a page at a time (the next page's cursor:
`X-Next-Cursor`, `Link`).

- **Sign-in:** permission `org.settings` (built-in roles from admin up)
- **Clients:** Python `list_deliveries` (every page: `iter_list_deliveries`), TypeScript `listDeliveries`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `hook_id` | path | string | yes |  |
| `status` | query | string or null |  |  |
| `before` | query | string (date-time) or null |  | **Deprecated.** page: deliveries made before this time; use `cursor` |
| `limit` | query | integer |  |  |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`WebhookDeliveryOut`](schemas.md#webhookdeliveryout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/org/webhooks/{hook_id}/deliveries/{delivery_id}/redeliver` { #redeliver }

Send a delivery's event again, now, as a new delivery with the same event `id`.

- **Sign-in:** permission `org.settings` (built-in roles from admin up)
- **Clients:** Python `redeliver`, TypeScript `redeliver`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `hook_id` | path | string | yes |  |
| `delivery_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`WebhookDeliveryOut`](schemas.md#webhookdeliveryout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/org/webhooks/{hook_id}/test` { #test_webhook }

Send a `webhook.test` event now and say how it went (tried again later like any delivery, if it failed).

- **Sign-in:** permission `org.settings` (built-in roles from admin up)
- **Clients:** Python `test_webhook`, TypeScript `testWebhook`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `hook_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`WebhookDeliveryOut`](schemas.md#webhookdeliveryout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
