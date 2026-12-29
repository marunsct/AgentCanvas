# Google Calendar

List calendars and events, create, update, move and delete events, find busy times, and start a workflow when an
event is added to a calendar.

## What it can do

| Action | Changes something | What it does |
|---|---|---|
| **Check the connection** (`who_am_i`) | no | The connected account's primary calendar (its id is the account's e-mail address). |
| **List calendars** (`list_calendars`) | no | The calendars in the account's calendar list, with their ids. |
| **List events** (`list_events`) | no | A calendar's events between two times (RFC 3339, e.g. 2026-12-24T09:00:00Z), in the order they start; repeating events come as each occurrence. calendar: primary, or a calendar's id. |
| **Read an event** (`get_event`) | no | One event of a calendar. |
| **Create an event** (`create_event`) | yes | Add an event: start and end are times (RFC 3339 with an offset, e.g. 2026-12-24T09:00:00+01:00), or start_date and end_date are days (YYYY-MM-DD, the end day not included) for an all-day event. send_updates: all, externalOnly or none (the default) says who gets an invitation by e-mail. |
| **Update an event** (`update_event`) | yes | Change an event's title, description or place; what is not given stays. (Move it to other times with Move an event.) |
| **Move an event** (`move_event`) | yes | Give an event new start and end times (RFC 3339 with an offset, e.g. 2026-12-24T09:00:00+01:00). |
| **Delete an event** (`delete_event`) | yes | Remove an event from a calendar (it is cancelled for its guests). |
| **Find busy times** (`free_busy`) | no | When each of the calendars given is busy between two times (to find a free slot). |

Triggers (checked on a schedule, for workflows that start when something happens in the app):

| Trigger | What starts it |
|---|---|
| **New event in a calendar** (`new_event`) | An event added to a calendar (primary, or a calendar's id). An event that was there before the trigger started counts once, the first time it is changed. One a workflow creates counts too: a workflow this starts must not create another in the same place. |

Scopes it asks for when someone connects:

- `https://www.googleapis.com/auth/calendar.readonly`: always, List calendars, List events, Read an event, Find busy times, New event in a calendar
- `https://www.googleapis.com/auth/calendar.events`: Create an event, Update an event, Move an event, Delete an event

## Set up the app in Google Cloud (an admin, once)

1. In the [Google Cloud console](https://console.cloud.google.com/), switch on the **Google Calendar API** for your
   project.
2. Under **APIs & Services › OAuth consent screen**, add the scopes listed above.
3. Under **Credentials**, create an **OAuth client ID** of type **Web application** with the redirect URI
   `<AgentCanvas address>/oauth/callback` (e.g. `https://canvas.example.com/oauth/callback`; **Settings › Connectors**
   shows it). One client can serve [Gmail](gmail.md), [Google Sheets](google_sheets.md), [Google Drive](google_drive.md)
   and Google Calendar: enter the same client id and secret for each.
4. Enter them in **Settings › Connectors › Google Calendar**, switch it on and save.

## Connect and use it

Once it is switched on, each person opens **Settings › Connectors**, clicks **Connect** and signs in at the app (or pastes a key);
**Test** runs *Check the connection*. An admin can also connect the organisation's **service** account, which
schedules, webhooks and deployments use. In a workflow, plug a **Business app** block into an agent's tools or use a
**Do something in an app** step ([Business apps on the canvas](../agents-and-connectors.md#business-apps-on-the-canvas)).
Actions that change something ask a person first by default.

## Good to know

- A calendar is `primary` (the connected account's own) or a calendar's id (an e-mail address, or
  `…@group.calendar.google.com` for a shared one; *List calendars* gives them).
- Times are RFC 3339 with an offset (`2026-12-30T10:00:00+01:00`). An all-day event takes `start_date` and
  `end_date` instead, the end day not included.
- **Create an event** sends invitations by e-mail only when `send_updates` is `all` or `externalOnly`.
- **New event in a calendar** asks Google for events changed since the last check and fires once per event: one
  that was already there counts the first time it is changed after the trigger started. Deleted events never fire.
