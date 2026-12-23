/** Webhooks (M6-T5, HELP-3): how a sender proves it is the one — AgentCanvas's own signature (for developers), a secret
 * address anyone with it may call (form tools, no-code apps), or the app's own signature (GitHub, Stripe, Slack…);
 * what is shown once when one is made; and for each webhook, the app's secret, "Listen for a test delivery" and the
 * click-to-map field mapper. */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { API_BASE, apiFetch } from "../api/client";
import type { PresetOut, SampleOut, TriggerCreated, TriggerOut } from "../api/generated";
import { useEditor } from "../editor/store";
import { inputFields } from "../run/inputForm";
import { FieldMapper, type Mapping } from "./FieldMapper";

type Auth = "token" | "preset" | "agentcanvas";

const usePresets = () => useQuery({ queryKey: ["webhook-presets"], queryFn: () => apiFetch<PresetOut[]>("/webhook-presets"), staleTime: Infinity });

/** The full public address of an API path (`/v1/hooks/…`). */
export function hookUrl(path: string): string {
  return `${location.origin}${API_BASE}${path.replace(/^\/v1/, "")}`;
}

export function NewWebhook({ onCreate }: {
  onCreate: (config: Record<string, unknown>, secret?: string) => Promise<void>;
}) {
  const presets = usePresets();
  const [auth, setAuth] = useState<Auth>("token");
  const [preset, setPreset] = useState("github");
  const [secret, setSecret] = useState("");
  const [hmac, setHmac] = useState({ header: "X-Signature", algorithm: "sha256", encoding: "hex", prefix: "", timestamp: "" });
  const chosen = presets.data?.find((p) => p.id === preset);
  const create = () => {
    const config: Record<string, unknown> = { auth };
    if (auth === "preset") {
      config.preset = preset;
      if (chosen?.configurable) {
        config.hmac = {
          signature_header: [hmac.header.trim() || "X-Signature"], algorithm: hmac.algorithm, encoding: hmac.encoding,
          prefix: hmac.prefix, ...(hmac.timestamp.trim()
            ? { timestamp_header: hmac.timestamp.trim(), payload: "{timestamp}.{body}", tolerance_s: 300 } : {}),
        };
      }
    }
    return onCreate(config, auth === "preset" && secret.trim() ? secret.trim() : undefined).then(() => setSecret(""));
  };
  return (
    <fieldset className="webhook-builder">
      <legend className="small">Webhook: a web address other apps call to start a run</legend>
      <div className="row gap wrap small">
        <label className="row gap">Who calls it
          <select aria-label="how the sender proves it is them" value={auth} onChange={(e) => setAuth(e.target.value as Auth)}>
            <option value="token">Anyone with a secret address (forms, no-code tools)</option>
            <option value="preset">An app that signs its calls (GitHub, Stripe, Slack…)</option>
            <option value="agentcanvas">My own code, signed the AgentCanvas way</option>
          </select>
        </label>
        {auth === "preset" && (
          <select aria-label="app" value={preset} onChange={(e) => setPreset(e.target.value)}>
            {(presets.data ?? []).map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
          </select>
        )}
      </div>
      {auth === "token" && (
        <p className="small muted">The address itself is the key: keep it like a password. Sends JSON or a form.</p>
      )}
      {auth === "preset" && chosen && (
        <>
          <p className="small muted" data-testid="preset-setup">{chosen.setup}{chosen.docs && <> <a href={chosen.docs} target="_blank" rel="noreferrer">How {chosen.label.split(" (")[0]} signs</a></>}</p>
          {chosen.configurable && (
            <div className="row gap wrap small" aria-label="how the app signs">
              <input aria-label="signature header" value={hmac.header} onChange={(e) => setHmac({ ...hmac, header: e.target.value })} size={16} />
              <select aria-label="hash" value={hmac.algorithm} onChange={(e) => setHmac({ ...hmac, algorithm: e.target.value })}>
                <option>sha256</option><option>sha1</option><option>sha512</option>
              </select>
              <select aria-label="encoding" value={hmac.encoding} onChange={(e) => setHmac({ ...hmac, encoding: e.target.value })}>
                <option value="hex">hex</option><option value="base64">base64</option>
              </select>
              <input aria-label="prefix" placeholder="prefix, e.g. sha256=" value={hmac.prefix} onChange={(e) => setHmac({ ...hmac, prefix: e.target.value })} size={12} />
              <input aria-label="timestamp header" placeholder="timestamp header (optional)" value={hmac.timestamp}
                onChange={(e) => setHmac({ ...hmac, timestamp: e.target.value })} size={20} />
            </div>
          )}
          {chosen.secret === "vendor" && chosen.scheme !== "basic" && (
            <label className="small">{chosen.secret_label} (you can paste it later, once {chosen.label.split(" (")[0]} shows it)
              <input type="password" autoComplete="off" aria-label="app secret" value={secret} onChange={(e) => setSecret(e.target.value)} />
            </label>
          )}
        </>
      )}
      <button type="button" className="small" onClick={() => void create()}>+ Webhook</button>
    </fieldset>
  );
}

/** What is shown once when a webhook is made or given a new secret: its address and what to paste where. */
export function CreatedWebhook({ t }: { t: TriggerCreated }) {
  const presets = usePresets();
  const auth = (t.config.auth as string | undefined) ?? "agentcanvas";
  const p = presets.data?.find((x) => x.id === t.config.preset);
  if (auth === "token" && t.secret_url) {
    return (
      <div className="key-box small" data-testid="webhook-secret">
        Secret address (shown once; anyone with it can start runs): <code>{hookUrl(t.secret_url)}</code>. POST JSON or a
        form to it.
      </div>
    );
  }
  if (auth === "preset" && p?.scheme === "basic" && t.secret) {
    const u = new URL(hookUrl(t.url ?? ""));
    u.username = "agentcanvas";
    u.password = t.secret;
    return (
      <div className="key-box small" data-testid="webhook-secret">
        Paste this address (it holds a user name and password, shown once) into {p.label}: <code>{u.toString()}</code>
      </div>
    );
  }
  if (auth === "preset") {
    return (
      <div className="key-box small" data-testid="webhook-secret">
        Address for {p?.label ?? "the app"}: <code>{hookUrl(t.url ?? "")}</code>
        {t.secret ? <> — {p?.secret_label ?? "secret"} to paste into the app (shown once): <code>{t.secret}</code></> : null}
      </div>
    );
  }
  return (
    <div className="key-box small" data-testid="webhook-secret">
      POST <code>{hookUrl(t.url ?? "")}</code> with headers <code>X-AgentCanvas-Timestamp: &lt;unix seconds&gt;</code> and{" "}
      <code>X-AgentCanvas-Signature: sha256=HMAC(timestamp + "." + body)</code> (refused after 5 minutes) — signing
      secret (shown once): <code>{t.secret}</code>
    </div>
  );
}

/** A webhook in the list: its address, the app's secret when it still needs one, a new secret, and listening for a
 * test delivery to map its fields. */
export function WebhookRow({ t, act, onShown }: {
  t: TriggerOut; act: (call: () => Promise<unknown>) => Promise<void>; onShown: (t: TriggerCreated) => void;
}) {
  const presets = usePresets();
  const wf = useEditor((s) => s.wf);
  const auth = (t.config.auth as string | undefined) ?? "agentcanvas";
  const p = presets.data?.find((x) => x.id === t.config.preset);
  const [secret, setSecret] = useState("");
  const [mapping, setMapping] = useState(false);
  const listening = !!t.listening_until;
  const sample = useQuery({
    queryKey: ["trigger-sample", t.id],
    queryFn: () => apiFetch<SampleOut>(`/triggers/${t.id}/sample`),
    enabled: mapping || listening || !!t.sample_at,
    refetchInterval: listening ? 2000 : false,
  });
  const caught = sample.data?.received_at ? sample.data : null;
  const stillListening = listening && !caught;
  const qc = useQueryClient();
  useEffect(() => { // a delivery was caught: the list stops saying it listens
    if (listening && caught) void qc.invalidateQueries({ queryKey: ["triggers"] });
  }, [listening, caught, qc]);
  const patch = (json: Record<string, unknown>) => act(async () => {
    const out = await apiFetch<TriggerCreated>(`/triggers/${t.id}`, { method: "PATCH", json });
    if (out.secret || out.secret_url) onShown(out);
  });
  const needsSecret = auth === "preset" && !t.secret_set && p?.secret === "vendor";
  const fields = wf ? inputFields(wf).map((f) => f.name) : [];
  return (
    <div className="webhook-row small">
      {needsSecret && (
        <div className="row gap wrap" data-testid="webhook-needs-secret">
          <span className="warn-text">⚠ Refuses every call until you paste {p?.label.split(" (")[0]}'s {p?.secret_label.toLowerCase()}.</span>
          <input type="password" autoComplete="off" aria-label={`${p?.label} secret`} value={secret} onChange={(e) => setSecret(e.target.value)} />
          <button type="button" className="small" disabled={!secret.trim()} onClick={() => void patch({ secret: secret.trim() }).then(() => setSecret(""))}>Save</button>
        </div>
      )}
      <div className="row gap wrap">
        {auth === "token" && <span className="muted">Secret address (shown when made)</span>}
        {auth === "preset" && p && <span className="muted">Signed by {p.label}</span>}
        <button type="button" className="link small" onClick={() => void patch({ rotate_secret: true })}
          hidden={auth === "preset" && p?.secret === "vendor"}>
          {auth === "token" ? "New secret address" : "New secret"}
        </button>
        <button type="button" className="link small" aria-pressed={listening}
          onClick={() => void act(() => apiFetch(`/triggers/${t.id}/listen`, { method: "POST", json: { on: !listening } }))}>
          {listening ? "Stop listening" : "Listen for a test delivery"}
        </button>
        <button type="button" className="link small" aria-expanded={mapping} onClick={() => setMapping(!mapping)}>
          {t.config.input_mapping ? "Edit field mapping" : "Map fields"}
        </button>
      </div>
      {stillListening && (
        <p className="muted" aria-live="polite" data-testid="webhook-listening">
          Listening… send a test from the app now (for ten minutes). The next call is kept to map its fields, not run.
        </p>
      )}
      {mapping && (caught
        ? <FieldMapper sample={caught.body} fields={fields} mapping={(t.config.input_mapping as Mapping | undefined) ?? null}
            onSave={(m) => patch({ input_mapping: m }).then(() => setMapping(false))} />
        : <p className="muted">No test delivery yet: press <b>Listen for a test delivery</b>, then send one from the app.</p>)}
    </div>
  );
}
