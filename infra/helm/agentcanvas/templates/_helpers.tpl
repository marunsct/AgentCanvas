{{- define "agentcanvas.fullname" -}}
{{- if contains .Chart.Name .Release.Name -}}{{ .Release.Name | trunc 63 | trimSuffix "-" }}
{{- else -}}{{ printf "%s-%s" .Release.Name .Chart.Name | trunc 63 | trimSuffix "-" }}{{- end -}}
{{- end -}}

{{- define "agentcanvas.labels" -}}
app.kubernetes.io/name: {{ .Chart.Name }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version }}
{{- end -}}

{{- define "agentcanvas.selector" -}}
app.kubernetes.io/name: {{ .root.Chart.Name }}
app.kubernetes.io/instance: {{ .root.Release.Name }}
app.kubernetes.io/component: {{ .component }}
{{- end -}}

{{/* The released images by default (values.yaml); your own builds or a mirror in image.*.repository (and tag). */}}
{{- define "agentcanvas.image" -}}
{{- $img := index .root.Values.image .component -}}
{{- $repo := required (printf "image.%s.repository is required: the released image (ghcr.io/marunsct/agentcanvas-%s, the default) or your own build or mirror (and image.%s.tag, default the chart's appVersion %s); see docs/user-guide/deploy.md" .component .component .component .root.Chart.AppVersion) $img.repository -}}
{{ $repo }}:{{ $img.tag | default .root.Chart.AppVersion }}
{{- end -}}

{{/* The keys the Secret must hold for the values given. */}}
{{- define "agentcanvas.secretKeys" -}}
{{- $keys := list "DATABASE_URL" "AGENTCANVAS_SECRET_KEY" "LANGGRAPH_AES_KEY" -}}
{{- if .Values.sandbox.enabled }}{{ $keys = append $keys "AGENTCANVAS_SANDBOX_TOKEN" }}{{ end -}}
{{- if and .Values.sandbox.enabled .Values.sandbox.egress.enabled }}{{ $keys = append $keys "AGENTCANVAS_EGRESS_SECRET" }}{{ end -}}
{{- with .Values.readReplica }}{{ if .enabled }}{{ $keys = append $keys .secretKey }}{{ end }}{{ end -}}
{{- with .Values.pooler }}{{ if .enabled }}{{ $keys = append $keys .secretKey }}{{ if ne .runStoreKey "DATABASE_URL" }}{{ $keys = append $keys .runStoreKey }}{{ end }}{{ end }}{{ end -}}
{{ join " " $keys }}
{{- end -}}

{{/* The Secret's name. When the cluster can be read (helm install/upgrade; not helm template), a Secret that is there
but lacks a required key fails the release instead of pods that crash-loop or never start. */}}
{{- define "agentcanvas.secret" -}}
{{- $keys := include "agentcanvas.secretKeys" . -}}
{{- $name := required (printf "secrets.existingSecret is required: a Secret with %s (see values.yaml)" $keys) .Values.secrets.existingSecret -}}
{{- $found := lookup "v1" "Secret" .Release.Namespace $name -}}
{{- if $found -}}
{{- range $key := splitList " " $keys -}}
{{- if not (hasKey (default dict $found.data) $key) -}}
{{- fail (printf "Secret %s has no %s (it needs %s)" $name $key $keys) -}}
{{- end -}}
{{- end -}}
{{- end -}}
{{ $name }}
{{- end -}}

{{/* config.authMode, checked: oidc (any OpenID Connect provider) or matura (sign-in, members and roles from Matura). */}}
{{- define "agentcanvas.authMode" -}}
{{- $mode := .Values.config.authMode | default "oidc" -}}
{{- if not (has $mode (list "oidc" "matura")) -}}
{{- fail (printf "config.authMode must be oidc or matura, not %q (dev mode, no sign-in, is refused in staging and prod)" $mode) -}}
{{- end -}}
{{ $mode }}
{{- end -}}

{{/* config.scriptExecution, checked: remote needs the sandbox service this chart runs. */}}
{{- define "agentcanvas.scriptExecution" -}}
{{- $mode := .Values.config.scriptExecution -}}
{{- if and (eq $mode "remote") (not .Values.sandbox.enabled) -}}
{{- fail "config.scriptExecution=remote runs workspace code in the sandbox service: set sandbox.enabled=true, or choose docker or langsmith (subprocess and inprocess are refused in staging and prod unless AGENTCANVAS_ALLOW_UNISOLATED_SCRIPTS=true)" -}}
{{- end -}}
{{ $mode }}
{{- end -}}

{{/* The workspaces volume is a claim (ReadWriteMany by default, shared by every API and worker pod): "true", or ""
when workspaces.storage is object (each pod's copy in an emptyDir, the blob store keeps them) or persistence is off. */}}
{{- define "agentcanvas.workspacesClaim" -}}
{{- if and (eq (include "agentcanvas.workspaceStorage" .) "volume") .Values.workspaces.persistence.enabled -}}true{{- end -}}
{{- end -}}

{{/* workspaces.storage, checked: object keeps every workspace in the blob store, so it needs one (blobStore.kind s3). */}}
{{- define "agentcanvas.workspaceStorage" -}}
{{- $storage := .Values.workspaces.storage | default "volume" -}}
{{- if and (eq $storage "object") (ne .Values.blobStore.kind "s3") -}}
{{- fail "workspaces.storage=object keeps workspaces in the blob store: set blobStore.kind=s3 with blobStore.s3.endpoint and .bucket" -}}
{{- end -}}
{{- $storage -}}
{{- end -}}

{{/* The workspaces volume of a pod: the shared claim, else an emptyDir (object storage: this pod's own copies). */}}
{{- define "agentcanvas.workspacesVolume" -}}
{{- if include "agentcanvas.workspacesClaim" . -}}
persistentVolumeClaim:
  claimName: {{ .Values.workspaces.persistence.existingClaim | default (printf "%s-workspaces" (include "agentcanvas.fullname" .)) }}
{{- else -}}
emptyDir: {{ if eq (include "agentcanvas.workspaceStorage" .) "object" }}{ sizeLimit: {{ .Values.workspaces.copySizeLimit }} }{{ else }}{}{{ end }}
{{- end -}}
{{- end -}}

{{/* Copies of published versions' workspace files (versionCode), which each API and worker pod makes for its runs: a
volume of its own on the node's disk. /tmp is shared with exports and uploads, and a pod whose emptyDir passes its
sizeLimit is evicted with every run in it. The folder inside the mount is the server's own (the mount is root's).
Values in config.extraEnv win. */}}
{{- define "agentcanvas.versionCodeEnv" -}}
{{- $v := .Values.versionCode -}}
{{- if gt (mul (int $v.maxMb) 10) (mul (int $v.volumeMb) 9) -}}
{{- fail (printf "versionCode.maxMb (%d) must be at most nine tenths of versionCode.volumeMb (%d): a pod whose volume is full is evicted" (int $v.maxMb) (int $v.volumeMb)) -}}
{{- end -}}
{{- range $name, $value := dict "AGENTCANVAS_VERSION_CODE_DIR" "/data/versions/code" "AGENTCANVAS_VERSION_CODE_MAX_MB" (int $v.maxMb) "AGENTCANVAS_VERSION_CODE_VOLUME_MB" (int $v.volumeMb) }}
{{- if not (hasKey $.Values.config.extraEnv $name) }}
- name: {{ $name }}
  value: {{ $value | quote }}
{{- end }}
{{- end }}
{{- end -}}

{{- define "agentcanvas.versionCodeVolume" -}}
emptyDir: { sizeLimit: {{ int .Values.versionCode.volumeMb }}Mi }
{{- end -}}

{{/* Environment shared by the API pods and the migration job. */}}
{{- define "agentcanvas.apiEnv" -}}
- name: AGENTCANVAS_ENV
  value: {{ .Values.config.env | quote }}
{{- with .Values.config.profile }}
- name: AGENTCANVAS_PROFILE
  value: {{ . | quote }}
{{- end }}
- name: AGENTCANVAS_EDITION
  value: {{ required "config.edition is required (dev or hosted)" .Values.config.edition | quote }}
- name: AGENTCANVAS_AUTO_MIGRATE
  value: "false"
- name: AGENTCANVAS_AUTH_MODE
  value: {{ include "agentcanvas.authMode" . | quote }}
- name: AGENTCANVAS_OIDC_ISSUER
  value: {{ required "config.oidc.issuer is required" .Values.config.oidc.issuer | quote }}
- name: AGENTCANVAS_OIDC_AUDIENCE
  value: {{ required "config.oidc.audience is required" .Values.config.oidc.audience | quote }}
- name: AGENTCANVAS_OIDC_CLIENT_ID
  value: {{ .Values.config.oidc.clientId | quote }}
- name: AGENTCANVAS_OIDC_SCOPES
  value: {{ .Values.config.oidc.scopes | quote }}
- name: AGENTCANVAS_BOOTSTRAP_ADMIN_EMAILS
  value: {{ .Values.config.bootstrapAdminEmails | toJson | quote }}
- name: AGENTCANVAS_CORS_ORIGINS
  value: {{ .Values.config.corsOrigins | toJson | quote }}
{{- if eq (include "agentcanvas.authMode" .) "matura" }}
{{- with .Values.config.matura }}
{{- if .url }}
- name: AGENTCANVAS_MATURA_URL
  value: {{ .url | quote }}
{{- end }}
{{- if .publicUrl }}
- name: AGENTCANVAS_MATURA_PUBLIC_URL
  value: {{ .publicUrl | quote }}
{{- end }}
{{- if .portalUrl }}
- name: AGENTCANVAS_MATURA_PORTAL_URL
  value: {{ .portalUrl | quote }}
{{- end }}
{{- if .auditUrl }}
- name: AGENTCANVAS_MATURA_AUDIT_URL
  value: {{ .auditUrl | quote }}
{{- end }}
{{- if .syncIntervalS }}
- name: AGENTCANVAS_MATURA_SYNC_INTERVAL_S
  value: {{ .syncIntervalS | quote }}
{{- end }}
{{- end }}
{{- end }}
- name: AGENTCANVAS_SCRIPT_EXECUTION
  value: {{ include "agentcanvas.scriptExecution" . | quote }}
{{- if eq .Values.config.scriptExecution "remote" }}
- name: AGENTCANVAS_SANDBOX_URL
  value: {{ printf "http://%s-sandbox:8090" (include "agentcanvas.fullname" .) | quote }}
{{- if .Values.sandbox.egress.enabled }}
- name: AGENTCANVAS_EGRESS_PROXY
  value: {{ printf "%s-egress:3128" (include "agentcanvas.fullname" .) | quote }}
# the API hands the sandbox the proxy's ClusterIP, not its name: the sandbox pods get no DNS (no names to leak through)
- name: AGENTCANVAS_EGRESS_PROXY_RESOLVE
  value: "true"
{{- end }}
{{- end }}
{{- if eq (include "agentcanvas.workspaceStorage" .) "object" }}
- name: AGENTCANVAS_WORKSPACE_STORAGE
  value: object
{{- end }}
{{- with .Values.blobStore }}
{{- if eq .kind "s3" }}
- name: AGENTCANVAS_BLOB_STORE
  value: s3
- name: AGENTCANVAS_BLOB_S3_ENDPOINT
  value: {{ required "blobStore.s3.endpoint is required with blobStore.kind s3" .s3.endpoint | quote }}
- name: AGENTCANVAS_BLOB_S3_BUCKET
  value: {{ required "blobStore.s3.bucket is required with blobStore.kind s3" .s3.bucket | quote }}
- name: AGENTCANVAS_BLOB_S3_REGION
  value: {{ .s3.region | quote }}
- name: AGENTCANVAS_BLOB_S3_PREFIX
  value: {{ .s3.prefix | quote }}
- name: AGENTCANVAS_BLOB_S3_VIRTUAL_HOSTED
  value: {{ .s3.virtualHosted | quote }}
{{- end }}
{{- end }}
- name: FORWARDED_ALLOW_IPS
  value: {{ .Values.config.forwardedAllowIps | quote }}
- name: AGENTCANVAS_METRICS_ENABLED
  value: {{ .Values.observability.metrics.enabled | quote }}
{{- with .Values.observability.otlpEndpoint }}
- name: OTEL_EXPORTER_OTLP_ENDPOINT
  value: {{ . | quote }}
- name: OTEL_SERVICE_NAME
  value: agentcanvas-api
{{- end }}
{{- with .Values.readReplica }}
{{- if .enabled }}
- name: AGENTCANVAS_DATABASE_READ_URL
  valueFrom:
    secretKeyRef:
      name: {{ include "agentcanvas.secret" $ }}
      key: {{ .secretKey }}
{{- end }}
{{- end }}
{{- range $name, $value := .Values.config.extraEnv }}
- name: {{ $name }}
  value: {{ $value | quote }}
{{- end }}
{{- end -}}

{{/* Spread a component's pods across nodes (a node lost takes one, not all); ScheduleAnyway keeps a one-node
cluster working. Call with (dict "root" . "component" "api"). */}}
{{/* What the API pods do with runs (AGENTCANVAS_ROLE): api.role, else api when the worker tier runs them, else all. */}}
{{- define "agentcanvas.apiRole" -}}
{{- $role := .Values.api.role | default (ternary "api" "all" .Values.worker.enabled) -}}
{{- if and (eq $role "api") (not .Values.worker.enabled) -}}
{{- fail "api.role api needs worker.enabled: true (nothing else would run the runs)" -}}
{{- end -}}
{{- $role -}}
{{- end -}}

{{/* A server's part in running runs (OPS-2a): its role and its limit of runs at once. root, role (api or worker). */}}
{{- define "agentcanvas.roleEnv" -}}
{{- $worker := eq .role "worker" -}}
- name: AGENTCANVAS_ROLE
  value: {{ ternary "worker" (include "agentcanvas.apiRole" .root) $worker | quote }}
- name: AGENTCANVAS_MAX_RUNS_PER_SERVER
  value: {{ ternary .root.Values.worker.maxRunsPerServer .root.Values.api.maxRunsPerServer $worker | quote }}
{{- /* API pods that run their own runs, more than one of them: each writes its runs' events to the database so
any replica the load balancer picks streams any run (servers in the api or worker role always do). An
AGENTCANVAS_RUN_EVENTS in config.extraEnv wins. */}}
{{- with .root.Values.api }}
{{- if and (not $worker) (eq (include "agentcanvas.apiRole" $.root) "all") (or .autoscaling.enabled (gt (int .replicas) 1)) (not (hasKey $.root.Values.config.extraEnv "AGENTCANVAS_RUN_EVENTS")) }}
- name: AGENTCANVAS_RUN_EVENTS
  value: shared
{{- end }}
{{- end }}
{{- end -}}

{{/* pooler.enabled: the control database through PgBouncer, the run store past it (it holds a session lock while it
upgrades its tables). Only for the API and worker pods: Jobs keep the Secret's DATABASE_URL. A Secret whose own
AGENTCANVAS_PERSISTENCE_URL this would hide fails the release: the conversations would seem gone. */}}
{{- define "agentcanvas.poolerEnv" -}}
{{- with .Values.pooler }}
{{- if .enabled }}
{{- $secret := include "agentcanvas.secret" $ }}
{{- $found := lookup "v1" "Secret" $.Release.Namespace $secret }}
{{- if and $found (hasKey (default dict $found.data) "AGENTCANVAS_PERSISTENCE_URL") (eq .runStoreKey "DATABASE_URL") }}
{{- fail (printf "Secret %s has an AGENTCANVAS_PERSISTENCE_URL (the run store's own database): set pooler.runStoreKey=AGENTCANVAS_PERSISTENCE_URL" $secret) }}
{{- end }}
{{- if hasKey $.Values.config.extraEnv "AGENTCANVAS_PERSISTENCE_URL" }}
{{- fail "pooler.enabled sets AGENTCANVAS_PERSISTENCE_URL: put it in the Secret and name its key in pooler.runStoreKey instead of config.extraEnv" }}
{{- end }}
- name: DATABASE_URL
  valueFrom:
    secretKeyRef: { name: {{ $secret }}, key: {{ .secretKey }} }
- name: AGENTCANVAS_PERSISTENCE_URL
  valueFrom:
    secretKeyRef: { name: {{ $secret }}, key: {{ .runStoreKey }} }
{{- end }}
{{- end }}
{{- end -}}

{{- define "agentcanvas.spread" -}}
{{- $component := .component -}}
{{- $root := .root -}}
{{- with .root.Values.topologySpread }}
{{- if .enabled }}
topologySpreadConstraints:
  - maxSkew: 1
    topologyKey: {{ .topologyKey }}
    whenUnsatisfiable: {{ .whenUnsatisfiable }}
    labelSelector:
      matchLabels:
        {{- include "agentcanvas.selector" (dict "root" $root "component" $component) | nindent 8 }}
{{- end }}
{{- end }}
{{- end -}}

{{- define "agentcanvas.podSecurity" -}}
runAsNonRoot: true
seccompProfile: { type: RuntimeDefault }
{{- end -}}

{{- define "agentcanvas.containerSecurity" -}}
allowPrivilegeEscalation: false
capabilities: { drop: [ALL] }
{{- end -}}

{{/* The API pods' service account: api.serviceAccount.name, else <fullname>-api when the chart creates it, else none. */}}
{{- define "agentcanvas.apiServiceAccount" -}}
{{- $sa := .Values.api.serviceAccount | default dict -}}
{{- if $sa.name -}}{{ $sa.name }}{{- else if $sa.create -}}{{ include "agentcanvas.fullname" . }}-api{{- end -}}
{{- end -}}

{{/* api.serviceAccount.podLabels on every pod that runs as the API's service account (AKS Workload Identity's
azure.workload.identity/use), as more lines of a labels block; nothing when the pods have no such account. */}}
{{- define "agentcanvas.identityLabels" -}}
{{- if include "agentcanvas.apiServiceAccount" . -}}
{{- with (.Values.api.serviceAccount | default dict).podLabels -}}{{ toYaml . }}{{- end -}}
{{- end -}}
{{- end -}}
