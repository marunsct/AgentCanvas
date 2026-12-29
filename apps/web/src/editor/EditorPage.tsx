/** The workflow editor: palette | canvas | inspector/run/code, with the problems dock below. */
import { ReactFlowProvider } from "@xyflow/react";
import { useEffect, useRef, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { useInbox, useNodeTypes } from "../api/queries";
import { Canvas } from "../canvas/Canvas";
import { isTyping } from "../canvas/keys";
import { Palette } from "../canvas/Palette";
import { CodePanel } from "../code/CodePanel";
import { CopilotPanel } from "../copilot/CopilotPanel";
import { stopCopilotStream, useCopilot } from "../copilot/copilot";
import { Inspector } from "../inspector/Inspector";
import { ProblemsPanel } from "../problems/ProblemsPanel";
import { TestsPanel } from "../release/TestsPanel";
import { PUBLISH_TABS, PublishDrawer } from "../release/PublishDrawer";
import { VersionsPanel } from "../release/VersionsPanel";
import { ExplainView } from "../run/ExplainView";
import { intoRunPanel } from "../run/focus";
import { RunPanel } from "../run/RunPanel";
import { useRun } from "../run/runStore";
import { reattach, stopStreaming } from "../run/session";
import { Timeline } from "../run/Timeline";
import { RunHistory } from "../run/RunHistory";
import { ErrorBoundary, QueryStatus } from "../ui/QueryStatus";
import { Tutor } from "../tutor/Tutor";
import { CommandPalette } from "./CommandPalette";
import { runErrorHelp } from "../help/diagnostics";
import { HelpText } from "../help/HelpText";
import { FrameworkBadges } from "./Frameworks";
import { NewerVersionNotice, PresenceBar } from "./PresenceBar";
import { usePresenceChannel } from "./presence";
import { MoreMenu, useHistory } from "./MoreMenu";
import { IN_MORE, useBarLevel } from "./barLevel";
import { HelpDrawer, useFirstVisitHelp } from "../help/HelpDrawer";
import { useT } from "../i18n";
import { useEditor } from "./store";
import { recallView } from "./viewMemory";
import { projectRole, useCan, useMe } from "../api/session";
import { type DockTab, type PublishTab, useUi } from "./ui";
import { SIMPLE_DOCK, SIMPLE_TABS } from "./simple";
import { PersonMenu } from "../app/AppShell";
import { TabList, TabPanel } from "./Tabs";

type Tab = "inspect" | "copilot" | "run" | "tests" | "versions" | "code";
// one word per idea: Run (try it now), Test cases (saved inputs and checks), Run history (past runs)
const SIDE_TABS: Record<Tab, string> = { inspect: "Inspector", copilot: "Copilot", run: "Run", tests: "Test cases", versions: "Versions", code: "Code" };
const DOCK_TABS: Record<DockTab, string> = { problems: "Problems", timeline: "Timeline", explain: "Explain", runs: "Run history" };

/** The topbar's save state: "Saving…", "Saved", "Not saved — retrying" while the server cannot be reached, or "Not
 * saved" with the reason after the server refused an edit. */
export function SaveState({ saving, unsaved, retrying = null }: { saving: boolean; unsaved: string | null; retrying?: string | null }) {
  if (retrying) return <span className="save-state unsaved" title={retrying} data-testid="save-state" role="status">Not saved — retrying</span>;
  if (saving) return <span className="save-state saving">Saving…</span>;
  if (unsaved) return <span className="save-state unsaved" title={unsaved} data-testid="save-state">Not saved</span>;
  return <span className="save-state" data-testid="save-state">Saved</span>;
}

/** Undo and Redo, off when there is nothing to undo or redo (or the person cannot edit). */
export function HistoryButtons({ canBuild }: { canBuild: boolean }) {
  const { canUndo, canRedo } = useHistory();
  return (
    <div className="toolbar-group" role="group" aria-label="History">
      <button type="button" onClick={() => useEditor.getState().undo()} title="Undo (Ctrl/⌘+Z)" aria-label="Undo"
        disabled={!canBuild || !canUndo}>↶</button>
      <button type="button" onClick={() => useEditor.getState().redo()} title="Redo (Ctrl/⌘+Shift+Z, or Ctrl+Y)" aria-label="Redo"
        disabled={!canBuild || !canRedo}>↷</button>
    </div>
  );
}

/** The editor bar's last group: Help, ✦ Copilot, ▶ Test, Publish and the person's menu. It never scrolls out of sight
 * on a narrow window, and has one primary button: ▶ Test, the first thing to do. `onTab` shows a side tab (and
 * closes the Publish drawer that lies over it). */
export function EditorActions({ onTab: show }: { onTab: (tab: "copilot" | "run") => void }) {
  const publishOpen = useUi((s) => s.publish !== null);
  const onTab = (tab: "copilot" | "run") => { useUi.getState().setPublish(null); show(tab); };
  return (
    <div className="topbar-actions" data-testid="topbar-actions">
      <button type="button" onClick={() => useUi.getState().setHelp(!useUi.getState().help)} data-testid="help-button"
        aria-label="Help" title="Help: a short guide for beginners (what the blocks, dots and arrows mean)">❓</button>
      <button type="button" onClick={() => onTab("copilot")} data-testid="copilot-button"
        title="Chat with the AI Copilot: describe a workflow, ask questions, get changes to review">✦ Copilot</button>
      <button type="button" className="primary" onClick={(e) => { onTab("run"); if (e.detail === 0) intoRunPanel(); /* pressed with a key */ }}>▶ Test</button>
      <button type="button" className={`publish-button${publishOpen ? " active" : ""}`} data-testid="publish-button" aria-haspopup="dialog"
        aria-expanded={publishOpen} onClick={() => useUi.getState().setPublish(publishOpen ? null : "api")}
        title="Publish behind an API, share as a chat page or widget, add triggers and schedules, send results, export">Publish</button>
      <PersonMenu />
    </div>
  );
}

/** The side tab an address asks for: what the go-live page sends people here to do ("?side=tests", or a step's
 * settings with "?node=n_send"). */
export function linkedSide(params: URLSearchParams): "run" | "tests" | "inspect" | null {
  const side = params.get("side");
  return side === "run" || side === "tests" ? side : params.get("node") ? "inspect" : null;
}

/** Whether the Run tab shows a run: one that starts, goes on, asks something or has ended. */
function runShown(): boolean {
  const r = useRun.getState();
  return r.running || r.starting || r.error !== null || r.finalOutput !== null || r.interrupts.length > 0 || Object.keys(r.status).length > 0;
}

/** Above a side tab that stays open when a block is clicked: the way to the block's settings. */
function OpenSettings({ id, onOpen }: { id: string | null; onOpen: () => void }) {
  const t = useT();
  const block = useEditor((s) => (id === null ? undefined : [...(s.wf?.nodes ?? []), ...(s.wf?.resources ?? [])].find((b) => b.id === id)));
  if (id !== null && !block) return null; // ▶ Start and ■ Finish have no settings, and a block may be gone by now
  return (
    <p className="side-pick small" role="status">
      <button type="button" className="link" onClick={onOpen}>
        {block ? t("editor.pick.block", { name: (block as { label?: string | null }).label || block.name }) : t("editor.pick.canvas")}
      </button>
    </p>
  );
}

export function EditorPage() {
  const canBuild = useCan("builder");
  const role = useMe((s) => projectRole(s.me));
  const { id } = useParams();
  const [params] = useSearchParams();
  const wf = useEditor((s) => s.wf);
  const notice = useEditor((s) => s.notice);
  const saving = useEditor((s) => s.pending.length > 0 || s.inflight);
  const unsaved = useEditor((s) => s.unsaved);
  const retrying = useEditor((s) => s.retrying);
  const [tab, setSideTab] = useState<Tab>("inspect");
  // the Publish drawer lies over the side panel: whatever shows a side tab (▶ Test, ✦ Copilot, the palette) closes it,
  // or the press seemed to do nothing
  const setTab = (t: Tab) => { useUi.getState().setPublish(null); setSideTab(t); };
  const [error, setError] = useState<string | null>(null);
  const nodeTypes = useNodeTypes();
  const dock = useUi((s) => s.dock);
  const setDock = useUi((s) => s.setDock);
  const blast = useUi((s) => s.blast);
  const simple = useUi((s) => s.simple);
/* oxlint-disable react-hooks/exhaustive-deps -- only switching to simple mode moves the open tab and dock */
  useEffect(() => {  // Simple mode hides some panels: leave them for one it shows
    if (!simple) return;
    if (!SIMPLE_TABS.has(tab)) setSideTab("inspect");
    if (!SIMPLE_DOCK.has(dock)) setDock("problems");
  }, [simple]);
/* oxlint-enable react-hooks/exhaustive-deps */
  const inbox = useInbox();
  const pendingDecisions = inbox.data?.length ?? 0;
  useFirstVisitHelp();
  const [bar, setBar] = useState<HTMLElement | null>(null);
  const level = useBarLevel(bar); // on a narrow window, what does not fit on the bar moves into More
  const copilotRequest = useCopilot((s) => s.request);
  useEffect(() => { if (copilotRequest) { useUi.getState().setPublish(null); setSideTab("copilot"); } }, [copilotRequest]);
  const sideRequest = useUi((s) => s.side);
  useEffect(() => { if (sideRequest) setSideTab(sideRequest.tab); }, [sideRequest]);

  // A click on a block (or the empty canvas) opens its settings, but never takes away what the side panel is showing:
  // a run's progress or result, a conversation, test cases. There a line above it offers the settings instead.
  const picked = useUi((s) => s.picked);
  const atPick = useRef(picked);
  const [offer, setOffer] = useState<typeof picked>(null);
  useEffect(() => {
    if (picked === atPick.current) return; // the click of another workflow's page
    atPick.current = picked;
    const idle = tab === "run" && !runShown();
    if (idle) setSideTab("inspect");
    setOffer(idle || tab === "inspect" ? null : picked);
  }, [picked, tab]);

  useEffect(() => () => { stopStreaming(); stopCopilotStream(); useUi.getState().setPublish(null); }, []); // leaving the editor: stop reading streams
  usePresenceChannel(id); // G-4: tell the others this workflow is open here, and hear who else has it

/* oxlint-disable react-hooks/exhaustive-deps -- runs when the workflow id changes, not on every search-param change */
  useEffect(() => {
    if (!id) return;
    let current = true; // false once another workflow is opened: its load error or selection is not this one's
    setError(null); // one failed open used to show "Could not load workflow" for every workflow after it
    stopStreaming(); // the last workflow's run and Copilot streams
    stopCopilotStream();
    useEditor.getState().reset();
    useUi.getState().setDiff(null); // the last workflow's version comparison coloured this one's nodes
    useUi.getState().setPublish(null); // its Publish drawer held the last workflow's key and checklist
    useRun.getState().setThread(null);
    useRun.setState({ runId: null, running: false });
    useCopilot.setState({ workflowId: null, conversation: null, ghost: null, error: null, busy: false, live: null });
    const sel = params.get("node") ?? recallView(id)?.selected; // "?node=n_send": a step to look at; else back from the Workspace: the block you had selected (S17)
    useEditor.getState().load(id)
      .then(() => {
        if (!current) return;
        const st = useEditor.getState();
        if (sel && (st.wf?.nodes.some((n) => n.id === sel) || st.wf?.resources.some((r) => r.id === sel))) st.select(sel);
      })
      .catch((e: Error) => { if (current) setError(e.message); });
    const publish = params.get("publish") as PublishTab | null; // "?publish=triggers": a link into the Publish drawer
    if (publish && PUBLISH_TABS.includes(publish)) useUi.getState().setPublish(publish);
    const side = linkedSide(params);
    if (side) setSideTab(side);
    const thread = params.get("thread");  // "open this run's timeline", e.g. from an experiment's results
    if (thread) {
      useRun.getState().setThread(thread);
      useUi.getState().setDock("timeline");
    } else reattach(id); // a run left going on, or waiting, by a reload
    return () => { current = false; };
  }, [id]);
/* oxlint-enable react-hooks/exhaustive-deps */

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (isTyping(e.target)) return;
      const mod = e.metaKey || e.ctrlKey;
      if (mod && e.key.toLowerCase() === "k") {
        e.preventDefault();
        useUi.getState().openPalette();
        return;
      }
      if (mod && e.key.toLowerCase() === "z") {
        e.preventDefault();
        if (e.shiftKey) useEditor.getState().redo();
        else useEditor.getState().undo();
      }
      if (e.ctrlKey && !e.shiftKey && e.key.toLowerCase() === "y") { // Windows' redo
        e.preventDefault();
        useEditor.getState().redo();
      }
      if (mod && e.key.toLowerCase() === "g") {
        e.preventDefault();
        void useEditor.getState().group?.();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  if (error) return <div className="page"><p className="error-text">Could not load workflow: {error}</p><Link to="/">Back</Link></div>;
  if (nodeTypes.isError) return <div className="page"><QueryStatus q={nodeTypes} what="the block catalogue" /><Link to="/">Back</Link></div>;
  if (!wf || !nodeTypes.data) return <div className="page muted" role="status">Loading workflow…</div>;

  return (
    <div className="editor">
      <header ref={setBar} className="topbar">
        <Link to="/" className="brand">AgentCanvas</Link>
        <span className="crumb" title={wf.name}>/ {wf.name}</span>
        {canBuild
          ? <SaveState saving={saving} unsaved={unsaved} retrying={retrying} />
          : <span className="save-state" data-testid="view-only" title={`your role is ${role}`}>View only</span>}
        <FrameworkBadges />
        <PresenceBar />
        <span className="spacer" />
        {level < IN_MORE.mode && <div className="toolbar-group" role="group" aria-label="Editor mode">
          <button type="button" className={simple ? "active" : ""} aria-pressed={simple} data-testid="simple-toggle"
            onClick={() => useUi.getState().setSimple(true)}
            title="Only the blocks and panels a first workflow needs">Simple</button>
          <button type="button" className={simple ? "" : "active"} aria-pressed={!simple} data-testid="full-toggle"
            onClick={() => useUi.getState().setSimple(false)} title="Every block, panel and tool">Full</button>
        </div>}
        {level < IN_MORE.evaluate && <Link to={`/workflows/${wf.id}/evaluation`} className="inbox-link" data-testid="evaluation-link"
          title="Datasets, evaluators and experiments: check this workflow's answers before you publish">Evaluate</Link>}
        {level < IN_MORE.inbox && <Link to="/inbox" className="inbox-link" data-testid="inbox-link">
          Inbox{pendingDecisions > 0 && <span className="badge warn">{pendingDecisions}</span>}
        </Link>}
        {level < IN_MORE.tools && <div className="toolbar-group" role="group" aria-label="Canvas tools">
          <button type="button" onClick={() => useUi.getState().openPalette()} title="Command palette (Ctrl/⌘+K)">⌘K</button>
          <button type="button" onClick={() => void useEditor.getState().tidy?.()} title="Auto-layout (ELK)">Tidy</button>
        </div>}
        <MoreMenu wfId={wf.id} blast={blast} simple={simple} level={level} pending={pendingDecisions} canBuild={canBuild} />
        {level < IN_MORE.history && <HistoryButtons canBuild={canBuild} />}
        <EditorActions onTab={setTab} />
      </header>
      <NewerVersionNotice />
      {notice && (
        <div className={`toast ${notice.kind}`} role="status">
          {notice.text}{notice.kind === "error" && <HelpText help={runErrorHelp(notice.text)} className="run-hint" />}
          {" "}<button type="button" className="link" onClick={() => useEditor.getState().setNotice(null)}>dismiss</button>
        </div>
      )}
      {/* the guided build's card stands under the palette: over the canvas or the dock it covered what its steps use */}
      <div className="editor-left">
        <Palette />
        <Tutor />
      </div>
      <main className="stage">
        <ReactFlowProvider>
          <Canvas />
        </ReactFlowProvider>
      </main>
      <aside className="side">
        <TabList prefix="side" label="Panels" value={tab} onChange={setTab}
          tabs={(["inspect", "copilot", "run", "tests", "versions", "code"] as Tab[]).filter((t) => !simple || SIMPLE_TABS.has(t))
            .map((t) => ({ id: t, label: SIDE_TABS[t] }))} />
        {offer && tab !== "inspect" && <OpenSettings id={offer.id} onOpen={() => { setOffer(null); setTab("inspect"); }} />}
        <TabPanel prefix="side" id={tab} className="tab-panel">
          <ErrorBoundary key={tab} label="This panel">
            {tab === "inspect" && <Inspector />}
            {tab === "copilot" && <CopilotPanel />}
            {tab === "run" && <RunPanel />}
            {tab === "tests" && <TestsPanel />}
            {tab === "versions" && <VersionsPanel />}
            {tab === "code" && <CodePanel />}
          </ErrorBoundary>
        </TabPanel>
      </aside>
      <footer className="dock">
        <TabList prefix="dock" label="Run details" className="tabs dock-tabs" value={dock} onChange={setDock}
          tabs={(["problems", "timeline", "explain", "runs"] as DockTab[]).filter((t) => !simple || SIMPLE_DOCK.has(t))
            .map((t) => ({ id: t, label: DOCK_TABS[t] }))} />
        <TabPanel prefix="dock" id={dock} className="tab-panel">
          <ErrorBoundary key={dock} label="This panel">
            {dock === "problems" && <ProblemsPanel />}
            {dock === "timeline" && <Timeline />}
            {dock === "explain" && <ExplainView />}
            {dock === "runs" && <RunHistory />}
          </ErrorBoundary>
        </TabPanel>
      </footer>
      <CommandPalette onRun={() => { setTab("run"); intoRunPanel(); }} onCopilot={() => setTab("copilot")} />
      <HelpDrawer />
      <PublishDrawer />
    </div>
  );
}
