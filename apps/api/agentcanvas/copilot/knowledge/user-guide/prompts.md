# Saved prompts

A **saved prompt** is a set of instructions for an AI step or an agent, kept once in the project and used by any of its
workflows. Each time you save it, it gets a new **version** (1, 2, 3…), and old versions never change. A **label** such
as `production` or `staging` points at one version, and blocks name the label rather than a number. You improve a
prompt, try it, then move the label: every block that follows the label picks it up.

## Settings › Prompts

**Settings › Prompts** lists the project's prompts with their newest version and their labels. **Open** one to:

- edit its text and **Save version** (an unchanged text is refused, so versions always differ), with an optional note
  of what changed;
- point a label at a version (**Point the label**), or remove one. `latest` is always the newest version and cannot be
  moved;
- **Show** any version's text, and **Changes** between a version and the one before it, line by line;
- see **where it is used**: the workflows whose drafts follow it (and with which label), and the live deployments
  published with it, with the version each one runs.

Builders and admins change prompts; everyone in the project can read them. A prompt cannot be deleted while a
workflow's draft follows it: unlink it there first. Published versions keep their own copy, so deleting a prompt never
changes what is live.

A project holds up to 500 prompts, each up to 1,000 versions and 20 labels; a text is at most 100,000 characters. A
prompt's name is lower case, with digits, dashes and underscores (`support-triage`); a label starts with a letter
(`production`, `eu-staging`).

## Using one in a block

A block's prompt settings (an AI step's **Prompt**, an agent's **System prompt**, and the like) have **Use a saved
prompt…** below them. Pick a prompt: the block follows its `latest` label, and its text is copied into the block. The
setting then shows the saved prompt's name, a menu to choose another label, the version that label points at now and
its text. **Unlink** stops following it; the block keeps the text it has.

The text copied into the block is its **fallback**. Placeholders such as `{{ state.ticket }}` work in a saved prompt
as they do in the block.

## What runs, and when it changes

- **Test runs** of the draft (any run that is not of a saved version or a deployment) use the version the label
  points at when the run starts. The run's events say which version each block used. Move a label and the next test
  run uses the new version, with nothing to save in the workflow.
- If the prompt or its label is not in the project, the block's own text is used instead, the run's events say so,
  and the editor shows a warning (W133).
- **Saving a version** of the workflow and **publishing** first copy the text each label points at into the draft, and
  note its version. A deployment runs that copy: moving a label later changes only the draft and its test runs. To
  change what is live, publish again ([Publish](publish.md#publish)).
- Publishing is refused (E134) while a block follows a prompt or label the project does not have, so a release never
  goes out with text nobody chose for it.

A saved prompt can only fill a prompt setting (E133 otherwise).

## In files, packs and the API

- **Projects as code**: each prompt is `prompts/<name>.yaml`, with every version and its labels
  ([Projects as code](projects-as-code.md#saved-prompts)). `agentcanvas pull` and `push` carry the folder.
- **Packs**: a workflow's pack carries the prompts its blocks follow, with the text their labels point at. Importing it
  makes those the project lacks; a prompt the project already has is kept as it is.
- **API**: `/v1/projects/{id}/prompts` lists and creates prompts; under `/{name}` are `versions`, `labels/{label}`
  (PUT `{"version": 3}` or DELETE), `diff?a=1&b=3` and `usage`. `POST /v1/workflows/{id}/prompts/sync` copies the
  current text into a draft without publishing.
