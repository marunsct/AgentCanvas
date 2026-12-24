/** Home: workflows of the current project; builders describe one for the Copilot to build, start the guided build,
 * preview and use a template, create an empty one or import one. A new project (fewer than 3 workflows) leads with
 * those; an established one leads with its list. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Link, useNavigate } from "react-router";
import { apiFetch } from "../api/client";
import { PROJECT_ID, PROJECT_NAME, useSetup, useTemplates, useWorkflows } from "../api/queries";
import { projectRole, useCan, useMe } from "../api/session";
import type { TemplateInfo } from "../api/types";
import { FileImport, FORMAT_LABELS, type ImportOut } from "../release/Import";
import { resumeTarget, startTour, TOUR_NAME } from "../tutor/Tutor";
import { QueryStatus } from "../ui/QueryStatus";
import { PageHeader } from "../ui/PageHeader";
import { kitNote } from "./gallery";
import { ModelGate, useModelReady } from "./ModelGate";
import { TabList, TabPanel } from "../editor/Tabs";
import { PackGallery } from "./PackGallery";
import { TemplateGallery } from "./TemplateGallery";
import { TemplatePreview } from "./TemplatePreview";
import { WorkflowList } from "./WorkflowList";
import { NextSteps } from "../guide/NextSteps";
import type { InvitationOut as Invitation, KitOut, ModelHealth, SettingsOut as CopilotSettingsOut } from "../api/generated";
import { toast } from "../ui/dialog";
import { useModelHealth } from "../api/queries"; // the setup banner's model status
import { ModelStatus } from "../ui/ModelStatus";
import { useRecipes, WizardCards } from "./wizards/WizardsPage";

/** A workflow's name from what someone asked the Copilot to build: the first line, cut at a word, at most 60 characters. */
export function nameFrom(description: string): string {
  const line = description.trim().split("\n")[0].trim().replace(/[.!?]+$/, "");
  if (line.length <= 60) return line || "Untitled workflow";
  const cut = line.slice(0, 60);
  return `${cut.slice(0, cut.lastIndexOf(" ") > 30 ? cut.lastIndexOf(" ") : 60).trim()}…`;
}

/** The Copilot's settings: whether it is on, and the model it would use ("Copilot settings" when it has its own). */
function useCopilotSettings() {
  return useQuery({
    queryKey: ["copilot-settings", PROJECT_ID],
    queryFn: () => apiFetch<CopilotSettingsOut>(`/projects/${PROJECT_ID}/copilot-settings`),
  });
}

export function HomePage() {
  const me = useMe((s) => s.me);
  const canBuild = useCan("builder");
  const workflows = useWorkflows();
  const templates = useTemplates();
  const { ready, model, health } = useModelReady();
  const copilot = useCopilotSettings();
  const copilotOn = copilot.data?.enabled !== false; // not known yet: shown (switched off, the box only led to "off")
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const [imported, setImported] = useState<ImportOut | null>(null);
  const [preview, setPreview] = useState<TemplateInfo | null>(null);
  const [picker, setPicker] = useState<"templates" | "gallery">("templates");
  const [tourGate, setTourGate] = useState(false);
  const onImported = (out: ImportOut) => {
    void qc.invalidateQueries({ queryKey: ["workflows"] });
    // a file AgentCanvas wrote comes back exactly: open it; otherwise show what was approximated first
    if (out.report.every((r) => r.startsWith("Restored exactly"))) navigate(`/workflows/${out.id}`);
    else setImported(out);
  };
  const create = useMutation({
    mutationFn: (body: { name: string; template?: string }) =>
      apiFetch<{ id: string; kit?: KitOut | null }>(`/projects/${PROJECT_ID}/workflows`, { method: "POST", json: body }),
    onSuccess: (wf) => {
      void qc.invalidateQueries({ queryKey: ["workflows"] });
      const note = kitNote(wf.kit);
      if (note) toast(note);
      navigate(`/workflows/${wf.id}`);
    },
  });

  const tour = useMutation({
    // the guided build under way, or the workflow an earlier one made: never another "My first workflow" per click
    mutationFn: async () => {
      const id = resumeTarget(workflows.data?.items ?? []);
      return id ? { id } : apiFetch<{ id: string }>(`/projects/${PROJECT_ID}/workflows`, { method: "POST", json: { name: TOUR_NAME } });
    },
    onSuccess: (wf) => {
      startTour(wf.id); // the editor gives the empty workflow the guided build's ready-to-run starter
      void qc.invalidateQueries({ queryKey: ["workflows"] });
      navigate(`/workflows/${wf.id}`);
    },
  });
  // the guided build runs a model in its first step: without one, ask to set it up first
  const startGuided = () => (ready === false ? setTourGate(true) : tour.mutate());
  const fresh = (workflows.data?.items.length ?? 0) < 3 && Boolean(workflows.data); // a new project: lead with ways to start

  const guided = canBuild && (
    <>
      {fresh && (
        <section className="guided">
          <h2>New here?</h2>
          <p className="muted">Run a ready-made AI workflow in the first step, then add data fields, a choice of paths and a human approval — four short steps.</p>
          <div className="row gap">
            <button type="button" className="primary" disabled={tour.isPending} onClick={startGuided}>Start the guided build</button>
            <Link to="/playground" className="button" data-testid="try-playground">Try a model in the playground</Link>
          </div>
        </section>
      )}
      {fresh && (
        <details className="guided next-work" data-testid="home-next-steps">
          <summary><b>After the first run: make it do real work</b></summary>
          <NextSteps />
        </details>
      )}
      {tourGate && <ModelGate what="The guided build" testId="tour-model-gate" health={health} onCancel={() => setTourGate(false)}
        onAnyway={() => { setTourGate(false); tour.mutate(); }} />}
      {tour.error && <p className="error-text">{(tour.error as Error).message}</p>}
    </>
  );
  const newWorkflow = canBuild && (
    <section id="new-workflow">
      <h2>New workflow</h2>
      <JobWizards fresh={fresh} />
      {!fresh && copilotOn && <BuildPrompt ready={ready} health={health} copilot={copilot.data} />}
      <form className="row gap" onSubmit={(e) => { e.preventDefault(); create.mutate({ name: name.trim() || "Untitled workflow" }); }}>
        <input placeholder="Workflow name" value={name} onChange={(e) => setName(e.target.value)} aria-label="workflow name" />
        <button type="submit" className={fresh ? "" : "primary"} disabled={create.isPending}>Create empty</button>
      </form>
      <h3>…or start from a template or a pack</h3>
      <TabList prefix="start" label="Start from" value={picker} onChange={setPicker} tabs={[
        { id: "templates", label: "Templates", testId: "picker-templates" },
        { id: "gallery", label: "Gallery", testId: "picker-gallery" },
      ]} />
      <TabPanel prefix="start" id={picker}>
        {picker === "templates" ? <>
          <QueryStatus q={templates} what="templates" />
          {templates.data && <TemplateGallery templates={templates.data} busy={create.isPending} onPick={setPreview} />}
        </> : <PackGallery projectId={PROJECT_ID} />}
      </TabPanel>
      {create.error && <p className="error-text">{(create.error as Error).message}</p>}
      <h3>…or bring one from OpenAI Agent Builder, Flowise, Langflow, n8n or another agent framework</h3>
      <FileImport projectId={PROJECT_ID} onDone={onImported} />
      {imported && (
        <div className="notes small" data-testid="import-notes">
          <p>Imported <b>{imported.name}</b>{imported.format ? ` from ${FORMAT_LABELS[imported.format] ?? imported.format}` : ""}.
            {imported.report.length ? " Check these before running it:" : " Everything carried over."}</p>
          <ul>{imported.report.map((r) => <li key={r}>{r}</li>)}</ul>
          <Link to={`/workflows/${imported.id}`} className="button primary">Open {imported.name}</Link>
        </div>
      )}
    </section>
  );

  return (
    <div className="page home">
      <PageHeader title="Workflows" description={`Everything built in ${PROJECT_NAME}.`}
        actions={canBuild ? <>
          <a className="button" href="#new-workflow">+ New workflow</a>
          <button type="button" data-testid="start-tour" disabled={tour.isPending} onClick={startGuided}
            title="Run a ready-made workflow, then build on it in four short steps">Guided build</button>
        </> : undefined} />
      <Invitations />
      {!canBuild && (
        <p className="muted" data-testid="read-only-note">You can view workflows and runs here; your role ({projectRole(me)}) cannot create or edit them.</p>
      )}
      {canBuild && <SetupBanner />}
      {canBuild && fresh && copilotOn && <BuildPrompt ready={ready} health={health} copilot={copilot.data} lead />}
      {guided}
      {fresh ? <>{newWorkflow}<h2 className="home-list-title">Your workflows</h2><WorkflowList /></> : <><WorkflowList />{newWorkflow}</>}
      {preview && (
        <TemplatePreview template={preview} defaultModel={model} ready={ready} health={health} busy={create.isPending}
          onClose={() => setPreview(null)}
          onUse={() => create.mutate({ name: name.trim() || preview.name, template: preview.id })} />
      )}
    </div>
  );
}

/** "Describe what you want to build": a new workflow opens in the editor with the Copilot in Build mode, and the
 * description sent as its first message. Without a model that answers it asks for one first; going ahead anyway is
 * offered only when the Copilot has a model to go ahead with (its own, or the project's that the check doubts): with
 * none it could only open an empty workflow and say "the Copilot needs a model". */
function BuildPrompt({ ready, health, copilot, lead = false }: {
  ready: boolean | undefined; health: ModelHealth | undefined; copilot: CopilotSettingsOut | undefined; lead?: boolean;
}) {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [text, setText] = useState("");
  const [gate, setGate] = useState(false);
  const build = useMutation({
    mutationFn: async (description: string) => {
      const wf = await apiFetch<{ id: string }>(`/projects/${PROJECT_ID}/workflows`, { method: "POST", json: { name: nameFrom(description) } });
      // the Copilot's store is the editor's (a chunk of its own): the editor opens its Copilot tab and sends this
      const { useCopilot } = await import("../copilot/copilot");
      useCopilot.getState().askFor(description, "build");
      return wf;
    },
    onSuccess: (wf) => {
      void qc.invalidateQueries({ queryKey: ["workflows"] });
      navigate(`/workflows/${wf.id}`);
    },
  });
  const go = () => { setGate(false); build.mutate(text.trim()); };
  const submit = (e?: FormEvent) => {
    e?.preventDefault();
    if (!text.trim() || build.isPending) return;
    if (ready === false) setGate(true);
    else go();
  };
  return (
    <form className={`build-prompt${lead ? " lead" : ""}`} onSubmit={submit} data-testid="build-prompt">
      {lead
        ? <h2><label htmlFor="build-prompt-text">What do you want to build?</label></h2>
        : <label htmlFor="build-prompt-text"><b>Describe it, and the Copilot builds it</b></label>}
      <textarea id="build-prompt-text" rows={lead ? 3 : 2} value={text} onChange={(e) => setText(e.target.value)}
        placeholder="e.g. Read support emails, sort them by topic, draft a reply and ask me before sending it"
        onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) submit(); }} />
      <div className="row gap">
        <button type="submit" className="primary" disabled={!text.trim() || build.isPending} data-testid="build-prompt-go">
          {build.isPending ? "Creating…" : "Build it with the Copilot"}</button>
        <span className="muted small">It proposes the blocks; you review each change before it is applied.</span>
      </div>
      {gate && (
        <ModelGate what="The Copilot" testId="build-model-gate" health={health} onCancel={() => setGate(false)}
          onAnyway={copilot?.resolved || health?.model ? go : undefined}>
          {!copilot?.resolved && !health?.model && (
            <p className="small muted" data-testid="build-model-gate-copilot">
              Or give the Copilot a model of its own in <Link to="/settings/copilot">Settings › Copilot</Link>.</p>
          )}
        </ModelGate>
      )}
      {build.error && <p className="error-text" role="alert">{(build.error as Error).message}</p>}
    </form>
  );
}

/** Until the project has a default model: a prompt to choose one (any provider, or a local model); then the model,
 * and whether it answers. */
function SetupBanner() {
  const setup = useSetup();
  const dm = setup.data?.default_model;
  const health = useModelHealth(null, Boolean(dm)); // a dead local server or a missing key shows here, not at a run
  if (!setup.data) return null;
  if (setup.data.done) {
    return dm ? (
      <p className="muted small" data-testid="default-model">
        New workflows use <code>{dm.model}</code> <ModelStatus health={health.data} />. <Link to="/settings/models">Change</Link>
      </p>
    ) : null;
  }
  return (
    <section className="guided" data-testid="setup-banner">
      <h2>Set up your model</h2>
      <p className="muted">Choose the AI model your workflows use: Claude, GPT, Gemini, Mistral, Groq, DeepSeek, Grok, or a local model with Ollama, LM Studio, vLLM or llama.cpp.</p>
      <Link to="/settings/models" className="button primary">Choose a model</Link>
    </section>
  );
}


/** Organisations that invited you while you belong to another one: joining is your choice (S11). */
function Invitations() {
  const invitations = useQuery({ queryKey: ["invitations"], queryFn: () => apiFetch<Invitation[]>("/me/invitations") });
  const answer = useMutation({
    mutationFn: ({ org, accept }: { org: string; accept: boolean }) =>
      apiFetch(`/me/invitations/${encodeURIComponent(org)}${accept ? "/accept" : ""}`, { method: accept ? "POST" : "DELETE" }),
    // accepting switches to the organisation just joined: start over in it
    onSuccess: (_, { accept }) => (accept ? location.assign("/") : void invitations.refetch()),
  });
  if (!invitations.data?.length) return null;
  return (
    <section className="guided" data-testid="invitations">
      {invitations.data.map((i) => (
        <p key={i.org_id} className="row gap">
          <span>You are invited to join <b>{i.org_name}</b> as {i.role}.</span>
          <button type="button" className="primary" onClick={() => answer.mutate({ org: i.org_id, accept: true })}>Join</button>
          <button type="button" onClick={() => answer.mutate({ org: i.org_id, accept: false })}>Decline</button>
        </p>
      ))}
      {answer.error && <p className="error-text">{(answer.error as Error).message}</p>}
    </section>
  );
}

/** The outcome wizards (HELP-8): a new project sees them as cards, the others a link. */
function JobWizards({ fresh }: { fresh: boolean }) {
  const recipes = useRecipes();
  if (!recipes.data?.length) return null;
  if (!fresh) return <p className="small" data-testid="home-wizards-link"><Link to="/wizards">Set up a job in a few questions</Link>: a support inbox, answers from your documents, a morning report, approvals, form submissions.</p>;
  return (
    <div data-testid="home-wizards">
      <h3>Set up a job in a few questions</h3>
      <WizardCards recipes={recipes.data} />
    </div>
  );
}
