import { useLayoutEffect } from "react";
import { useLocation, useNavigationType } from "react-router";

/** Another page opens at its top: the browser keeps the scroll position of the page before, so a link low on one page
 * led to the middle of the next. Back and Forward keep their place (the browser restores it), and so do a page's own
 * filters (only the query changes) and links to a section. */
export function usePageTop() {
  const { pathname, hash } = useLocation();
  const back = useNavigationType() === "POP";
  useLayoutEffect(() => {
    if (!back && !hash) window.scrollTo(0, 0);
  }, [pathname]); // eslint-disable-line react-hooks/exhaustive-deps -- only a change of page counts
}
