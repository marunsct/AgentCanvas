/** The pages of one workflow (its evaluation, its files): the page, or "not found" when there is no such workflow. */
import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { Link, useParams } from "react-router";
import { ApiError, apiFetch } from "../api/client";
import type { WorkflowOut } from "../api/generated";
import { useT } from "../i18n";
import { usePageTitle } from "../ui/pageTitle";

export function NotFound({ what }: { what?: string }) {
  const t = useT();
  const title = what ?? t("shell.notFound");
  usePageTitle(title);
  return <div className="page" data-testid="not-found"><h2>{title}</h2><Link to="/">{t("shell.goHome")}</Link></div>;
}

export function KnownWorkflow({ children }: { children: ReactNode }) {
  const t = useT();
  const { id = "" } = useParams();
  // the page's own query (same key): asked for once
  const wf = useQuery({ queryKey: ["workflow", id], queryFn: () => apiFetch<WorkflowOut>(`/workflows/${encodeURIComponent(id)}`) });
  if (wf.error instanceof ApiError && wf.error.status === 404) return <NotFound what={t("shell.noWorkflow")} />;
  return children; // shown while it is asked for, and with the page's own errors otherwise
}
