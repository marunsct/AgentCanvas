# Test as three personas (2026-12-27)

After release 0.32.3 was merged and deployed, the whole product was tested by three personas. What was fixed is in the
CHANGELOG's section "Test as three personas, 2026-12-27"; the choices are in [decisions.md](decisions.md) (PT-1 to PT-14).

## Who tested what

| Persona | Area | Result |
|---|---|---|
| Unit tester | Server | 59 new test functions (about 185 cases); 15,000 hostile requests gave a 500 on 14 routes before the fixes, 13,616 gave none after |
| Unit tester | Web app | Coverage by lines 82.6 → 88.1 %, by branches 72.0 → 77.1 % |
| Functional tester | App connectors | 14 bugs |
| Functional tester | Messages, triggers, sign-in | 14 bugs, 5 improvements |
| Functional tester | Rollout, load, recovery, evaluation | 11 bugs, 5 improvements |
| Functional tester | Models, MCP, A2A, knowledge, storage, exports | 23 bugs, 2 suspected |
| Functional tester | Settings, roles, permissions | 12 bugs, 5 improvements (97 checks fine) |
| End user | 42 templates and 6 jobs for the Copilot, with a real local model | 14 bugs, 5 improvements |

## The worst of what was found, all fixed

- The Copilot built "ask for approval, then send" with nothing reading the answer: Reject still sent the e-mail (E135).
- A person could approve their own request from Slack although the step forbids it.
- A schema could make the server fetch an address, and a pattern in one could keep it busy for hours.
- What an organisation guard hides in a tool's answer still reached the caller and the stored run; agents of other frameworks
  inside a LangGraph flow had no guards at all.
- Preview exports sent the prompts and the key of a model with its own address to OpenAI.
- An operator who suspended their own organisation could not get back in.
- An API caller never got the result of a run that had paused.

## Open

- `github_issues_to_slack` can post the agent's own failure text to Slack.
- `POST /org/members/{id}/erase` needs only `data.export`, yet it removes the member: a decision for the owner.
- An unguarded workflow's own error text and "budget exceeded" reach API callers.
- The editor's W031 does not know the server's step limit.
- A project whose own model key cannot be read may fall back to the server's key.
- The code scan reports "Regular expression injection" at `schema_check.py`: patterns in users' schemas are run by design, after
  a check that they end soon.

## Not tested

- **Real services.** Every app, mail server, sign-in server, key service and store was a stand-in on this machine. Real Slack,
  Teams, Google, Zendesk, Azure, Sentinel or LangSmith accounts were not used.
- PostgreSQL beyond what CI runs; two API servers at once; the database going away.
- A microphone and speech services; a real screen reader; the shipped nginx's list of sites that may show the widget.
- MCP questions from servers that use the older way; `agent_network` with a real model.

## Requests that left the machine by mistake

The brief was that nothing leaves it. Testing exports and embeddings sent about four requests to OpenAI and one to Mistral, with
made-up text and made-up keys, all refused (401). CrewAI and Agno exports probably sent their usage telemetry, and ADK exports
probably fetched a public price list. Later runs had outside connections blocked. The exports no longer do either.
