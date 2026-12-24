/** The frame around every page except the editor (which has its own bar and borrows `PersonMenu`): one top bar with
 * the project, the product's pages, Settings and the person's menu, so moving between pages never goes through Home. */
import { useMutation, useQuery } from "@tanstack/react-query";
import { Activity, AppWindow, BookOpen, Brain, Building2, ChevronDown, FlaskConical, FolderCode, Globe, Inbox, LayoutGrid, LifeBuoy, LogOut, Plus, Radio, Settings, Sparkles, Table2, User } from "lucide-react";
import { Suspense } from "react";
import { NavLink, Outlet, useLocation } from "react-router";
import { maturaMode, signInEnabled, signOut, switchOrganisation } from "../api/auth";
import { apiFetch } from "../api/client";
import { savePreference } from "../api/preferences";
import { PROJECT_ID, PROJECT_NAME, switchProject, useInbox, WORKSPACE_ID, WORKSPACES, chooseWorkspace } from "../api/queries";
import { useCan, useCanOrg, useMe, useRunOnly } from "../api/session";
import { useNewItems } from "../inbox/useNewItems";
import { type Locale, LOCALES, setLocale, useI18n, useT } from "../i18n";
import { ThemeSwitcher } from "../theme/ThemeSwitcher";
import { promptDialog } from "../ui/dialog";
import { Menu } from "../ui/Menu";
import { ErrorBoundary } from "../ui/QueryStatus";

const ICON = { size: 15, strokeWidth: 1.8, "aria-hidden": true } as const;

export function AppShell() {
  const t = useT();
  return (
    <>
      <TopBar />
      {/* a page that crashes keeps the bar above it, so another page is one click away */}
      <RouteBoundary label={t("shell.thisPage")}>
        <Suspense fallback={<div className="page muted" role="status">{t("common.loading")}</div>}><Outlet /></Suspense>
      </RouteBoundary>
    </>
  );
}

/** An error boundary that starts afresh on every page: one crash used to stay on screen after moving to another. */
export function RouteBoundary({ label, children }: { label: string; children: React.ReactNode }) {
  const { pathname } = useLocation();
  return <ErrorBoundary resetKey={pathname} label={label}>{children}</ErrorBoundary>;
}

const navLink = (to: string, label: string, icon: React.ReactNode, testId?: string, end = false) => (
  <NavLink to={to} end={end} data-testid={testId} title={label} className={({ isActive }) => `nav-link${isActive ? " active" : ""}`}>
    {icon}<span className="nav-label">{label}</span>
  </NavLink>
);

function TopBar() {
  return useRunOnly() ? <AppsBar /> : <FullBar />;
}

/** The bar of someone who only runs apps (the `user` role, HELP-6): Apps and their own menu, no project, nothing
 * they could not open. */
function AppsBar() {
  const t = useT();
  return (
    <header className="topbar app-bar">
      <NavLink to="/apps" className="brand" aria-label={t("shell.brandApps")}>{t("shell.brand")}</NavLink>
      <nav className="nav-links" aria-label={t("shell.pages")}>
        {navLink("/apps", t("nav.apps"), <AppWindow {...ICON} />, "apps-link")}
      </nav>
      <span className="spacer" />
      <PersonMenu />
    </header>
  );
}

function FullBar() {
  const t = useT();
  const canBuild = useCan("builder");
  const inbox = useInbox().data;
  const pending = inbox?.length ?? 0;
  useNewItems(inbox);
  const link = navLink;
  return (
    <header className="topbar app-bar">
      <NavLink to="/" className="brand" aria-label={t("shell.brandHome")}>{t("shell.brand")}</NavLink>
      <ProjectSwitcher />
      <nav className="nav-links" aria-label={t("shell.pages")}>
        {link("/", t("nav.workflows"), <LayoutGrid {...ICON} />, "workflows-link", true)}
        {link("/apps", t("nav.apps"), <AppWindow {...ICON} />, "apps-link")}
        {canBuild && link("/playground", t("nav.playground"), <Sparkles {...ICON} />, "playground-link")}
        {link("/live", t("nav.live"), <Globe {...ICON} />, "live-link")}
        {link("/runs", t("nav.runs"), <Activity {...ICON} />, "runs-link")}
        {link("/evaluation", t("nav.evaluation"), <FlaskConical {...ICON} />, "evaluation-nav-link")}
        <NavLink to="/inbox" data-testid="inbox-link" title={t("nav.inbox")} className={({ isActive }) => `nav-link${isActive ? " active" : ""}`}>
          <Inbox {...ICON} /><span className="nav-label">{t("nav.inbox")}</span>{pending > 0 && <span className="badge warn" aria-label={t("nav.inboxWaiting", { n: pending })}>{pending}</span>}
        </NavLink>
        {link("/knowledge", t("nav.knowledge"), <BookOpen {...ICON} />, "knowledge-link")}
        {link("/tables", t("nav.tables"), <Table2 {...ICON} />, "tables-link")}
        {link("/memory", t("nav.memory"), <Brain {...ICON} />, "memory-link")}
        {link("/workspace", t("nav.workspace"), <FolderCode {...ICON} />, "workspace-link")}
        {link("/events", t("nav.events"), <Radio {...ICON} />, "events-link")}
      </nav>
      <span className="spacer" />
      {link("/settings", t("nav.settings"), <Settings {...ICON} />, "settings-link")}
      <PersonMenu />
    </header>
  );
}

/** The project the app works in: switch to another, or (builders) make a new one. Switching reloads the app, since
 * every page reads the project chosen at start-up. */
function ProjectSwitcher() {
  const t = useT();
  const canBuild = useCanOrg("builder"); // making a project is the organisation's role, not the current project's
  const projects = useQuery({ queryKey: ["projects", WORKSPACE_ID], queryFn: () =>
    apiFetch<{ id: string; name: string }[]>(WORKSPACE_ID ? `/projects?workspace_id=${encodeURIComponent(WORKSPACE_ID)}` : "/projects") });
  const create = useMutation({
    mutationFn: (name: string) => apiFetch<{ id: string }>("/projects", { method: "POST", json: { name, workspace_id: WORKSPACE_ID } }),
    onSuccess: (p) => switchProject(p.id),
  });
  const pickWorkspace = useMutation({ mutationFn: (id: string | null) => chooseWorkspace(id), onSuccess: () => location.assign("/") });
  return (
    <Menu align="left" className="project-switcher" testId="project-switcher" title={t("shell.switchProject")}
      label={<><span className="crumb" data-testid="project-name">{PROJECT_NAME}</span><ChevronDown {...ICON} size={13} /></>}>
      {(close) => (
        <>
          <p className="menu-heading">{t("shell.projects")}</p>
          {projects.data?.map((p) => (
            <button key={p.id} type="button" role="menuitemradio" aria-checked={p.id === PROJECT_ID}
              className={p.id === PROJECT_ID ? "active" : ""} onClick={() => { close(); if (p.id !== PROJECT_ID) switchProject(p.id); }}>
              {p.name}
            </button>
          ))}
          {projects.isError && <p className="error-text small">{t("shell.projectsError", { error: (projects.error as Error).message })}</p>}
          {canBuild && (
            <button type="button" role="menuitem" data-testid="new-project" onClick={async () => {
              close();
              const name = (await promptDialog({ title: t("shell.newProject"), body: t("shell.newProjectBody"),
                confirm: t("common.create"), input: { label: t("common.name"), required: true } }))?.trim();
              if (name) create.mutate(name);
            }}><Plus {...ICON} /> {t("shell.newProjectMenu")}</button>
          )}
          {create.error && <p className="error-text small" role="alert">{(create.error as Error).message}</p>}
          {WORKSPACES.length > 0 && (
            <>
              <hr />
              <p className="menu-heading">{t("shell.workspace")}</p>
              <select aria-label={t("shell.workspaceLabel")} data-testid="workspace-switcher" value={WORKSPACE_ID ?? ""} disabled={pickWorkspace.isPending}
                onChange={(e) => pickWorkspace.mutate(e.target.value || null)}>
                <option value="">{t("shell.allWorkspaces")}</option>
                {WORKSPACES.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
              </select>
              {pickWorkspace.error && <p className="error-text small" role="alert">{(pickWorkspace.error as Error).message}</p>}
            </>
          )}
        </>
      )}
    </Menu>
  );
}

/** Who is signed in: their role, the organisation (and switching it in Matura mode), the theme, signing out. */
export function PersonMenu() {
  const t = useT();
  const locale = useI18n((s) => s.locale);
  const me = useMe((s) => s.me);
  const orgs = Object.keys(me.memberships);
  const initial = me.email ? me.email.slice(0, 1).toUpperCase() : <User {...ICON} />;
  return (
    <Menu testId="me" className="person-menu" title={me.email || t("shell.you")}
      label={<span className="avatar" aria-label={t("shell.avatar", { who: me.email || t("shell.you"), role: me.role })}>{initial}</span>}>
      {(close) => (
        <>
          <div className="menu-person">
            <b>{me.email || t("shell.localDeveloper")}</b>
            <span className="muted small" data-testid="me-role">{me.role}{me.org_names?.[me.org_id] ? ` · ${me.org_names[me.org_id]}` : ""}
              {me.project_role && me.project_role !== me.role && <>{t("shell.projectRole", { role: me.project_role })}</>}</span>
          </div>
          {maturaMode() && orgs.length > 1 && (
            <>
              <hr />
              <p className="menu-heading">{t("shell.organisation")}</p>
              <select aria-label={t("shell.organisationLabel")} data-testid="org-switcher" value={me.org_id}
                onChange={(e) => void switchOrganisation(e.target.value)}>
                {orgs.map((id) => <option key={id} value={id}>{me.org_names?.[id] ?? id}</option>)}
              </select>
            </>
          )}
          <hr />
          <p className="menu-heading">{t("shell.theme")}</p>
          <ThemeSwitcher />
          <p className="menu-heading">{t("shell.language")}</p>
          <select aria-label={t("shell.languageLabel")} data-testid="language-switcher" value={locale === "pseudo" ? "en" : locale}
            onChange={(e) => { void setLocale(e.target.value); savePreference({ locale: e.target.value as Locale }); }}>
            {LOCALES.map((l) => <option key={l.id} value={l.id} lang={l.id}>{l.label}</option>)}
          </select>
          <hr />
          <NavLink to="/guide" role="menuitem" data-testid="guide-link" onClick={close}><LifeBuoy {...ICON} /> {t("shell.userGuide")}</NavLink>
          {/* the service's operators only (OPS-7b): every organisation on this server */}
          {me.operator && <NavLink to="/operator" role="menuitem" data-testid="operator-link" onClick={close}><Building2 {...ICON} /> {t("shell.operatorConsole")}</NavLink>}
          {signInEnabled() && (
            <>
              <hr />
              <button type="button" role="menuitem" onClick={() => void signOut()}><LogOut {...ICON} /> {t("shell.signOut")}</button>
            </>
          )}
        </>
      )}
    </Menu>
  );
}
