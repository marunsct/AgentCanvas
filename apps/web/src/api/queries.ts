/** Server data hooks (TanStack Query). Catalog data is static per server build. */
import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { maturaMode } from "./auth";
import { apiFetch } from "./client";
import { canOrg, setProjectRole, type Role } from "./session";
import type { AdapterManifest, AgentFrameworkOut, ModelInfo, NodeManifest, ProviderInfo, SetupOut, TemplateInfo, WorkflowPage } from "./types";
import type { InterruptOut, McpConnector, ModelHealth, ModelOption, WaitingPage, WorkspaceOut } from "./generated";

/** The project the app works in, chosen at startup (see `chooseProject`); a live binding, so pages read the choice. */
export let PROJECT_ID = "prj_default";
export let PROJECT_NAME = "Default project";

/** A Matura workspace of the organisation (TS26): projects can be grouped by them in Matura mode. */
export type Workspace = WorkspaceOut;
/** The organisation's workspaces (empty outside Matura mode) and the one picked, null = all of them. */
export let WORKSPACES: Workspace[] = [];
export let WORKSPACE_ID: string | null = null;

const PROJECT_KEY = "agentcanvas.project";
const WORKSPACE_KEY = "agentcanvas.workspace";
const FOLLOWED = "agentcanvas.followed"; // the project and page `followProject` last started over for

function stored(key: string): string | null {
  try { return localStorage.getItem(key); } catch { return null; /* storage blocked */ }
}

function store(key: string, value: string | null): void {
  try {
    if (value === null) localStorage.removeItem(key); else localStorage.setItem(key, value);
  } catch { /* storage blocked */ }
}

/** Pick the project for this session: the last one used if it is still visible, else the organisation's first
 * (creating one when the organisation has none). In Matura mode only projects of the picked workspace count, and a
 * workspace without one gets one. Runs once, after sign-in and before any page loads, and again on a new workspace. */
export async function chooseProject(): Promise<string> {
  WORKSPACES = maturaMode() ? await apiFetch<Workspace[]>("/workspaces") : [];
  const saved = stored(WORKSPACE_KEY);
  const ws = WORKSPACES.find((w) => w.id === saved) ?? null;
  WORKSPACE_ID = ws?.id ?? null;
  // `role`: the caller's role in each project (E-10); the list holds only the projects they see
  let projects = await apiFetch<{ id: string; name: string; role?: Role | null; permissions?: string[] | null }[]>(
    ws ? `/projects?workspace_id=${encodeURIComponent(ws.id)}` : "/projects");
  if (projects.length === 0) {
    const where = ws ? `the workspace '${ws.name}'` : "your organisation";
    if (!canOrg("builder")) {
      throw new Error(`${where} has no project you can see yet; ask an admin to add you to one, or a builder to create one`);
    }
    const body = ws ? { name: `${ws.name} project`, workspace_id: ws.id } : { name: "Default project" };
    projects = [await apiFetch<{ id: string; name: string; role?: Role | null; permissions?: string[] | null }>("/projects", { method: "POST", json: body })];
  }
  const chosen = projects.find((p) => p.id === stored(PROJECT_KEY)) ?? projects[0];
  PROJECT_ID = chosen.id;
  PROJECT_NAME = chosen.name;
  store(PROJECT_KEY, PROJECT_ID);
  setProjectRole(chosen.role, chosen.permissions);
  try { // following it worked: the same link may be followed again after going back to another project
    if (sessionStorage.getItem(FOLLOWED)?.startsWith(`${PROJECT_ID} `)) sessionStorage.removeItem(FOLLOWED);
  } catch { /* storage blocked */ }
  return PROJECT_ID;
}

/** Open a page of another project (a workflow reached from the Inbox, Runs or a link) in that project: remember it
 * and load the page again. False when that cannot work (storage blocked, or already tried for this page because the
 * project is not one this session may pick), so the caller says so instead of reloading forever. */
export function followProject(id: string): boolean {
  if (id === PROJECT_ID) return false;
  const marker = `${id} ${location.pathname}`;
  try {
    if (sessionStorage.getItem(FOLLOWED) === marker) return false;
    sessionStorage.setItem(FOLLOWED, marker);
  } catch {
    return false;
  }
  store(PROJECT_KEY, id);
  if (stored(PROJECT_KEY) !== id) return false;
  location.reload();
  return true;
}

/** Work in another project: remembered for next time, and the app starts over in it (pages read the project chosen
 * at start-up). */
export function switchProject(id: string): void {
  store(PROJECT_KEY, id);
  location.assign("/");
}

/** Matura mode: work in another workspace (null = all), moving to one of its projects. Restores the previous
 * workspace when the new one cannot be used (no project in it and no right to make one). */
export async function chooseWorkspace(id: string | null): Promise<string> {
  const before = stored(WORKSPACE_KEY);
  store(WORKSPACE_KEY, id);
  try {
    return await chooseProject();
  } catch (e) {
    store(WORKSPACE_KEY, before);
    await chooseProject();
    throw e;
  }
}

export function useNodeTypes() {
  // includes the project's workspace custom nodes, so it refreshes quickly after workspace edits (FR-CN-01)
  return useQuery({
    queryKey: ["node-types", PROJECT_ID],
    queryFn: () => apiFetch<NodeManifest[]>(`/node-types?project_id=${PROJECT_ID}`),
    staleTime: 2_000,
  });
}

export interface WorkspaceCatalog {
  /** `library`: from the organisation library's version the project pins (`org.` import paths, DEV-9b) */
  tools: { name: string; import_path: string; description: string; workflow?: string | null; library?: boolean }[];
  nodes: string[];
  scripts: {
    name: string; import_path: string; description: string; workflow?: string | null; language?: "python" | "javascript";
    library?: boolean;
  }[];
  handlers: { name: string; type: string; filter: string | null; dedup_key: string | null; import_path: string; targets: string[] }[];
  problems: { path: string; message: string; code?: string }[];
  schemas: string[];
}

/** The workspace's tools, scripts, custom blocks and handlers; with `workflowId`, only shared code and that
 * workflow's own (S17). */
export function useWorkspaceCatalog(workflowId?: string | null) {
  return useQuery({
    queryKey: ["workspace-catalog", PROJECT_ID, workflowId ?? null],
    queryFn: () => apiFetch<WorkspaceCatalog>(
      `/projects/${PROJECT_ID}/workspace/catalog${workflowId ? `?workflow_id=${encodeURIComponent(workflowId)}` : ""}`),
    staleTime: 2_000,
  });
}

/** The one-click MCP connector gallery (S15). */
export function useMcpConnectors() {
  return useQuery({
    queryKey: ["mcp-connectors"],
    queryFn: () => apiFetch<McpConnector[]>("/mcp-connectors"),
    staleTime: Infinity,
  });
}

export function useManifests(): Map<string, NodeManifest> {
  const { data } = useNodeTypes();
  return useMemo(() => new Map((data ?? []).map((m) => [m.type, m])), [data]);
}

/** The frameworks this server can run workflows on (S20): abilities and which blocks each runs. */
export function useFrameworks() {
  return useQuery({ queryKey: ["frameworks"], queryFn: () => apiFetch<AdapterManifest[]>("/frameworks"), staleTime: 30_000 }); // set-up state can change
}

/** Frameworks an Agent block can be designed for, in their own code (S21). */
export function useAgentFrameworks() {
  return useQuery({
    queryKey: ["agent-frameworks"], queryFn: () => apiFetch<AgentFrameworkOut[]>("/agent-frameworks"), staleTime: Infinity,
  });
}

export function useModels() {
  return useQuery({ queryKey: ["models"], queryFn: () => apiFetch<ModelInfo[]>("/models"), staleTime: Infinity });
}

/** The chat models set up to answer in the current project (a key, or a local server that lists them). */
export function useChatModels() {
  return useQuery({
    queryKey: ["chat-models", PROJECT_ID], staleTime: 30_000,
    queryFn: () => apiFetch<ModelOption[]>(`/projects/${PROJECT_ID}/chat-models`),
  });
}

/** Whether a model can answer in the current project now (the project's model when `model` is omitted): ready,
 * no_key, unreachable, unknown or not_set, with why. The server keeps local answers 30 s. */
export function useModelHealth(model?: string | null, enabled = true) {
  return useQuery({
    queryKey: ["model-health", PROJECT_ID, model ?? null], staleTime: 30_000, enabled,
    queryFn: () => apiFetch<ModelHealth>(`/projects/${PROJECT_ID}/model-health${model ? `?model=${encodeURIComponent(model)}` : ""}`),
  });
}

/** The embedding models a knowledge base can use in the current project: built-in, keyed, or served locally. */
export function useEmbeddingModels() {
  return useQuery({
    queryKey: ["embedding-models", PROJECT_ID], staleTime: 30_000,
    queryFn: () => apiFetch<ModelOption[]>(`/projects/${PROJECT_ID}/embedding-models`),
  });
}

/** Model providers (`provider:` prefixes), where each one's key comes from and whether the server has it installed. */
export function useModelProviders() {
  return useQuery({ queryKey: ["model-providers"], queryFn: () => apiFetch<ProviderInfo[]>("/model-providers"), staleTime: Infinity });
}

/** First-run setup of the current project: its default model. */
export function useSetup() {
  return useQuery({ queryKey: ["setup", PROJECT_ID], queryFn: () => apiFetch<SetupOut>(`/projects/${PROJECT_ID}/setup`) });
}

/** Names of the current project's secrets (values never leave the server). */
export function useSecretNames() {
  return useQuery({ queryKey: ["secrets"], queryFn: () => apiFetch<{ name: string; environment?: string | null }[]>(`/projects/${PROJECT_ID}/secrets`) });
}

/** The environments a project's values can differ in (DEV-2): the organisation's list, or the usual three. */
export function useEnvironments(): string[] {
  const q = useQuery({ queryKey: ["org-settings"], queryFn: () => apiFetch<{ offered_environments?: string[] }>("/org/settings") });
  return q.data?.offered_environments ?? ["dev", "staging", "prod"];
}

export function useTemplates() {
  return useQuery({ queryKey: ["templates"], queryFn: () => apiFetch<TemplateInfo[]>("/templates"), staleTime: 60_000 });
}

export function useWorkflows(enabled = true) {
  return useQuery({
    queryKey: ["workflows", PROJECT_ID], enabled,
    queryFn: async (): Promise<WorkflowPage> => { // every page: the home list finds, filters and pages them itself
      const items: WorkflowPage["items"] = [];
      let cursor: string | null | undefined;
      do {
        const page = await apiFetch<WorkflowPage>(`/projects/${PROJECT_ID}/workflows?limit=200${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ""}`);
        items.push(...page.items);
        cursor = page.next_cursor;
      } while (cursor && items.length < 10_000);
      return { items, next_cursor: null };
    },
  });
}

/** A run waiting for a person (an approval or an answer), in any workflow of the organisation, with who may decide it
 * (E-6). */
export type InboxItem = InterruptOut;

/** What waits for a person; `batch`: only the rows of that bulk run. */
export function useInbox(batch: string | null = null) {
  return useQuery({
    queryKey: batch ? ["inbox", "batch", batch] : ["inbox"], refetchInterval: 5000,
    queryFn: () => apiFetch<InboxItem[]>(batch ? `/inbox?batch_id=${encodeURIComponent(batch)}&limit=500` : "/inbox"),
  });
}

/** What a step names the signed-in person for (Waiting for me): all that someone who only runs apps sees of an Inbox. */
export function useWaiting() {
  return useQuery({
    queryKey: ["waiting"], refetchInterval: 10_000,
    queryFn: async (): Promise<WaitingPage["items"]> => { // every page: the count in the bar and the list are whole
      const items: WaitingPage["items"] = [];
      let cursor: string | null | undefined;
      do {
        const page: WaitingPage = await apiFetch<WaitingPage>(`/waiting${cursor ? `?cursor=${encodeURIComponent(cursor)}` : ""}`);
        items.push(...page.items);
        cursor = page.next_cursor;
      } while (cursor && items.length < 1_000);
      return items;
    },
  });
}

/** Inbox items withdrawn because their conversation moved on past the question (its state was edited, it went back
 * to an earlier point, or a new message started it over): nobody can answer them any more. */
export function useWithdrawn() {
  return useQuery({
    queryKey: ["inbox", "withdrawn"], queryFn: () => apiFetch<InboxItem[]>("/inbox?status=withdrawn&limit=50"), refetchInterval: 30_000,
  });
}
