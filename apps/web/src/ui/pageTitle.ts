/** The browser tab's title: the page shown, then the product's name; the name alone again once the page is left (an app's
 * name used to stay on every page opened after it). */
import { useEffect } from "react";

const PRODUCT = "AgentCanvas";

export function usePageTitle(title: string | undefined): void {
  useEffect(() => {
    if (!title) return;
    document.title = `${title} · ${PRODUCT}`;
    return () => { document.title = PRODUCT; };
  }, [title]);
}
