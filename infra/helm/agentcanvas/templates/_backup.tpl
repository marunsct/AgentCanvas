{{/* Backups and restores (OPS-6): docs/user-guide/disaster-recovery.md. */}}

{{/* backup.target, checked: pvc (a volume of its own) or s3 (a bucket, with blobStore.s3's address). */}}
{{- define "agentcanvas.backupTarget" -}}
{{- $target := .Values.backup.target | default "pvc" -}}
{{- if and (eq $target "s3") (not .Values.blobStore.s3.endpoint) -}}
{{- fail "backup.target=s3 reaches the bucket at blobStore.s3.endpoint (with its region and credentials): set it, and backup.s3.bucket or blobStore.s3.bucket" -}}
{{- end -}}
{{- if and (eq $target "s3") (not (or .Values.backup.s3.bucket .Values.blobStore.s3.bucket)) -}}
{{- fail "backup.target=s3 needs backup.s3.bucket (or blobStore.s3.bucket)" -}}
{{- end -}}
{{- $target -}}
{{- end -}}

{{/* The backup volume claim's name. */}}
{{- define "agentcanvas.backupClaim" -}}
{{- .Values.backup.persistence.existingClaim | default (printf "%s-backups" (include "agentcanvas.fullname" .)) -}}
{{- end -}}

{{/* Where python -m agentcanvas.ops.backup and .restore find the backups, as settings. */}}
{{- define "agentcanvas.backupEnv" -}}
{{- if eq (include "agentcanvas.backupTarget" .) "s3" }}
- name: AGENTCANVAS_BACKUP_TARGET
  value: s3
- name: AGENTCANVAS_BACKUP_S3_BUCKET
  value: {{ .Values.backup.s3.bucket | quote }}
- name: AGENTCANVAS_BACKUP_S3_PREFIX
  value: {{ .Values.backup.s3.prefix | quote }}
{{- if ne .Values.blobStore.kind "s3" }}{{/* else apiEnv names the bucket's address already */}}
- name: AGENTCANVAS_BLOB_S3_ENDPOINT
  value: {{ .Values.blobStore.s3.endpoint | quote }}
- name: AGENTCANVAS_BLOB_S3_REGION
  value: {{ .Values.blobStore.s3.region | quote }}
- name: AGENTCANVAS_BLOB_S3_VIRTUAL_HOSTED
  value: {{ .Values.blobStore.s3.virtualHosted | quote }}
{{- end }}
{{- else }}
- name: AGENTCANVAS_BACKUP_TARGET
  value: fs
- name: AGENTCANVAS_BACKUP_DIR
  value: /backups
{{- end }}
- name: AGENTCANVAS_BACKUP_KEEP
  value: {{ .Values.backup.keep | quote }}
- name: TMPDIR
  value: /work
- name: HOME
  value: /tmp
{{- end -}}

{{/* The Secrets of a pod that connects as the database's owner: the main one, then migrateExistingSecret (wins). */}}
{{- define "agentcanvas.ownerEnvFrom" -}}
- secretRef:
    name: {{ include "agentcanvas.secret" . }}
{{- with .Values.secrets.migrateExistingSecret }}
- secretRef:
    name: {{ . }}   # the owner's MIGRATE_DATABASE_URL: every table, whatever the API's role may read
{{- end }}
{{- end -}}

{{/* The database URL for libpq tools (pg_dump, pg_restore, psql), as a shell line: the owner's when set. */}}
{{- define "agentcanvas.pgUrl" -}}
url=$(printf '%s' "${MIGRATE_DATABASE_URL:-$DATABASE_URL}" | sed -E 's#^postgres(ql)?\+[a-z0-9]+:#postgresql:#')
export PGOPTIONS='-c agentcanvas.all_tenants=on'   # row-level security shows the owner every organisation
{{- end -}}

{{/* The pod of a backup: pg_dump in the Postgres image (as new as the server), then the API image's
python -m agentcanvas.ops.backup adds the workspaces and the manifest and sends them to the target.
Call with (dict "root" . "label" "" ). */}}
{{- define "agentcanvas.backupPod" -}}
{{- $root := .root -}}
{{- $target := include "agentcanvas.backupTarget" $root -}}
{{- $claim := include "agentcanvas.workspacesClaim" $root -}}
restartPolicy: Never
automountServiceAccountToken: false
enableServiceLinks: false   # no <SERVICE>_PORT variables (see api.yaml)
{{- with include "agentcanvas.apiServiceAccount" $root }}
serviceAccountName: {{ . }}   # the API's cloud identity: the bucket (IRSA) and a KMS key
{{- end }}
{{- with $root.Values.imagePullSecrets }}
imagePullSecrets: {{ toYaml . | nindent 2 }}
{{- end }}
securityContext:
  {{- include "agentcanvas.podSecurity" $root | nindent 2 }}
  runAsUser: 10001
  runAsGroup: 10001
  fsGroup: 10001
  fsGroupChangePolicy: OnRootMismatch
initContainers:
  - name: dump
    image: {{ $root.Values.backup.image | quote }}
    env:
      - { name: HOME, value: /tmp }
    envFrom:
      {{- include "agentcanvas.ownerEnvFrom" $root | nindent 6 }}
    command:
      - sh
      - -c
      - |
        set -eu
        {{- include "agentcanvas.pgUrl" $root | nindent 8 }}
        pg_dump --format=custom --enable-row-security --dbname="$url" -f /work/db.dump
    resources:
      {{- toYaml $root.Values.backup.resources | nindent 6 }}
    securityContext:
      {{- include "agentcanvas.containerSecurity" $root | nindent 6 }}
      readOnlyRootFilesystem: true
    volumeMounts:
      - { name: work, mountPath: /work }
      - { name: tmp, mountPath: /tmp }
containers:
  - name: backup
    image: {{ include "agentcanvas.image" (dict "root" $root "component" "api") }}
    imagePullPolicy: {{ $root.Values.image.api.pullPolicy }}
    command: ["python", "-m", "agentcanvas.ops.backup", "--dump", "/work/db.dump"{{ with .label }}, "--label", {{ . | quote }}, "--keep", {{ $root.Values.backup.keepPreUpgrade | quote }}{{ end }}]
    env:
      {{- include "agentcanvas.apiEnv" $root | nindent 6 }}
      {{- include "agentcanvas.backupEnv" $root | nindent 6 }}
    envFrom:
      {{- include "agentcanvas.ownerEnvFrom" $root | nindent 6 }}
    resources:
      {{- toYaml $root.Values.backup.resources | nindent 6 }}
    securityContext:
      {{- include "agentcanvas.containerSecurity" $root | nindent 6 }}
      readOnlyRootFilesystem: true
    volumeMounts:
      - { name: work, mountPath: /work }
      - { name: tmp, mountPath: /tmp }
      {{- if eq $target "pvc" }}
      - { name: backups, mountPath: /backups }
      {{- end }}
      {{- if $claim }}
      - { name: workspaces, mountPath: /data/workspaces, readOnly: true }
      {{- end }}
volumes:
  - name: tmp
    emptyDir: { sizeLimit: 64Mi }
  - name: work   # the dump and the workspaces archive on their way to the target
    emptyDir: { sizeLimit: {{ $root.Values.backup.workSizeLimit }} }
  {{- if eq $target "pvc" }}
  - name: backups
    persistentVolumeClaim:
      claimName: {{ include "agentcanvas.backupClaim" $root }}
  {{- end }}
  {{- if $claim }}
  - name: workspaces
    persistentVolumeClaim:
      claimName: {{ $root.Values.workspaces.persistence.existingClaim | default (printf "%s-workspaces" (include "agentcanvas.fullname" $root)) }}
  {{- end }}
{{- end -}}
