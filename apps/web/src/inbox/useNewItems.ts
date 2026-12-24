/** Says in the app that something new waits for this person (N5), on whatever page they are; the Inbox itself shows it. */
import { useEffect, useRef } from "react";
import { useLocation } from "react-router";
import type { InboxItem } from "../api/queries";
import { t } from "../i18n";
import { toast } from "../ui/dialog";

type Waits = Pick<InboxItem, "id" | "kind" | "may_decide" | "workflow_name">;

/** `page`: where the items are listed, and so need no word of their own. */
export function useNewItems(items: Waits[] | undefined, page = "/inbox"): void {
  const { pathname } = useLocation();
  const seen = useRef<Set<string> | null>(null);
  useEffect(() => {
    if (!Array.isArray(items)) return; // not loaded, or a proxy's page instead of the list: the bar stays up
    const before = seen.current;
    const mine = items.filter((i) => i.kind !== "timer" && i.may_decide === true);
    seen.current = new Set([...(before ?? []), ...items.map((i) => i.id)]);
    if (!before || pathname === page) return; // what waited when the app opened is the badge's to say
    const fresh = mine.filter((i) => !before.has(i.id));
    if (fresh.length) toast(t("notify.new", { n: fresh.length, workflow: fresh[0].workflow_name ?? "" }));
  }, [items, page, pathname]);
}
