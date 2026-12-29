import type { ReactNode } from "react";
import { Link, Outlet } from "react-router";
import { useAppsOnly } from "../api/session";
import { useT } from "../i18n";
import { usePageTitle } from "../ui/pageTitle";

/** The pages workflows are built and watched on. Someone who only runs apps and opens one by its address is told it is
 * not for their role: they got a page whose every request the API refused. */
export function ForBuilders({ children }: { children?: ReactNode }) {
  return useAppsOnly() ? <NotForYou /> : children ?? <Outlet />;
}

function NotForYou() {
  const t = useT();
  const title = t("shell.notForYou");
  usePageTitle(title);
  return (
    <div className="page" data-testid="not-for-you">
      <h2>{title}</h2>
      <p>{t("shell.notForYouWhy")}</p>
      <Link to="/apps">{t("shell.goToApps")}</Link>
    </div>
  );
}
