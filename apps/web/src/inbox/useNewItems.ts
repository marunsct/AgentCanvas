/** Says in the app that something new waits for this person (N5), on whatever page they are; the Inbox itself shows it. */
import { useEffect, useRef } from "react";
import { useLocation } from "react-router";
import type { InboxItem } from "../api/queries";
import { t } from "../i18n";
import { toast } from "../ui/dialog";

export function useNewItems(items: InboxItem[] | undefined): void {
  const { pathname } = useLocation();
  const seen = useRef<Set<string> | null>(null);
  useEffect(() => {
    if (!items) return;
    const before = seen.current;
    const mine = items.filter((i) => i.kind !== "timer" && i.may_decide === true);
    seen.current = new Set([...(before ?? []), ...items.map((i) => i.id)]);
    if (!before || pathname === "/inbox") return; // what waited when the app opened is the badge's to say
    const fresh = mine.filter((i) => !before.has(i.id));
    if (fresh.length) toast(t("notify.new", { n: fresh.length, workflow: fresh[0].workflow_name ?? "" }));
  }, [items, pathname]);
}
