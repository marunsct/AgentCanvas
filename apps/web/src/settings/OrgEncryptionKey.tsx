/** Settings › Organisation › Security › Encryption key (SEC-7a): which key wraps the organisation's data key (the key
 * every stored credential is encrypted with), and, for admins, using a key of the organisation's own (BYOK: an AWS
 * KMS, Google Cloud KMS, Azure Key Vault or Vault Transit key the server may use), wrapping again after a rotation,
 * and going back to the server's key. Revoking the server's access to an own key makes the secrets unreadable. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiFetch } from "../api/client";
import type { EncryptionKeyOut } from "../api/generated";
import { useCanOrg } from "../api/session";
import { confirmDialog, toast } from "../ui/dialog";
import { ago } from "../ui/time";
import { latestError } from "./latest";

const EXAMPLES: Record<string, string> = {
  aws: "aws:arn:aws:kms:eu-west-1:123456789012:key/…",
  gcp: "gcp:projects/…/locations/…/keyRings/…/cryptoKeys/…",
  azure: "azure:https://<vault>.vault.azure.net/keys/<name>",
  vault: "vault:transit/<key>",
};

const KINDS: Record<string, string> = {
  server: "the server's master key", aws: "AWS KMS", gcp: "Google Cloud KMS", azure: "Azure Key Vault", vault: "Vault Transit",
};

/** What the status line says about the key in use. */
export function keyLine(k: EncryptionKeyOut): string {
  const by = k.kind === "server" ? KINDS.server : `the organisation's own key (${KINDS[k.kind] ?? k.kind})`;
  return `Secrets are encrypted with ${k.cipher} under a data key wrapped by ${by}.`;
}

export function OrgEncryptionKey() {
  const qc = useQueryClient();
  const admin = useCanOrg("admin");
  const q = useQuery({ queryKey: ["encryption-key"], queryFn: () => apiFetch<EncryptionKeyOut>("/org/encryption-key") });
  const [spec, setSpec] = useState("");
  const done = (out: EncryptionKeyOut, what: string) => { qc.setQueryData(["encryption-key"], out); setSpec(""); toast(what); };
  const use = useMutation({
    mutationFn: () => apiFetch<EncryptionKeyOut>("/org/encryption-key", { method: "PUT", json: { key: spec.trim() } }),
    onSuccess: (out) => done(out, "The organisation's own key now wraps its data key"),
  });
  const back = useMutation({
    mutationFn: () => apiFetch<EncryptionKeyOut>("/org/encryption-key", { method: "DELETE" }),
    onSuccess: (out) => done(out, "The server's key wraps the data key again"),
  });
  const rewrap = useMutation({
    mutationFn: () => apiFetch<EncryptionKeyOut>("/org/encryption-key/rewrap", { method: "POST" }),
    onSuccess: (out) => done(out, "Wrapped again with the key's newest version"),
  });
  const k = q.data;
  if (!k) return null;
  const error = latestError(use, back, rewrap);
  return (
    <div aria-label="Encryption key" data-testid="encryption-key">
      <h3>Encryption key</h3>
      <p className="small">{keyLine(k)}</p>
      {!k.available && (
        <p className="callout small" role="alert" data-testid="encryption-key-unavailable">
          The data key cannot be unwrapped now, so secrets cannot be read and runs that need one fail.
          {k.error ? ` ${k.error}` : ""} Restore the server's access to the key in your key service.
        </p>
      )}
      {admin && k.key && <p className="small">Key: <code className="mono">{k.key}</code>{k.rotated_at ? `, wrapped ${ago(k.rotated_at)}` : ""}</p>}
      {admin && (k.kinds.length > 0 ? (
        <>
          <p className="muted small">
            Use a key of your own: grant this server wrap and unwrap (encrypt and decrypt) on it, then enter it here. It
            is tried first; nothing is re-encrypted. If you later revoke the server's access, this organisation's secrets
            become unreadable within minutes, until access is back.
          </p>
          <div className="row gap">
            <input className="mono grow" aria-label="organisation key" data-testid="encryption-key-input" value={spec}
              placeholder={EXAMPLES[k.kinds[0]] ?? "aws:arn:aws:kms:…"} onChange={(e) => setSpec(e.target.value)} />
            <button type="button" disabled={!spec.trim() || use.isPending} onClick={() => use.mutate()}>
              {k.kind === "server" ? "Use this key" : "Change key"}
            </button>
          </div>
          <p className="muted small">Allowed here: {k.kinds.map((x) => KINDS[x] ?? x).join(", ")}.</p>
        </>
      ) : <p className="muted small">This server does not let organisations use a key of their own.</p>)}
      {admin && k.kind !== "server" && (
        <div className="row gap">
          <button type="button" disabled={rewrap.isPending} onClick={() => rewrap.mutate()}
            title="After rotating the key in your key service, so its newest version wraps the data key">Wrap again</button>
          <button type="button" className="link small" disabled={back.isPending}
            onClick={async () => {
              if (await confirmDialog({ title: "Go back to the server's key?", body: "The server's master key wraps the data key again; your key is no longer needed to read this organisation's secrets.", confirm: "Go back" })) back.mutate();
            }}>Use the server's key</button>
        </div>
      )}
      {error && <p className="error-text small" role="alert">Could not change the key: {error.message}</p>}
    </div>
  );
}
