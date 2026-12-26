# End-to-end browser test of 2026-12-26

Six testers used every page, menu and option of the web app in a browser, each with a copy of the app and data of its own;
a seventh pass used the Copilot with a real local model. What they found was checked against the code and fixed on
`claude/e2e-pass`, nearly all with a test that fails without the fix. The fixes were then merged and checked again together, which found more.

- What changed for people: `CHANGELOG.md`, "End-to-end browser test of 2026-12-26".
- Choices made on the way, each with how to reverse it: [decisions.md](decisions.md), E2E-1 to E2E-12.

## Results

| Check, on the finished branch | Result |
|---|---|
| Server tests | 7,181 passed, 88 skipped, none failed |
| Web unit tests | 1,286 passed, none failed |
| Browser tests on a production build, axe included | 141 passed, 9 skipped, none failed |
| Three workflows built by the Copilot with the local model, accepted and run | all three ran, asked only for the real input, and gave sensible answers |

## What was used

| Area | Covered |
|---|---|
| Home, templates, wizards, guide | 42 template previews opened, 42 workflows made from them, 40 run; 7 wizards; 17 import samples and bad files; the guided build; 50 guide pages |
| Editor | all 52 block types added, filled, reloaded and compared; connection rules, undo, 11 frameworks, two tabs at once, 180 blocks |
| Running and checking | run panel, breakpoints, forks, approvals, Inbox, bulk runs, summary links, evaluation, Live, events |
| Publishing | publish, promote, roll back, API keys, share page, widget, apps, schedules, webhooks, forms, 37 exports, 15 imports |
| Settings | all 35 sections, with saving, wrong input and deleting |
| Every page | 63 pages in English and German, light and dark, at 1300, 768 and 375 px; axe on each; as user, viewer, reviewer and builder |

## Found and fixed

Numbers are the testers' own (T1 start and find, T2 editor, T3 running and checking, T4 publishing, T5 Settings, T6 data,
roles and every page). Several testers met the same fault; it is listed once.

### Serious

| Finding | Was |
|---|---|
| T6-1 | Workspace › New file with the path of an existing file replaced its code with starter code, without asking |
| T3-1 | One red-team run made every later experiment and release gate score 0% |
| T4-1 | A change that breaks callers was published with a green tick |
| T4-2 | The first API key made by a promotion was never shown to anyone |
| T4-3 | Secrets shown once appeared off screen, without a Copy button |
| T5-1 | A requested deletion of the organisation could not be taken back in the app after a reload |
| T1-1 | Adding a connection inside a wizard reloaded the page and lost every answer |
| T1-2 | Texts said that test runs only preview; a run from the Run panel is real |
| T1-3, T2-6 | Delete after paste removed the original block too |
| T2-1 | Lists in a block's settings lay side by side, too narrow to use |
| T2-2 | Tidy and Go to in the command palette did nothing on a workflow just opened |
| T2-4 | Memory shared per user could not be made to work from the editor |
| T3-2 | Editing the state during an approval left the run stuck |

### Medium

| Finding | Was |
|---|---|
| T1-4, T2-3 | A Submit button that did nothing in every block's settings |
| T1-5, T5-18 | A project that could not be made said nothing |
| T1-6, T3-14, T4-5, T5-3, T6-13 | Refusals read "1 invalid field(s)" without the field or the reason |
| T1-7, T1-8 | Support inbox failed with Gmail; Morning report refused a pasted spreadsheet link |
| T1-9 | The Playground lost its instructions, tools and name, and sent a failed message twice |
| T1-10 | Long template previews opened at their end |
| T1-11, T2-7 | "No problems" on an empty workflow, one longer than the step limit, and imported placeholders |
| T1-12, T6-11 | Guide links shown as raw text or leading nowhere |
| T1-13 | The guided build counted a leftover arrow as done |
| T2-5 | "Group of steps" from the palette could never be filled |
| T2-8, T2-9 | Numbers hard to type, raw errors, and nothing marked red |
| T2-10 | Renaming a data field left places that used the old name |
| T3-3, T3-4 | Only the first breakpoint worked; a run paused at one was lost after a reload |
| T3-5 | Files, JSON and an unsent message were lost on switching tabs |
| T3-6, T3-7 | A stopped run looked finished; a failed step read "is waiting (paused)" |
| T3-8, T3-9 | Chat did not follow new messages; typed answers were changed (1.50 became 1.5) |
| T3-11, T3-11b, T3-12 | Comparing frameworks could not start; mistyped rules were dropped silently; a double click started two experiments |
| T4-4 | Forms could not ask for a file, and saving one dropped its file field |
| T4-6 to T4-9 | Unusable webhook addresses, "Saved." after a failed save, a refused promotion without its reason, triggers of an unpublished environment that looked healthy |
| T5-2 | A policy for "dev,prod" protected neither |
| T5-4 | An open editor filled the audit log |
| T5-5 to T5-8 | Removing an environment a rule needs, one card discarding another's edits, an Edit that looked dead, a 500 for an AWS key |
| T6-2, T6-3 | Proposed code in a 48 px box; a double click on Accept said it failed |
| T6-4, T6-5 | Long values widened whole pages; Settings scrolled sideways on narrow windows |
| T6-6, T6-7 | Pictures refused though the guide promises them; people who only use apps could not read the guide |
| T6-8, T6-9 | Focus could not be seen on tick boxes and blocks; viewers were offered buttons that only refuse |

### Small faults and improvements

T1-14 to T1-27, T2-11 to T2-17, T3-10, T3-13, T3-15, T3-16, T4-10 to T4-16, T5-9 to T5-20, T6-10, T6-12, T6-14 to T6-24 and the
testers' lists of improvements: fixed or built, except what "Left open" names. Among the improvements: cut, duplicate,
select all and paste into another tab; undo for moves and Tidy; a search in Settings and in the guide; one-click fixes for
missing data fields; test cases against a saved version; filters that stay after a reload.

### Found with the real local model

- The proposal and its question left the conversation a few lines of room on a laptop; they are now part of it.
- Blocks named a cloud model the project does not use. The project's own model comes first now, and a model without a key is
  refused once.
- The Copilot asked permission to test on a local model, which costs nothing, and its test runs left questions in the Inbox.
- Long builds ran out of steps with a finished proposal and no answer.
- The run form asked people for values the AI was about to work out.
- A reply step that never saw the customer's message passed every check. It is a warning now (W035).

### Found while checking the merged fixes

- On windows up to 900 px the guide and the operator console had lost their page lists: two fixes that were fine alone.
- A template preview still opened at the wrong place when no model is set up, and "Use it anyway" needed a second click.
- Tab left the command palette; links on a decision card were hard to read.
- One of the new tests would have broken the build of the web image.
- The Inbox, approval links and forms still said "Failed to fetch" when the server could not be reached.
- One test left its trace recorder on, so a server test run grew to 6-7 GB. Only the tests: a server sends its spans through a
  bounded queue.

## Left open

| What | Why |
|---|---|
| Legal holds ask for typed ids, not a picker (T5) | A feature of its own; the ids work |
| The person menu has a list and radio buttons inside a menu (T6-14) | Needs another layout of that menu; keyboard and mouse work |
| The guide's code blocks cannot be reached by keyboard at 375 px (T6-14) | Low |
| German is still partly English: the Playground, operator console, model notice, a form's default "Send" (T1-21, T6-15) | The rest of the translation is a task of its own |
| Go live, Knowledge and Evaluation at 375 px (T6-5) | Not checked again after the fixes |
| Below 700 px the editor's top bar scrolls sideways | The editor on a phone is not supported |
| Shared pages of chat runs made before this change show the first message and the last answer only | The rest was not stored for them |
| Data fields added by hand are `inout`, so the run form asks for them | Changing the default would change existing workflows' API |
| Invitations accept an address such as `x@y` through the API | The web app refuses it |
| Settings on a narrow window (T5-16) has no automated test | Checked by hand at 820 px |

## Not tested

- **Needs outside services:** sending to Slack, Teams and e-mail; OAuth sign-in to apps; IMAP, Mailgun, SendGrid and Postmark;
  live MCP servers and the registry; Presidio, Bedrock, Azure and cloud keys; pulling from LangSmith.
- **Needs a second person or a proxy:** joining an invitation, an app's audience, session limits, the widget's site list.
- **Needs time or traffic:** approval deadlines and escalation, a canary's or shadow's results, drift alerts, summary links
  that expire.
- **Not reached:** voice, Excel upload, stopping a bulk run, resuming a wait for an event, "Publish anyway" at an evaluation
  gate, fine-tuning downloads, the real scores of five evaluator kinds.

- **Saved in Settings, effect not proven:** actions per run, e-mail domains, memory retention, the audit of reads, encrypted
  run content, the connector approval list, policies for one resource, guards other than personal data in the input.

One test message was really sent, by mistake: a sample alert to `example.com`, which refused it. It held sample text only.
