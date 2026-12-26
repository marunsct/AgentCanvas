# Coming from OpenAI Agent Builder, Flowise, Langflow or n8n

Already built a flow in another visual builder? Bring it with you. On the home page, under **…or bring one from
Langflow, Flowise, n8n or another agent framework**, press **Import a file…** and pick the JSON file the other
builder exports. AgentCanvas recognises which builder wrote it and creates a new workflow:

- a file that carried over completely opens straight away;
- otherwise a note lists what changed or did not carry over (a tool AgentCanvas has no block for, a chat memory
  component, a custom code node), with a link to open the workflow. Check those points, then run it.

The same button also imports [Open Agent Spec](agents-and-connectors.md) files (from WayFlow, or pyagentspec's
LangGraph and AutoGen adapters).

!!! note "Two builders have closed"
    **OpenAI's Agent Builder** and its Evals were [shut down](https://developers.openai.com/api/docs/deprecations) on
    30 November 2026. **Flowise** [reached its end of life](https://github.com/FlowiseAI/Flowise/discussions/6727) on
    31 August 2026. Files from both import here: see
    [Moving from Flowise or OpenAI Agent Builder](#moving-from-flowise-or-openai-agent-builder). (Both pages checked on
    2026-12-25.)

## Moving from Flowise or OpenAI Agent Builder

1. **Get the file.**
    - *Flowise:* on your own server, open the flow's settings (⚙) and choose **Export Chatflow** or **Export
      Agentflow**. Do it for each flow, and keep the documents and keys the flows use.
    - *OpenAI Agent Builder:* the builder is gone, so you need the Agents SDK code you exported in Python before it
      closed, or the code your application runs now. Without either, describe the flow to the
      [Copilot](copilot.md) and it builds a first version.
2. **Import it** with **Import a file…** on the home page, and read the notes: they list each thing that did not carry
   over.
3. **Replace what is missing.** Documents go to a [knowledge base](knowledge.md). Apps the importer did not map become
   [business app steps](connectors/index.md) or [steps that act](actions.md). Custom code becomes a Python step.
4. **Check it against the old one.** Run a few real questions, save the good answers as
   [test cases](evaluation.md), and compare models if you like. Saved tests send nothing;
   ▶ Run in the editor does, unless you tick **Dry run**.
5. **Publish it**, and point your application or website at the new address ([Publish](publish.md)). To keep running
   on the OpenAI Agents SDK, set the framework to it and [export the project](export.md).

## How to export from each builder

| Builder | Where the file comes from |
|---|---|
| **Langflow** | In the flow, **⋮ → Export** (or the flow's menu on the projects page → **Export**), with *Save with my API keys* switched off. |
| **Flowise** | Chatflows and Agentflows: the flow's settings (⚙) → **Export Chatflow** / **Export Agentflow**. |
| **n8n** | The workflow's **⋯ → Download**, or select all nodes on the canvas and copy them (Ctrl/⌘+C) into a `.json` file. |

API keys are never kept from the file: models use the project's keys (see [Models and API keys](models.md)), and app
steps the connections made here. A header, parameter, field or value that is named like a credential, or looks like one,
is left out, and the notes say which. The importer cannot recognise every secret: a password in the middle of a prompt
comes along as text, so look through your prompts.

## What becomes what

AgentCanvas workflows are a sequence of **steps** that read and write named **fields**; the other builders draw
data flowing between components. The importer keeps the components that *do* something as steps and folds the rest
into them.

| In the file | In AgentCanvas |
|---|---|
| Chat Input, Chat Trigger, a chatflow's question | The workflow is a chatbot: it reads the chat (`messages`), and prompts use `{{ state.messages[-1].content }}` for the latest message |
| Text Input, form inputs, `$json.<name>` from a webhook or manual trigger | An input field `<name>` |
| Prompt / Prompt Template | The instructions of the AI step it feeds; `{variables}` become `{{ state.<field> }}`, and a doubled brace (`{{` in a JSON example) is one plain brace, as in the builder. Text that would read as a template tag is kept as plain text (wrapped in `{% raw %}`), and the report says so |
| A model component that answers (OpenAI, Anthropic, Gemini, Ollama, Groq…), LLM Chain, Basic LLM Chain, Flowise LLM node | **Ask AI** step with its own model block; its answer is in `<name>_reply` |
| Agent, Tool Agent, AI Agent, Flowise Agent node | **AI agent** step; the chat model plugged into it becomes its model block |
| API Request, Requests Get/Post, HTTP Request tool plugged into an agent | **HTTP tool** block (only the URL's host is allowed) |
| n8n HTTP Request, Flowise HTTP node, Langflow API Request on its own | **HTTP request** step with its method, address, parameters, headers and body. Later steps read its answer. A dry run or a saved test only shows what it would send |
| n8n app tools plugged into an AI Agent (Slack, Gmail, Google Sheets, Notion, HubSpot…) | A **Business app** block plugged into the agent, with only the actions its tools did. Settings n8n had fixed are listed in the notes, for the agent's instructions ([more](#n8n-app-tools-of-an-agent)) |
| n8n Slack, Gmail, Google Sheets, Airtable, GitHub, Outlook, Teams, Jira and Google Calendar nodes used as steps; a Flowise Gmail tool that sends or drafts | A **Do something in an app** step with its settings ([which actions](#n8n-app-steps-and-triggers)) |
| n8n Schedule Trigger, Webhook and app triggers; a Flowise schedule or webhook start | A [trigger](publish.md#triggers), **switched off**, that fills the input fields the steps read |
| If-Else / Conditional Router, If, Switch, Flowise Condition | **Path** step with a rule for each branch (equals, contains, starts with, regex, empty, number comparisons) |
| Flowise Human Input | **Ask for approval**, then a path: *proceed* or *reject* |
| Edit Fields (Set), Direct Reply | **Set values** step |
| Chat memory (Message History, Buffer Memory, Simple Memory) | Left out: a conversation keeps its messages on its own |
| Anything else (custom code, databases, app actions we do not have…) | A placeholder **Set values** step that writes a TODO, listed in the notes with the reason |

A step that needs several earlier steps (two prompts feeding one model) gets a **Wait for all** in front of it.
Branches that exclude each other (the two sides of an If) do not: whichever ran continues.

The model names in the file are kept (`openai:gpt-4.1-mini`, `ollama:llama3.3`…); a model the catalogue does not
know shows a warning in **Problems**, and you can pick another in the model block.

## n8n app steps and triggers

| n8n node | What is kept |
|---|---|
| Slack | post a message (to a channel, a person's ID or a thread), read a channel, list channels, add a reaction |
| Gmail | send, reply, draft, get, get many, mark as read or unread, add or remove one label, get a thread |
| Google Sheets | get rows (without its filter), append a row |
| Airtable | get, search, create, delete; update by record id; create or update by up to three fields |
| GitHub | create, get, edit and comment on an issue, get a repository's issues |
| Outlook, Teams | send, reply to and get an e-mail; post or reply in a channel |
| Jira, Google Calendar | create, get, update and search issues, add a comment; create, get and delete an event |

| n8n trigger | Here |
|---|---|
| Schedule Trigger | A schedule in the workflow's time zone. Rules in seconds and "every few weeks" have none |
| Webhook | A webhook with a secret address of its own. n8n's address and sign-in do not carry over, and the app must send `POST` |
| Gmail, Google Sheets (row added), Slack (messages of one channel), GitHub (issues), Outlook, Google Drive (new file in a folder), Google Calendar (event created) | The [app trigger](connectors/index.md) of that connector. A Gmail trigger gets a step that reads the e-mail, when later steps use its text |

After the import:

1. An admin switches the connectors on and connects them in **Settings › Connectors**.
2. Open the workflow. A setting the file left open (an empty channel, say) is marked in **Problems**.
3. Try it, publish it, then switch its triggers on under **Publish › Triggers**. For a webhook, press **New secret
   address** first and give that address to the sending app.

Two things work differently. n8n runs a step once for **each item** it gets; here a step runs once, so after a step
that gives a list (rows, e-mails) the next ones read the first item. Put them in a **Repeat for each item** step to do
all: the notes say where. And a **dry run or a saved test sends nothing**, so the answer of a web request or of a step that changes
something is empty in it, and paths that depend on it take their "otherwise" side.

## n8n app tools of an agent

An app node plugged into an n8n **AI Agent** (Gmail, Slack…) becomes a **Business app** block plugged into the agent
here. Each agent gets one block per app, with only the actions its tools did. The block is set like one you add
yourself: an action that changes something asks a person first, and it uses the connection made here.

This works for Slack, Gmail, Google Sheets, Google Drive, Google Calendar, Airtable, GitHub, Outlook, Teams, Excel,
SharePoint, Jira, Notion, HubSpot, Linear, Asana, Zendesk, Stripe, Twilio, Salesforce and ServiceNow, for the
operations their [connectors](connectors/index.md) have.

- **What n8n had fixed is not fixed here.** A tool that could only post to one channel or read one sheet becomes an
  action whose fields the agent fills in. The notes list these values, or say that there were some: write them in the
  agent's instructions, and use a connection that reaches no more than it should.
- **What does not map is named in the notes**, with what to add: an operation the connector does not have (deleting a
  Slack message, changing the sheet row that has a certain value), or an app without a connector (Telegram, say).
- A tool that was switched off in n8n is left out.

## From OpenAI Agent Builder or the Agents SDK

Use the Python code that Agent Builder exported for the Agents SDK, saved as a `.py` file (any Python file written with the [OpenAI Agents SDK](https://openai.github.io/openai-agents-python/) works the same way).
**Import a file…** reads it without running it:

| In the code | In AgentCanvas |
|---|---|
| `Agent(name=…, instructions=…, model=…)` | **AI agent** step with its instructions and an AI model block (`openai:<model>`); `model_settings` keep `max_tokens` (and `temperature` for models that take one) |
| instructions written as a function (Agent Builder writes one when they use variables) | the text the function returns; the workflow input is the chat message the agent already gets, other variables are listed in the notes |
| `output_type=SomeModel` (a Pydantic class in the file) | the agent's **answer shape**, written to `structured_response` |
| `@function_tool` functions | **Python tool** blocks; their code goes to the workspace as `tools/<workflow>_tools.py`, as LangChain `@tool`s |
| `handoffs=[…]`, `other.as_tool(…)` | the agent becomes a **Planning Agent** with the others as its specialists (their answers come back to it) |
| the `Runner.run(…)` calls | the order of the steps |
| `WebSearchTool`, `FileSearchTool`, code interpreter, hosted MCP (inline or assigned to a name, as Agent Builder writes them) | listed in the notes with what to use instead (an HTTP tool, a knowledge base, a script, an App connector at the MCP server's address) |
| guardrails, `if`/`else` between agents | listed in the notes: add a safety step or a **Choose a path** step |

Agent Builder's file search used OpenAI vector stores: upload the same files to a [knowledge base](knowledge.md).
Its evaluations did not come with the code; build a [dataset and evaluators](evaluation.md) from a few runs.

## Through the API

```bash
curl -X POST http://localhost:7777/api/v1/projects/prj_default/workflows/import \
  -H 'Content-Type: application/json' \
  -d "{\"file\": $(cat my-flow.json)}"
```

For Agents SDK code send `{"code": "<the Python>"}` instead of `file`. The answer has the new workflow, the `format`
it recognised (`langflow`, `flowise`, `n8n`, `agentspec` or `openai_agents`) and the `report` lines. Triggers it made
are in `GET /v1/workflows/{id}/triggers`, switched off.
