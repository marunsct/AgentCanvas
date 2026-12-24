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
3. **Replace what is missing.** Documents go to a [knowledge base](knowledge.md). Slack, e-mail, web requests and
   spreadsheets become [steps that act](actions.md) or [business app steps](connectors/index.md). Custom code becomes a
   Python step.
4. **Check it against the old one.** Run a few real questions, save the good answers as
   [test cases](evaluation.md), and compare models if you like. Test runs send nothing.
5. **Publish it**, and point your application or website at the new address ([Publish](publish.md)). To keep running
   on the OpenAI Agents SDK, set the framework to it and [export the project](export.md).

## How to export from each builder

| Builder | Where the file comes from |
|---|---|
| **Langflow** | In the flow, **⋮ → Export** (or the flow's menu on the projects page → **Export**), with *Save with my API keys* switched off. |
| **Flowise** | Chatflows and Agentflows: the flow's settings (⚙) → **Export Chatflow** / **Export Agentflow**. |
| **n8n** | The workflow's **⋯ → Download**, or select all nodes on the canvas and copy them (Ctrl/⌘+C) into a `.json` file. |

API keys are never read from the file: models use the project's keys (see [Models and API keys](models.md)).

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
| API Request, Requests Get/Post, HTTP Request tool | **HTTP tool** block (only the URL's host is allowed) |
| If-Else / Conditional Router, If, Switch, Flowise Condition | **Path** step with a rule for each branch (equals, contains, starts with, regex, empty, number comparisons) |
| Flowise Human Input | **Ask for approval**, then a path: *proceed* or *reject* |
| Edit Fields (Set), Direct Reply | **Set values** step |
| Chat memory (Message History, Buffer Memory, Simple Memory) | Left out: a conversation keeps its messages on its own |
| Anything else (custom code, Slack, databases…) | A placeholder **Set values** step that writes a TODO, listed in the notes |

A step that needs several earlier steps (two prompts feeding one model) gets a **Wait for all** in front of it.
Branches that exclude each other (the two sides of an If) do not: whichever ran continues.

The model names in the file are kept (`openai:gpt-4.1-mini`, `ollama:llama3.3`…); a model the catalogue does not
know shows a warning in **Problems**, and you can pick another in the model block.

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
it recognised (`langflow`, `flowise`, `n8n`, `agentspec` or `openai_agents`) and the `report` lines.
