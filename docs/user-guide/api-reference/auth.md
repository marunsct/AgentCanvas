<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: auth

The 19 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`POST /v1/auth/backchannel-logout`](#backchannel_logout) | `backchannel_logout` |
| [`GET /v1/auth/callback`](#auth_callback) | `auth_callback` |
| [`GET /v1/auth/config`](#auth_config) | `auth_config` |
| [`GET /v1/auth/login`](#auth_login) | `auth_login` |
| [`POST /v1/auth/logout`](#auth_logout) | `auth_logout` |
| [`POST /v1/auth/saml/acs`](#saml_acs) | `saml_acs` |
| [`GET /v1/auth/saml/login`](#saml_login) | `saml_login` |
| [`GET /v1/auth/saml/metadata`](#saml_metadata) | `saml_metadata` |
| [`GET /v1/auth/saml/slo`](#saml_slo_redirect) | `saml_slo_redirect` |
| [`POST /v1/auth/saml/slo`](#saml_slo_post) | `saml_slo_post` |
| [`GET /v1/me`](#me) | `me` |
| [`GET /v1/me/export`](#export_me) | `export_me` |
| [`GET /v1/me/invitations`](#my_invitations) | `my_invitations` |
| [`DELETE /v1/me/invitations/{org_id}`](#decline_invitation) | `decline_invitation` |
| [`POST /v1/me/invitations/{org_id}/accept`](#accept_invitation) | `accept_invitation` |
| [`PUT /v1/me/preferences`](#put_preferences) | `put_preferences` |
| [`GET /v1/me/sessions`](#my_sessions) | `my_sessions` |
| [`DELETE /v1/me/sessions`](#sign_out_everywhere) | `sign_out_everywhere` |
| [`DELETE /v1/me/sessions/{session_id}`](#end_my_session) | `end_my_session` |

## `POST /v1/auth/backchannel-logout` { #backchannel_logout }

The identity provider says someone signed out there (OpenID Connect Back-Channel Logout 1.0): the sessions of
that provider session (`sid`), or all of that person's (`sub`), end. Configure
`<public URL>/api/v1/auth/backchannel-logout` as the client's back-channel logout URL. Cookie sessions only.

- **Sign-in:** none: part of signing in
- **Clients:** Python `backchannel_logout`, TypeScript `backchannelLogout`

**Body** (`application/x-www-form-urlencoded`, required): [`Body_backchannel_logout_v1_auth_backchannel_logout_post`](schemas.md#body_backchannel_logout_v1_auth_backchannel_logout_post)

| Field | Type | Required | Description |
|---|---|---|---|
| `logout_token` | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | any |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/auth/callback` { #auth_callback }

Where the identity provider sends the browser back (cookie sessions): the code is exchanged, the ID token
checked, and a session started; then on to the page the sign-in started from.

- **Sign-in:** none: part of signing in
- **Clients:** Python `auth_callback`, TypeScript `authCallback`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `code` | query | string or null |  |  |
| `state` | query | string or null |  |  |
| `error` | query | string or null |  |  |
| `error_description` | query | string or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `302` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/auth/config` { #auth_config }

How the web app signs in: `dev` (no sign-in), `oidc` with the public client details, `matura` (the same,
plus the portal and the parameter that signs in to another organisation), or `saml` (cookie sessions: the web app
opens `/v1/auth/login`).

- **Sign-in:** none: part of signing in
- **Clients:** Python `auth_config`, TypeScript `authConfig`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`AuthConfig`](schemas.md#authconfig) |

## `GET /v1/auth/login` { #auth_login }

Sign in to the web app (cookie sessions): off to the identity provider (code flow with PKCE), back at
`/v1/auth/callback`. `prompt=login` and `acr_values` ask the provider for a fresh, stronger sign-in. In SAML
mode: an AuthnRequest instead (`/v1/auth/saml/login`), back at `/v1/auth/saml/acs`.

- **Sign-in:** none: part of signing in
- **Clients:** Python `auth_login`, TypeScript `authLogin`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `return_to` | query | string |  | the web app's page to come back to |
| `prompt` | query | one of `"login"`, `"select_account"`, `"consent"` or null |  |  |
| `acr_values` | query | string or null |  |  |
| `step` | query | boolean |  | asked again for a stronger sign-in (not asked a third time) |

| Answer | Meaning | Body |
|---|---|---|
| `302` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/auth/logout` { #auth_logout }

Sign out of the web app (cookie sessions): this session ends and its cookies are cleared. The answer names the
identity provider's sign-out page, when it has one, so the browser signs out there too (SAML: its single logout,
with a LogoutRequest). Needs X-CSRF-Token.

- **Sign-in:** none: part of signing in
- **Clients:** Python `auth_logout`, TypeScript `authLogout`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`LogoutOut`](schemas.md#logoutout) |

## `POST /v1/auth/saml/acs` { #saml_acs }

The assertion consumer service: the identity provider posts its answer here (HTTP-POST binding). A good,
signed assertion for this service that answers the sign-in this browser started starts a session; then on to the
page the sign-in started from. Anything else gets a short page saying why.

- **Sign-in:** none: part of signing in
- **Clients:** Python `saml_acs`, TypeScript `samlAcs`

**Body** (`application/x-www-form-urlencoded`, required): [`Body_saml_acs_v1_auth_saml_acs_post`](schemas.md#body_saml_acs_v1_auth_saml_acs_post)

| Field | Type | Required | Description |
|---|---|---|---|
| `RelayState` | string or null |  |  |
| `SAMLResponse` | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `302` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/auth/saml/login` { #saml_login }

Sign in with SAML: off to the identity provider with an AuthnRequest, back at `/v1/auth/saml/acs`.
`prompt=login` asks the provider for a fresh sign-in (ForceAuthn), `acr_values` for these authentication
contexts. `GET /v1/auth/login` comes here too in SAML mode.

- **Sign-in:** none: part of signing in
- **Clients:** Python `saml_login`, TypeScript `samlLogin`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `return_to` | query | string |  | the web app's page to come back to |
| `prompt` | query | string or null |  | sign in again at the provider |
| `acr_values` | query | string or null |  |  |
| `step` | query | boolean |  | asked again for a stronger sign-in (not asked a third time) |

| Answer | Meaning | Body |
|---|---|---|
| `302` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/auth/saml/metadata` { #saml_metadata }

This service's SAML metadata, for the identity provider: its entity id, the assertion consumer service
(HTTP-POST) and single logout addresses, and its signing certificate when it has one.

- **Sign-in:** none: part of signing in
- **Clients:** Python `saml_metadata`, TypeScript `samlMetadata`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response |  |

## `GET /v1/auth/saml/slo` { #saml_slo_redirect }

Single logout on the HTTP-Redirect binding. A LogoutRequest from the identity provider (its query string
signed) ends that person's sessions from that provider session, and the browser goes back with our
LogoutResponse; the provider's LogoutResponse to our own sign-out leads back to the app.

- **Sign-in:** none: part of signing in
- **Clients:** Python `saml_slo_redirect`, TypeScript `samlSloRedirect`

| Answer | Meaning | Body |
|---|---|---|
| `303` | Successful Response |  |

## `POST /v1/auth/saml/slo` { #saml_slo_post }

Single logout on the HTTP-POST binding: a signed LogoutRequest from the identity provider ends that person's
sessions from that provider session (the answer goes back to the provider); a LogoutResponse to our own sign-out
leads back to the app.

- **Sign-in:** none: part of signing in
- **Clients:** Python `saml_slo_post`, TypeScript `samlSloPost`

**Body** (`application/x-www-form-urlencoded`): [`Body_saml_slo_post_v1_auth_saml_slo_post`](schemas.md#body_saml_slo_post_v1_auth_saml_slo_post)

| Field | Type | Required | Description |
|---|---|---|---|
| `RelayState` | string or null |  |  |
| `SAMLRequest` | string or null |  |  |
| `SAMLResponse` | string or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `303` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/me` { #me }

The signed-in user, the organisation this request acts in and their role there.

- **Sign-in:** any signed-in person or token, for themselves
- **Clients:** Python `me`, TypeScript `me`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`MeOut`](schemas.md#meout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/me/export` { #export_me }

Your own data as JSON (GDPR Art. 15 and 20): your account and memberships, and in this organisation your API
tokens (never the secret), app-connector sign-ins, Copilot chats, the conversations you started with each run's
input, answer and steps, your decisions, long-term memories, files, bulk runs with each row's input and audit
entries. Audited.

- **Sign-in:** any signed-in person or token, for themselves
- **Clients:** Python `export_me`, TypeScript `exportMe`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | any |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/me/invitations` { #my_invitations }

Organisations that invited you while you belong to another one; joining needs your acceptance.

- **Sign-in:** any signed-in person or token, for themselves
- **Clients:** Python `my_invitations`, TypeScript `myInvitations`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`InvitationOut`](schemas.md#invitationout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/me/invitations/{org_id}` { #decline_invitation }

Decline Invitation

- **Sign-in:** any signed-in person or token, for themselves
- **Clients:** Python `decline_invitation`, TypeScript `declineInvitation`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `org_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/me/invitations/{org_id}/accept` { #accept_invitation }

Join the organisation; it becomes your default.

- **Sign-in:** any signed-in person or token, for themselves
- **Clients:** Python `accept_invitation`, TypeScript `acceptInvitation`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `org_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/me/preferences` { #put_preferences }

Save the signed-in person's preferences (merged: a field left out keeps its value).

- **Sign-in:** any signed-in person or token, for themselves
- **Clients:** Python `put_preferences`, TypeScript `putPreferences`

**Body** (`application/json`, required): [`Preferences`](schemas.md#preferences)

| Field | Type | Required | Description |
|---|---|---|---|
| `approval_email` | boolean or null |  | e-mail me when something waits for my decision in the Inbox, whatever the organisation's own notifications say; none: only what the organisation sends |
| `locale` | one of `"en"`, `"de"` or null |  | the web app's language; none: the organisation's default |
| `simple_mode` | boolean or null |  | the editor opens in Simple mode |
| `theme` | one of `"system"`, `"light"`, `"medium"`, `"dark"` or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`Preferences`](schemas.md#preferences) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/me/sessions` { #my_sessions }

Your web sessions (cookie sessions): where and when you signed in and last used each, newest first, with
those that ended in the last 30 days. Empty when the web app keeps its tokens itself (token sessions).

- **Sign-in:** any signed-in person or token, for themselves
- **Clients:** Python `my_sessions` (every page: `iter_my_sessions`), TypeScript `mySessions`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `limit` | query | integer or null |  | at most this many (default: all of them) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`SessionOut`](schemas.md#sessionout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/me/sessions` { #sign_out_everywhere }

Sign out everywhere: every web session of yours ends (with `others=true`, all but this one), and the identity
provider's bearer tokens issued until now are refused, so other browsers and scripts that use them must sign in
again. API tokens are not affected (revoke them under API tokens).

- **Sign-in:** any signed-in person or token, for themselves
- **Clients:** Python `sign_out_everywhere`, TypeScript `signOutEverywhere`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `others` | query | boolean |  | keep the session this request was made with |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`SignedOutOut`](schemas.md#signedoutout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/me/sessions/{session_id}` { #end_my_session }

End one of your web sessions (say, on a computer you no longer use).

- **Sign-in:** any signed-in person or token, for themselves
- **Clients:** Python `end_my_session`, TypeScript `endMySession`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `session_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
