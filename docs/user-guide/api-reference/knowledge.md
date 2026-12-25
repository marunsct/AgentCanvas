<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: knowledge

The 26 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/knowledge/{kb_id}`](#get_knowledge_base) | `get_knowledge_base` |
| [`PATCH /v1/knowledge/{kb_id}`](#update_knowledge_base) | `update_knowledge_base` |
| [`DELETE /v1/knowledge/{kb_id}`](#delete_knowledge_base) | `delete_knowledge_base` |
| [`GET /v1/knowledge/{kb_id}/documents`](#list_documents) | `list_documents` |
| [`POST /v1/knowledge/{kb_id}/documents`](#upload_documents) | `upload_documents` |
| [`POST /v1/knowledge/{kb_id}/documents/sitemap`](#add_sitemap) | `add_sitemap` |
| [`POST /v1/knowledge/{kb_id}/documents/text`](#add_text) | `add_text` |
| [`POST /v1/knowledge/{kb_id}/documents/url`](#add_url) | `add_url` |
| [`PATCH /v1/knowledge/{kb_id}/documents/{doc_id}`](#set_document_meta) | `set_document_meta` |
| [`DELETE /v1/knowledge/{kb_id}/documents/{doc_id}`](#delete_document) | `delete_document` |
| [`GET /v1/knowledge/{kb_id}/documents/{doc_id}/chunks`](#list_chunks) | `list_chunks` |
| [`POST /v1/knowledge/{kb_id}/recrawl`](#recrawl_now) | `recrawl_now` |
| [`PUT /v1/knowledge/{kb_id}/recrawl`](#set_recrawl) | `set_recrawl` |
| [`POST /v1/knowledge/{kb_id}/reindex`](#reindex_knowledge_base) | `reindex_knowledge_base` |
| [`POST /v1/knowledge/{kb_id}/search`](#search_knowledge) | `search_knowledge` |
| [`GET /v1/knowledge/{kb_id}/sources`](#list_knowledge_sources) | `list_knowledge_sources` |
| [`POST /v1/knowledge/{kb_id}/sources`](#create_knowledge_source) | `create_knowledge_source` |
| [`PATCH /v1/knowledge/{kb_id}/sources/{source_id}`](#update_knowledge_source) | `update_knowledge_source` |
| [`DELETE /v1/knowledge/{kb_id}/sources/{source_id}`](#delete_knowledge_source) | `delete_knowledge_source` |
| [`POST /v1/knowledge/{kb_id}/sources/{source_id}/sync`](#sync_knowledge_source) | `sync_knowledge_source` |
| [`GET /v1/knowledge/{kb_id}/unanswered`](#list_unanswered) | `list_unanswered` |
| [`DELETE /v1/knowledge/{kb_id}/unanswered`](#clear_unanswered) | `clear_unanswered` |
| [`GET /v1/projects/{project_id}/knowledge`](#list_knowledge_bases) | `list_knowledge_bases` |
| [`POST /v1/projects/{project_id}/knowledge`](#create_knowledge_base) | `create_knowledge_base` |
| [`GET /v1/projects/{project_id}/knowledge-defaults`](#get_knowledge_defaults) | `get_knowledge_defaults` |
| [`PUT /v1/projects/{project_id}/knowledge-defaults`](#put_knowledge_defaults) | `put_knowledge_defaults` |

## `GET /v1/knowledge/{kb_id}` { #get_knowledge_base }

Get Knowledge Base

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_knowledge_base`, TypeScript `getKnowledgeBase`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `kb_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`KnowledgeBaseOut`](schemas.md#knowledgebaseout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PATCH /v1/knowledge/{kb_id}` { #update_knowledge_base }

A new embedding model or chunking marks the knowledge base stale until it is reindexed.

- **Sign-in:** permission `knowledge.manage` (built-in roles from builder up)
- **Clients:** Python `update_knowledge_base`, TypeScript `updateKnowledgeBase`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `kb_id` | path | string | yes |  |

**Body** (`application/json`, required): [`KnowledgeBasePatch`](schemas.md#knowledgebasepatch)

| Field | Type | Required | Description |
|---|---|---|---|
| `chunking` | [`Chunking`](schemas.md#chunking) or null |  |  |
| `description` | string or null |  |  |
| `embedding` | [`Embedding`](schemas.md#embedding) or null |  |  |
| `name` | string or null |  |  |
| `rerank` | [`RerankSpec`](schemas.md#rerankspec) or null |  | the reranker its searches use; null removes it (left out: unchanged) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`KnowledgeBaseOut`](schemas.md#knowledgebaseout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/knowledge/{kb_id}` { #delete_knowledge_base }

Delete Knowledge Base

- **Sign-in:** permission `knowledge.manage` (built-in roles from builder up)
- **Clients:** Python `delete_knowledge_base`, TypeScript `deleteKnowledgeBase`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `kb_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/knowledge/{kb_id}/documents` { #list_documents }

List Documents

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_documents` (every page: `iter_list_documents`), TypeScript `listDocuments`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `kb_id` | path | string | yes |  |
| `limit` | query | integer or null |  | at most this many (default: all of them) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`DocumentOut`](schemas.md#documentout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/knowledge/{kb_id}/documents` { #upload_documents }

Upload files (multipart field `files`, up to 20 at a time, 20 MB each), in one transaction: a file that
cannot be read or added (unreadable, the same text twice, too many chunks) adds none of them.

- **Sign-in:** permission `knowledge.manage` (built-in roles from builder up)
- **Clients:** Python `upload_documents`, TypeScript `uploadDocuments`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `kb_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`multipart/form-data`, required): [`BodyUploadDocumentsV1KnowledgeKbIdDocumentsPost`](schemas.md#bodyuploaddocumentsv1knowledgekbiddocumentspost)

| Field | Type | Required | Description |
|---|---|---|---|
| `files` | array of string | yes | PDF, Word, HTML, Markdown, text, CSV or JSON files |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | array of [`DocumentOut`](schemas.md#documentout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/knowledge/{kb_id}/documents/sitemap` { #add_sitemap }

Add every page of a sitemap (up to 500, on the sitemap's own host) and keep following it: a re-crawl adds
its new pages and removes the ones that left it. Private and internal addresses are refused.

- **Sign-in:** permission `knowledge.manage` (built-in roles from builder up)
- **Clients:** Python `add_sitemap`, TypeScript `addSitemap`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `kb_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`SitemapIn`](schemas.md#sitemapin)

| Field | Type | Required | Description |
|---|---|---|---|
| `url` | string | yes | a sitemap.xml (or a sitemap index) on a public host |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`RecrawlResult`](schemas.md#recrawlresult) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/knowledge/{kb_id}/documents/text` { #add_text }

Add Text

- **Sign-in:** permission `knowledge.manage` (built-in roles from builder up)
- **Clients:** Python `add_text`, TypeScript `addText`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `kb_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`TextIn`](schemas.md#textin)

| Field | Type | Required | Description |
|---|---|---|---|
| `text` | string | yes |  |
| `title` | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`DocumentOut`](schemas.md#documentout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/knowledge/{kb_id}/documents/url` { #add_url }

Add a public web page or document by its address (private and internal addresses are refused).

- **Sign-in:** permission `knowledge.manage` (built-in roles from builder up)
- **Clients:** Python `add_url`, TypeScript `addUrl`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `kb_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`UrlIn`](schemas.md#urlin)

| Field | Type | Required | Description |
|---|---|---|---|
| `url` | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`DocumentOut`](schemas.md#documentout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PATCH /v1/knowledge/{kb_id}/documents/{doc_id}` { #set_document_meta }

Set a document's metadata: field names with text, numbers, true/false or lists of them, which a Search
knowledge step's filter matches. Searches see it at once.

- **Sign-in:** permission `knowledge.manage` (built-in roles from builder up)
- **Clients:** Python `set_document_meta`, TypeScript `setDocumentMeta`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `kb_id` | path | string | yes |  |
| `doc_id` | path | string | yes |  |

**Body** (`application/json`, required): [`DocumentPatch`](schemas.md#documentpatch)

| Field | Type | Required | Description |
|---|---|---|---|
| `meta` | object or null | yes | what a Search knowledge step's filter matches: {"team": "sales", "tags": ["policy"]}; null clears |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`DocumentOut`](schemas.md#documentout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/knowledge/{kb_id}/documents/{doc_id}` { #delete_document }

Delete Document

- **Sign-in:** permission `knowledge.manage` (built-in roles from builder up)
- **Clients:** Python `delete_document`, TypeScript `deleteDocument`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `kb_id` | path | string | yes |  |
| `doc_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/knowledge/{kb_id}/documents/{doc_id}/chunks` { #list_chunks }

How the document was split (200 chunks at a time).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_chunks` (every page: `iter_list_chunks`), TypeScript `listChunks`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `kb_id` | path | string | yes |  |
| `doc_id` | path | string | yes |  |
| `limit` | query | integer |  | at most this many |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`ChunkOut`](schemas.md#chunkout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/knowledge/{kb_id}/recrawl` { #recrawl_now }

Fetch the web pages and sitemaps now: changed pages are replaced, new sitemap pages added, gone ones removed.

- **Sign-in:** permission `knowledge.manage` (built-in roles from builder up)
- **Clients:** Python `recrawl_now`, TypeScript `recrawlNow`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `kb_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`RecrawlResult`](schemas.md#recrawlresult) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/knowledge/{kb_id}/recrawl` { #set_recrawl }

Fetch the knowledge base's web pages and sitemaps again every `every_hours` hours (null: never).

- **Sign-in:** permission `knowledge.manage` (built-in roles from builder up)
- **Clients:** Python `set_recrawl`, TypeScript `setRecrawl`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `kb_id` | path | string | yes |  |

**Body** (`application/json`, required): [`RecrawlIn`](schemas.md#recrawlin)

| Field | Type | Required | Description |
|---|---|---|---|
| `every_hours` | integer or null |  | fetch the web pages again this often; null turns it off |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`KnowledgeBaseOut`](schemas.md#knowledgebaseout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/knowledge/{kb_id}/reindex` { #reindex_knowledge_base }

Chunk and embed every document again with the knowledge base's current settings.

- **Sign-in:** permission `knowledge.manage` (built-in roles from builder up)
- **Clients:** Python `reindex_knowledge_base`, TypeScript `reindexKnowledgeBase`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `kb_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`KnowledgeBaseOut`](schemas.md#knowledgebaseout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/knowledge/{kb_id}/search` { #search_knowledge }

What a Search knowledge block with these settings would find in a run you start: of the documents synced with
their permissions, only those you may open in the app.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `search_knowledge`, TypeScript `searchKnowledge`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `kb_id` | path | string | yes |  |

**Body** (`application/json`, required): [`SearchIn`](schemas.md#searchin)

| Field | Type | Required | Description |
|---|---|---|---|
| `filter` | object or null |  | only documents whose metadata matches: {field: value or [values]} |
| `min_score` | number |  | 0-1 in every mode (see the guide) Default `0.0`. |
| `mode` | one of `"hybrid"`, `"semantic"`, `"keyword"` |  | Default `"hybrid"`. |
| `query` | string | yes |  |
| `rerank` | boolean |  | with the knowledge base's reranker, when it has one Default `true`. |
| `top_k` | integer |  | Default `5`. |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`SearchOut`](schemas.md#searchout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/knowledge/{kb_id}/sources` { #list_knowledge_sources }

The folders and buckets the knowledge base keeps in step with.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_knowledge_sources` (every page: `iter_list_knowledge_sources`), TypeScript `listKnowledgeSources`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `kb_id` | path | string | yes |  |
| `limit` | query | integer or null |  | at most this many (default: all of them) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`SourceOut`](schemas.md#sourceout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/knowledge/{kb_id}/sources` { #create_knowledge_source }

Follow a Google Drive folder (and the folders in it) or an S3 bucket prefix. Nothing is fetched until it
syncs: Sync now, or every `every_hours` hours.

- **Sign-in:** permission `knowledge.manage` (built-in roles from builder up)
- **Clients:** Python `create_knowledge_source`, TypeScript `createKnowledgeSource`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `kb_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`SourceIn`](schemas.md#sourcein)

| Field | Type | Required | Description |
|---|---|---|---|
| `config` | object | yes | google_drive: {"folder_id"}; sharepoint: {"drive_id", "folder_id" (optional)}; s3: {"bucket", "region", "prefix", "endpoint", "path_style", "access_key_id": {"$secret": NAME}, "secret_access_key": {"$secret": NAME}} |
| `connector` | string | yes | google_drive or sharepoint (or another connector that is a knowledge source), or s3 for an S3-compatible bucket |
| `every_hours` | integer or null |  | sync this often; null: by hand only |
| `mirror_permissions` | boolean |  | runs a person started find only the files that person may open in the app (not for s3) Default `false`. |
| `name` | string |  | what the source is called here (the folder's name) Default `""`. |
| `service_access` | one of `"everyone"`, `"all"` |  | with mirror_permissions, what runs no person started find: files everyone may read, or all Default `"everyone"`. |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`SourceOut`](schemas.md#sourceout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PATCH /v1/knowledge/{kb_id}/sources/{source_id}` { #update_knowledge_source }

Rename the source, change how often it syncs, or (admins, for an app) follow another folder or change whether
it mirrors permissions (switched on, its documents are hidden until the next sync reads who may open them).

- **Sign-in:** permission `knowledge.manage` (built-in roles from builder up)
- **Clients:** Python `update_knowledge_source`, TypeScript `updateKnowledgeSource`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `kb_id` | path | string | yes |  |
| `source_id` | path | string | yes |  |

**Body** (`application/json`, required): [`SourcePatch`](schemas.md#sourcepatch)

| Field | Type | Required | Description |
|---|---|---|---|
| `config` | object or null |  | follow another folder or bucket prefix |
| `every_hours` | integer or null |  | null: by hand only |
| `mirror_permissions` | boolean or null |  | on: its documents are hidden until the next sync reads who may open them |
| `name` | string or null |  |  |
| `service_access` | one of `"everyone"`, `"all"` or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`SourceOut`](schemas.md#sourceout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/knowledge/{kb_id}/sources/{source_id}` { #delete_knowledge_source }

Stop following the source; the documents it added are removed.

- **Sign-in:** permission `knowledge.manage` (built-in roles from builder up)
- **Clients:** Python `delete_knowledge_source`, TypeScript `deleteKnowledgeSource`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `kb_id` | path | string | yes |  |
| `source_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/knowledge/{kb_id}/sources/{source_id}/sync` { #sync_knowledge_source }

Sync now: new and changed files are fetched and indexed (up to 100 at a time), deleted ones removed. 409 while
another sync of the source runs.

- **Sign-in:** permission `knowledge.manage` (built-in roles from builder up)
- **Clients:** Python `sync_knowledge_source`, TypeScript `syncKnowledgeSource`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `kb_id` | path | string | yes |  |
| `source_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`SyncResult`](schemas.md#syncresult) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/knowledge/{kb_id}/unanswered` { #list_unanswered }

The questions runs searched this knowledge base for and found nothing (no passage above the step's minimum
score), the most asked first: what to add. Test runs are left out.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_unanswered`, TypeScript `listUnanswered`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `kb_id` | path | string | yes |  |
| `days` | query | integer |  |  |
| `limit` | query | integer |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`Unanswered`](schemas.md#unanswered) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/knowledge/{kb_id}/unanswered` { #clear_unanswered }

Forget the unanswered questions (for example after adding the documents they asked for).

- **Sign-in:** permission `knowledge.manage` (built-in roles from builder up)
- **Clients:** Python `clear_unanswered`, TypeScript `clearUnanswered`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `kb_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/projects/{project_id}/knowledge` { #list_knowledge_bases }

List Knowledge Bases

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_knowledge_bases` (every page: `iter_list_knowledge_bases`), TypeScript `listKnowledgeBases`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `limit` | query | integer or null |  | at most this many (default: all of them) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`KnowledgeBaseOut`](schemas.md#knowledgebaseout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/projects/{project_id}/knowledge` { #create_knowledge_base }

A new, empty knowledge base, or with `sample` the sample one (its documents already added).

- **Sign-in:** permission `knowledge.manage` (built-in roles from builder up)
- **Clients:** Python `create_knowledge_base`, TypeScript `createKnowledgeBase`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`KnowledgeBaseIn`](schemas.md#knowledgebasein)

| Field | Type | Required | Description |
|---|---|---|---|
| `chunking` | [`Chunking`](schemas.md#chunking) or null |  |  |
| `description` | string |  | Default `""`. |
| `embedding` | [`Embedding`](schemas.md#embedding) or null |  |  |
| `name` | string |  | lower-case letters, digits, '-', '_' Default `""`. |
| `sample` | `"handbook"` or null |  | load a sample knowledge base instead |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`KnowledgeBaseOut`](schemas.md#knowledgebaseout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/projects/{project_id}/knowledge-defaults` { #get_knowledge_defaults }

What a new knowledge base uses when it names no chunking (Settings &gt; Knowledge).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_knowledge_defaults`, TypeScript `getKnowledgeDefaults`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`KnowledgeDefaults`](schemas.md#knowledgedefaults) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/projects/{project_id}/knowledge-defaults` { #put_knowledge_defaults }

Set the chunking new knowledge bases start with. Existing ones keep theirs.

- **Sign-in:** permission `knowledge.manage` (built-in roles from builder up)
- **Clients:** Python `put_knowledge_defaults`, TypeScript `putKnowledgeDefaults`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

**Body** (`application/json`, required): [`KnowledgeDefaults`](schemas.md#knowledgedefaults)

| Field | Type | Required | Description |
|---|---|---|---|
| `chunking` | [`Chunking`](schemas.md#chunking) |  | how new knowledge bases split their documents, unless they say |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`KnowledgeDefaults`](schemas.md#knowledgedefaults) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
