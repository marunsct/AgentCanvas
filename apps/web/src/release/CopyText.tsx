/** A value people copy into another app (an address, a link): shown in full, with a Copy button that says whether it
 * worked. */
import { useState } from "react";

export function CopyText({ text, label, testId }: { text: string; label: string; testId?: string }) {
  const [note, setNote] = useState<string | null>(null);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setNote("Copied.");
    } catch {
      setNote("Could not copy: select the text and copy it yourself.");
    }
  };
  return (
    <span className="row gap wrap copy-text">
      <code data-testid={testId}>{text}</code>
      <button type="button" className="small" aria-label={`copy ${label}`} onClick={() => void copy()}>Copy</button>
      {note && <span className="small muted" role="status">{note}</span>}
    </span>
  );
}
