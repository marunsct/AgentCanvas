# Template gallery

On **Home**, under **…or start from a template or a pack**, the gallery holds 41 ready-to-run workflows for common jobs, at
three levels: **beginner**, **intermediate** and **advanced**. Search by name, description or tag (for example
`email`, `sql` or `approval`), pick a level, or click a category chip to narrow the list. Each card shows the
category, a short description, tags, how many blocks the workflow has, its level and what else it adds to your
project (below). Clicking a card (or focusing it and pressing **Enter**) opens a preview: the steps in the order a
run meets them (the ones that wait for a person are marked) and what the template needs — the model (your project's
model replaces the template's own), tools, app connectors, a knowledge base or memory, approvals, secrets, and for a
template that does real work, what it does and the connections or business apps to set up first.
**Use this template** creates the workflow, named after the template unless you typed a name, and opens it in the
editor. Without a project model the preview first asks you to set one up.

Every block in the palette, and every feature that lives outside the canvas, is shown by at least one template, so
when you want to see how something is used, there is a template that uses it.

## Templates that do real work

Many templates end in a step that acts: **Send email**, **Post message** (Slack or Teams), **HTTP request** (your CRM
or another web service) or **Add row** (a table on the **Tables** page). See [Steps that act](actions.md). Where an
AI wrote what is sent, a person approves it first: the run waits in the Run tab or the Inbox, and only an approved
text goes out.

- **The card says what it needs.** "Does: sends an e-mail (after a person approves)", and under **Set up first** the
  connection it names, for example *'Status channel': a Slack, Teams or webhook connection*, with a link to
  **Settings › Mailboxes and webhooks**. Add a connection with exactly that name and the template uses it. A Send email step
  with no connection sends through the server's mail server, which an operator sets up.
- **It opens without errors.** A step whose connection does not exist yet shows a warning (**W132**), not an error,
  so you can open and try the template first. Publishing waits until the connection is there.
- **Dry runs and saved tests only preview.** ▶ Run with **Dry run** ticked and a test case never send: each step that acts
  shows what it would have sent ("Would post a message to 'Status channel': …"). No key or account is needed.
- **Rows stay in your project.** An Add row step that writes to a table of this project needs no approval: the row
  never leaves the project. The table is made with its first row.

| Template | What it does in the end |
|---|---|
| **Email reply with approval** | Sends the approved reply to the customer. |
| **Incident summary** | Posts the approved summary to your status channel (Slack or Teams). |
| **Feedback sentiment triage** | Adds each piece of feedback, its sentiment and the reply to the *Feedback* table. |
| **Meeting notes and action items** | Sends the approved follow-up e-mail to the attendees. |
| **Quote with a follow-up** | Sends the approved quote, then waits for the customer's reply. |
| **Social media posts** | Reads the last posts in the *Content calendar* table, so as not to repeat them, and adds the three new ones, to review and post. |
| **Lead qualification** | Adds every lead and its tier (and a hot lead's drafted e-mail) to the *Leads* table. |
| **Daily metrics report** | Posts the approved report to your team's channel every weekday morning. |
| **Lead scoring with research** | Sends the approved first e-mail to a hot lead and saves every lead in your CRM. |
| **Support inbox from email events** | Sends each approved reply in the customer's thread and logs it in the *Support log* table. |
| **GitHub issues digest to Slack** | Posts the digest to a Slack channel through the Slack business app; nothing when the issues could not be read. |
| **Shared folder digest** | Posts the approved digest to a Slack channel through the Slack business app. |
| **Draft a reply on each ticket** | Adds the draft to the Zendesk ticket as an internal note. |

Steps that act run on every framework; business app steps, like the last template's, run on LangGraph only
([What each framework can do](frameworks.md#what-each-framework-can-do)).

## What a template adds beside the workflow

Some templates bring more than the workflow. The card says what ("Also adds 3 workspace files, a dataset of 4
examples, 2 evaluators, 2 saved tests"), and a message after you create it confirms what was added:

- **Workspace files**: an event handler (`events/`), a script (`scripts/`), a custom block (`nodes/`) or Python
  tools (`tools/`), written to your [Workspace](workspace.md). A file you already have is kept as it is.
- **An evaluation dataset** with **evaluators**, ready for an experiment in the [Evaluation Studio](evaluation.md).
- **Saved tests**, in the editor's **Test cases** tab.
- **A schedule**, under **Publish › Triggers & schedules**. It is created switched off; turn it on when you are ready.

Templates use the model you chose in first-run setup. Every template validates with no errors (one that names a
connection you have not added yet shows a warning until you do) and runs end to end on the demo model, so you can press **▶ Run** straight away; the run input is pre-filled with the workflow's input
fields. Templates that pause for a person (an approval or a tool call) show the question in the Run tab.

!!! tip "Make it yours"
    Templates are starting points. Replace sample text in prompts (the FAQ in **Customer FAQ bot**, the handbook in
    **Onboarding buddy**) with your own, swap models in the Inspector, and add steps from the palette.

## Packs and the gallery

A **pack** is one workflow with everything it brings, in a single `.acpack` file you can share: the workflow, the
workspace code and data files it uses (custom blocks, tools, scripts, the event handlers that start it), its
evaluation dataset, evaluators, saved tests and schedules, what it needs (models, connectors, connections, secrets by
name) and a README. Secret values never go in a pack: a value typed into a key, token or password field is emptied
and the pack says so. A pack carries one dataset and the evaluators that need no model; webhook, e-mail and form
triggers and model-graded evaluators are listed as left out, to add again after importing.

- **Share one.** In the editor, open **Publish** and choose **Share as a pack…**. Give it a version, an author and a
  licence (for example `MIT`), then **Download the pack**. Admins can also **Add to the organisation's gallery**.
- **Use one.** On **Home**, under **…or start from a template or a pack**, open the **Gallery** tab. It lists your
  organisation's packs and the ones that **come with AgentCanvas**: the templates above that do real work, as packs.
  A server can show a public gallery in their place. **Import a pack file…** opens a pack you
  were sent.
- **Review it first.** Every pack opens in a review: what it is, who made it, its licence, what it needs and adds,
  what it could not carry, and every line of code it brings. A file your project already has is kept; the pack's
  copy is not imported. A pack with code imports only after you tick **I have read this code**, and only for people
  who may change the project's code.
- **Nothing runs.** Importing makes the workflow and what comes with it. Schedules are switched off, and blocks that
  follow your project's model use it; a block that names its own model keeps it.

Admins remove a pack from the organisation's gallery with **Remove** on its card; workflows made from it stay. The
server checks every pack before it shows it: its size, its files and that each one is exactly the file its list
names. A pack from the public gallery must match the fingerprint the gallery lists, or it is refused. A public
gallery is set by the server operator (`AGENTCANVAS_GALLERY_INDEX_URL`, [Server settings](server-settings.md)) and is
shown instead of the packs that come with the server; there is no public AgentCanvas gallery yet. The file format is in the developer documentation (`docs/developer/gallery-format.md`).

## Getting started

| Template | What it does | Level |
|---|---|---|
| **Approval workflow** | An LLM drafts, a human approves (or edits) the draft, and only approved drafts are published. | beginner |
| **Chat assistant** | A single tool-less agent that chats over the `messages` channel. Start here and add tools. | beginner |
| **Classify and route** | An LLM classifies the input, a router picks a branch, each branch writes a reply. | beginner |
| **AI triage with a confidence check** | An AI decides whether a message is a question or a complaint, says how sure it is and why, and sends anything it is unsure about to a person. | intermediate |

## Customer support

| Template | What it does | Level |
|---|---|---|
| **Email reply with approval** | Drafts a reply to an email in the tone you choose; a person approves or edits it, then it is sent to the customer. Dry runs and saved tests only show the e-mail they would send. | beginner |
| **Customer FAQ bot** | A support chatbot that answers only from the FAQ in its instructions and hands anything else to a person. Replace the sample FAQ with your own. | beginner |
| **Feedback sentiment triage** | Reads a piece of customer feedback, labels its sentiment and routes it: negative feedback gets a careful drafted reply, positive feedback a thank-you. Each one is added to the Feedback table (Tables page). | beginner |
| **Support triage** | Classify a ticket's urgency; urgent tickets are escalated and wait for a manager, the rest get a drafted reply. | intermediate |
| **Memory concierge** | Remembers each guest's preferences from one conversation to the next, uses them when it answers, and deletes them all when the guest says "forget me". | intermediate |
| **Support inbox from email events** | Each email that reaches your support address starts a run: it is checked for prompt injection, personal data is hidden, your workspace code tidies it, and an AI sorts it and drafts a reply. A person adds a missing order number; every reply is approved (urgent ones by a manager) before it is sent in the customer's thread, and each is logged in the Support log table. Adds an event handler, a script, a dataset, evaluators and tests. | advanced |
| **Draft a reply on each ticket** | Each new Zendesk ticket gets a drafted reply as an internal note: only your agents see it, and they send, change or ignore it. Personal data is hidden from the AI, and a ticket that tries to give the AI instructions gets no draft. An admin switches Zendesk on in Settings › Connectors. | beginner |

## Content

| Template | What it does | Level |
|---|---|---|
| **Blog post writer** | Outline, then draft, then an editor's review: a rejected draft is revised and comes back for review until the editor approves it. | intermediate |
| **Social media posts** | Turns one announcement into a LinkedIn post, a post for X and an Instagram caption, one step per network. It reads the newest entries of the Content calendar table first, so the new posts do not repeat them, and adds the new ones to it (Tables page) for someone to review and post. | beginner |
| **Translation with glossary** | Translates text into another language using your glossary for brand and product terms, then checks that every glossary term was used. | beginner |
| **Editorial crew** | A CrewAI crew researches and writes an article, an editor agent polishes it under a house rule, and a person approves it. Runs on CrewAI (`make crewai` on the server). | advanced |

## Sales

| Template | What it does | Level |
|---|---|---|
| **Lead qualification** | Scores an inbound lead (need, budget, timeline) as structured output; hot leads get a drafted first email, and every lead is added to the Leads table (Tables page) with its tier, for the sales team to follow up. | intermediate |
| **Product description writer** | Writes shop-ready product copy (headline, description, bullet points, SEO keywords) from a list of facts, as structured output. | beginner |
| **Quote with a follow-up** | Drafts a quote for a customer; once you approve it, it is e-mailed to them. Then it [waits](widgets.md#wait) up to three days for their reply (an event with the customer's address). If nobody replies, it writes a friendly reminder. Send the event `quote.replied` with the customer's address as its `key`. | intermediate |
| **Lead scoring with research** | Your own scoring block rates each inbound lead with clear rules; for a hot lead an agent looks the company up with Python tools from the workspace and drafts a first email, which is sent once a sales rep approves it. Every lead is saved in your CRM through its web API. Adds the block, the tools, a dataset, evaluators and tests. | advanced |

## Data extraction

| Template | What it does | Level |
|---|---|---|
| **Data extraction** | Turn free text (an email, an invoice) into validated structured fields with an agent's structured output. | beginner |
| **Meeting notes and action items** | Turns a meeting transcript into a summary, decisions and action items (owner, task, due date) as structured output, then drafts the follow-up email; once you approve it, it is sent to the attendees. | intermediate |

## Research

| Template | What it does | Level |
|---|---|---|
| **Ask your documents** | Answers questions from a knowledge base (Knowledge page) with citations: Search knowledge finds the best passages by words and meaning, then the model answers only from them and cites them as [1], [2]. Load the sample 'handbook' knowledge base to try it, and score its search with the sample retrieval eval set. | beginner |
| **Document Q&A** | Answers a question about a document you paste in (a contract, a manual, a policy): it first quotes the relevant passages, then answers only from them. | beginner |
| **Q&A from memory** | Answers from facts your workflows saved in memory: recalls the closest ones from the `knowledge` memory space and answers only from them. Fill the space first with Remember steps. For your documents, use *Ask your documents* and a [knowledge base](knowledge.md) instead. | intermediate |
| **Research brief** | Map-reduce research: one LLM call per topic in parallel, then a Deep Agent writes the brief and keeps findings in the user's long-term /memories/ folder. | intermediate |
| **Web research agent** | Plans search queries for a question, then an agent researches it with a Wikipedia search tool and writes a sourced answer. Every web call waits for your approval. | intermediate |
| **Resilient research agent** | A research agent built to keep going: a to-do list, long-term memory, shorter long chats, retries and backup models; a writer drafts in scratch files and must pass a quality check. | advanced |
| **Mixed-framework team** | Two agents from two frameworks in one flow: an OpenAI Agents SDK researcher hands its notes to a CrewAI writer, whose typed answer (a title and a summary) is checked where the two meet. Exports as one project that installs each framework. Runs need CrewAI on the server (`make crewai`). | intermediate |

## HR

| Template | What it does | Level |
|---|---|---|
| **Onboarding buddy** | A chat assistant for new hires that answers from your handbook excerpts and never repeats email addresses people paste in. Replace the sample handbook with yours. | beginner |
| **Resume screening** | Compares a resume with a job description (skills and experience only) as structured output; a recruiter approves the recommendation before anything happens. | intermediate |

## Engineering

| Template | What it does | Level |
|---|---|---|
| **Code review assistant** | Reviews a diff from two angles (bugs and security, then readability and tests) and writes one review comment. | intermediate |
| **GitHub issues digest to Slack** | An agent reads a repository's open issues in GitHub and writes a short digest, the most urgent first; then the digest is posted to a Slack channel. When the issues cannot be read, nothing is posted and the run says why. An admin switches GitHub and Slack on in Settings › Connectors and connects the organisation's accounts there; to try it, connect your own. | beginner |
| **Incident summary** | Turns raw incident notes (alerts, chat, timeline) into a timeline and a blameless summary; the incident lead approves it, then it is posted to your status channel in Slack or Teams. | beginner |
| **SQL query helper** | Drafts a SQL query that answers a question about your tables and explains it in plain English. It never connects to a database: you review and run the query yourself. | beginner |
| **Parallel code review panel** | Security, performance and readability reviewers look at a pull request at the same time (a group of steps with parallel branches and a Wait for all), and a lead reviewer writes one verdict. | advanced |
| **Incident agent network** | An incident lead weighs what three agents find (one over A2A, one over MCP, one built with the OpenAI Agents SDK), checks the issue tracker through an app connector and opens an issue after you approve. Replace its placeholder addresses. Not offered on the hosted service. | advanced |

## Operations

| Template | What it does | Level |
|---|---|---|
| **Policy compliance check** | Checks a document against your rules, quoting every passage that breaks one. Anything that is not clearly compliant goes to a reviewer. | intermediate |
| **Travel itinerary planner** | Plans a day-by-day itinerary within your budget from a short trip description, then writes a packing list for it. | beginner |
| **Content safety gate** | Checks a review or forum post for harmful content, turns it into a structured summary and checks the summary's format before it is ready to publish; anything that fails is held for a moderator. | intermediate |
| **Daily metrics report** | Every weekday morning your Python code gathers yesterday's numbers, an AI writes a short report as structured data and its format is checked; once someone approves it in the Inbox, it is posted to your team's Slack or Teams channel. Adds the script and a schedule (switched off). | intermediate |
| **Shared folder digest** | Each week (or day) an agent looks at a shared Google Drive folder, reads the files that changed and writes a short digest: what is new, what was decided, what needs someone. A person approves it, then it is posted to a Slack channel. An admin switches Google Drive and Slack on in Settings › Connectors. | advanced |

## Good to know

- **Human approval.** Approval workflow, Support triage, Email reply with approval, Blog post writer, Resume
  screening, Incident summary, Policy compliance check, Meeting notes and action items, Quote with a follow-up,
  Daily metrics report, Lead scoring with research and Support inbox from email events pause for a person; answer
  in the Run tab or the [Inbox](run-and-debug.md).
- **Waiting.** Quote with a follow-up pauses at a Wait step until the customer's reply event arrives or three days
  pass, then continues on its own ([Waiting runs](run-and-debug.md#waiting-runs)). In the Run tab it shows as
  *Waiting*; send `{"type": "quote.replied", "data": {"key": "<the customer's address>"}}` on the **Events** page to
  try the reply.
- **Structured output.** Data extraction, Product description writer, Lead qualification, Meeting notes and action
  items and Resume screening return validated JSON in the `structured_response` field.
- **Web access.** Web research agent can call Wikipedia's public search API; each call waits for your approval
  (remove the tool from **Tools that need approval** on the Researcher block to let it search freely).
- **No database access.** SQL query helper only drafts a query from the schema you paste; you run it yourself.
- **Documents or memory.** To answer questions from documents (manuals, policies, help pages), use *Ask your
  documents* with a [knowledge base](knowledge.md#knowledge-or-memory). Q&A from memory answers from facts workflows
  saved in the `knowledge` [memory](memory.md) space instead; Memory concierge remembers, recalls and forgets per person; Resilient research agent keeps findings with memory
  tools.
- **Events and code.** Support inbox from email events starts on an event your handler receives; send one from the
  [Events](workspace.md) page to try it. Lead scoring with research and Daily metrics report run your workspace code.
- **Safety.** Support inbox checks for prompt injection and hides personal data; Content safety gate checks for
  harmful content and the output format.
- **Other frameworks.** Every template exports as a project (see [Export and deploy](export.md)); exports to other
  agent frameworks list what does not carry over before you download.
