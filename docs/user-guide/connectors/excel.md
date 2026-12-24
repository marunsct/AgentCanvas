# Excel (Microsoft 365)

Read and change Excel workbooks kept in OneDrive or SharePoint: their worksheets, ranges and tables. A workbook is
named by its item id (and the document library it is in, when it is not in your own OneDrive). It uses Microsoft
Graph; workbooks on a computer or a file share are not covered.

## What it can do

| Action | Changes something | What it does |
|---|---|---|
| **Check the connection** (`who_am_i`) | no | The Microsoft 365 account the connection signs in as. |
| **Find workbooks** (`find_workbooks`) | no | Files in your OneDrive whose name or text match words (workbooks end in .xlsx), with their ids. |
| **List worksheets** (`list_worksheets`) | no | The worksheets of a workbook. |
| **Read a range** (`read_range`) | no | The values of a range of a worksheet (A1:D20), or of all its used cells when no range is given. |
| **List tables** (`list_tables`) | no | The tables (Insert › Table) of a workbook. |
| **Read table rows** (`read_table_rows`) | no | Rows of a table, from the first (or after skip rows), at most top of them. |
| **Add rows to a table** (`add_table_rows`) | yes | Add rows at the end of a table: each row a list of values in the table's column order. |
| **Update a range** (`update_range`) | yes | Write values into a range (A1:C2 takes two rows of three values). |

Scopes it asks for when someone connects:

- `offline_access`
- `User.Read`
- `Files.Read.All`: Find workbooks, List worksheets, Read a range, List tables, Read table rows
- `Files.ReadWrite.All`: Add rows to a table, Update a range

## Set up the app in Microsoft Entra (an admin, once)

1. In the [Microsoft Entra admin centre](https://entra.microsoft.com/), open **App registrations › New
   registration**. Name it (e.g. *AgentCanvas*), choose **Accounts in this organizational directory only**, and add
   a **Web** redirect URI: `<AgentCanvas address>/oauth/callback` (e.g. `https://canvas.example.com/oauth/callback`; the address is `AGENTCANVAS_PUBLIC_URL`, and **Settings › Connectors** shows it).
2. Under **API permissions › Add a permission › Microsoft Graph › Delegated permissions**, add the permissions
   listed above (`offline_access` and `User.Read` too), then **Grant admin consent** for your organisation.
3. Under **Certificates & secrets**, create a **client secret** and copy its *value* (it is shown once). Note when it
   expires: connections stop working then, until you enter a new one.
4. In **Settings › Connectors › Excel (Microsoft 365)**, enter the app's **Application (client) ID** and the secret, set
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

- **Find workbooks** searches your own OneDrive and gives each file's id. For a workbook in a SharePoint
  library, use the SharePoint and OneDrive connector's **Find sites**, **List document libraries** and **Search
  files** to find its library (`drive_id`) and id.
- Ranges are in A1 notation (`A1:D20`). **Read a range** without a range reads every used cell of the sheet.
  **Update a range** takes rows of values that fit the range exactly (`B2:C3` takes two rows of two).
- **Add rows to a table** adds rows at the end of a table (Insert › Table in Excel), each a list of values in
  the table's column order: tables grow with their rows, and formulas and formatting follow.
- Workbooks are read and written without an Excel session, so each call stands alone; a workbook someone has
  open is updated for them too.
