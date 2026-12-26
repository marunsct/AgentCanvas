/** The user guide, in the app: the same pages the Copilot searches, so its answers can link to the section they came
 * from ("From: Guide › Models › Local models"). Links between pages stay in the app. */
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, NavLink, useLocation, useNavigate, useParams } from "react-router";
import { apiFetch } from "../api/client";
import type { GuideHit, GuidePage as Page, GuidePageRef } from "../api/generated";
import { Inline, Markdown, slug } from "../ui/Markdown";
import { usePageTitle } from "../ui/pageTitle";
import { QueryStatus } from "../ui/QueryStatus";
import { useDebounced } from "../ui/useDebounced";
import { grouped } from "./groups";

/** The documentation site: it also has the parts of the documentation that are not in the app. */
const SITE = "https://marunsct.github.io/AgentCanvas/";

/** `deploy.md#tls` -> `/guide/deploy#tls`; a page or picture of the documentation the app does not have
 * (`connectors/slack.md`, `../trust/index.md`) -> its address on the documentation site; anything else as it is. */
export function guideLink(href: string): string {
  const own = /^([a-z0-9-]+)\.md(#[\w-]+)?$/.exec(href);
  if (own) return `/guide/${own[1]}${own[2] ?? ""}`;
  if (!/^(\.\.\/)?[\w-]+(\/[\w.-]+)*\.(md|png|svg|gif|webp)(#[\w-]+)?$/.test(href)) return href;
  const url = new URL(href, `${SITE}user-guide/`);
  url.pathname = url.pathname.replace(/(^|\/)(index|README)\.md$/, "$1").replace(/\.md$/, "/");
  return url.href;
}

/** A search's hit: the page, at the section it was found in. */
export const hitLink = (h: GuideHit) => `/guide/${h.page}${h.section === h.title || h.section === h.page ? "" : `#${slug(h.section)}`}`;

export function GuidePage() {
  const { page = "index" } = useParams();
  const { hash } = useLocation();
  const navigate = useNavigate();
  const pages = useQuery({ queryKey: ["guide"], queryFn: () => apiFetch<GuidePageRef[]>("/guide"), staleTime: Infinity });
  const doc = useQuery({ queryKey: ["guide", page], queryFn: () => apiFetch<Page>(`/guide/${page}`), staleTime: Infinity });
  usePageTitle(doc.data?.title);
  const [typed, setTyped] = useState("");
  const [menu, setMenu] = useState(false); // in a narrow window the pages are behind a button, as in Settings
  useEffect(() => setMenu(false), [page, hash]);
  const q = useDebounced(typed.trim(), 250);
  const found = useQuery({
    queryKey: ["guide-search", q], enabled: q !== "", staleTime: Infinity,
    queryFn: () => apiFetch<GuideHit[]>(`/guide/search?q=${encodeURIComponent(q)}`),
  });
  useEffect(() => {  // a link to a section: scroll to it once the page is there
    if (!doc.data) return;
    if (hash) document.getElementById(decodeURIComponent(hash.slice(1)))?.scrollIntoView();
    else window.scrollTo(0, 0);
  }, [doc.data, hash]);
  const all = Array.isArray(pages.data) ? pages.data : [];
  return (
    <div className="page guide-page">
      <div className="settings-layout">
        <button type="button" className="settings-menu" aria-expanded={menu} aria-controls="guide-rail" onClick={() => setMenu(!menu)}>
          <span>Guide › <b>{doc.data?.title ?? "Pages"}</b></span><span aria-hidden="true">▾</span>
        </button>
        <nav id="guide-rail" className={`settings-rail${menu ? " open" : ""}`} aria-label="guide pages">
          <input type="search" placeholder="Search the guide" aria-label="search the guide" value={typed} maxLength={200}
            onChange={(e) => setTyped(e.target.value)} onKeyDown={(e) => { if (e.key === "Escape") setTyped(""); }} />
          {typed.trim() ? (
            <div className="rail-group" data-testid="guide-hits">
              {all.filter((p) => p.title.toLowerCase().includes(typed.trim().toLowerCase())).map((p) => (
                <Link key={p.page} to={`/guide/${p.page}`}>{p.title}</Link>
              ))}
              {(found.data ?? []).map((h) => (
                <Link key={`${h.page}#${h.section}`} to={hitLink(h)}><Inline text={h.section === h.page ? h.title : h.section} /><small className="muted">{h.title}</small></Link>
              ))}
              {found.data?.length === 0 && q === typed.trim() && !all.some((p) => p.title.toLowerCase().includes(q.toLowerCase()))
                && <p className="muted small">Nothing in the guide matches “{q}”.</p>}
              {found.error && <p className="error-text small" role="alert">{(found.error as Error).message}</p>}
            </div>
          ) : grouped(all).map((g) => (
            <div key={g.title} className="rail-group" role="group" aria-label={g.title}>
              <span className="rail-heading">{g.title}</span>
              {g.pages.map((p) => (
                <NavLink key={p.page} to={`/guide/${p.page}`} className={({ isActive }) => (isActive || (page === p.page) ? "active" : "")}>
                  {p.title}</NavLink>
              ))}
            </div>
          ))}
        </nav>
        <article className="settings-content guide-content" data-testid="guide"
          onClick={(e) => {  // links to other pages of the guide move within the app, without reloading it
            const a = (e.target as HTMLElement).closest("a");
            const href = a?.getAttribute("href");
            if (href?.startsWith("/guide/") && !e.metaKey && !e.ctrlKey) { e.preventDefault(); void navigate(href); }
          }}>
          <QueryStatus q={doc} what="this page of the guide" />
          {doc.data && <div className="settings-card"><Markdown page text={doc.data.markdown} link={guideLink} /></div>}
        </article>
      </div>
    </div>
  );
}
