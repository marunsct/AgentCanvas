/** What AgentCanvas sends to your address: event webhooks, run callbacks and release notices (hand-written).
 *
 * Each is a signed `POST`: `X-AgentCanvas-Signature` is `sha256=` and the hex HMAC-SHA256, with the secret, of the
 * `X-AgentCanvas-Timestamp` value, a `.` and the body exactly as it was sent. */

/** AgentCanvas did not sign this delivery with your secret, or not lately: answer 401 and do nothing with it. */
export class WebhookError extends Error {
  override name = "WebhookError";
}

/** A request's headers: a `Headers`, or Node.js's `req.headers`. */
export type WebhookHeaders =
  | { get(name: string): string | null }
  | Record<string, string | string[] | undefined>;

export interface WebhookOptions {
  /** seconds a delivery may be old, and the sender's clock ahead (300 by default) */
  tolerance?: number;
}

const encoder = new TextEncoder();

/**
 * The delivery's JSON, once its signature and its time are checked; throws `WebhookError` when either is wrong.
 *
 *     const event = await verifyWebhook(process.env.AGENTCANVAS_WEBHOOK_SECRET, await request.text(), request.headers);
 *
 * - `secret`: the webhook's signing secret or the deployment's callback secret, or several while you change it.
 * - `body`: the request's body as it arrived; JSON that was parsed and written again has another signature.
 *
 * A delivery can still come twice within the time limit (every retry has the same `id`, a callback the same
 * `X-AgentCanvas-Delivery`): keep the ones you have seen.
 */
export async function verifyWebhook<T = Record<string, unknown>>(
  secret: string | readonly string[] | undefined,
  body: string | Uint8Array,
  headers: WebhookHeaders,
  { tolerance = 300 }: WebhookOptions = {},
): Promise<T> {
  const secrets = typeof secret === "string" ? [secret] : [...(secret ?? [])];
  if (!secrets.length || !secrets.every(Boolean)) {
    throw new TypeError("verifyWebhook needs the secret: an empty one would accept what anyone signs");
  }
  if (typeof body !== "string" && !(body instanceof Uint8Array)) {
    throw new TypeError("verifyWebhook needs the body as it arrived (a string or bytes), not parsed JSON");
  }
  const raw = typeof body === "string" ? encoder.encode(body) : body;
  const stamp = header(headers, "x-agentcanvas-timestamp");
  const signature = /^sha256=([0-9a-f]{64})$/.exec(header(headers, "x-agentcanvas-signature"));
  if (!/^[0-9]{1,12}$/.test(stamp) || !signature) throw new WebhookError("the request has no AgentCanvas signature");

  const prefix = encoder.encode(`${stamp}.`);
  const signed = new Uint8Array(prefix.length + raw.length);
  signed.set(prefix);
  signed.set(raw, prefix.length);
  const given = Uint8Array.from(signature[1]!.match(/../g)!, (hex) => parseInt(hex, 16));
  let good = false;
  for (const s of secrets) {
    // Web Crypto compares in constant time
    const key = await crypto.subtle.importKey("raw", encoder.encode(s), { name: "HMAC", hash: "SHA-256" }, false, ["verify"]);
    good = (await crypto.subtle.verify("HMAC", key, given, signed)) || good;
  }
  if (!good) throw new WebhookError("the signature does not match: another secret, or the body was changed on its way");
  if (!(Math.abs(Date.now() / 1000 - Number(stamp)) <= tolerance)) {
    throw new WebhookError("the delivery is too old (or this server's clock is wrong)");
  }
  return JSON.parse(new TextDecoder().decode(raw)) as T;
}

/** One header's value; none when it is missing or sent twice. */
function header(headers: WebhookHeaders, name: string): string {
  if (typeof headers.get === "function") return (headers as { get(name: string): string | null }).get(name) ?? "";
  const found = Object.entries(headers).filter(([k]) => k.toLowerCase() === name);
  const value = found.length === 1 ? found[0]![1] : undefined;
  return typeof value === "string" ? value : "";
}
