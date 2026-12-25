# SharePoint and OneDrive

Find SharePoint sites, document libraries and files, upload files and make folders, and keep a knowledge base in
step with a document library or a folder in it. OneDrive for work or school works the same way (it is a library
too). It uses Microsoft Graph; SharePoint Server on your own servers is not covered.

## What it can do

| Action | Changes something | What it does |
|---|---|---|
| **Check the connection** (`who_am_i`) | no | The Microsoft 365 account the connection signs in as. |
| **Find sites** (`search_sites`) | no | SharePoint sites whose name matches words (all you can reach when left out), with their ids. |
| **List document libraries** (`list_libraries`) | no | The document libraries (drives) of a site, with their ids. |
| **List a folder** (`list_folder`) | no | The files and folders in a folder (the library's top when no folder is given). |
| **Search files** (`search_files`) | no | Files in a library (your OneDrive when none is given) whose name or text match words. |
| **Get a file's details** (`get_file`) | no | A file's name, size, address, folder and who changed it last. |
| **Upload a file** (`upload_file`) | yes | Make a file from text in a folder (the library's top by default); a file of that name is kept and the new one renamed unless conflict says otherwise. |
| **Make a folder** (`create_folder`) | yes | Make a folder inside another (the library's top by default); a name in use gets a number added. |

It is also a knowledge source: a knowledge base can follow a document library or a folder in it.

Scopes it asks for when someone connects:

- `offline_access`
- `User.Read`
- `Sites.Read.All`: Find sites, List document libraries, knowledge sources
- `Files.Read.All`: List a folder, Search files, Get a file's details, knowledge sources
- `Files.ReadWrite.All`: Upload a file, Make a folder

## Set up the app in Microsoft Entra (an admin, once)

1. In the [Microsoft Entra admin centre](https://entra.microsoft.com/), open **App registrations › New
   registration**. Name it (e.g. *AgentCanvas*), choose **Accounts in this organizational directory only**, and add
   a **Web** redirect URI: `<AgentCanvas address>/oauth/callback` (e.g. `https://canvas.example.com/oauth/callback`; the address is `AGENTCANVAS_PUBLIC_URL`, and **Settings › Connectors** shows it).
2. Under **API permissions › Add a permission › Microsoft Graph › Delegated permissions**, add the permissions
   listed above (`offline_access` and `User.Read` too), then **Grant admin consent** for your organisation.
3. Under **Certificates & secrets**, create a **client secret** and copy its *value* (it is shown once). Note when it
   expires: connections stop working then, until you enter a new one.
4. In **Settings › Connectors › SharePoint and OneDrive**, enter the app's **Application (client) ID** and the secret, set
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

- Libraries are named by their ids (`drive_id`, e.g. `b!…`): **Find sites** and **List document libraries**
  give them. Without one, the actions use your own OneDrive.
- **Upload a file** makes a file from text (Markdown, CSV, plain text…), up to 4 MB. A file of the same name is
  kept and the new one gets a number added, unless `conflict` is `replace` or `fail`.
- As a knowledge source (**Knowledge › Sources › Add a SharePoint library**), an admin picks a site, then a
  library, and optionally a folder in it. A whole library is listed with Microsoft Graph's delta query (every file
  at any depth, in one pass); a folder is listed with the folders inside it. Word, PDF, text, Markdown, CSV, HTML
  and JSON files are read; others are skipped. A file is downloaded from SharePoint's own pre-signed address, which
  AgentCanvas follows once and sends no token to. See
  [Knowledge](../knowledge.md#keep-a-google-drive-folder-a-sharepoint-library-or-an-s3-bucket-in-step).
- The knowledge source reads with the organisation's **service** connection: what the knowledge base holds is
  what that account can see. With **Mirror permissions** on, each sync also reads each file's permissions (people
  and Entra ID groups; not SharePoint's own site groups, nor organisation-wide links), so a run finds only what its
  person may open ([permission mirroring](../knowledge.md#who-finds-a-synced-file-permission-mirroring)).
