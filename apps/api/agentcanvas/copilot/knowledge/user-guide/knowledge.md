# Knowledge

A **knowledge base** is a set of documents your workflows can search: policies, manuals, help pages, notes.
Open it from **Knowledge** in the top bar. A workflow searches it with the **Search knowledge** block, which finds
the passages that best answer a question and numbers them so the answer can cite them as [1], [2].

## Knowledge or memory?

| Use | For | In a workflow |
|---|---|---|
| **Knowledge** (this page) | Documents you add: manuals, policies, help pages, notes. Split, indexed and cited | **Search knowledge** block; the *Ask your documents* template |
| **[Memory](memory.md)** | What workflows learn as they run, per person or per workflow: preferences, past answers | **Remember**, **Recall** and **Forget** blocks, memory tools |

To build question answering over your documents (often called RAG), start from **Ask your documents**: a Search
knowledge step finds the passages, and an Ask AI step answers only from them, citing them as [1], [2].

## Try the sample

Click **Load the sample handbook**. It adds `handbook`: 22 pages of the employee handbook of Lumen Labs, a made-up
company. Type a question in the search box, for example *how many vacaton days do I get* (the typo is on
purpose), and switch between the three ways to match:

| Match by | What it does | Good for |
|---|---|---|
| **Hybrid** (default) | Both rankings below, fused (reciprocal-rank fusion) | Most questions |
| **Meaning** | Embeddings: compares what the question and each passage are about | Word forms, misspellings; with a provider model, synonyms too |
| **Keywords** | Exact words, ranked by BM25 | Codes, names, rare terms |

Then create a workflow from the **Ask your documents** template: it searches `handbook` and answers with
citations.

## Add documents

Create a knowledge base (its name is lower-case letters, digits, `-` and `_`, e.g. `product-docs`), then open
**Add documents**:

- **Upload files**: PDF, Word (`.docx`), HTML, Markdown, text, CSV and JSON, and pictures (PNG, JPEG, TIFF, BMP,
  WebP); up to 20 files at a time, 20 MB each. Text files may be UTF-8, UTF-16 or Windows-1252. PDF pages are kept, so citations name the page. Pages of a scanned
  PDF and picture files are read with OCR ([Tesseract](https://github.com/tesseract-ocr/tesseract), included in the
  Docker image; elsewhere install it and it is found on the path). A page that already has text is not OCR'd. See
  *Reading scans* below.
- **Add a public web page or document** by its address. Only public addresses are fetched: private, internal
  and cloud-metadata addresses are refused, also after a redirect. Pages up to 5 MB.
- **Add every page of a sitemap**: give the address of a `sitemap.xml` (or a sitemap index) and its pages are added,
  up to 500, those on the sitemap's own host.
- **Paste text** with a title.

The same text twice is refused. Click a document to see how it was split into chunks.

**Rename…** changes the knowledge base's name and description. A Search knowledge block finds the knowledge base
by its name, so a block that names the old one needs the new name.

### Keep web pages up to date

Under the documents, **Fetch web pages again** sets how often (every 6 hours, daily or weekly) the server fetches the
base's web pages and sitemaps again; **Fetch now** does it at once. A page whose text changed replaces its document
(the old passages leave the index), a page new to a followed sitemap is added, and a page that left the sitemap is
removed. A page that cannot be fetched keeps its document and is listed as failed in the result shown next to the
setting. A page you removed by hand is not added back while the sitemap still lists it. The same refusal of private
and internal addresses applies to every fetch, redirects and sitemaps included.

### Keep a Google Drive folder, a SharePoint library or an S3 bucket in step

Under **Sources**, a knowledge base can follow a **Google Drive folder** (and the folders inside it), a
**SharePoint or OneDrive document library** (or a folder in it), a **Confluence space** (its pages, see
[Confluence](connectors/confluence.md)), or an **S3 bucket** (AWS S3, or an S3-compatible service such as MinIO, Cloudflare R2 or Ceph) and a key prefix. Each **sync**
compares what the source holds now with what it added before:

- a new file is fetched, read like an upload and added;
- a changed file is fetched again and its document replaced (a new revision with the same text, say a rename, only
  notes the revision: nothing is embedded again);
- a deleted file (or one moved out, or in the bin) has its document removed;
- a file of a type the knowledge base cannot read (a video, a picture without OCR) is skipped, and one larger than
  `AGENTCANVAS_KNOWLEDGE_SYNC_MAX_MB` (20 MB by default) is not fetched and is listed as failed.

**Sync now** runs it at once; the list next to it sets a schedule (every 6 hours, daily, weekly, or by hand), and
each source shows its last result. One sync fetches at most 100 files: a large first sync goes on at the next one.
A source that lists more than 5,000 files fails without removing anything; follow a smaller folder or a longer
prefix. A synced document is removed by its sync, not by hand: remove the file at the source, or remove the source
(which removes its documents and leaves the files where they are). A sync that stopped half way (a restart) keeps
what it added, and the next sync carries on.

- **Google Drive**: an admin switches the [Google Drive connector](connectors/google_drive.md) on and connects the
  organisation's **service** connection under **Settings › Connectors**. Every sync reads with that connection,
  never a person's, so what the knowledge base holds does not depend on who pressed Sync; an admin adds the folder
  (browse the service connection's folders, or paste a folder id). Anyone who can change the knowledge base can then
  sync it or change its schedule. Google Docs are read as Markdown (their headings are kept), Sheets as CSV and
  Slides as text; PDF, Word, text, Markdown, CSV and HTML files as they are.
- **SharePoint or OneDrive**: the same, with the [SharePoint and OneDrive connector](connectors/sharepoint.md) and
  its **service** connection. An admin picks a site, then one of its document libraries, and optionally a folder in
  it (or pastes the ids). A whole library is listed in one pass with Microsoft Graph's delta query, every file at any
  depth; a folder is listed with the folders inside it. PDF, Word, text, Markdown, CSV, HTML and JSON files are read.
  Each file is downloaded from SharePoint's own short-lived address, which needs (and gets) no token.
- **S3 bucket**: give the bucket, its region and a prefix (optional), and pick two of the project's secrets: the
  access key id and the secret access key (add them under **Settings › Secrets** first; the source names them and
  never holds the keys). For another S3-compatible service give its address as the endpoint, and tick path-style
  addresses if it needs them (MinIO, Ceph). Requests are signed with those keys only, never the server's own AWS
  keys, and never go to a cloud metadata address (on the hosted edition, to public addresses only). Read-only keys
  for the one bucket are enough (`s3:ListBucket` and `s3:GetObject`).

#### Who finds a synced file: permission mirroring

By default permissions are not copied: every run that searches the knowledge base can find every synced document,
whoever can open the file at the source. Follow a folder whose files everyone in the project may read, or switch
**Mirror permissions** on for the source (Google Drive and SharePoint or OneDrive; not S3, which has no per-file
readers). An admin switches it on or off.

With it on, each sync also reads who may open each file there, and a run finds only the files the person who started
it may open:

- **people** match by their verified e-mail address, the whole **domain** of that address (a file shared with
  "everyone at example.com"), and the **groups** your directory gives them over
  [SCIM](accounts.md#provisioning-from-your-directory-scim) in this organisation: a Google group matches by its
  address, an Entra ID group by its object id (as Entra's SCIM provisioning sends it) or its address;
- a file shared with **anyone** (public on the web) is found by every run;
- a sharing **link** grants only the people it names: "anyone with the link" and organisation-wide links grant no one
  here, as there is no knowing who holds the link. Neither do SharePoint's own site groups (Owners, Members,
  Visitors), which Microsoft Graph cannot expand: give access through a Microsoft 365 or Entra ID group instead;
- **runs no person started** (a schedule, a webhook, a deployment's end users, an exported project) find only the files
  everyone may read. Set **Runs no person started find** to **all files** on the source to let them find everything
  it holds (a deployment's own answers then draw on files its end users may not be able to open: choose it only
  where that is meant).

**How fresh:** permissions are read again at every sync, so a permission taken away in the app reaches searches by
the next sync at the latest: at most the source's schedule (say 6 hours) plus the sync's own time. Sync now applies
it at once. A change of group in your directory reaches searches as soon as SCIM tells AgentCanvas. Switching
mirroring on hides the source's files from every run until the next sync has read their permissions; switching it off
shows them to every run at once. A file whose permissions cannot be read (the app refused, or was busy) is hidden and
listed as failed until a sync can read them.

A step whose result is cached keeps one cache per person, so one person's passages never answer another.

Mirroring decides what runs **find**. People who can open the knowledge base in AgentCanvas still see all its
documents and their passages there; **Search** on the knowledge base's page shows what a run you start would find.

For other sources, download the files and upload them, or connect the source's MCP server to an agent (see
[Agents and connectors](agents-and-connectors.md)).

## Chunking and embeddings

Documents are split into **chunks** of about the size you choose (800 characters by default; a project can set
other defaults for its new knowledge bases under **Settings › Knowledge**):

- **By heading** (default): a chunk stays under one Markdown heading and remembers it.
- **By paragraph**, **by sentence**, or **fixed size** windows that overlap.

Each chunk gets an **embedding**. The built-in embedder works offline and needs no key: it matches word forms
and close spellings ("reimbursed" finds "reimbursement"), not synonyms. For meaning across different words, use
a provider's embedding model: pick it under **Add documents › Embed with**, or set the default for new knowledge
bases in **Settings › Models › By purpose**. The list shows only embedding models that can answer: OpenAI's,
Mistral's or Gemini's when their key is a project secret, and the embedding models your local server lists (for
example `text-embedding-nomic-embed-text-v1.5` in LM Studio or `nomic-embed-text` in Ollama; a chat model cannot
embed). An embedding model on the same server as the project's model uses the same address and key.

Changing the chunking or the embedding model marks the knowledge base **stale**; click **Reindex** to split and
embed every document again. Until then it is searched by keywords only, whatever the block's **Match by** says
(the stored vectors may come from the old model, and comparing them with a question embedded by the new one gives
noise), and an export ships it without vectors.

## The Search knowledge block

| Setting | Meaning |
|---|---|
| Knowledge base | Its name, e.g. `handbook` |
| Search for | A template, by default `{{ state.question }}` |
| Match by | Hybrid, meaning or keywords |
| At most | How many passages to keep (5) |
| Minimum score | Drop weaker passages, from 0 to 1 (0 keeps the best ones); the scale below |
| Only documents where | Optional: metadata the documents must have, e.g. `team` = `{{ state.team }}` (see [Filter by metadata](#filter-by-metadata)) |
| Rerank | Use the knowledge base's reranker, when it has one (on by default; see [Rerank](#rerank)) |
| Save the passages in | A list of `{cite, title, text, page, source, score}` |
| Save the sources in | Optional: the citation list. The chat page, apps, Slack and Teams name the documents an answer cites as [1], [2] under it, by title and page (never their address); leave this empty to show none |

A passage's `score` and the minimum score are on one scale from 0 to 1, whatever the match:

| Match by | Score |
|---|---|
| Keywords | Relative to the best match, which scores 1 (0.5: half as strong a match) |
| Meaning | How close the passage's embedding is to the question's (cosine similarity) |
| Hybrid | 1: first in both rankings; 0.5: first in one of them; lower further down |

An AI step can then quote them, for example:

```jinja
{% for p in state.passages %}[{{ p.cite }}] {{ p.title }}: {{ p.text }}
{% endfor %}
```

**Exports** ship each knowledge base the workflow searches as `src/knowledge/<name>.jsonl`, and the exported
project searches it the same way the server does.

### Filter by metadata

Give a document metadata: on the **Knowledge** page click the document's name, then **Edit metadata**, and write one
field a line, such as `team: sales` or `tags: policy, travel` (commas make a list; put text that holds a comma in
double quotes). Through the API, use `PATCH /v1/knowledge/{id}/documents/{document}` with `{"meta": {"team": "sales", "year":
2026, "tags": ["policy", "travel"]}}`: names with text, numbers, true/false or lists of them, up to 8 KB. A search's
filter then keeps only the documents that have every field it names set to one of its values (a list in the
document matches when any of its items does), and scores the passages among those. A document without metadata
never passes a filter. In the block, each text value is a template, so `{{ state.region }}` searches the region the
run is about; a value that comes out empty does not filter. `POST /v1/knowledge/{id}/search` takes the same `filter`.

A filter narrows what is searched for a better answer. It is not access control: anyone who can edit the workflow
can change it.

### Rerank

A knowledge base can name a **reranker**: **Reranker › Change reranker…** on its page, or `PATCH /v1/knowledge/{id}`
with `rerank`. A reranked search finds more
candidates (four times *At most*, between 20 and 50), and the reranker picks the best ones and puts them in its
order; the citation numbers follow that order. Two kinds:

| Kind | How it ranks | Settings |
|---|---|---|
| `model` | a project model reads the question and the numbered passages and lists the useful ones, best first | `model`: `<provider>:<model>`, one your organisation approves |
| `http` | a reranking service's `/rerank` endpoint | `url`; `format`: `cohere` (also Jina, Voyage, Mixedbread) or `tei` (Text Embeddings Inference); `model` if the service wants one; `api_key`: `{"$secret": "NAME"}`, a project secret |

```json
{"rerank": {"kind": "http", "url": "https://api.cohere.com/v2/rerank", "model": "rerank-v3.5",
            "api_key": {"$secret": "COHERE_KEY"}}}
```

A service's relevance score is added to each passage as `rerank_score`; `score` stays the search's own. A reranker
that fails (down, a wrong key, an answer it cannot read) leaves the search's own order, so a run never fails
because of it. `"rerank": null` removes it. Exports search their knowledge files without a reranker, and the filter
and reranker apply on LangGraph workflows (the other frameworks search without them).

A `model` reranker's calls cost like any model call. In a run they are the run's own: in its tokens and cost, its
budget and the spending caps. A search on the knowledge page counts against the spending caps too (listed under
**Outside runs** in Settings › Organisation › Spending); at a cap it keeps the search's own order. Where your
organisation refuses models without a price under a cap, a reranker model without one is not used. An `http`
service is billed by its provider: AgentCanvas does not know its price and counts nothing for it.

### Unanswered questions

When a Search knowledge step in a run finds nothing (no passage above its minimum score), the question is noted.
Open **Unanswered questions** on the knowledge base's page to see them, and **Clear the list** once you have added what
was missing. Through the API, `GET /v1/knowledge/{id}/unanswered` lists the questions of the last 30 days (`days`, up to 365), the most asked
first, with how many runs asked and the latest one: what to add to the knowledge base. Questions from test runs
(experiments, test cases) are left out. The notes are deleted with their run; `DELETE` on the same address clears
them, for example after adding the missing documents. Set a minimum score on the block for this to mean something:
with 0, a search finds nothing only when no passage shares a word or any meaning with the question.

## Measure retrieval

Add a **retrieval** evaluator on the workflow's Evaluate page. It scores the passages a run found against the
example's `reference.relevant`, the documents a good search finds:

```json
{"input": {"question": "How many vacation days do I get?"}, "reference": {"relevant": ["vacation-policy"]}}
```

Config: `channel` (default `passages`), `k`, `metric` (`recall`, `precision`, `hit` or `mrr`) and `match_by`
(`source`: the file name without extension or the page address; `title`; `id`; or `text`, a phrase the passage
contains).

To compare search settings, run an **experiment** with two targets, one overriding the block's mode. On the
sample handbook's 50 questions (`registry/knowledge/handbook.eval.jsonl`, with typos and paraphrases), hybrid
search finds the right page in the top 3 for 95% of questions against 93% for keywords alone (MRR 0.94 against
0.92).

To measure a reranker, run the same dataset twice, once with *Rerank* off on the block, and compare recall and MRR.

## Limits

- On PostgreSQL with pgvector (the Docker image) search runs in the database and holds up to 1,000,000 chunks per
  knowledge base: meaning uses an approximate nearest-neighbour index (HNSW, cosine) per embedding size, keywords
  use full-text search weighted like BM25, and hybrid fuses both as before. Scores and citations are the same as
  above. Embedding sizes of 384, 512, 768, 1024, 1536 and 3072 are indexed; another size is searched exactly, which
  is slower on large bases.
- On SQLite (and PostgreSQL without pgvector) search runs in memory on each server: up to 50,000 chunks per
  knowledge base.
- Roles: everyone can search; builders add, change and delete.

## Reading scans

OCR is on when Tesseract is installed (`AGENTCANVAS_OCR=auto`, the default; `off` never runs it). Only PDF pages
with almost no text and picture files are read. Set the language with `AGENTCANVAS_OCR_LANGUAGES` (Tesseract codes
joined by `+`, e.g. `eng+deu`); the Docker image has English, and
`docker build --build-arg OCR_LANGS="deu fra" -f infra/Dockerfile.api .` adds others. At most
`AGENTCANVAS_OCR_MAX_PAGES` (100) pages of a file are read, and the text says when pages were left out. OCR makes
mistakes on poor scans: check what it read under the document's chunks. Without Tesseract a scan is refused with a
message that says so.
