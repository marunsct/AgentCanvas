# Pack and gallery format

A **pack** (`.acpack`) is one workflow with everything it brings, in one file. A **gallery index** is a static JSON
file that lists packs, so anyone can run a public gallery from a plain web server or a Git repository's pages. The
server reads both in `apps/api/agentcanvas/services/packs.py`; the API is in `apps/api/agentcanvas/api/v1/packs.py`.

## The pack file

A pack is a zip file. It holds exactly these files, and nothing else:

| File | What it is |
| --- | --- |
| `pack.json` | What the pack is, and the SHA-256 of every other file in it. |
| `workflow.ir.json` | The workflow, as a template document (below). |
| `workspace/<path>` | Workspace files the workflow uses, under `tools/`, `nodes/`, `scripts/`, `events/` or `flows/`. Text files only (`.py`, `.json`, `.md`, `.txt`, `.toml`, `.yaml`, `.yml`, `.jinja`, `.j2`), at most 1 MB each. |
| `README.md` | What it does, in Markdown (optional; at most 200 kB). |
| `screenshot.png` | A PNG image (optional; at most 1 MB). |

### pack.json

```json
{
  "format": "agentcanvas.pack",
  "format_version": 1,
  "name": "Lead scoring",
  "version": "1.0.0",
  "author": "Ada Lovelace",
  "licence": "MIT",
  "description": "Scores a lead, researches the hot ones and drafts an e-mail for a person to approve.",
  "category": "Sales",
  "tags": ["crm", "email"],
  "needs": {"models": ["openai:gpt-4o-mini"], "secrets": ["CRM_KEY"], "connections": [], "connectors": []},
  "code": ["workspace/nodes/lead_scoring.py"],
  "left_out": ["a webhook trigger: make it again after importing"],
  "files": {
    "README.md": "<sha256>",
    "workflow.ir.json": "<sha256>",
    "workspace/nodes/lead_scoring.py": "<sha256>"
  }
}
```

`name` (at most 120 characters) and `files` are required. `version` is letters, digits, `.`, `+` and `-` (at most
40 characters). `needs`, `code` and `left_out` are what the exporting server found; an importing server works them
out again from the pack itself and does not trust these copies.

### workflow.ir.json

A template document, the same shape as the files in `apps/api/agentcanvas/registry/templates/`: the Graph IR of the
workflow with, in `metadata`:

- `gallery`: `category`, `tags`, `sample_input` (the Run panel's first input).
- `kit`: `dataset` (`name`, `description`, `examples`), `evaluators` (kinds `exact`, `regex`, `json_schema`,
  `trajectory`, `code`), `tests` (`name`, `input`, `expect`, `mocks`) and `triggers` (`cron` schedules only). See
  `services/template_kit.py`. `kit.files` must be empty: workspace files are the pack's `workspace/` entries, so each
  one is listed and hashed.

The workflow's own code folder is written as a placeholder: `flows/{{workflow_key}}/` in paths and
`flows.{{workflow_key}}.` in import paths, and the workflow's id as `{{workflow_id}}` in workspace files. The
importing server puts the new workflow's folder and id in their place.

### What a server refuses

A pack is refused, with a message saying why, when:

- the file is larger than 5 MB, holds more than 300 files, or its files come to more than 20 MB unpacked (whatever
  the zip's headers say);
- a name is absolute, has `..`, a backslash, a drive letter, a control or format character, or names `.git`;
- an entry is a link, is encrypted, or appears twice;
- a file is missing from `pack.json`'s `files`, a listed file is missing, or a file's SHA-256 is not the one listed;
- a workspace file is outside the code folders, is not a text file, or is not UTF-8;
- `workflow.ir.json` is not a valid workflow, or its kit is not valid (an evaluator's settings, a schedule).

Importing executes nothing. The review lists the code a pack brings (workspace Python files, Python evaluators, app
connectors that start a program on the server, framework agents); importing a pack with code needs `accept_code`
and the `code.edit` permission. That code runs later, when the workflow runs or (an event handler) when its event
arrives. A file the project already has is kept, and a pack writes into `flows/` only its own workflow's folder.
With `AGENTCANVAS_SCRIPT_EXECUTION=inprocess` (development), the server imports custom block modules to read their
settings, as it does for every workspace file; the other modes only read them.

Secret values never go in a pack: the export empties any configuration value whose key names a secret (`api_key`,
`token`, `password`, `secret`, `authorization`) unless it is a `{"$secret": NAME}` reference or a `{{ template }}`.

## The gallery index

```json
{
  "format": "agentcanvas.gallery",
  "items": [
    {
      "id": "lead-scoring",
      "name": "Lead scoring",
      "version": "1.0.0",
      "description": "Scores a lead and drafts an e-mail for a person to approve.",
      "author": "Ada Lovelace",
      "licence": "MIT",
      "category": "Sales",
      "tags": ["crm"],
      "pack_url": "packs/lead-scoring-1.0.0.acpack",
      "sha256": "<the pack file's SHA-256>",
      "size": 48213,
      "homepage": "https://example.com/lead-scoring",
      "needs": {"secrets": ["CRM_KEY"]}
    }
  ]
}
```

- `id`: lower-case letters, digits, `.`, `_` and `-`, at most 80 characters, unique in the index.
- `pack_url`: absolute, or relative to the index's own address. It must be `https` (`http` only for the machine
  itself), with no user name or password. The server never follows a redirect: give the final address.
- `sha256`: the pack file's SHA-256 in hex. A pack whose bytes do not match is refused.
- `size` (optional): an entry that says it is larger than 5 MB is left out.

The server operator names the index with `AGENTCANVAS_GALLERY_INDEX_URL`; it is shown in place of the packs that come
with the server. The server fetches it (at most 1 MB, kept
for ten minutes) and the packs, never the browser; on the hosted edition only from public addresses. Entries that do
not follow these rules are left out; text is cut to size and stripped of control and direction characters. An index
that cannot be read leaves the organisation's own gallery listed, with the reason.

## The packs that come with the server

`apps/api/agentcanvas/registry/gallery/` holds an index and its packs, one for each template with a step that acts
(send, post, add a row, a web request, a business app). The gallery shows them when no public index is named.
`make gallery` builds them from `registry/templates`: run it after changing one of those templates, and commit the
result. `tests/test_builtin_gallery.py` builds them again and compares. A pack whose contents changed gets the next
patch version. The index follows the rules above with addresses relative to itself, so the folder can be put on a web
server as it is to start a public gallery.

## The organisation's gallery

Admins add packs (`POST /v1/org/gallery`, from a workflow with `?workflow_id=` or a pack file as `archive`) and
remove them (`DELETE /v1/org/gallery/{id}`). A name and version are added once. The pack is kept whole, in the
database or the blob store (`gallery/<org>/<id>`), and everyone in the organisation may import it.

## Making a pack by hand

Zip the files, with every file but `pack.json` listed in `pack.json`'s `files`:

```python
import hashlib, json, zipfile

files = {"workflow.ir.json": open("workflow.ir.json", "rb").read(), "README.md": b"# My pack\n"}
info = {"format": "agentcanvas.pack", "format_version": 1, "name": "My pack", "version": "1.0.0",
        "files": {n: hashlib.sha256(d).hexdigest() for n, d in files.items()}}
with zipfile.ZipFile("my-pack-1.0.0.acpack", "w", zipfile.ZIP_DEFLATED) as zf:
    zf.writestr("pack.json", json.dumps(info, indent=2))
    for name, data in files.items():
        zf.writestr(name, data)
```

A pack's `workflow.ir.json` is also a template: copied to `registry/templates/<name>.ir.json` (with its workspace
files moved into `metadata.kit.files`), it shows in the template gallery.
