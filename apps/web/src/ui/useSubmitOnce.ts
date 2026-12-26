import { type FormEvent, type MouseEvent, useRef } from "react";

/** The handlers of a form that makes something: `<form {...useSubmitOnce(() => create.mutateAsync())}>` runs once for a
 * double click. A disabled button is too late for it: the button is disabled on the next draw, and a quick server has
 * answered (and enabled it again) before the second click comes. So the second click of a double click submits
 * nothing, and nothing is submitted while the first still runs. The mutation shows its own error. */
export function useSubmitOnce(run: () => Promise<unknown>) {
  const busy = useRef(false);
  return {
    onClick: (e: MouseEvent) => {
      if (e.detail > 1 && (e.target as Element).closest("button[type=submit]")) e.preventDefault();
    },
    onSubmit: (e: FormEvent) => {
      e.preventDefault();
      if (busy.current) return;
      busy.current = true;
      void run().catch(() => {}).finally(() => { busy.current = false; });
    },
  };
}
