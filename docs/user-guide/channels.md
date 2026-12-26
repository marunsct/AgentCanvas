# Talk to a deployment from Slack or Teams

A published workflow can answer people in Slack. They mention its bot in a channel, or write to it directly, and the
answer comes in the thread. A reply in the same thread goes on with the same conversation. When the workflow needs
an approval, Slack shows **Approve** and **Deny** buttons, and the people who may decide can press them there.

You connect a Slack app of your own: AgentCanvas gives you everything to paste, and you need no code. For Microsoft
Teams, see [Talk to a deployment from Teams](#talk-to-a-deployment-from-teams) below: it works the same way.

## Connect Slack

1. Publish the workflow ([Publish and integrate](publish.md)). Its first text input gets each message (an input
   named like `question`, `message` or `query` first). The workflow's answer is the reply.
2. Open **Publish › Share & embed** and, under the deployment, **Slack**. Press **Set up Slack**. You get an *app
   manifest* and two addresses.
3. In Slack, open [api.slack.com/apps](https://api.slack.com/apps), press **Create New App › From a manifest**,
   pick your workspace and paste the manifest (**Copy** next to it). Create the app.
4. In the new app:
    - **Basic Information › App Credentials**: copy the **Signing Secret**;
    - **Install App** (or **OAuth & Permissions**): install it to your workspace, then copy the **Bot User OAuth
      Token** (it starts with `xoxb-`).
5. Back in AgentCanvas, paste both and press **Save**. AgentCanvas asks Slack whether the token works and shows the
   workspace it is for.
6. In Slack, open **Event Subscriptions** and press **Retry** (or **Verify**) next to the request URL: Slack checks
   it now that AgentCanvas knows the signing secret. **Interactivity & Shortcuts** has the second address already.
7. Invite the bot to a channel (`/invite @your-bot`) and mention it, or open it under **Apps** in Slack and write
   to it.

The panel says **Ready** once the token and the secret are saved. If Slack later refuses the token (it was revoked,
or the app was removed), the panel shows why: paste a new token.

The app asks Slack only for what it needs: to read messages that mention it and direct messages to it, to post its
answers, and to look up a person's e-mail address when they press a button (`app_mentions:read`, `chat:write`,
`im:history`, `users:read`, `users:read.email`). It never reads a channel's other messages.

## What people see

- The bot answers in a thread under the message: first *Working on it…*, then the answer in its place.
- Files are not read. A message with a file is answered by its text, and the bot says so; one without any text is
  asked for again in words.
- The first answer in a thread says that it comes from an AI (the deployment's [AI notice](publish.md#share-as-an-app-or-a-chat-widget)
  wording, without the link page's own changes).
- A reply in the same thread continues the conversation; a new message starts a new one.
- If the workflow asks something (an *Ask a person* step), the question appears in the thread: the answer is a reply
  in that thread.
- While a message is still being answered, or an approval waits, a new message in that thread is not started: the
  bot says so.
- Text the workflow writes is shown as text: it cannot mention `@channel` or anyone else, or show a link under other
  words.

## Approvals in Slack

When a run waits for an *Ask for approval* step (or an agent's tool approval), the thread shows what is to be
approved, with **Approve** and **Deny**. Pressing one decides as the AgentCanvas member whose e-mail address is the
one Slack has for that person, with the same checks as the Inbox:

- they must be a member of the organisation, with a role in the project that may decide (reviewer or above);
- if the step names who decides (roles, groups or people), they must be one of them;
- if your organisation does not let people approve their own runs, or the step says **Not the person who started the
  run**, the person who wrote the message cannot approve it, here or in the Inbox;
- people of another workspace (Slack Connect) cannot decide: their workspace says what their address is.

Anyone else is told, in a message only they see, why they cannot decide. The decision is in the audit log
(`slack_interaction`, with the member as who did it); the message then shows who decided, without the buttons, and
the answer follows in the thread. The item is in the Inbox too: deciding it there also continues the Slack thread.

Approvals are decided in the Inbox only, never in Slack, when:

- you untick **Approvals can be decided in Slack** in the panel;
- your organisation requires a multi-factor sign-in to decide, or the server's sign-in decides roles (Matura);
- the item is a question that needs a written answer.

## What applies to Slack runs

A message from Slack starts an ordinary run of the deployment:

- the organisation's [policies](accounts.md#policies-when-a-run-starts), run holds and
  [guards](accounts.md#organisation-guards) apply. While runs are held, the bot says the assistant is paused;
- the deployment's rate limits count it, and its [limits for each end user](publish.md#limits-for-each-end-user)
  count each Slack person as one end user (`slack:<deployment>:<workspace>:<person>`);
- the Runs page shows its source as *slack*;
- switching the Slack app off in the panel, or taking the deployment down, stops the answers at once.

## Security

- Every request from Slack is checked against the app's signing secret (Slack's signature over the time and the
  body; requests more than five minutes old are refused) before anything else happens. Slack sends a message again
  when it gets no answer in time: the second one starts nothing.
- The bot token and the signing secret are encrypted with your organisation's data key. They are never shown again,
  in the app, the API or the audit log.
- AgentCanvas talks to `slack.com` only. Answers waiting to be posted are kept encrypted, and tried again for a
  while if Slack does not take them.
- Removing the Slack app in the panel deletes its token and secret; remove the app in Slack too.

## For developers

`GET`, `PUT` and `DELETE /v1/deployments/{dep_id}/channels/slack` read, set up (`{"bot_token", "signing_secret",
"enabled", "approvals"}`; the first `PUT`, even empty, makes the addresses and the manifest) and remove a
deployment's Slack app. Slack calls `POST /v1/channels/slack/{binding_id}/events` and
`POST /v1/channels/slack/{binding_id}/interactions`.

## Talk to a deployment from Teams

A published workflow can answer people in Microsoft Teams too. They write to its bot in a personal chat, or mention
it in a channel or a group chat, and the answer comes in the same place. Approvals show **Approve** and **Deny** on a
card. You register a bot of your own in Azure; AgentCanvas gives you the address to paste and the Teams app to upload.

### Connect Teams

1. Publish the workflow, as for Slack. Its first text input gets each message.
2. Open **Publish › Share & embed** and, under the deployment, **Microsoft Teams**. Press **Set up Teams**. You get
   the bot's *messaging endpoint*.
3. In the [Azure portal](https://portal.azure.com), create an **Azure Bot**. Choose **Single Tenant** and let it
   create a new app registration. Then, in the bot:
    - **Configuration**: paste the messaging endpoint, and copy the **Microsoft App ID** and the **App Tenant ID**;
    - **Configuration › Manage Password** (the app registration's **Certificates & secrets**): make a **New client
      secret** and copy its **Value** (not its ID);
    - **Channels**: add **Microsoft Teams**.
4. Back in AgentCanvas, paste the App ID, the tenant ID and the client secret, and press **Save**. AgentCanvas signs
   the bot in with Microsoft to check them.
5. Press **Download the Teams app** and upload the file in Teams: **Apps › Manage your apps › Upload an app** (or
   your Teams admin uploads it in the Teams admin centre, for everyone). Add it to a team or a chat, or open it to
   write to it.

The panel says **Ready** once the three values are saved and Microsoft accepted them. If Microsoft later refuses
the secret (it expired, or was deleted), the panel shows why: make a new secret and paste it. Client secrets expire:
note the date Azure shows.

### What people see in Teams

- In a channel, the bot answers in the thread of the message that mentions it; a reply in that thread that mentions
  it again continues the conversation. Teams gives a bot only the messages that mention it.
- Files and pictures are not read. A message with a file is answered by its text, and the bot says so; one without any
  text is asked for again in words.
- A personal chat with the bot, and a group chat, are each one conversation that goes on.
- First *Working on it…*, then the answer in its place. The first answer says it comes from an AI.
- Text the workflow writes is shown as text: a link shows its address, never other words over it, and no picture is
  loaded.
- Questions, busy and approval waits work as in Slack.

### Approvals in Teams

Pressing **Approve** or **Deny** decides as the AgentCanvas member whose e-mail address is the one Teams has for
that person, with the same checks as the Inbox and as Slack. Guests, and people of another tenant, cannot decide.
Teams cannot show a bot's message to one person in a channel, so a refusal is said in the conversation, naming the
person. The decision is in the audit log (`teams_messages`, with `via: teams` and the member as who did it); the card
then shows who decided, without its buttons.

The same switches apply: untick **Approvals can be decided in Teams** to keep them to the Inbox. Multi-factor sign-in
and Matura keep them to the Inbox too.

### Security in Teams

- Every request from Teams carries a token Microsoft signed. AgentCanvas checks it before anything else, as
  Microsoft asks: signed with one of the Bot Framework's published keys, issued by the Bot Framework, for this bot's
  App ID, not expired, from a key Microsoft endorses for Teams, and for the Teams service the message came from.
  The keys are cached and fetched again when Microsoft changes them. Anything else is refused.
- A message Teams sends twice starts nothing.
- The client secret is encrypted with your organisation's data key and never shown again.
- AgentCanvas talks to Microsoft only: its sign-in (`login.microsoftonline.com`), its keys
  (`login.botframework.com`) and the Teams service a message came from, which must be one of Microsoft's
  addresses. The bot's token is sent nowhere else.
- The bot works in Microsoft's commercial cloud. Government clouds (GCC High, DoD) are not supported yet.

### For developers (Teams)

`GET`, `PUT` and `DELETE /v1/deployments/{dep_id}/channels/teams` read, set up (`{"app_id", "tenant_id",
"app_password", "enabled", "approvals"}`) and remove a deployment's Teams bot;
`GET /v1/deployments/{dep_id}/channels/teams/package` is the Teams app package (a zip). Teams calls
`POST /v1/channels/teams/{binding_id}/messages`. Each Teams person is one end user,
`teams:<deployment>:<tenant>:<person>`, and the Runs page shows the source *teams*.
