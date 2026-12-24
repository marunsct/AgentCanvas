# Microsoft Teams

Post messages and replies to Microsoft Teams channels, read a channel's messages, and list the teams and channels
the connected account belongs to. Messages are posted as the person (or service account) who connected. To let
people talk to a deployment *in* Teams, use the Teams channel instead ([Slack and Teams](../channels.md)).

## What it can do

| Action | Changes something | What it does |
|---|---|---|
| **Check the connection** (`who_am_i`) | no | The Microsoft 365 account the connection signs in as. |
| **List teams** (`list_teams`) | no | The teams the connected account is a member of, with their ids. |
| **List channels** (`list_channels`) | no | The channels of a team, with their ids. |
| **Post to a channel** (`post_message`) | yes | Post a message to a channel, as the connected account (text, or html with format html). |
| **Reply in a channel** (`reply_to_message`) | yes | Reply to a channel message, in its thread. |
| **Read a channel's messages** (`read_messages`) | no | The newest messages of a channel (without their replies). |

Scopes it asks for when someone connects:

- `offline_access`
- `User.Read`
- `Team.ReadBasic.All`: List teams
- `Channel.ReadBasic.All`: List channels
- `ChannelMessage.Send`: Post to a channel, Reply in a channel
- `ChannelMessage.Read.All`: Read a channel's messages

## Set up the app in Microsoft Entra (an admin, once)

1. In the [Microsoft Entra admin centre](https://entra.microsoft.com/), open **App registrations › New
   registration**. Name it (e.g. *AgentCanvas*), choose **Accounts in this organizational directory only**, and add
   a **Web** redirect URI: `<AgentCanvas address>/oauth/callback` (e.g. `https://canvas.example.com/oauth/callback`; the address is `AGENTCANVAS_PUBLIC_URL`, and **Settings › Connectors** shows it).
2. Under **API permissions › Add a permission › Microsoft Graph › Delegated permissions**, add the permissions
   listed above (`offline_access` and `User.Read` too), then **Grant admin consent** for your organisation.
3. Under **Certificates & secrets**, create a **client secret** and copy its *value* (it is shown once). Note when it
   expires: connections stop working then, until you enter a new one.
4. In **Settings › Connectors › Microsoft Teams**, enter the app's **Application (client) ID** and the secret, set
   **Tenant** to your tenant's id or domain (e.g. `contoso.onmicrosoft.com`; **Overview** shows both), switch it on
   and save.

One app registration can serve Outlook mail, Excel, Microsoft Teams and SharePoint and OneDrive: add the permissions
of each connector you use to it, and enter the same client ID, secret and tenant for each.

## Connect and use it

Once it is switched on, each person opens **Settings › Connectors**, clicks **Connect** and signs in at the app (or pastes a key);
**Test** runs *Check the connection*. An admin can also connect the organisation's **service** account, which
schedules, webhooks and deployments use. In a workflow, plug a **Business app** block into an agent's tools or use a
**Do something in an app** step ([Business apps on the canvas](../agents-and-connectors.md#business-apps-on-the-canvas)).
Actions that change something ask a person first by default.

## Good to know

- Teams and channels are named by their ids: **List teams** and **List channels** give them (a channel's id
  looks like `19:…@thread.tacv2`). **Reply in a channel** needs the id of the message replied to.
- Messages are plain text unless `format` is `html`; Teams keeps simple formatting (bold, lists, links) and
  removes the rest.
- **Read a channel's messages** needs `ChannelMessage.Read.All`, which only an admin can consent to. Leave it
  out of the app registration if you only post: the other actions keep working, and that one says the permission
  is missing.
- Posting to a private or shared channel needs the connected account to be a member of it.
