/** A secret the server shows only when it is made (an API key, a webhook's secret address, a token): what it is for,
 * the value with a Copy button, and that this is the only time. What makes one is often far from here on the page, so
 * the box comes into view and takes the focus each time there is a new value (T4-3). */
import { useEffect, useRef, type ReactNode } from "react";
import { useT } from "../i18n";
import { CopyText } from "../release/CopyText";

export function ShownOnce({ value, label, children, testId, valueTestId, again = false, onDone, more }: {
  value: string;
  label: string; // what it is, for the Copy button and a screen reader
  children?: ReactNode; // what it is for, above the value
  testId?: string;
  valueTestId?: string;
  again?: boolean; // not a secret: the page shows it again later (a form's link)
  onDone?: () => void; // a button that puts it away
  more?: ReactNode; // below the value: how to use it
}) {
  const t = useT();
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    box.current?.focus({ preventScroll: true });
    box.current?.scrollIntoView?.({ block: "center" });
  }, [value]);
  return (
    <div ref={box} className="key-box small" role="group" tabIndex={-1} aria-label={label} data-testid={testId}>
      {children && <div>{children}</div>}
      <CopyText text={value} label={label} testId={valueTestId} />
      {!again && <p>{t("shownOnce.note")}</p>}
      {more}
      {onDone && <button type="button" className="small" onClick={onDone}>{t("notify.webhook.done")}</button>}
    </div>
  );
}
