/** Webhooks (M6-T5, HELP-3): how a sender proves it is the one — AgentCanvas's own signature (for developers), a secret
 * address anyone with it may call (form tools, no-code apps), or the app's own signature (GitHub, Stripe, Slack…);
 * what is shown once when one is made; and for each webhook, the app's secret, "Listen for a test delivery" and the
 * click-to-map field mapper. */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { API_BASE, apiFetch } from "../api/client";
import type { PresetOut, SampleOut, TriggerCreated, TriggerOut } from "../api/generated";
import { useEditor } from "../editor/store";
import { rich, useT } from "../i18n";
import { inputFields } from "../run/inputForm";
import { confirmDialog } from "../ui/dialog";
import { ShownOnce } from "../ui/ShownOnce";
import { CopyText } from "./CopyText";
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
  const t = useT();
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
      <legend className="small">{t("webhook.title")}</legend>
      <div className="row gap wrap small">
        <label className="row gap">{t("webhook.who")}
          <select aria-label={t("webhook.auth")} value={auth} onChange={(e) => setAuth(e.target.value as Auth)}>
            <option value="token">{t("webhook.auth.token")}</option>
            <option value="preset">{t("webhook.auth.preset")}</option>
            <option value="agentcanvas">{t("webhook.auth.own")}</option>
          </select>
        </label>
        {auth === "preset" && (
          <select aria-label={t("webhook.app")} value={preset} onChange={(e) => setPreset(e.target.value)}>
            {(presets.data ?? []).map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
          </select>
        )}
      </div>
      {auth === "token" && (
        <p className="small muted">{t("webhook.tokenNote")}</p>
      )}
      {auth === "preset" && chosen && (
        <>
          <p className="small muted" data-testid="preset-setup">{chosen.setup}{chosen.docs && <> <a href={chosen.docs} target="_blank" rel="noreferrer">{t("webhook.docs", { app: chosen.label.split(" (")[0] })}</a></>}</p>
          {chosen.configurable && (
            <div className="row gap wrap small" aria-label={t("webhook.signing")}>
              <input aria-label={t("webhook.signatureHeader")} value={hmac.header} onChange={(e) => setHmac({ ...hmac, header: e.target.value })} size={16} />
              <select aria-label={t("webhook.hash")} value={hmac.algorithm} onChange={(e) => setHmac({ ...hmac, algorithm: e.target.value })}>
                {/* i18n-ignore: names of hashes */}
                <option>sha256</option><option>sha1</option><option>sha512</option>
              </select>
              <select aria-label={t("webhook.encoding")} value={hmac.encoding} onChange={(e) => setHmac({ ...hmac, encoding: e.target.value })}>
                {/* i18n-ignore: names of encodings */}
                <option value="hex">hex</option><option value="base64">base64</option>
              </select>
              <input aria-label={t("webhook.prefix")} placeholder={t("webhook.prefixPlaceholder")} value={hmac.prefix} onChange={(e) => setHmac({ ...hmac, prefix: e.target.value })} size={12} />
              <input aria-label={t("webhook.timestampHeader")} placeholder={t("webhook.timestampPlaceholder")} value={hmac.timestamp}
                onChange={(e) => setHmac({ ...hmac, timestamp: e.target.value })} size={20} />
            </div>
          )}
          {chosen.secret === "vendor" && chosen.scheme !== "basic" && (
            <label className="small">{t("webhook.secretLater", { secret: chosen.secret_label ?? "", app: chosen.label.split(" (")[0] })}
              <input type="password" autoComplete="off" aria-label={t("webhook.appSecret")} value={secret} onChange={(e) => setSecret(e.target.value)} />
            </label>
          )}
        </>
      )}
      <button type="button" className="small" onClick={() => void create()}>{t("webhook.add")}</button>
    </fieldset>
  );
}

/** What is shown once when a webhook is made or given a new secret: its address and what to paste where. */
export function CreatedWebhook({ t: made }: { t: TriggerCreated }) {
  const t = useT();
  const presets = usePresets();
  const auth = (made.config.auth as string | undefined) ?? "agentcanvas";
  const p = presets.data?.find((x) => x.id === made.config.preset);
  if (auth === "token" && made.secret_url) {
    return (
      <ShownOnce value={hookUrl(made.secret_url)} label={t("webhook.secretAddress")} testId="webhook-secret">
        {t("webhook.madeToken")}
      </ShownOnce>
    );
  }
  if (auth === "preset" && p?.scheme === "basic" && made.secret) {
    const u = new URL(hookUrl(made.url ?? ""));
    u.username = "agentcanvas";
    u.password = made.secret;
    return (
      <ShownOnce value={u.toString()} label={t("webhook.secretAddress")} testId="webhook-secret">
        {t("webhook.madeBasic", { app: p.label })}
      </ShownOnce>
    );
  }
  if (auth === "preset") {
    const address = rich("webhook.madeAddress", { app: p?.label ?? t("webhook.theApp"), url: <code>{hookUrl(made.url ?? "")}</code> });
    const what = p?.secret_label ?? t("webhook.secret");
    return made.secret ? (
      <ShownOnce value={made.secret} label={what} testId="webhook-secret">
        <p>{address}</p>{t("webhook.madeSecret", { what })}
      </ShownOnce>
    ) : (
      <ShownOnce again value={hookUrl(made.url ?? "")} label={t("webhook.address")} testId="webhook-secret">
        {t("webhook.madeFor", { app: p?.label ?? t("webhook.theApp") })}
      </ShownOnce>
    );
  }
  return (
    <ShownOnce value={made.secret ?? ""} label={t("webhook.signingSecret")} testId="webhook-secret">
      {rich("webhook.madeOwn", {
        url: <code>{hookUrl(made.url ?? "")}</code>,
        // i18n-ignore: headers
        timestamp: <code>X-AgentCanvas-Timestamp: &lt;unix seconds&gt;</code>,
        // i18n-ignore: headers
        signature: <code>X-AgentCanvas-Signature: sha256=HMAC(timestamp + "." + body)</code>,
      })}
    </ShownOnce>
  );
}

/** A webhook in the list: its address, the app's secret when it still needs one, a new secret, and listening for a
 * test delivery to map its fields. */
export function WebhookRow({ t: trigger, act, onShown }: {
  t: TriggerOut; act: (call: () => Promise<unknown>) => Promise<void>; onShown: (t: TriggerCreated) => void;
}) {
  const t = useT();
  const presets = usePresets();
  const wf = useEditor((s) => s.wf);
  const auth = (trigger.config.auth as string | undefined) ?? "agentcanvas";
  const p = presets.data?.find((x) => x.id === trigger.config.preset);
  const [secret, setSecret] = useState("");
  const [mapping, setMapping] = useState(false);
  const listening = !!trigger.listening_until;
  const sample = useQuery({
    queryKey: ["trigger-sample", trigger.id],
    queryFn: () => apiFetch<SampleOut>(`/triggers/${trigger.id}/sample`),
    enabled: mapping || listening || !!trigger.sample_at,
    refetchInterval: listening ? 2000 : false,
  });
  const caught = sample.data?.received_at ? sample.data : null;
  const stillListening = listening && !caught;
  const qc = useQueryClient();
  useEffect(() => { // a delivery was caught: the list stops saying it listens
    if (listening && caught) void qc.invalidateQueries({ queryKey: ["triggers"] });
  }, [listening, caught, qc]);
  const patch = (json: Record<string, unknown>) => act(async () => {
    const out = await apiFetch<TriggerCreated>(`/triggers/${trigger.id}`, { method: "PATCH", json });
    if (out.secret || out.secret_url) onShown(out);
  });
  // the caller uses the one it has until someone gives it the new one
  const rotate = async () => {
    const address = auth === "token";
    if (await confirmDialog({
      title: address ? t("webhook.newAddressTitle") : t("webhook.newSecretTitle"),
      body: address ? t("webhook.newAddressBody") : t("webhook.newSecretBody"),
      confirm: address ? t("webhook.newAddress") : t("webhook.newSecret"), danger: true,
    })) await patch({ rotate_secret: true });
  };
  const needsSecret = auth === "preset" && !trigger.secret_set && p?.secret === "vendor";
  const fields = wf ? inputFields(wf).map((f) => f.name) : [];
  return (
    <div className="webhook-row small">
      {needsSecret && (
        <div className="row gap wrap" data-testid="webhook-needs-secret">
          <span className="warn-text">{t("webhook.needsSecret", { app: p?.label.split(" (")[0] ?? "", secret: p?.secret_label.toLowerCase() ?? "" })}</span>
          <input type="password" autoComplete="off" aria-label={t("webhook.secretOf", { app: p?.label ?? "" })} value={secret} onChange={(e) => setSecret(e.target.value)} />
          <button type="button" className="small" disabled={!secret.trim()} onClick={() => void patch({ secret: secret.trim() }).then(() => setSecret(""))}>{t("common.save")}</button>
        </div>
      )}
      {trigger.url && <CopyText text={hookUrl(trigger.url)} label={t("webhook.address")} testId="webhook-address" />}
      <div className="row gap wrap">
        {auth === "token" && <span className="muted">{t("webhook.addressHidden")}</span>}
        {auth === "preset" && p && <span className="muted">{t("webhook.signedBy", { app: p.label })}</span>}
        {!(auth === "preset" && p?.secret === "vendor") && ( // the app made that one
          <button type="button" className="link small" onClick={() => void rotate()}>
            {auth === "token" ? t("webhook.newAddress") : t("webhook.newSecret")}
          </button>
        )}
        <button type="button" className="link small" aria-pressed={listening}
          onClick={() => void act(() => apiFetch(`/triggers/${trigger.id}/listen`, { method: "POST", json: { on: !listening } }))}>
          {listening ? t("webhook.stopListening") : t("webhook.listen")}
        </button>
        <button type="button" className="link small" aria-expanded={mapping} onClick={() => setMapping(!mapping)}>
          {trigger.config.input_mapping ? t("webhook.editMapping") : t("webhook.map")}
        </button>
      </div>
      {stillListening && (
        <p className="muted" aria-live="polite" data-testid="webhook-listening">
          {t("webhook.listening")}
        </p>
      )}
      {mapping && (caught
        ? <FieldMapper sample={caught.body} fields={fields} mapping={(trigger.config.input_mapping as Mapping | undefined) ?? null}
            onSave={(m) => patch({ input_mapping: m }).then(() => setMapping(false))} />
        : <p className="muted">{rich("webhook.noDelivery", { button: <b>{t("webhook.listen")}</b> })}</p>)}
    </div>
  );
}
