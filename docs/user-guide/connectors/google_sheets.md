# Google Sheets

Read, add and update rows in Google Sheets, and start a workflow when a row is added to a sheet.

## What it can do

| Action | Changes something | What it does |
|---|---|---|
| **Check the connection** (`who_am_i`) | no | The Google account the connection signs in as. |
| **Describe a spreadsheet** (`get_spreadsheet`) | no | A spreadsheet's title and its sheets (tabs), with their sizes. |
| **Read a range** (`read_range`) | no | The cells of a range in A1 notation (e.g. Sheet1!A1:D20, or a sheet's name for all of it), row by row, as they are shown. |
| **Read rows as records** (`read_rows`) | no | A sheet's rows as records named by its first (header) row, each with its row number. |
| **Add a row** (`append_row`) | yes | Add one row after the last row of a sheet's table. Values are entered as a person would type them (=SUM(A1:A3) is a formula, 12/24/2026 a date). |
| **Update cells** (`update_range`) | yes | Write values into a range, row by row (e.g. Sheet1!B2:C3 with [[1, 2], [3, 4]]). Values are entered as a person would type them. |

Triggers (checked on a schedule, for workflows that start when something happens in the app):

| Trigger | What starts it |
|---|---|
| **New row in a sheet** (`new_row`) | A row is added at the end of a sheet whose first row names its columns. Rows inserted above others, or rows filled in later, are not seen as new. One a workflow adds counts too: a workflow this starts must not add another in the same place. |

Scopes it asks for when someone connects:

- `openid`
- `email`
- `https://www.googleapis.com/auth/drive.metadata.readonly`: the list of spreadsheets under **Choose…** (files' names and details, never what is in them)
- `https://www.googleapis.com/auth/spreadsheets`: Describe a spreadsheet, Read a range, Read rows as records, Add a row, Update cells, New row in a sheet

## Set up the app in Google (an admin, once)

1. In the [Google Cloud console](https://console.cloud.google.com/), pick or create a project for AgentCanvas.
2. Under **APIs & Services › Library**, switch on the **Google Sheets API**.
3. Under **Google Auth Platform** (the OAuth consent screen), set the app's name and support e-mail. Choose
   **Internal** if only people in your Google Workspace organisation will connect; otherwise **External**. Under
   **Data access**, add the scopes listed above.
4. Under **Clients**, create a client of type **Web application**. Add the authorised redirect URI
   `<AgentCanvas address>/oauth/callback`
   (e.g. `https://canvas.example.com/oauth/callback`; the address is `AGENTCANVAS_PUBLIC_URL`, and **Settings › Connectors** shows it).
5. Copy the client ID and client secret into **Settings › Connectors › Google Sheets**, switch it on and save.

Use **one** Google client for Gmail, Google Sheets and Google Drive: switch on each API in step 2, add each
connector's scopes in step 3, and enter the same client ID and secret on each connector's page. An organisation keeps
one client per sign-in server, so entering a different client on one Google connector replaces it for the others.
AgentCanvas asks Google for offline access, so a connection keeps working after the first hour; it renews its token
by itself.

The `spreadsheets` scope lets a connection read and change every spreadsheet the person can open. *Check the
connection* also asks for `openid` and `email`, to show which account is connected.

## Connect and use it

Once it is switched on, each person opens **Settings › Connectors**, clicks **Connect** and signs in at the app (or pastes a key);
**Test** runs *Check the connection*. An admin can also connect the organisation's **service** account, which
schedules, webhooks and deployments use. In a workflow, plug a **Business app** block into an agent's tools or use a
**Do something in an app** step ([Business apps on the canvas](../agents-and-connectors.md#business-apps-on-the-canvas)).
Actions that change something ask a person first by default.

## Good to know

- **Choose…** under *spreadsheet* lists the account's spreadsheets. It needs the **Google Drive API** switched on in
  step 2. A connection made before this list existed keeps working, and connecting again adds the list.
- A spreadsheet's id is the long part of its address, between `/d/` and `/edit`; pasting the address works too.
- Ranges are in A1 notation: `Sheet1!A1:D20`, or a sheet's name for all of it. A sheet name with spaces is fine in
  **Read rows as records** and **New row in a sheet**, which take the name alone; in a range, quote it as Google
  does (`'Q4 leads'!A1:D20`). Quote a name that looks like a cell too: `Q4` is a cell of the first sheet, `'Q4'`
  the sheet of that name. **Choose…** under *range* writes the quotes for you.
- **Add a row** and **Update cells** enter values as a person typing them would: `=SUM(A1:A3)` is a formula and
  `24/12/2026` a date in the spreadsheet's locale.
- **Read rows as records** and **New row in a sheet** use the sheet's first row as column names: each row comes as
  `{row, values, fields}`, where `fields` maps column names to the row's values.
- **New row in a sheet** reads the sheet each time and fires for rows numbered after the last one it saw. It suits
  sheets that grow at the bottom (a form's responses, a log). Rows inserted higher up, or deleted rows that move
  others up, are not seen as new; a row filled in after it was first seen fires once, when first seen.
