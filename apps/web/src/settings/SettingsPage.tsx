/** Settings: one place for everything that is configured rather than built, by scope: this project, the organisation,
 * and the person. A section the person's role cannot change is shown read-only with a sentence saying so; a section
 * whose data their role cannot read is not listed: by their role in the project for its sections, in the organisation
 * for the organisation's. Old addresses (/setup, /members, /audit, /policies) lead here. */
import { lazy, Suspense, useState } from "react";
import { Navigate, NavLink, useParams } from "react-router";
import { PROJECT_NAME } from "../api/queries";
import { hasPermission, useAppsOnly, useCan, useCanOrg, useMe, type Role } from "../api/session";
import { CopilotSettings } from "../copilot/CopilotSettings";
import { useUi } from "../editor/ui";
import { msg, useT } from "../i18n";
import { LanguageSwitcher } from "../i18n/LanguageSwitcher";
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
import { ProjectFiles } from "./ProjectFiles";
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
  id: string; /** a message key */ label: string; group: "Project" | "Organisation" | "You"; read?: Role; perm?: string; render: () => React.ReactNode;
}

export const SECTIONS: Section[] = [
  { id: "general", group: "Project", label: msg("settings.nav.general"), render: () => <><ProjectSettings /><ProjectRunLimit /><ProjectFiles /></> },
  { id: "models", group: "Project", label: msg("settings.nav.models"), render: () => <><ModelSettings /><ModelDefaults /></> },
  { id: "copilot", group: "Project", label: msg("settings.nav.copilot"), render: () => <CopilotSettings /> },
  { id: "secrets", group: "Project", label: msg("settings.nav.secrets"), render: () => <SecretsSettings /> },
  { id: "variables", group: "Project", label: msg("settings.nav.variables"), render: () => <VariablesSettings /> },
  { id: "prompts", group: "Project", label: msg("settings.nav.prompts"), render: () => <PromptsSettings /> },
  { id: "action-connections", group: "Project", label: msg("settings.nav.action-connections"), render: () => <ActionConnections /> },
  { id: "sandbox", group: "Project", label: msg("settings.nav.sandbox"), render: () => <SandboxSettings /> },
  { id: "knowledge", group: "Project", label: msg("settings.nav.knowledge"), render: () => <KnowledgeSettings /> },
  { id: "observability", group: "Project", label: msg("settings.nav.observability"), render: () => <TraceExportSettings /> },
  { id: "project-members", group: "Project", label: msg("settings.nav.project-members"), render: () => <ProjectMembers /> },
  { id: "project-spending", group: "Project", label: msg("settings.nav.project-spending"), read: "admin", render: () => <ProjectSpending /> },
  { id: "organisation", group: "Organisation", label: msg("settings.nav.organisation"), render: () => <><OrgSettings /><OrgLimits /><OrgRunQueue /><StopRuns /><LegalHolds /><OrgData /></> },
  { id: "security", group: "Organisation", label: msg("settings.nav.security"), render: () => <OrgSecurity /> },
  { id: "safety", group: "Organisation", label: msg("settings.nav.safety"), render: () => <OrgSafety /> },
  { id: "members", group: "Organisation", label: msg("settings.nav.members"), render: () => <MembersPage /> },
  { id: "roles", group: "Organisation", label: msg("settings.nav.roles"), render: () => <OrgRoles /> },
  { id: "org-models", group: "Organisation", label: msg("settings.nav.org-models"), render: () => <OrgModels /> },
  { id: "policies", group: "Organisation", label: msg("settings.nav.policies"), render: () => <PoliciesPage /> },
  { id: "incidents", group: "Organisation", label: msg("settings.nav.incidents"), render: () => <OrgIncidents /> },
  { id: "connectors", group: "Organisation", label: msg("settings.nav.connectors"), render: () => <ConnectorsSettings /> },
  { id: "notifications", group: "Organisation", label: msg("settings.nav.notifications"), read: "admin", perm: "org.settings", render: () => <NotificationSettings /> },
  { id: "event-webhooks", group: "Organisation", label: msg("settings.nav.event-webhooks"), read: "admin", perm: "org.settings", render: () => <OrgWebhooks /> },
  { id: "spending", group: "Organisation", label: msg("settings.nav.spending"), read: "admin", perm: "spending.read", render: () => <><SpendingCaps /><SpendingSettings /></> },
  { id: "service-accounts", group: "Organisation", label: msg("settings.nav.service-accounts"), read: "admin", perm: "tokens.manage", render: () => <ServiceAccounts /> },
  { id: "audit", group: "Organisation", label: msg("settings.nav.audit"), read: "admin", perm: "audit.read", render: () => <AuditPage /> },
  { id: "server", group: "Organisation", label: msg("settings.nav.server"), read: "admin", render: () => <ServerSettings /> },
  { id: "appearance", group: "You", label: msg("settings.nav.appearance"), render: () => <Appearance /> },
  { id: "shortcuts", group: "You", label: msg("settings.nav.shortcuts"), render: () => <Shortcuts /> },
  { id: "your-notices", group: "You", label: msg("settings.nav.your-notices"), render: () => <YourNotices /> },
  { id: "connections", group: "You", label: msg("settings.nav.connections"), render: () => <ConnectionsSettings /> },
  { id: "sessions", group: "You", label: msg("settings.nav.sessions"), render: () => <Sessions /> },
  { id: "tokens", group: "You", label: msg("settings.nav.tokens"), render: () => <ApiTokens /> },
  { id: "your-data", group: "You", label: msg("settings.nav.your-data"), render: () => <MyData /> },
  { id: "about", group: "You", label: msg("settings.nav.about"), render: () => <About /> },
];

const GROUP: Record<Section["group"], string> = {
  Project: msg("settings.nav.project"), Organisation: msg("settings.nav.org"), You: msg("settings.nav.you"),
};

export function SettingsPage() {
  const t = useT();
  const { section } = useParams();
  // a project's sections follow the role in the project, the organisation's the role in the organisation (E-10)
  const projectAdmin = useCan("admin");
  const orgAdmin = useCanOrg("admin");
  const org = useMe((s) => s.me.org_names?.[s.me.org_id]);
  const me = useMe((s) => s.me);
  const appsOnly = useAppsOnly(); // the API refuses them everything but what is their own
  const visible = SECTIONS.filter((s) => (s.group === "You" || !appsOnly) && (s.read !== "admin" || (s.group === "Project" ? projectAdmin : orgAdmin)
    || (s.group !== "Project" && s.perm !== undefined && hasPermission(me, s.perm))));
  const current = visible.find((s) => s.id === section);
  const [find, setFind] = useState("");
  const [menu, setMenu] = useState(false); // on a phone the sections are behind a button
  if (!current) return <Navigate to={`/settings/${visible[0].id}`} replace />;
  const groups = { Project: PROJECT_NAME, Organisation: org ?? t("settings.nav.thisOrg"), You: t("settings.nav.onlyYou") } as const;
  const wanted = find.trim().toLowerCase();
  const listed = visible.filter((s) => `${t(s.label)} ${t(GROUP[s.group])}`.toLowerCase().includes(wanted));
  return (
    <div className="page settings-page">
      <PageHeader title={t("settings.nav.title")} />
      <div className="settings-layout">
        <button type="button" className="settings-menu" aria-expanded={menu} aria-controls="settings-rail" onClick={() => setMenu(!menu)}>
          <span>{t(GROUP[current.group])} › <b>{t(current.label)}</b></span><span aria-hidden="true">▾</span>
        </button>
        <nav id="settings-rail" className={`settings-rail${menu ? " open" : ""}`} aria-label={t("settings.nav.sections")}>
          <input type="search" value={find} aria-label={t("settings.nav.find")} placeholder={t("settings.nav.find")} onChange={(e) => setFind(e.target.value)} />
          {listed.length === 0 && <p className="muted small" role="status">{t("settings.nav.noMatch")}</p>}
          {(Object.keys(groups) as Section["group"][]).filter((g) => listed.some((s) => s.group === g)).map((g) => (
            <div key={g} className="rail-group" role="group" aria-labelledby={`rail-${g}`}>
              <p className="rail-heading" id={`rail-${g}`}>{t(GROUP[g])}<small>{groups[g]}</small></p>
              {listed.filter((s) => s.group === g).map((s) => (
                <NavLink key={s.id} to={`/settings/${s.id}`} data-testid={`settings-${s.id}`} onClick={() => setMenu(false)}
                  className={({ isActive }) => (isActive ? "active" : "")}>{t(s.label)}</NavLink>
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
  const t = useT();
  return (
    <section className="settings-card" aria-label="Appearance">
      <h2>Appearance</h2>
      <p className="muted small">Your colour theme. System follows your computer's light or dark setting.</p>
      <ThemeSwitcher />
      <h3>{t("shell.language")}</h3>
      <p className="muted small">{t("settings.appearance.language")}</p>
      <LanguageSwitcher testId="settings-language" />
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
  [`${MOD} Z`, "Undo, also a move or Tidy (a Copilot proposal you accepted is one step)"],
  [`${MOD} Shift Z`, "Redo (Ctrl Y too)"],
  [`${MOD} C / ${MOD} X / ${MOD} V`, "Copy, cut and paste the selected blocks, also into another workflow or tab"],
  [`${MOD} D`, "Duplicate the selected blocks"],
  [`${MOD} A`, "Select every block"],
  ["Shift or " + MOD + " click", "Add a block to the selection, or take it out"],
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
