/** First-run setup: the model new workflows use (any provider, hosted or local), its API key and a connection test. */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router";
import { apiFetch } from "../api/client";
import { PROJECT_ID, useChatModels, useModelHealth, useModelProviders, useModels, useSecretNames, useSetup } from "../api/queries";
import { can, useMay } from "../api/session";
import type { ServerModelsOut, TestOut, UsedProjectModel } from "../api/generated";
import type { SetupOut } from "../api/types";
import { QueryStatus } from "../ui/QueryStatus";
import { confirmDialog, toast } from "../ui/dialog";
import { ModelStatus } from "../ui/ModelStatus";
import { providerHint } from "../inspector/widgets";
import { latestError } from "../settings/latest";
import { useT } from "../i18n";
import { ModelReach } from "./ModelReach";

export function SetupPage() {
  const providers = useModelProviders();
  const models = useModels();
  const setup = useSetup();
  const saved = setup.data?.default_model?.model;
  const health = useModelHealth(null, Boolean(saved));
  const secretNames = useSecretNames();
  const ready = useChatModels(); // a hosted provider's models are listed only when its key is set somewhere
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [providerId, setProviderId] = useState("anthropic");
  const [model, setModel] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [apiKey, setApiKey] = useState("");
  const maySaveKey = useMay("secrets.manage");
  const t = useT();

  const provider = providers.data?.find((p) => p.id === providerId);
  const suggestions = useMemo(() => (models.data ?? []).filter((m) => m.provider === providerId), [models.data, providerId]);
  const canList = Boolean(provider?.local || provider?.base_url_required);

  // start from the saved default model, if any
  useEffect(() => {
    const dm = setup.data?.default_model;
    if (!dm) return;
    const [p, ...rest] = dm.model.split(":");
    setProviderId(p);
    setModel(rest.join(":"));
    setBaseUrl(dm.base_url ?? "");
  }, [setup.data]);

  const pick = (id: string) => {
    setProviderId(id);
    setModel((models.data ?? []).find((m) => m.provider === id)?.id.split(":").slice(1).join(":") ?? "");
    setBaseUrl("");
    setApiKey("");
    for (const m of [test, found, save, skip]) m.reset();
  };

  const body = () => ({ model: `${providerId}:${model.trim()}`, base_url: baseUrl.trim() || null, api_key: apiKey.trim() || null });
  const test = useMutation({
    mutationFn: () => apiFetch<TestOut>(`/projects/${PROJECT_ID}/setup/test`, { method: "POST", json: body() }),
  });
  // the models a local server or OpenAI-compatible API offers (its /models list), to pick instead of typing
  const found = useMutation({
    mutationFn: () => apiFetch<ServerModelsOut>(`/projects/${PROJECT_ID}/setup/server-models`, {
      method: "POST", json: { provider: providerId, base_url: baseUrl.trim() || null, api_key: apiKey.trim() || null },
    }),
    onSuccess: (r) => { if (r.ok && r.models.length && !r.models.includes(model.trim())) setModel(r.models[0]); },
  });
  // the first choice (from the Home banner) goes back home to build; a later change stays in Settings
  const done = (out: SetupOut) => {
    const first = !setup.data?.done;
    qc.setQueryData(["setup", PROJECT_ID], out);
    for (const key of ["secrets", "model-health", "chat-models", "embedding-models", "copilot-models", "model-reach"]) void qc.invalidateQueries({ queryKey: [key] });
    if (first) { navigate("/"); return; }
    toast(`New workflows use ${out.default_model?.model ?? "no default model"}`);
    if (out.default_model && out.default_model.model !== saved) void offerEverywhere(out.default_model.model);
  };
  // the project's model changed: blocks that follow it change with it; offer the same to those that name their own
  const offerEverywhere = async (model: string) => {
    if (!(await confirmDialog({
      title: `Use ${model} in every model block?`,
      body: "Model blocks that follow the project's model use it from their workflow's next test run; published versions keep the model they were saved with until you publish them again. Blocks that name a model of their own keep it, unless you switch them too: every model block of every workflow in this project then follows the project's model (each workflow is saved as an edit).",
      confirm: "Switch every model block",
    }))) return;
    try {
      const r = await apiFetch<UsedProjectModel>(`/projects/${PROJECT_ID}/use-project-model`, { method: "POST" });
      toast(`${r.blocks} model block(s) in ${r.workflows} workflow(s) now follow the project's model`);
      void qc.invalidateQueries({ queryKey: ["workflows"] });
    } catch (e) { toast(`Could not switch the model blocks: ${(e as Error).message}`); }
  };
  const save = useMutation({
    mutationFn: () => apiFetch<SetupOut>(`/projects/${PROJECT_ID}/setup`, { method: "PUT", json: body() }),
    onSuccess: done,
  });
  const skip = useMutation({ mutationFn: () => apiFetch<SetupOut>(`/projects/${PROJECT_ID}/setup/skip`, { method: "POST" }), onSuccess: done });

  const failed = latestError(found, test, save, skip);

  // hosted providers need a key; local servers and OpenAI-compatible APIs take one only if they require it
  const keyName = provider?.key_env ?? provider?.optional_key_env ?? (provider?.base_url_required ? "OPENAI_COMPATIBLE_API_KEY" : null);
  const keyOptional = !provider?.key_env && Boolean(keyName);
  const needsKey = Boolean(keyName);
  const keySaved = setup.data?.key_secret === keyName && setup.data?.key_set;
  const keyKnown = keySaved || Boolean(keyName && secretNames.data?.some((x) => x.name === keyName))
    || Boolean(ready.data?.some((m) => m.id.startsWith(`${providerId}:`) && !m.local));
  const showUrl = Boolean(provider?.local || provider?.base_url_required || provider?.id === "azure_openai");
  const hosted = (providers.data ?? []).filter((p) => !p.local);
  const local = (providers.data ?? []).filter((p) => p.local);

  return (
    <section className="settings-card setup" aria-label="Models">
      <h2>Models</h2>
      <p className="muted">
        The model this project's workflows use unless a block chooses another. Pick any hosted provider or a model running on your own machine. New workflows from templates will use it, and you can
        still choose another model on any Chat model box on the canvas.
      </p>
      {saved && <p data-testid="setup-current">The project's model now: <code>{saved}</code> <ModelStatus health={health.data} /></p>}
      {saved && <ModelReach />}
      <QueryStatus q={providers} what="model providers" />
      {!can("builder") && <p className="muted">Your role cannot change the project's model.</p>}
      {providers.data && can("builder") && (
        <form className="setup-form" onSubmit={async (e) => {
          e.preventDefault();
          // a hosted provider with no key typed and none saved: every run with it would fail, so say so first
          if (needsKey && !keyOptional && !apiKey.trim() && !keyKnown && !(await confirmDialog({
            title: `Save ${provider?.label ?? "this model"} without an API key?`,
            body: `No ${keyName} is saved for this project or set on the server, so runs with this model fail until it is added (Settings › Secrets).`,
            confirm: "Save without a key",
          }))) return;
          save.mutate();
        }}>
          <label htmlFor="setup-provider">Provider</label>
          <select id="setup-provider" value={providerId} onChange={(e) => pick(e.target.value)} aria-label="provider">
            <optgroup label="Hosted">{hosted.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}</optgroup>
            <optgroup label="On your machine">{local.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}</optgroup>
          </select>
          {provider && <p className="small muted" data-testid="setup-hint">{providerHint(provider)}</p>}

          {showUrl && <>
            <label htmlFor="setup-url">{provider?.id === "azure_openai" ? "Endpoint (optional)" : "Server address"}</label>
            <input id="setup-url" className="mono" value={baseUrl} aria-label="base URL" required={provider?.base_url_required}
              placeholder={provider?.base_url ?? "https://…/v1"} onChange={(e) => setBaseUrl(e.target.value)} />
          </>}

          {needsKey && <>
            <label htmlFor="setup-key">API key{keyOptional ? " (only if the server requires one)" : ""}</label>
            <input id="setup-key" type="password" autoComplete="off" value={apiKey} aria-label="API key"
              placeholder={keySaved ? "saved — leave empty to keep it" : `stored as the project secret ${keyName}`}
              onChange={(e) => setApiKey(e.target.value)} />
            {maySaveKey
              ? <p className="small muted">Stored encrypted as the project secret <code>{keyName}</code>. It is never shown again.</p>
              : <p className="small muted" data-testid="setup-key-refused">{t("setup.keyNotYours", { name: keyName ?? "" })}</p>}
          </>}

          <label htmlFor="setup-model">Model</label>
          <input id="setup-model" className="mono" list="setup-models" value={model} required aria-label="model"
            placeholder={(provider?.example ?? "").split(":").slice(1).join(":").replace(/^<.*>$/, "") || "the model's name on the server"} onChange={(e) => setModel(e.target.value)} />
          <datalist id="setup-models">
            {(found.data?.ok ? found.data.models : []).map((m) => <option key={`server-${m}`} value={m}>on the server</option>)}
            {suggestions.map((m) => <option key={m.id} value={m.id.split(":").slice(1).join(":")}>{m.label}</option>)}
          </datalist>
          {found.data?.ok && <p className="small muted" data-testid="setup-found">
            {found.data.models.length ? `Found ${found.data.models.length} on the server: pick one in the Model box.` : "The server lists no models: load or pull one first."}
          </p>}
          {found.data && !found.data.ok && <p className="small error-text" data-testid="setup-found">Could not list the server's models: {found.data.error}</p>}

          <div className="row gap">
            {canList && <button type="button" disabled={found.isPending} onClick={() => found.mutate()} data-testid="setup-find-models">
              {found.isPending ? "Looking…" : "Find models on the server"}
            </button>}
            <button type="button" disabled={!model.trim() || test.isPending} onClick={() => test.mutate()}>
              {test.isPending ? "Testing…" : "Test connection"}
            </button>
            <button type="submit" className="primary" disabled={!model.trim() || save.isPending || Boolean(apiKey.trim() && !maySaveKey)}
              title={apiKey.trim() && !maySaveKey ? t("setup.keyNotYours", { name: keyName ?? "" }) : undefined}>Save</button>
            {!setup.data?.done && <button type="button" className="link" title="Stop showing “Set up your model” on Workflows; templates keep their own models"
              onClick={() => skip.mutate()}>Not now, hide the reminder</button>}
          </div>
          {test.data?.ok && <p className="ok-text" data-testid="setup-test">Connected. The model replied: “{test.data.reply}”</p>}
          {test.data && !test.data.ok && <p className="error-text" data-testid="setup-test">Could not reach the model: {test.data.error}</p>}
          {failed && <p className="error-text" role="alert">{failed.message}</p>}
        </form>
      )}
    </section>
  );
}
