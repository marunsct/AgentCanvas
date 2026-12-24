/** Palette › Browse the MCP registry (COMP-2): remote MCP servers from the public registry, fetched by the server.
 * Each shows who published it and where it points; Add asks the server how it signs in, then makes an ordinary App
 * connector block (a sign-in, a header that reads a secret, or nothing). Beside the gallery and the business apps. */
import { useInfiniteQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { apiFetch } from "../api/client";
import type { ProbeOut, RegistryPage, RegistryServer } from "../api/generated";
import { toast } from "../ui/dialog";
import { useDebounced } from "../ui/useDebounced";
import { addElement, type Preset } from "./Canvas";

/** A block name from the server's title: letters, digits and _ only, like the gallery's. */
export const blockName = (s: Pick<RegistryServer, "title" | "name">): string =>
  (s.title || s.name.split("/")[1] || "mcp").toLowerCase().replace(/[^a-z0-9_]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 40) || "mcp";

/** The secret a header reads: PAYPAL_AUTHORIZATION, ACME_X_API_KEY. */
export const secretName = (block: string, header: string): string =>
  `${block}_${header}`.toUpperCase().replace(/[^A-Z0-9_]+/g, "_").replace(/_+/g, "_").slice(0, 63);

/** The App connector block a server becomes, from how it signs in. Pure. */
export function presetFor(s: RegistryServer, probe: ProbeOut | null): { preset: Preset; secrets: string[] } {
  const name = blockName(s);
  const config: Record<string, unknown> = { transport: "http", url: s.url };
  if (probe?.auth === "oauth") {
    config.oauth = { identity: "starter" };
    return { preset: { name, config }, secrets: [] };
  }
  const wanted = new Set([
    ...(s.headers ?? []).filter((h) => h.required || h.secret).map((h) => h.name),
    ...(probe?.auth === "header" ? probe.headers ?? [] : []),
  ]);
  if (wanted.size === 0) return { preset: { name, config }, secrets: [] };
  const headers: Record<string, unknown> = {};
  const secrets: string[] = [];
  for (const h of wanted) {
    const secret = secretName(name, h);
    headers[h] = { $secret: secret };
    secrets.push(secret);
  }
  config.headers = headers;
  return { preset: { name, config }, secrets };
}

/** What to tell the builder after adding: the one thing left to do. */
export function nextStep(probe: ProbeOut | null, secrets: string[]): string {
  if (probe?.auth === "oauth") {
    return probe.ready === false
      ? "Added. An admin enters this app's OAuth client in Settings › My app sign-ins, then select the block and click Connect."
      : "Added. Select the block and click Connect to sign in with your own account.";
  }
  if (secrets.length) return `Added. Store ${secrets.join(" and ")} in Settings › Secrets (a key is often "Bearer <token>").`;
  return "Added. Select the block and click Browse tools.";
}

export function RegistryBrowser({ onClose }: { onClose: () => void }) {
  const [q, setQ] = useState("");
  const search = useDebounced(q.trim(), 350);
  const box = useRef<HTMLDivElement>(null);
  const [adding, setAdding] = useState<string | null>(null);
  const [failed, setFailed] = useState<{ name: string; message: string } | null>(null);
  const pages = useInfiniteQuery({
    queryKey: ["mcp-registry", search],
    queryFn: ({ pageParam }) => apiFetch<RegistryPage>(`/mcp-registry?${new URLSearchParams({ search, cursor: pageParam })}`),
    initialPageParam: "",
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    staleTime: 5 * 60_000,
  });
  const first = pages.data?.pages[0];
  const servers = pages.data?.pages.flatMap((p) => p.servers ?? []) ?? [];
  const blocking = first?.policy !== "warn";

  useEffect(() => {
    const before = document.activeElement;
    box.current?.querySelector<HTMLElement>("input")?.focus();
    return () => { if (before instanceof HTMLElement) before.focus(); };
  }, []);
  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") { e.stopPropagation(); onClose(); }
    if (e.key !== "Tab" || !box.current) return; // keep focus inside the dialog
    const all = [...box.current.querySelectorAll<HTMLElement>("input, a, button")].filter((el) => !el.hasAttribute("disabled"));
    const [head, tail] = [all[0], all[all.length - 1]];
    if (e.shiftKey && document.activeElement === head) { e.preventDefault(); tail.focus(); }
    else if (!e.shiftKey && document.activeElement === tail) { e.preventDefault(); head.focus(); }
  };

  const add = async (s: RegistryServer, probe: ProbeOut | null) => {
    const { preset, secrets } = presetFor(s, probe);
    addElement("mcp.server", undefined, preset);
    toast(nextStep(probe, secrets));
    onClose();
  };
  const check = async (s: RegistryServer) => {
    setAdding(s.name);
    setFailed(null);
    try {
      const probe = await apiFetch<ProbeOut>("/mcp-registry/probe", { method: "POST", json: { url: s.url } });
      await add(s, probe);
    } catch (e) {
      setFailed({ name: s.name, message: e instanceof Error ? e.message : String(e) });
    } finally {
      setAdding(null);
    }
  };

  return (
    <div className="dialog-overlay" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div ref={box} className="dialog registry-browser" role="dialog" aria-modal="true" aria-labelledby="registry-title"
        onKeyDown={onKey} data-testid="registry-browser">
        <h2 id="registry-title">Browse the MCP registry</h2>
        <p className="muted small">
          Remote MCP servers anyone can list{first?.source ? <> (from <code>{first.source}</code>)</> : null}. Check who
          published one and where it points before you add it. For checked ones, use <b>App connectors</b>; for
          business apps with actions and triggers, <b>Settings › Connectors</b>.
        </p>
        <input className="search" type="search" placeholder="Search the registry…" value={q} aria-label="Search the registry"
          onChange={(e) => setQ(e.target.value)} />
        {pages.isPending && <p className="muted small" role="status">Loading…</p>}
        {pages.isError && <p className="error-text small" role="alert">Could not read the registry: {(pages.error as Error).message}</p>}
        {first?.reason && <p className="empty-state" data-testid="registry-reason">{first.reason}</p>}
        {first && !first.reason && servers.length === 0 && <p className="empty-state">No remote servers found.</p>}
        <ul className="registry-list" aria-label="Servers">
          {servers.map((s) => {
            const blocked = !s.approved && blocking;
            return (
              <li key={s.name} className="registry-item" data-testid={`registry-${s.name}`}>
                <div className="row gap">
                  <b>{s.title}</b>
                  <span className="muted small">{s.version}</span>
                  {s.deprecated && <span className="badge warn">deprecated</span>}
                  {!s.approved && <span className="badge err" title="Not on the organisation's approved connectors (Settings › Policies)">not approved</span>}
                  {s.gallery_id && <span className="badge ok" title="Also in the checked gallery under App connectors">in the gallery</span>}
                </div>
                {s.description && <p className="small">{s.description}</p>}
                <p className="muted small">
                  Published as <code>{s.publisher}</code>
                  {s.own_domain ? " · on the publisher's own domain" : " · not on the publisher's own domain"}
                  {" · "}<code>{s.url}</code>
                  {s.repository && <> · <a href={s.repository} target="_blank" rel="noopener noreferrer">source</a></>}
                  {(s.headers ?? []).length > 0 && ` · needs ${(s.headers ?? []).map((h) => h.name).join(", ")}`}
                </p>
                <div className="row gap">
                  <button type="button" className="primary small" disabled={blocked || adding !== null}
                    title={blocked ? "Not on the approved connectors: ask an admin to add its host in Settings › Policies" : undefined}
                    aria-label={`Add ${s.title}`} onClick={() => void check(s)}>
                    {adding === s.name ? "Checking…" : "Add"}</button>
                  {failed?.name === s.name && (
                    <>
                      <span className="error-text small" role="alert">Could not ask it how it signs in: {failed.message}</span>
                      <button type="button" className="small" onClick={() => void add(s, null)}>Add anyway</button>
                    </>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
        {pages.hasNextPage && (
          <button type="button" className="small" disabled={pages.isFetchingNextPage} onClick={() => void pages.fetchNextPage()}>
            {pages.isFetchingNextPage ? "Loading…" : "More"}</button>
        )}
        <div className="dialog-actions">
          <button type="button" className="cancel" onClick={onClose}>Close</button>
        </div>
      </div>
    </div>
  );
}
