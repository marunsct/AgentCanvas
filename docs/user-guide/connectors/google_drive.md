# Google Drive

Search Google Drive, read Docs and text files as text, upload files, start a workflow when a file is
added to a folder, and keep a [knowledge base](../knowledge.md#keep-a-google-drive-folder-a-sharepoint-library-or-an-s3-bucket-in-step) in
step with a folder.

## What it can do

| Action | Changes something | What it does |
|---|---|---|
| **Check the connection** (`who_am_i`) | no | The Google account the connection signs in as. |
| **Search for files** (`search_files`) | no | Files the account can see (not in the bin), by words in their text or name, a folder, or a type. Give at least one; all that are given must match. |
| **Describe a file** (`get_file`) | no | A file's name, type, size, dates, folder and address. |
| **Read a Google Doc, Sheet or Slides as text** (`export_document`) | no | The text of a Google Docs, Sheets (first sheet, as CSV) or Slides file, up to 10 MB. Comes back as value. |
| **Read a text file** (`read_file_text`) | no | The content of a file stored in Drive as text (a .txt, .csv, .md or .json file, up to 5 MB). Comes back as value. For Google Docs use Read a Google Doc. |
| **Upload a file** (`upload_file`) | yes | Create a file from text, in a folder or in My Drive. With convert, a text file becomes a Google Doc and a CSV a Google Sheet. |

Triggers (checked on a schedule, for workflows that start when something happens in the app):

| Trigger | What starts it |
|---|---|
| **New file in a folder** (`new_file`) | A file is created in a folder (one moved in from elsewhere keeps its first creation time and is not seen). One a workflow creates counts too: a workflow this starts must not create another in the same place. |

Scopes it asks for when someone connects:

- `https://www.googleapis.com/auth/drive.readonly`: Search for files, Describe a file, Read a Google Doc, Sheet or Slides as text, Read a text file, New file in a folder
- `https://www.googleapis.com/auth/drive.file`: Upload a file

## Set up the app in Google (an admin, once)

1. In the [Google Cloud console](https://console.cloud.google.com/), pick or create a project for AgentCanvas.
2. Under **APIs & Services › Library**, switch on the **Google Drive API**.
3. Under **Google Auth Platform** (the OAuth consent screen), set the app's name and support e-mail. Choose
   **Internal** if only people in your Google Workspace organisation will connect; otherwise **External**. Under
   **Data access**, add the scopes listed above.
4. Under **Clients**, create a client of type **Web application**. Add the authorised redirect URI
   `<AgentCanvas address>/oauth/callback`
   (e.g. `https://canvas.example.com/oauth/callback`; the address is `AGENTCANVAS_PUBLIC_URL`, and **Settings › Connectors** shows it).
5. Copy the client ID and client secret into **Settings › Connectors › Google Drive**, switch it on and save.

Use **one** Google client for Gmail, Google Sheets and Google Drive: switch on each API in step 2, add each
connector's scopes in step 3, and enter the same client ID and secret on each connector's page. An organisation keeps
one client per sign-in server, so entering a different client on one Google connector replaces it for the others.
AgentCanvas asks Google for offline access, so a connection keeps working after the first hour; it renews its token
by itself.

`drive.readonly` (search and read every file the person can open) is a **restricted** scope: an **External** app
needs Google's verification, including a security assessment, before people outside its test users can connect.
`drive.file` (upload) lets the connection change only the files it created.

## Connect and use it

Once it is switched on, each person opens **Settings › Connectors**, clicks **Connect** and signs in at the app (or pastes a key);
**Test** runs *Check the connection*. An admin can also connect the organisation's **service** account, which
schedules, webhooks and deployments use. In a workflow, plug a **Business app** block into an agent's tools or use a
**Do something in an app** step ([Business apps on the canvas](../agents-and-connectors.md#business-apps-on-the-canvas)).
Actions that change something ask a person first by default.

## Good to know

- A file's or folder's id is the long part of its address (`/d/<id>/` or `/folders/<id>`); `root` is My Drive.
- **Search for files** looks in shared drives too. Give words (`text`, searched in names and content), part of a
  name, a folder, a type (e.g. `application/pdf`, `application/vnd.google-apps.document`), or several of them.
- **Read a Google Doc, Sheet or Slides as text** exports the file (plain text, CSV for a Sheet's first sheet,
  Markdown or HTML), up to Google's 10 MB export limit. **Read a text file** reads a file stored as it is (a `.txt`,
  `.csv` or `.md` file) up to 5 MB; it does not read PDFs or images (sync them into a [knowledge base](../knowledge.md)
  instead).
- A **knowledge source** (Knowledge › Sources) follows a folder and the folders inside it with the organisation's
  service connection (`drive.readonly`): an admin connects it and picks the folder. Docs are read as Markdown,
  Sheets as CSV, Slides as text. With **Mirror permissions** on, each sync also reads each file's sharing (people,
  groups, a domain or anyone, inherited sharing included), so a run finds only what its person may open
  ([permission mirroring](../knowledge.md#who-finds-a-synced-file-permission-mirroring)).
- **Upload a file** creates a file from text. With `convert`, a text file becomes a Google Doc and a CSV a Google
  Sheet. In an export it is left out (AgentCanvas builds the upload), as `GAPS.md` says.
- **New file in a folder** fires for files created in the folder after its first check. A file moved in from
  elsewhere keeps its creation time, so it is not seen.
