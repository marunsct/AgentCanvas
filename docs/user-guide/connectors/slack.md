# Slack

Post and read messages, react to them, list channels, look people up by e-mail, and start a workflow when a
message is posted in a channel.

## What it can do

| Action | Changes something | What it does |
|---|---|---|
| **Check the connection** (`who_am_i`) | no | The workspace and bot user the connection signs in as. |
| **Post a message** (`post_message`) | yes | Post a message to a channel (by ID, e.g. C0123456789), optionally as a reply in a thread. |
| **List channels** (`list_channels`) | no | The workspace's public channels that are not archived. |
| **Read a channel's messages** (`read_messages`) | no | A channel's latest messages, newest first (up to 100), optionally only those after a time (a message ts). |
| **React to a message** (`add_reaction`) | yes | Add an emoji reaction (its name without colons, e.g. white_check_mark) to a message. |
| **Find a person by e-mail** (`find_user_by_email`) | no | The Slack user with this e-mail address. |

Triggers (checked on a schedule, for workflows that start when something happens in the app):

| Trigger | What starts it |
|---|---|
| **New message in a channel** (`new_message`) | A message posted in a channel the app is in. What the app itself posts there does not count, so a workflow may answer in the same channel. |

Scopes it asks for when someone connects:

- `chat:write`: Post a message
- `channels:read`: List channels
- `channels:history`: Read a channel's messages, New message in a channel
- `reactions:write`: React to a message
- `users:read`: Find a person by e-mail
- `users:read.email`: Find a person by e-mail

## Set up the app in Slack (an admin, once)

1. At [api.slack.com/apps](https://api.slack.com/apps), choose **Create New App › From scratch** and pick your
   workspace.
2. Under **OAuth & Permissions**, add the redirect URL `<AgentCanvas address>/oauth/callback`
   (e.g. `https://canvas.example.com/oauth/callback`; the address is `AGENTCANVAS_PUBLIC_URL`, and **Settings › Connectors** shows it), and add the scopes listed above as **Bot Token
   Scopes**.
3. Under **Basic Information**, copy the client ID and client secret into **Settings › Connectors › Slack**, switch
   it on and save.

The app posts and reads as its bot user: invite it to a channel (`/invite @your-app`) before it reads or posts there.
Connections made before an upgrade that added scopes (this one added `reactions:write`) need **Reconnect** to use the
new actions.

## Connect and use it

Once it is switched on, each person opens **Settings › Connectors**, clicks **Connect** and signs in at the app (or pastes a key);
**Test** runs *Check the connection*. An admin can also connect the organisation's **service** account, which
schedules, webhooks and deployments use. In a workflow, plug a **Business app** block into an agent's tools or use a
**Do something in an app** step ([Business apps on the canvas](../agents-and-connectors.md#business-apps-on-the-canvas)).
Actions that change something ask a person first by default.

## Good to know

- Channels are named by id (`C0123456789`): **List channels** gives them, or Slack's channel details show it.
- **New message in a channel** fires for messages posted after its first check, in a channel the app is in. What the
  app itself posts starts nothing, so a message one workflow posts does not start another one either.
