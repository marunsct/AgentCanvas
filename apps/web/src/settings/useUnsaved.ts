/** Text typed and not saved: leaving the page (a link, Back, closing the tab) asks first. Returns what to ask before
 * the page itself drops the text: true when it may go. Needs a data router (App.tsx). */
import { useCallback, useEffect } from "react";
import { type BlockerFunction, useBlocker } from "react-router";
import { confirmDialog } from "../ui/dialog";

export function useUnsaved(dirty: boolean, title: string): () => Promise<boolean> {
  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault(); };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);
  const leave = async () => !dirty || await confirmDialog({
    title, body: "The text is not saved yet.", confirm: "Discard it", cancel: "Keep editing", danger: true,
  });
  const blocker = useBlocker(useCallback<BlockerFunction>(
    ({ currentLocation, nextLocation }) => dirty && currentLocation.pathname !== nextLocation.pathname, [dirty],
  ));
  useEffect(() => {
    if (blocker.state !== "blocked") return;
    void leave().then((ok) => (ok ? blocker.proceed() : blocker.reset()));
    // oxlint-disable-next-line react-hooks/exhaustive-deps -- once per blocked navigation
  }, [blocker.state]);
  return leave;
}
