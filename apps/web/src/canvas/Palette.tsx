/** Node palette (M2-T4): categories from the registry, search, drag onto the canvas (or click to add). */
import { useMemo, useState } from "react";
import { Link } from "react-router";
import { useEditor } from "../editor/store";
import { useMcpConnectors, useNodeTypes, useSetup, useWorkspaceCatalog } from "../api/queries";
import type { McpConnector } from "../api/generated";
import type { NodeManifest } from "../api/types";
import { addElement, DND_MIME, manifestCache, type Preset, projectModel } from "./Canvas";
import { QueryStatus } from "../ui/QueryStatus";
import { categoryRank, firstSentence } from "../help/glossary";
import { GROUP_TYPE, paletteTypes } from "../editor/simple";
import { useUi } from "../editor/ui";
import { onActivate } from "./keys";
import { useBusinessConnectors } from "../settings/businessConnectors";
import { RegistryBrowser } from "./RegistryBrowser";

/** The gallery marks connectors whose program the sandbox's browser image comes with (the hosted edition allows
 *  only those). Not in the generated types yet. */
const runsInSandbox = (c: McpConnector): boolean => Boolean((c as McpConnector & { sandboxable?: boolean }).sandboxable);

/** The palette section of the organisation library's custom blocks (`workspace/catalog.py` LIBRARY_CATEGORY). */
export const LIBRARY_CATEGORY = "Organisation library";

interface WorkspaceItem {
  key: string;
  type: string;
  label: string;
  hint: string;
  preset: Preset;
}

export function Palette() {
  const nodeTypes = useNodeTypes();
  const { data } = nodeTypes;
  const catalog = useWorkspaceCatalog(useEditor((s) => s.workflowId));
  const connectors = useMcpConnectors();
  const [q, setQ] = useState("");
  const [browsing, setBrowsing] = useState(false);
  const simple = useUi((st) => st.simple);
  for (const m of data ?? []) manifestCache.set(m.type, m);
  const dm = useSetup().data?.default_model;
  projectModel.current = dm ? Object.fromEntries(Object.entries(dm).filter(([, v]) => v != null)) : null;

  const groups = useMemo(() => {
    const needle = q.trim().toLowerCase();
    const hit = (m: NodeManifest) =>
      !needle || `${m.label} ${m.type} ${m.description ?? ""} ${m.category}`.toLowerCase().includes(needle);
    const out = new Map<string, NodeManifest[]>();
    for (const m of paletteTypes(data ?? [], simple)) {
      if (hit(m) && m.category !== LIBRARY_CATEGORY) out.set(m.category, [...(out.get(m.category) ?? []), m]);
    }
    return [...out.entries()].sort(([a], [b]) => categoryRank(a) - categoryRank(b) || a.localeCompare(b));
  }, [data, q, simple]);

  // workspace tools and scripts are presets of the generic tool / script types (M5-T5); the organisation library's
  // (DEV-9b: the version the project pins, under org/) get their own section, with its custom blocks
  const [workspaceItems, libraryItems] = useMemo(() => {
    const needle = q.trim().toLowerCase();
    const items: (WorkspaceItem & { library: boolean })[] = [
      ...(catalog.data?.tools ?? []).map((t) => ({
        key: `tool:${t.import_path}`, type: "tool.python", label: t.name, library: Boolean(t.library),
        hint: t.library ? "organisation library tool" : t.workflow ? "this workflow's tool" : "shared workspace tool",
        preset: { name: t.name, config: { import_path: t.import_path } },
      })),
      ...(catalog.data?.scripts ?? []).map((sc) => ({
        key: `script:${sc.import_path}`, type: "core.script", label: sc.name, library: Boolean(sc.library),
        hint: sc.library ? "organisation library script" : sc.workflow ? "this workflow's script" : "shared workspace script",
        preset: { name: sc.name, config: { import_path: sc.import_path, ...(sc.language === "javascript" ? { language: "javascript" } : {}) } },
      })),
    ];
    const shown = items.filter((i) => !needle || `${i.label} ${i.hint}`.toLowerCase().includes(needle));
    return [shown.filter((i) => !i.library), shown.filter((i) => i.library)];
  }, [catalog.data, q]);
  const libraryBlocks = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return (data ?? []).filter((m) => m.category === LIBRARY_CATEGORY
      && (!needle || `${m.label} ${m.type} ${m.description ?? ""} ${LIBRARY_CATEGORY}`.toLowerCase().includes(needle)));
  }, [data, q]);

  // the connector gallery: each one is an App connector (MCP) block, filled in (S15)
  const connectorItems = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return (connectors.data ?? []).filter(
      (c) => !needle || `${c.name} ${c.category} ${c.description} mcp connector`.toLowerCase().includes(needle),
    );
  }, [connectors.data, q]);
  const connectorPreset = (c: McpConnector): Preset => ({ name: c.id.replace(/[^a-z0-9_]/gi, "_"), config: c.config });

  // business apps the organisation switched on: each one a Business app block with the app chosen (COMP-3)
  const business = useBusinessConnectors();
  const appItems = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return (business.data?.connectors ?? []).filter((c) => c.org.enabled).filter(
      (c) => !needle || `${c.title} ${c.category} ${c.description} business app`.toLowerCase().includes(needle),
    );
  }, [business.data, q]);

  // a search that finds nothing left an empty column, with no word on the blocks that are kept elsewhere
  const matches = (m: NodeManifest) => `${m.label} ${m.type}`.toLowerCase().includes(q.trim().toLowerCase());
  const nothing = Boolean(q.trim() && data) && !groups.length && !libraryItems.length && !libraryBlocks.length && !appItems.length
    && (simple || (!workspaceItems.length && !connectorItems.length));
  const grouping = nothing && !simple && (data ?? []).some((m) => m.type === GROUP_TYPE && matches(m));
  const hidden = nothing && simple ? paletteTypes(data ?? [], false).filter(matches).length : 0;

  return (
    <aside className="palette" aria-label="Block palette">
      <input className="search" placeholder="Search blocks…" value={q} onChange={(e) => setQ(e.target.value)}
        aria-label="Search blocks" />
      {!q && (
        <p className="start-tip">
          Drag a block onto the canvas. <b>Steps</b> (solid border) run in order; <b>add-ons</b> (dashed) such as an AI model
          plug into a step. Hover a block to learn what it does.
        </p>
      )}
      <QueryStatus q={nodeTypes} what="blocks" />
      {nothing && (
        <p className="muted small" role="status" data-testid="palette-nothing">
          No block matches “{q.trim()}”.
          {grouping && <> To group steps, select them on the canvas and pick <b>⧉ Subgraph</b> under More (Ctrl/⌘+G).</>}
          {hidden > 0 && <> {hidden === 1 ? "One block is" : `${hidden} blocks are`} hidden in Simple mode: switch to <b>Full</b> at the top.</>}
          {" "}Looking for an app, such as Gmail or Slack? It is offered here once an admin switches it on
          in <Link to="/settings/connectors">Settings › Connectors</Link>.
        </p>
      )}
      {simple && !q && <p className="muted small" data-testid="simple-note">Simple mode shows the blocks most workflows need. Switch to <b>Full</b> at the top for every block.</p>}
      {!simple && workspaceItems.length > 0 && (
        <section>
          <h4>Workspace</h4>
          {workspaceItems.map((i) => (
            <div
              key={i.key} className="palette-item kind-workspace" draggable
              title={i.preset.config?.import_path as string} data-testid={`palette-ws-${i.label}`}
              onDragStart={(e) => {
                e.dataTransfer.setData(DND_MIME, `${i.type}\n${JSON.stringify(i.preset)}`);
                e.dataTransfer.effectAllowed = "move";
              }}
              onDoubleClick={() => addElement(i.type, undefined, i.preset)}
            >
              <b role="button" tabIndex={0} aria-describedby={`palette-blurb-ws-${i.key}`}
                onKeyDown={onActivate(() => addElement(i.type, undefined, i.preset))}>{i.label}</b>
              <small id={`palette-blurb-ws-${i.key}`}>{i.hint}</small>
            </div>
          ))}
        </section>
      )}
      {(libraryItems.length > 0 || libraryBlocks.length > 0) && (
        <section data-testid="palette-library">
          <h4 title="Blocks, tools and scripts your organisation shares: the version this project pins (Workspace › Organisation library)">
            {LIBRARY_CATEGORY}</h4>
          {libraryBlocks.map((m) => (
            <div
              key={m.type} className={`palette-item kind-${m.kind}`} draggable
              title={`${m.description ?? ""}\n(${m.type})`} data-testid={`palette-${m.type}`}
              style={{ borderLeftColor: m.color ?? "#64748b" }}
              onDragStart={(e) => { e.dataTransfer.setData(DND_MIME, m.type); e.dataTransfer.effectAllowed = "move"; }}
              onDoubleClick={() => addElement(m.type)}
            >
              <b role="button" tabIndex={0} aria-describedby={`palette-blurb-${m.type}`} onKeyDown={onActivate(() => addElement(m.type))}>{m.label}</b>
              <small className="blurb" id={`palette-blurb-${m.type}`}>{firstSentence(m.description) || m.type} · organisation library block</small>
            </div>
          ))}
          {libraryItems.map((i) => (
            <div
              key={i.key} className="palette-item kind-workspace" draggable
              title={i.preset.config?.import_path as string} data-testid={`palette-lib-${i.label}`}
              onDragStart={(e) => {
                e.dataTransfer.setData(DND_MIME, `${i.type}\n${JSON.stringify(i.preset)}`);
                e.dataTransfer.effectAllowed = "move";
              }}
              onDoubleClick={() => addElement(i.type, undefined, i.preset)}
            >
              <b role="button" tabIndex={0} aria-describedby={`palette-blurb-lib-${i.key}`}
                onKeyDown={onActivate(() => addElement(i.type, undefined, i.preset))}>{i.label}</b>
              <small id={`palette-blurb-lib-${i.key}`}>{i.hint}</small>
            </div>
          ))}
        </section>
      )}
      {appItems.length > 0 && (
        <section data-testid="palette-business-apps">
          <h4>Business apps</h4>
          {appItems.map((c) => {
            const preset: Preset = { name: c.id, config: { connector: c.id } };
            return (
              <div
                key={c.id} className="palette-item kind-resource" draggable title={c.description} data-testid={`palette-app-${c.id}`}
                onDragStart={(e) => {
                  e.dataTransfer.setData(DND_MIME, `connector.app\n${JSON.stringify(preset)}`);
                  e.dataTransfer.effectAllowed = "move";
                }}
                onDoubleClick={() => addElement("connector.app", undefined, preset)}
              >
                <b role="button" tabIndex={0} aria-describedby={`palette-blurb-app-${c.id}`}
                  onKeyDown={onActivate(() => addElement("connector.app", undefined, preset))}>
                  {c.title}<span className="visually-hidden"> business app</span></b>
                <small className="blurb" id={`palette-blurb-app-${c.id}`}>
                  {firstSentence(c.description)}{c.custom && " · your organisation's own"} · plug into an agent's tools{c.connection.you === "active" ? "" : " · connect your account in Settings"}
                </small>
              </div>
            );
          })}
        </section>
      )}
      {!simple && connectorItems.length > 0 && (
        <details className="palette-connectors" open={!!q.trim()} data-testid="palette-connectors">
          <summary><h4>App connectors ({connectorItems.length})</h4></summary>
          {connectorItems.map((c) => (
            <div
              key={c.id} className="palette-item kind-resource" draggable
              title={`${c.description}${c.setup ? `\n${c.setup}` : ""}`} data-testid={`palette-connector-${c.id}`}
              onDragStart={(e) => {
                e.dataTransfer.setData(DND_MIME, `mcp.server\n${JSON.stringify(connectorPreset(c))}`);
                e.dataTransfer.effectAllowed = "move";
              }}
              onDoubleClick={() => addElement("mcp.server", undefined, connectorPreset(c))}
            >
              <b role="button" tabIndex={0} aria-describedby={`palette-blurb-connector-${c.id}`}
                onKeyDown={onActivate(() => addElement("mcp.server", undefined, connectorPreset(c)))}>
                {c.name}<span className="visually-hidden"> connector</span></b>
              <small className="blurb" id={`palette-blurb-connector-${c.id}`}>
                {c.description}
                {(c.secrets ?? []).length > 0 && ` · needs ${(c.secrets ?? []).map((x) => x.name).join(", ")}`}
                {c.local && (runsInSandbox(c) ? " · starts a program, also in the sandbox" : " · starts a program")}
                {c.auth === "oauth" && " · you sign in with Connect"}
              </small>
            </div>
          ))}
        </details>
      )}
      {!simple && (
        <button type="button" className="link small palette-registry" data-testid="palette-browse-registry"
          title="Remote MCP servers from the public MCP registry: check who published one before adding it"
          onClick={() => setBrowsing(true)}>Browse the MCP registry…</button>
      )}
      {browsing && <RegistryBrowser onClose={() => setBrowsing(false)} />}
      {groups.map(([cat, items]) => (
        <section key={cat}>
          <h4>{cat}</h4>
          {items.map((m) => (
            <div
              key={m.type} className={`palette-item kind-${m.kind}`} draggable
              title={`${m.description ?? ""}\n(${m.type})`} data-testid={`palette-${m.type}`}
              style={{ borderLeftColor: m.color ?? "#64748b" }}
              onDragStart={(e) => { e.dataTransfer.setData(DND_MIME, m.type); e.dataTransfer.effectAllowed = "move"; }}
              onDoubleClick={() => addElement(m.type)}
            >
              {/* the button is the block's name (its visible label, WCAG 2.5.3); the blurb beside it is its description */}
              <b role="button" tabIndex={0} aria-describedby={`palette-blurb-${m.type}`} onKeyDown={onActivate(() => addElement(m.type))}>
                {m.label}{m.stability && m.stability !== "stable" && (
                <span className="badge beta" title="This block may still change; its settings or behaviour can differ in a later version">
                  {m.stability}</span>)}</b>
              <small className="blurb" id={`palette-blurb-${m.type}`}>{firstSentence(m.description) || m.type}{m.provenance === "workspace" ? " · workspace" : ""}</small>
            </div>
          ))}
        </section>
      ))}
    </aside>
  );
}
