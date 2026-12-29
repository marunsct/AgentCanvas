# Twilio

Send SMS and WhatsApp messages from a Twilio account, and read the messages it sent and received. It signs in with
a Twilio API key's SID and secret, which each person (or an admin, for the service account) enters.

## What it can do

| Action | Changes something | What it does |
|---|---|---|
| **Check the connection** (`who_am_i`) | no | The Twilio account the connection reaches, and whether it is active. Needs the Auth token or a Main API key: Twilio does not let a Standard key read the account. |
| **Send an SMS** (`send_sms`) | yes | Send a text message to a phone number (E.164, e.g. +4915112345678), from one of the account's numbers or a messaging service. |
| **Send a WhatsApp message** (`send_whatsapp`) | yes | Send a WhatsApp message from the account's WhatsApp sender. Within 24 hours of the person's last message any text may go; otherwise WhatsApp takes only an approved template (content_sid, with content_variables as a JSON object in a string, e.g. {"1": "Ana"}). |
| **List messages** (`list_messages`) | no | Messages the account sent or received, newest first; with to or from, only those (a WhatsApp number as whatsapp:+4915112345678). |
| **Read a message** (`get_message`) | no | One message and its delivery status, by its SID (SM... or MM...). |

## Set up Twilio (an admin, once)

1. In **Settings › Connectors › Twilio**, set **Account SID** to the account's SID (`AC…`, on the Twilio Console's home
   page), switch it on and save.
2. In the Twilio Console, under **Account › API keys & tokens**, create a **Standard** API key. Enter its **SID** as
   the user name and its **secret** as the password with **Connect** (or for the service account). The Account SID
   and Auth token work too, but give the connection the whole account.

## Connect and use it

Once it is switched on, each person opens **Settings › Connectors**, clicks **Connect** and signs in at the app (or pastes a key);
**Test** runs *List messages* (a read, which a Standard key may do). An admin can also connect the organisation's **service** account, which
schedules, webhooks and deployments use. In a workflow, plug a **Business app** block into an agent's tools or use a
**Do something in an app** step ([Business apps on the canvas](../agents-and-connectors.md#business-apps-on-the-canvas)).
Actions that change something ask a person first by default.

## Good to know

- Phone numbers are E.164 (`+4915112345678`). A message comes from one of the account's numbers (`from`) or a
  messaging service (`messaging_service_sid`).
- WhatsApp takes free text only within 24 hours of the person's last message; otherwise send an approved template
  (`content_sid`, with its variables as JSON text in `content_variables`).
- Sending a message costs money on your Twilio account. Messages that arrive are not a trigger here: point the
  number's incoming-message webhook at a [webhook trigger](../publish.md#triggers) instead.
