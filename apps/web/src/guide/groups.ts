/** The user guide's pages by what they are for, in reading order: the documentation site's own order (mkdocs.yml, which
 * groups.test.ts compares). A page not listed here comes last. */
import type { GuidePageRef } from "../api/generated";

export const GROUPS: { title: string; pages: string[] }[] = [
  { title: "Start here", pages: ["index", "run-locally", "beginner-guide", "getting-started", "templates", "switching", "concepts"] },
  { title: "Build and run", pages: ["models", "canvas", "frameworks", "copilot", "widgets", "actions", "run-and-debug", "workspace", "prompts", "knowledge", "memory", "evaluation"] },
  { title: "Ship", pages: ["publish", "apps", "channels", "agents-and-connectors", "export", "projects-as-code", "cli", "ci", "api", "clients", "cookbook", "events"] },
  { title: "Settings and administration", pages: ["settings", "accounts", "security", "ai-act", "licensing", "editions", "evaluate", "compare"] },
  { title: "Operate a server", pages: ["deploy", "operations", "reference-architectures", "sizing", "slo", "disaster-recovery", "operator", "server-settings", "releases", "support-policy"] },
  { title: "Questions", pages: ["faq"] },
];

/** The pages there are, in their groups; a group without a page is left out. */
export function grouped(pages: GuidePageRef[]): { title: string; pages: GuidePageRef[] }[] {
  const listed = new Set(GROUPS.flatMap((g) => g.pages));
  return [
    ...GROUPS.map((g) => ({ title: g.title, pages: g.pages.flatMap((p) => pages.filter((x) => x.page === p)) })),
    { title: "More", pages: pages.filter((p) => !listed.has(p.page)) },
  ].filter((g) => g.pages.length > 0);
}
