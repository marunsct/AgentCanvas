# Backups, restores and disaster recovery

This page is for the people who run an AgentCanvas server. It says what a backup holds, how to make one and put it
back, how long a recovery takes on each kind of installation, and how to rehearse it.

## What a backup holds

`python -m agentcanvas.ops.backup` writes three files under one name, `agentcanvas-<UTC time>[-<label>]`:

| File | What it is |
|---|---|
| `<name>.dump` | the database: every organisation's workflows, versions, deployments, runs, conversations, secrets (encrypted), audit log. `pg_dump --format=custom`; with SQLite, a copy of the database file |
| `<name>.workspaces.tar.gz` | the projects' workspaces. With a shared volume, the folder itself (each git repository with its history); with `AGENTCANVAS_WORKSPACE_STORAGE=object`, each project's published git bundle. Either kind restores into either kind of server |
| `<name>.manifest.json` | written last, so a backup without one is incomplete: when, which release and database revision, each file's size and sha256, and what a restore needs to decrypt (below) |

Files people attached to runs and organisation export archives are **not** in the backup when
`AGENTCANVAS_BLOB_STORE` is `fs` or `s3`: they stay in that folder or bucket. Turn on versioning for the bucket (a
deleted or overwritten file can then be brought back) and replicate it to another region. With `db` (the default)
they are in the database, and so in the dump.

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
the `backup` container says `backup failed:` and why (a bucket that refuses the credentials, a full volume, a dump
over the 5 GiB a single bucket upload takes: back up to a volume then).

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

After a restore, check `GET /readyz`, sign in and open a recent conversation. Runs that were going when the backup
was taken show as running: cancel or resume them from the Run panel. With object workspaces each server's copy goes
back to the backup's commit before its next read.

## Recovery point and time

The recovery point (RPO) is how much you may lose; the recovery time (RTO) is how long until people work again.
These are what each arrangement can reach, measured on small installations; time your own drill. The arrangements
themselves, with diagrams and Terraform, are in [Reference architectures](reference-architectures.md).

| Arrangement | RPO | RTO | What it takes |
|---|---|---|---|
| One server, Compose, nightly `backup.sh` | 24 h | 15–60 min | a copy of the backups and the keys off the host |
| Kubernetes, managed Postgres with point-in-time recovery, nightly backup to a bucket | minutes (the provider's log shipping) | 30–60 min: the provider's restore, then roll the pods | PITR 7 days or more; versioned blob bucket |
| Warm standby: a streaming replica in another region, buckets replicated | seconds to a minute | 10–20 min: promote, point the release at it | below |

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

## Rehearse it

Every quarter, restore the newest backup into a scratch installation: another namespace with an empty database of its
own, a copy of the Secret that points at it, and `helm install` with `restore.enabled=true` and the backup's target:
check `/readyz`, sign in, open a recent conversation, run a workflow that uses workspace code and a project secret.
Write down how long it took and compare it with the RTO above. CI restores a Compose backup and a Helm
one on every change (`scripts/restore-drill.sh` damages the data on a kind cluster, and restores it with the chart's
Job); that proves the scripts, not your copies or your keys.

## Upgrading Compose with the shortest gap

Compose prod runs two API containers (`API_REPLICAS`) behind its web server, and a running conversation survives a
restart (its run is handed over). An upgrade's only gap is the moment the API containers are replaced:

1. Pull or build the new images: `docker compose -f infra/compose.prod.yml --env-file infra/.env.prod pull`.
2. Take a backup: `infra/scripts/backup.sh`.
3. Migrate with the new image while the old API keeps serving: `docker compose ... run --rm migrate`. Migrations
   only add, so the old release works on the migrated database.
4. Replace the API, then the web server: `docker compose ... up -d --no-deps api`, then `... up -d --no-deps web`.
   Each old container drains its streams and hands its runs over before it stops (the stop grace period); open
   streams reconnect, and requests in the seconds the new containers take to answer `/readyz` get 502 from the web
   server.
5. If anything goes wrong, start the previous images again: the database stays readable by them (Rolling back in
   [Deploy and operate](deploy.md)), or restore the backup from step 2.

No request is refused only with two hosts behind a load balancer, upgraded one after the other, or with Kubernetes,
whose rolling update keeps the old pods until the new ones are ready.
