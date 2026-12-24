/** Apps (HELP-6): the gallery of the apps shared with the signed-in person — forms and chats colleagues published for
 * them — by category, with a search. Everyone has it; for the run-only `user` role it is the whole app. */
import { useQuery } from "@tanstack/react-query";
import { AppWindow } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router";
import { apiFetch } from "../api/client";
import type { AppCard } from "../api/generated";
import { EmptyState } from "../ui/EmptyState";
import { PageHeader } from "../ui/PageHeader";
import { QueryStatus } from "../ui/QueryStatus";
import { AppIcon } from "./AppIcon";
import { categories } from "./shape";

export function AppsPage() {
  const apps = useQuery({ queryKey: ["apps"], queryFn: () => apiFetch<AppCard[]>("/apps") });
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState<string | null>(null);
  const all = useMemo(() => apps.data ?? [], [apps.data]);
  const cats = useMemo(() => categories(all), [all]);
  const words = search.trim().toLowerCase();
  const shown = all.filter((a) => (category === null || a.category.trim() === category)
    && (!words || `${a.title} ${a.description} ${a.category}`.toLowerCase().includes(words)));
  return (
    <div className="page" data-testid="apps-page">
      <PageHeader title="Apps" description="Forms and assistants your colleagues made for you: fill one in and get the result." />
      <QueryStatus q={apps} what="your apps" empty={
        <EmptyState icon={AppWindow} title="No apps shared with you yet" testId="apps-empty">
          When someone publishes a workflow as an app for your organisation or your project, it appears here.
        </EmptyState>
      } />
      {all.length > 0 && (
        <>
          <div className="gallery-tools">
            {all.length > 6 && (
              <input type="search" className="gallery-search" placeholder="Search apps" aria-label="search apps"
                value={search} onChange={(e) => setSearch(e.target.value)} />
            )}
            {cats.length > 1 && (
              <div className="gallery-chips" role="group" aria-label="categories">
                <button type="button" className="gallery-chip" aria-pressed={category === null} onClick={() => setCategory(null)}>All</button>
                {cats.map((c) => (
                  <button key={c || "other"} type="button" className="gallery-chip" aria-pressed={category === c}
                    onClick={() => setCategory(c)}>{c || "Other"}</button>
                ))}
              </div>
            )}
          </div>
          {shown.length === 0 && <p className="muted">No app matches.</p>}
          <ul className="cards gallery-cards">
            {shown.map((a) => (
              <li key={a.id}>
                <Link to={`/apps/${encodeURIComponent(a.id)}`} className="card" data-testid={`app-card-${a.id}`}>
                  <span className="row gap"><AppIcon name={a.icon} /><b>{a.title}</b></span>
                  {a.description && <span className="muted">{a.description}</span>}
                  <small>{a.mode === "chat" ? "Chat" : "Form"}{a.category ? ` · ${a.category}` : ""}{a.environment !== "prod" ? ` · ${a.environment}` : ""}</small>
                </Link>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}
