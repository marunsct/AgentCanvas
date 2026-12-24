/** A value people copy into another app (an address, a link): shown in full, with a Copy button that says whether it
 * worked. */
import { useState } from "react";
import { useT } from "../i18n";

export function CopyText({ text, label, testId }: { text: string; label: string; testId?: string }) {
  const t = useT();
  const [note, setNote] = useState<string | null>(null);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setNote(t("common.copied"));
    } catch {
      setNote(t("common.copyFailed"));
    }
  };
  return (
    <span className="row gap wrap copy-text">
      <code data-testid={testId}>{text}</code>
      <button type="button" className="small" aria-label={t("common.copyWhat", { what: label })} onClick={() => void copy()}>{t("common.copy")}</button>
      {note && <span className="small muted" role="status">{note}</span>}
    </span>
  );
}
