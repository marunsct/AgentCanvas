# Backups, restores and disaster recovery

This page is for the people who run an AgentCanvas server. It says what a backup holds, how to make one and put it
back, how long a recovery takes on each kind of installation, and how to rehearse it.

## What a backup holds

`python -m agentcanvas.ops.backup` writes three files (four with SQLite) under one name, `agentcanvas-<UTC time>[-<label>]`:

| File | What it is |
|---|---|
| `<name>.dump` | the database: every organisation's workflows, versions, deployments, runs, conversations, secrets (encrypted), audit log. `pg_dump --format=custom`; with SQLite, a copy of the database file |
| `<name>.checkpoints.sqlite` | with SQLite only: a copy of the file beside the database that holds the conversations' saved state (what a paused run goes on from) and long-term memory. Postgres has them in the database, so in the dump |
| `<name>.workspaces.tar.gz` | the projects' workspaces. With a shared volume, the folder itself (each git repository with its history); with `AGENTCANVAS_WORKSPACE_STORAGE=object`, each project's published git bundle. Either kind restores into either kind of server |
| `<name>.manifest.json` | written last, so a backup without one is incomplete: when, which release and database revision, each file's size and sha256, and what a restore needs to decrypt (below) |

**What is outside a backup.** With `AGENTCANVAS_BLOB_STORE` `fs` or `s3` these stay in that folder or bucket and are
**not** in any backup:

- files people attached to runs;
- the steps and recordings of archived runs (`AGENTCANVAS_RUN_ARCHIVE_DAYS`);
- packs in an organisation's gallery, and organisation export archives.

Turn on versioning for the bucket (a deleted or overwritten object can then be brought back) and replicate it to another
region. With `db` (the default) they are in the database, and so in the dump. A restore says which of them the restored
database names and the bucket does not have ([After a restore](#after-a-restore)). Also outside: the keys (below), your
settings (`infra/.env.prod`, the Helm values and Secret), and the copies of published versions' workspace files, which
the server makes again.

### Keys: what a restore needs to decrypt

No key is ever written into a backup. The manifest names them instead:

- `master_key`, `previous_master_keys`: the ids of the master keys of the server that made the backup (`local:<hash>`
  for a key file or one derived from `AGENTCANVAS_SECRET_KEY`, `aws:<key ARN>`, `gcp:...`, `azure:...`, `vault:...`);
- `data_keys_wrapped_by`: the master keys that wrap the organisations' data keys in this dump;
- `organisation_keys`: organisations' own keys (BYOK), by reference. The restored server reaches them with its own
  cloud credentials, as before;
- `secret_key_check`, `checkpoint_key_check`: check values of `AGENTCANVAS_SECRET_KEY` and `LANGGRAPH_AES_KEY` (an
  HMAC of a fixed text: equal for equal keys, and the key cannot be found from it).

A restore compares them with its own settings and **refuses, before it changes anything**, when it lacks one: the
organisations' secrets or the conversations would come back unreadable. Keep these with your secret manager,
apart from the backups:

| Key | Without it |
|---|---|
| `AGENTCANVAS_SECRET_KEY`, or the master key in `AGENTCANVAS_KMS_KEY` (and any in `AGENTCANVAS_KMS_PREVIOUS_KEYS`) | project secrets, webhook signing secrets and app-connector sign-ins are lost |
| `LANGGRAPH_AES_KEY` | encrypted conversation checkpoints cannot be resumed |
| access to an organisation's own KMS key | that organisation's secrets stay unreadable (503) until access is given to the new server |

`--ignore-keys` restores anyway, for when losing what a missing key encrypted is the lesser evil.

## Making backups

Settings (also in [Server settings](server-settings.md)):

- `AGENTCANVAS_BACKUP_TARGET`: `fs` (files in `AGENTCANVAS_BACKUP_DIR`, a volume of its own) or `s3` (a bucket at
  the `AGENTCANVAS_BLOB_S3_*` address with its credentials: `AGENTCANVAS_BACKUP_S3_BUCKET`, default the blob store's
  bucket, under `AGENTCANVAS_BACKUP_S3_PREFIX`, default `backups`). A bucket of its own, in another account or region,
  survives more than one beside the data.
- `AGENTCANVAS_BACKUP_KEEP` (7): the newest backups kept; older ones, and incomplete ones older than the newest kept,
  are deleted after each backup. Each label is counted on its own (the nightly backups have none), so backups made
  before upgrades never push out the nightly ones, in a folder or a bucket.

Run it as the database's owner (`MIGRATE_DATABASE_URL` is used when set): it reads every organisation's rows. An
owner that is no superuser (a managed Postgres's) also needs to be a member of the API's role, which makes some tables
itself: `python -m agentcanvas.db.app_role`, which the migration Job runs, sees to it. It
needs `pg_dump` on the PATH, at least as new as the server, unless `--dump` names a dump already made. The dump and
the workspaces are taken one after the other, not at one instant: a workspace saved in between may be newer than
the dump. It exits 1 when anything failed.

**SQLite: two files, one installation.** Beside `agentcanvas.db` lies `agentcanvas.checkpoints.db`: the conversations'
saved state and long-term memory. The two belong together. The backup command copies both as they were at one instant,
also while the server runs, and a restore puts both back. **To copy them by hand**, stop the API first, then copy
`agentcanvas.db`, `agentcanvas.checkpoints.db`, any `-wal` and `-shm` files beside them, and the workspaces folder; put
all of them back together. With only the first file, every run that waits for a person or a time ends in an error when it
is answered, and conversations have forgotten what was said.

Backups made with SQLite before the command copied the second file still restore. The restore (and `restore list`,
`check`) then says under `missing` what the backup lacks, and leaves the server's own `agentcanvas.checkpoints.db`, if
there is one, as it is: it may be all that is left of those conversations.

**Helm.** `backup.enabled: true` runs it nightly (`backup.schedule`): `pg_dump` in the Postgres image
(`backup.image`), then the API image adds the workspaces and the manifest. `backup.target: pvc` keeps them in a
volume of their own (`backup.persistence`; copy it off the cluster too, with a volume snapshot), `backup.target: s3`
sends them to `backup.s3.bucket` (default `blobStore.s3.bucket`) under `backup.s3.prefix`, reached with
`blobStore.s3`'s address and the API's credentials (the Secret's `AGENTCANVAS_BLOB_S3_*` keys, or a role for
`api.serviceAccount`). `migrations.preDump: true` also makes one labelled `pre-upgrade` before every upgrade's
migrations; a failed one stops the upgrade before anything changed. The newest `backup.keep` (7) nightly and
`backup.keepPreUpgrade` (5) pre-upgrade backups are kept. Every `helm upgrade` makes a pre-upgrade one, those that only
change values too, so the newest one from before the last migration is always kept as well.

**Compose.** `infra/scripts/backup.sh` (in [Deploy and operate](deploy.md#backups)) makes the same files in a folder;
either restore reads either's backups. It deletes none: remove old ones yourself (a cron job on the folder).

### When a backup fails

`AgentCanvasBackupFailed` (a backup Job failed) and `AgentCanvasBackupStale` (none succeeded for 26 hours) come
from kube-state-metrics. Read the failed pod's log (`kubectl logs job/<release>-agentcanvas-backup-<n> --all-containers`):
`pg_dump` errors are the `dump` container's (a server newer than `backup.image`'s client, a wrong owner password);
the `backup` container says `backup failed:` and why (a bucket that refuses the credentials, a full volume).

### Large databases

Files over 64 MiB go to a bucket in parts, so a dump may be larger than the 5 GiB a bucket takes at once, up to its
limit for one object (5 TiB). Each part is checked by the store against its MD5 and SHA-256 and sent again when it
fails; the finished object's size is compared, and a restore checks the whole file against the manifest's sha256. A
backup that fails removes the parts it sent, and the next one removes those of a backup that was killed more than a
day ago (the credentials need `s3:AbortMultipartUpload` and `s3:ListBucketMultipartUploads`; a bucket lifecycle rule for
incomplete multipart uploads does the same and is worth having).

With a large database raise, in Helm, `backup.workSizeLimit` (the dump and the workspaces archive lie there on their way:
the compressed size of both, and a restore needs the same), `backup.activeDeadlineSeconds` (1 hour: `pg_dump` and the
upload together) and `restore.activeDeadlineSeconds`; for `migrations.preDump`, helm's `--timeout` too. From a few hundred
GB on, let your provider's point-in-time recovery be the backup and make the portable one weekly.

## Restoring

Look first: `python -m agentcanvas.ops.restore list` shows the backups, and `restore check --from <name>` fetches
one and checks every file's sha256, that this release knows its database revision (one from a later release is
refused) and the keys, changing nothing. `--from latest` is the default.

**Which one.** After damage, name the last good backup: the newest one may already hold the damage. `latest` is the
newest complete backup; it prints which one that is and which others there are. In the Helm Job it is the newest made
before the upgrade began, so never one made during the restore itself.

**Helm.** Upgrade the release with `restore.enabled` (Helm 3.14 or later, for `--reset-then-reuse-values`):

```sh
helm upgrade <release> <chart> --version <version> --reset-then-reuse-values \
  --set restore.enabled=true --set restore.from=<name>
```

What happens, in this order:

1. No backup is made and no migration runs: `migrations.preDump` and the migration Job are off while
   `restore.enabled` is set, so neither can overwrite, outdate or stop the restore.
2. The API and worker Deployments go to 0 replicas; their autoscalers and the nightly backup pause.
3. A Job fetches and checks the backup, then waits until no other session uses the database
   (`restore.waitIdleSeconds`, 180).
4. It replaces the database, in one transaction: a failure leaves the database as it was. Everything in the `public`
   schema is dropped first, tables that a later release added too, so keep that schema for AgentCanvas. Extensions
   stay.
5. It runs this release's migrations, gives the API's role its grants again, and puts the workspaces back. Its log
   stays after it ends: `kubectl logs job/<release>-agentcanvas-restore-<revision> --all-containers` (without
   `-agentcanvas` when the release's name has it).

Then start the API again, with the same chart version:

```sh
helm upgrade <release> <chart> --version <version> --reset-then-reuse-values --set restore.enabled=false
```

**Which chart version.** The one you run, when the data is damaged but the release is good. When an **upgrade's
migration** is what went wrong, use the version you had **before** the upgrade, and the `pre-upgrade` backup:

- it failed: the restore with the new version would run the same migration again on the restored data and fail again
  (the database is then restored, and the Job says so; restore once more with the earlier version);
- it finished but damaged data: with the new version it would damage the restored data again.

If your values set `image.api.tag` and `image.web.tag`, set them back too.

Do not use `--reuse-values` with another chart version: Helm then keeps every default of the old chart, so new
settings are missing and templates that read them fail. `--reset-then-reuse-values` takes the new chart's defaults and
puts your own values on top.

**Anywhere else** (Compose, a VM): stop the API and workers, then `python -m agentcanvas.ops.restore run --from <name>
--yes` with the server's settings and the owner's `DATABASE_URL`. Compose's `infra/scripts/restore.sh` does the same
for a backup in a folder.

### After a restore

Check `GET /readyz`, sign in and open a recent conversation. Runs that were going when the backup
was taken show as running: cancel or resume them from the Run panel. With object workspaces each server's copy goes
back to the backup's commit before its next read.

**What did not come back.** The database, the workspaces and the bucket come back separately, so the database can name
what is not there. Every restore ends by looking for it and prints it; `python -m agentcanvas.ops.verify` does so at any
time (after a failover, say) and exits 1 when something is missing (`--json`: all of it). It changes nothing.

| Missing | What people see | What to do |
|---|---|---|
| A live version's workspace commit | every run of that deployment is refused with 409 "Workspace code missing" | below |
| A published workspace (object storage) | the project's files answer 503, and its workflows that use them do not run | wait for the bucket's replication, or point the project at an older bundle, below |
| A paused run's saved state (SQLite: the `.checkpoints` file) | it is in the Inbox, and answering it ends in an error | bring back the `.checkpoints` file that belongs to this database; otherwise start the run again |
| An attached file | opening it answers an error; the conversation is there | bring the object back (the bucket's versioning, its replica); otherwise it is lost |
| An archived run | the run is listed, its steps answer 503 | the same |
| A gallery pack, an export part | importing or downloading it fails | the same, or publish the pack and make the export again |

**"Workspace code missing".** A published version runs the workspace files of the commit it was made with, never newer
ones in their place. The commit is missing when the workspaces are older than the database: a lost volume restored from
last night's backup beside a database restored to a minute ago, or a standby whose bucket lagged behind. In this order:

1. **Bring back the newest workspaces you have**: the volume's snapshot, the bucket's replica (or its older object
   versions), a later backup (`restore fetch` it, then `restore workspaces --dir <folder> --yes`). The workspaces may
   safely be newer than the database: they hold the older commits too. So restore them from the newest backup, even when
   the database goes back to an older one.
2. **See what is left**: `python -m agentcanvas.ops.verify` lists the workflows, environments and commits. The doctor
   names the first few as well (`live versions`).
3. **Publish each of them again.** Open its project, look at the files its steps use (they are as old as the workspace
   that came back: put back what was changed since), test, and publish to the same environment. Its address and keys
   stay. This makes a new version with the files as they are now; nothing else brings a lost commit back.
4. Conversations that wait for an answer on a lost version cannot go on: start them again.

Do not delete the old versions first: the list above is made from them.

**A project whose published workspace is not in the bucket** (object storage, a standby that lagged): when replication
will not bring it, take the newest bundle that is there, `workspaces/<project>/<commit>.bundle`, and point the project at
it as the database's owner: `UPDATE project SET workspace_head = '<commit>' WHERE id = '<project>';`. What was saved in
between is lost; then go on from step 2.

## Recovery point and time

The recovery point (RPO) is how much you may lose; the recovery time (RTO) is how long until people work again.
These are what each arrangement can reach, measured on small installations; time your own drill. The arrangements
themselves, with diagrams and Terraform, are in [Reference architectures](reference-architectures.md).

| Arrangement | RPO | RTO | What it takes |
|---|---|---|---|
| One server, Compose, nightly `backup.sh` | 24 h | 15–60 min | a copy of the backups and the keys off the host |
| Kubernetes, managed Postgres with point-in-time recovery, nightly backup to a bucket | minutes (the provider's log shipping) | 30–60 min: the provider's restore, then roll the pods | PITR 7 days or more; versioned blob bucket |
| Warm standby: a streaming replica in another region, buckets replicated | seconds to a minute | 10–20 min: promote, point the release at it | below |

These hold for the database and the workspaces. Attached files and archived runs are only as safe as their bucket: its
versioning and replication are their recovery point.

The Helm pre-upgrade dump (`migrations.preDump`) holds everything saved until the upgrade began. If the migration
went wrong, restore it with the chart version you had before ([Restoring](#restoring)); what people saved after the
dump is lost.

### A warm standby in another region

1. **Database:** a streaming replica in the second region (your provider's cross-region read replica, or Postgres
   physical replication). It holds the encrypted secrets, the conversations and the published workspace commits.
2. **Buckets:** replicate the blob bucket (attached files, and with object workspaces the git bundles) and the
   backup bucket to the second region (S3 Cross-Region Replication, GCS dual-region or Storage Transfer, MinIO site
   replication). With `AGENTCANVAS_WORKSPACE_STORAGE=object` there is no workspaces volume to copy; with a shared
   volume, replicate it too, or switch to object storage first (`python -m agentcanvas.storage.migrate --workspaces`).
3. **Keys:** the standby's Secret has the same `AGENTCANVAS_SECRET_KEY`, `LANGGRAPH_AES_KEY` and master key (a KMS
   key replicated to the region, or a multi-region key), and its service account may use the organisations' own keys.
4. **The release:** installed in the second region with `api.replicas: 0` and `worker.replicas: 0` (or not
   installed), pointing at the replica and the replicated buckets.
5. **Fail over:** promote the replica, scale the API and workers up (the migration Job runs first), move the DNS
   name or the ingress. Runs that were going are handed over or show as running.
6. **Look for what the buckets lagged behind with:** `python -m agentcanvas.ops.verify` in an API pod. The database may
   be seconds old and the bucket minutes: a workflow published just before the failover then has no workspace commit
   here, and its runs are refused ([After a restore](#after-a-restore)). Wait for the replication to finish before you
   publish anything again.

## Rehearse it

Every quarter, restore the newest backup into a scratch installation: another namespace with an empty database of its
own, a copy of the Secret that points at it, and `helm install` with `restore.enabled=true` and the backup's target:
check `/readyz`, sign in, open a recent conversation, run a workflow that uses workspace code and a project secret.
Write down how long it took and compare it with the RTO above. CI restores a Compose backup and a Helm
one on every change (`scripts/restore-drill.sh` damages the data on a kind cluster, and restores it with the chart's
Job); that proves the scripts, not your copies or your keys.

## Upgrading Compose without downtime

`infra/scripts/upgrade.sh` upgrades compose prod while it serves. Set `API_IMAGE` and `WEB_IMAGE` in `infra/.env.prod` to
the new tags, keep the old images, and run it. It

1. checks that every image is there (or pulls it), takes a backup (`SKIP_BACKUP=1` leaves it out) and migrates the
   database while the old servers go on serving: migrations only add, so the release before runs on the new schema;
2. replaces the sandbox, egress and API containers **one at a time**: starts a new one beside the old ones, waits until
   it is healthy and 15 seconds more (the web server looks the API's address up every 10 s), then stops an old one as
   gracefully as ever: it takes no new request, its streams get 30 s to end, its runs are handed over;
3. replaces the web server last, and only when its image or settings changed.

**What callers notice.** Requests and streams of the API: nothing, or a stream that reconnects after 30 s; a request that
reaches a server just stopping goes to the next one. The web server has the host's port and cannot run twice, so the
port is closed while its container is replaced, normally a few seconds (the script prints the upper bound). Let the TLS
proxy in front try again in that time and nobody sees it: `lb_try_duration 15s` in Caddy's `reverse_proxy`, or a
second AgentCanvas host behind a load balancer. Allow two to three minutes for the whole upgrade.
In a rehearsal with two API containers (25 December 2026), 4 of 1,060 requests were refused, all in the second in which
the web server was replaced.

**What it needs.** Memory and database connections for one more container of each kind while it runs: `max_connections=200`
fits three API containers, so raise it first when `API_REPLICAS` is 3 or more. A web server from a release that did not
look the API's address up again is refused before anything changes: upgrade once with `up -d --wait`. Postgres is
never touched: a new Postgres image takes its own `up -d --wait postgres`, in a quiet hour.

**When it goes wrong.** A new container that does not become healthy within `HEALTHY_S` (240 s) is removed, its last log lines are
printed, the old ones go on serving and the script ends with 1. **To roll back**, there or after an upgrade that finished,
put the previous tags back in `infra/.env.prod` and run `SKIP_BACKUP=1 infra/scripts/upgrade.sh`: the same way back, one
container at a time, with the schema left as it is ([Rolling back](deploy.md#rolling-back)). Only damaged data needs the
backup from step 1.

A plain `docker compose ... up -d --wait` still works and is quicker, but replaces every API container at once: requests get
502 for the half minute or so until the new ones are ready.
