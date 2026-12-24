/** A workload's own identity instead of a stored secret (hand-written; `POST /v1/auth/token-exchange`). */
import { AgentCanvasClient } from "./client.ts";
import type { ClientOptions } from "./runtime.ts";
import type { TokenExchangeIn } from "./schema.ts";

export interface WorkloadIdentity extends Omit<TokenExchangeIn, "subject_token"> {
  /** the workload's identity token, or a function that answers a current one (a process that runs for longer than an
   * hour needs one: identity tokens end too) */
  subject_token: string | (() => string | Promise<string>);
}

const RENEW_BEFORE_MS = 300_000; // a traded token is renewed this long before it ends (or halfway, when shorter)

/**
 * A client's `token`: the workload's identity token (GitHub Actions' OIDC token, a Kubernetes service account's) traded
 * for a one-hour token of a service account that trusts it, and traded again before it ends.
 *
 *     const token = workloadToken({ service_account_id: "sa_…", subject_token: readToken }, { baseUrl });
 *     const api = new AgentCanvasClient({ baseUrl, token });
 */
export function workloadToken(identity: WorkloadIdentity, options: ClientOptions = {}): () => Promise<string> {
  const anonymous = new AgentCanvasClient({ ...options, token: "" });
  let current: { token: string; renewAt: number; endsAt: number } | null = null;
  let renewing: Promise<string> | null = null;

  const renew = async (): Promise<string> => {
    const asked = Date.now();
    try {
      const { subject_token: subject, ...limits } = identity;
      const answer = await anonymous.tokenExchange({
        ...limits,
        subject_token: typeof subject === "function" ? await subject() : subject,
      });
      const lasts = answer.expires_in * 1000;
      const renewAt = asked + Math.max(lasts - RENEW_BEFORE_MS, lasts / 2);
      current = { token: answer.access_token, renewAt, endsAt: asked + lasts };
      return current.token;
    } catch (e) {
      if (!current || Date.now() >= current.endsAt) throw e;
      current.renewAt = Date.now() + 60_000; // the token in hand still works: try again in a minute
      return current.token;
    }
  };

  return async () => {
    if (current && Date.now() < current.renewAt) return current.token;
    renewing ??= renew().finally(() => {
      renewing = null;
    });
    return renewing;
  };
}
