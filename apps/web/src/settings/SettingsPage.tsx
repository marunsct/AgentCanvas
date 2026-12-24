/** Settings: one place for everything that is configured rather than built, by scope: this project, the organisation,
 * and the person. A section the person's role cannot change is shown read-only with a sentence saying so; a section
 * whose data their role cannot read is not listed: by their role in the project for its sections, in the organisation
 * for the organisation's. Old addresses (/setup, /members, /audit, /policies) lead here. */
import { lazy, Suspense } from "react";
import { Navigate, NavLink, useParams } from "react-router";
import { PROJECT_NAME } from "../api/queries";
import { hasPermission, useCan, useCanOrg, useMe, type Role } from "../api/session";
import { CopilotSettings } from "../copilot/CopilotSettings";
import { useUi } from "../editor/ui";
import { TraceExportSettings } from "../observability/TraceExportSettings";
import { ThemeSwitcher } from "../theme/ThemeSwitcher";
import { PageHeader } from "../ui/PageHeader";
import { About } from "./About";
import { ApiTokens } from "./ApiTokens";
import { ConnectionsSettings } from "./ConnectionsSettings";
import { ConnectorsSettings } from "./ConnectorsSettings";
import { ModelDefaults } from "./ModelDefaults";
import { NotificationSettings } from "./NotificationSettings";
import { OrgWebhooks } from "./OrgWebhooks";
import { OrgLimits } from "./OrgLimits";
import { OrgIncidents } from "./OrgIncidents";
import { OrgModels } from "./OrgModels";
import { OrgRoles } from "./OrgRoles";
import { OrgSecurity } from "./OrgSecurity";
import { OrgSafety } from "./OrgSafety";
import { OrgSettings } from "./OrgSettings";
import { LegalHolds, MyData, OrgData } from "./OrgData";
import { StopRuns } from "./StopRuns";
import { KnowledgeSettings } from "./KnowledgeSettings";
import { ProjectMembers } from "./ProjectMembers";
import { ProjectSettings } from "./ProjectSettings";
import { OrgRunQueue, ProjectRunLimit } from "./RunQueue";
import { ProjectSpending } from "./ProjectSpending";
import { SandboxSettings } from "./SandboxSettings";
import { SecretsSettings } from "./SecretsSettings";
import { YourNotices } from "./YourNotices";
import { VariablesSettings } from "./VariablesSettings";
import { PromptsSettings } from "./PromptsSettings";
import { ActionConnections } from "./ActionConnections";
import { ServerSettings } from "./ServerSettings";
import { ServiceAccounts } from "./ServiceAccounts";
import { Sessions } from "./Sessions";
import { SpendingCaps } from "./SpendingCaps";
import { SpendingSettings } from "./SpendingSettings";

const ModelSettings = lazy(() => import("../app/SetupPage").then((m) => ({ default: m.SetupPage })));
const MembersPage = lazy(() => import("../app/MembersPage").then((m) => ({ default: m.MembersPage })));
const PoliciesPage = lazy(() => import("../app/PoliciesPage").then((m) => ({ default: m.PoliciesPage })));
const AuditPage = lazy(() => import("../app/AuditPage").then((m) => ({ default: m.AuditPage })));

/** `read: "admin"`: listed for admins only, or for a role with the permission `perm` (a custom role, SEC-4). */
interface Section {
  id: string; group: "Project" | "Organisation" | "You"; label: string; read?: Role; perm?: string; render: () => React.ReactNode;
}

export const SECTIONS: Section[] = [
  { id: "general", group: "Project", label: "General", render: () => <><ProjectSettings /><ProjectRunLimit /></> },
  { id: "models", group: "Project", label: "Models", render: () => <><ModelSettings /><ModelDefaults /></> },
  { id: "copilot", group: "Project", label: "Copilot", render: () => <CopilotSettings /> },
  { id: "secrets", group: "Project", label: "Secrets", render: () => <SecretsSettings /> },
  { id: "variables", group: "Project", label: "Variables", render: () => <VariablesSettings /> },
  { id: "prompts", group: "Project", label: "Prompts", render: () => <PromptsSettings /> },
  { id: "action-connections", group: "Project", label: "Connections", render: () => <ActionConnections /> },
  { id: "sandbox", group: "Project", label: "Sandbox", render: () => <SandboxSettings /> },
  { id: "knowledge", group: "Project", label: "Knowledge", render: () => <KnowledgeSettings /> },
  { id: "observability", group: "Project", label: "Observability", render: () => <TraceExportSettings /> },
  { id: "project-members", group: "Project", label: "Members", render: () => <ProjectMembers /> },
  { id: "project-spending", group: "Project", label: "Spending", read: "admin", render: () => <ProjectSpending /> },
  { id: "organisation", group: "Organisation", label: "General", render: () => <><OrgSettings /><OrgLimits /><OrgRunQueue /><StopRuns /><LegalHolds /><OrgData /></> },
  { id: "security", group: "Organisation", label: "Security", render: () => <OrgSecurity /> },
  { id: "safety", group: "Organisation", label: "Safety", render: () => <OrgSafety /> },
  { id: "members", group: "Organisation", label: "Members", render: () => <MembersPage /> },
  { id: "roles", group: "Organisation", label: "Roles", render: () => <OrgRoles /> },
  { id: "org-models", group: "Organisation", label: "Models", render: () => <OrgModels /> },
  { id: "policies", group: "Organisation", label: "Policies", render: () => <PoliciesPage /> },
  { id: "incidents", group: "Organisation", label: "AI incidents", render: () => <OrgIncidents /> },
  { id: "connectors", group: "Organisation", label: "Connectors", render: () => <ConnectorsSettings /> },
  { id: "notifications", group: "Organisation", label: "Notifications", read: "admin", perm: "org.settings", render: () => <NotificationSettings /> },
  { id: "event-webhooks", group: "Organisation", label: "Event webhooks", read: "admin", perm: "org.settings", render: () => <OrgWebhooks /> },
  { id: "spending", group: "Organisation", label: "Spending", read: "admin", perm: "spending.read", render: () => <><SpendingCaps /><SpendingSettings /></> },
  { id: "service-accounts", group: "Organisation", label: "Service accounts", read: "admin", perm: "tokens.manage", render: () => <ServiceAccounts /> },
  { id: "audit", group: "Organisation", label: "Audit log", read: "admin", perm: "audit.read", render: () => <AuditPage /> },
  { id: "server", group: "Organisation", label: "Server", read: "admin", render: () => <ServerSettings /> },
  { id: "appearance", group: "You", label: "Appearance", render: () => <Appearance /> },
  { id: "shortcuts", group: "You", label: "Keyboard shortcuts", render: () => <Shortcuts /> },
  { id: "your-notices", group: "You", label: "My notices", render: () => <YourNotices /> },
  { id: "connections", group: "You", label: "Connections", render: () => <ConnectionsSettings /> },
  { id: "sessions", group: "You", label: "Sessions", render: () => <Sessions /> },
  { id: "tokens", group: "You", label: "API tokens", render: () => <ApiTokens /> },
  { id: "your-data", group: "You", label: "Your data", render: () => <MyData /> },
  { id: "about", group: "You", label: "About", render: () => <About /> },
];

export function SettingsPage() {
  const { section } = useParams();
  // a project's sections follow the role in the project, the organisation's the role in the organisation (E-10)
  const projectAdmin = useCan("admin");
  const orgAdmin = useCanOrg("admin");
  const org = useMe((s) => s.me.org_names?.[s.me.org_id]);
  const me = useMe((s) => s.me);
  const visible = SECTIONS.filter((s) => s.read !== "admin" || (s.group === "Project" ? projectAdmin : orgAdmin)
    || (s.group !== "Project" && s.perm !== undefined && hasPermission(me, s.perm)));
  const current = visible.find((s) => s.id === section);
  if (!current) return <Navigate to={`/settings/${visible[0].id}`} replace />;
  const groups = { Project: PROJECT_NAME, Organisation: org ?? "This organisation", You: "Only you" } as const;
  return (
    <div className="page settings-page">
      <PageHeader title="Settings" />
      <div className="settings-layout">
        <nav className="settings-rail" aria-label="Settings sections">
          {(Object.keys(groups) as Section["group"][]).map((g) => (
            <div key={g} className="rail-group">
              <p className="rail-heading">{g}<small>{groups[g]}</small></p>
              {visible.filter((s) => s.group === g).map((s) => (
                <NavLink key={s.id} to={`/settings/${s.id}`} data-testid={`settings-${s.id}`}
                  className={({ isActive }) => (isActive ? "active" : "")}>{s.label}</NavLink>
              ))}
            </div>
          ))}
        </nav>
        <div className="settings-content" data-testid={`settings-section-${current.id}`}>
          <Suspense fallback={<p className="muted" role="status">Loading…</p>}>{current.render()}</Suspense>
        </div>
      </div>
    </div>
  );
}

function EditorMode() {
  const simple = useUi((s) => s.simple);
  const setSimple = useUi((s) => s.setSimple);
  return (
    <div className="segmented" role="radiogroup" aria-label="Editor mode">
      {([[true, "Simple"], [false, "Full"]] as const).map(([on, label]) => (
        <button type="button" key={label} role="radio" aria-checked={simple === on} className={simple === on ? "active" : ""}
          onClick={() => setSimple(on)}>{label}</button>
      ))}
    </div>
  );
}

function Appearance() {
  return (
    <section className="settings-card" aria-label="Appearance">
      <h2>Appearance</h2>
      <p className="muted small">Your colour theme. System follows your computer's light or dark setting.</p>
      <ThemeSwitcher />
      <h3>Editor</h3>
      <p className="muted small">
        Simple shows only the blocks and panels a first workflow needs; Full shows everything. This is the mode the
        editor opens in, wherever you sign in; the Simple and Full buttons in the editor change it too.
      </p>
      <EditorMode />
    </section>
  );
}

const MOD = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform) ? "⌘" : "Ctrl";
const SHORTCUTS: [string, string][] = [
  ["?", "Show these shortcuts, from any page"],
  [`${MOD} K`, "Command palette: add a block, run, open the Copilot, or type a request for it"],
  [`${MOD} Z`, "Undo (a Copilot proposal you accepted is one step)"],
  [`${MOD} Shift Z`, "Redo"],
  [`${MOD} C / ${MOD} V`, "Copy and paste the selected blocks"],
  [`${MOD} G`, "Turn the selected steps into a subgraph"],
  ["Delete / Backspace", "Delete the selected blocks or wires"],
  ["Enter or Space", "Add the focused block from the palette; open a port's menu"],
  ["Tab / Shift Tab", "Move between the canvas, the palette and the panels"],
  ["Escape", "Close a menu, a dialog or the command palette"],
  ["Enter", "Send a message to the Copilot (Shift Enter for a new line)"],
];

function Shortcuts() {
  return (
    <section className="settings-card" aria-label="Keyboard shortcuts">
      <h2>Keyboard shortcuts</h2>
      <p className="muted small">In the workflow editor unless said otherwise. Shortcuts do nothing while you type in a field.</p>
      <table className="table">
        <tbody>{SHORTCUTS.map(([k, what]) => <tr key={k}><td style={{ width: "34%" }}><kbd>{k}</kbd></td><td>{what}</td></tr>)}</tbody>
      </table>
    </section>
  );
}
