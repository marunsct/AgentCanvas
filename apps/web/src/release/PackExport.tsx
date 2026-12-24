/** Share as a pack (COMP-10): download this workflow with its code, dataset, evaluators, tests and schedules as one
 * .acpack file, or (admins) add it to the organisation's gallery. Importing one: app/PackGallery.tsx. */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiDownload, apiFetch } from "../api/client";
import type { GalleryEntry } from "../api/generated";
import { useCanOrg } from "../api/session";
import { toast } from "../ui/dialog";

/** The query of a pack download from what the form says (empty fields left out). Pure. */
export function packQuery(f: { version: string; author: string; licence: string }): string {
  const q = new URLSearchParams();
  if (f.version.trim()) q.set("version", f.version.trim());
  if (f.author.trim()) q.set("author", f.author.trim());
  if (f.licence.trim()) q.set("licence", f.licence.trim());
  const s = q.toString();
  return s ? `?${s}` : "";
}

export function PackExport({ wfId, name }: { wfId: string; name: string }) {
  const admin = useCanOrg("admin");
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ version: "1.0.0", author: "", licence: "" });
  const [error, setError] = useState<string | null>(null);
  const base = name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "") || "workflow";
  const download = () => {
    setError(null);
    apiDownload(`/workflows/${wfId}/pack${packQuery(form)}`, `${base}-${form.version || "1.0.0"}.acpack`)
      .catch((e: Error) => setError(e.message));
  };
  const share = useMutation({
    mutationFn: () => apiFetch<GalleryEntry>(`/org/gallery?workflow_id=${encodeURIComponent(wfId)}`, {
      method: "POST", json: { meta: { version: form.version || "1.0.0", author: form.author, licence: form.licence } },
    }),
    onSuccess: (item) => {
      void qc.invalidateQueries({ queryKey: ["gallery"] });
      toast(`${item.name} ${item.version} is in your organisation's gallery.`);
    },
  });
  const field = (key: keyof typeof form, label: string, placeholder: string) => (
    <label className="small">{label}{" "}
      <input value={form[key]} placeholder={placeholder} aria-label={`pack ${key}`}
        onChange={(e) => setForm({ ...form, [key]: e.target.value })} />
    </label>
  );
  return (
    <div className="small" data-testid="pack-export">
      <button type="button" className="link" onClick={() => setOpen(!open)} aria-expanded={open}
        title="One file with this workflow, the workspace code it uses, its dataset, evaluators, tests and schedules">
        ⬇ Share as a pack…</button>
      {open && (
        <div className="notes">
          <p className="muted">A pack carries the draft, the code it uses, its dataset, evaluators, saved tests and schedules. Secret values never go in it.</p>
          <div className="row gap">
            {field("version", "Version", "1.0.0")}
            {field("author", "Author", "you or your team")}
            {field("licence", "Licence", "e.g. MIT")}
          </div>
          <div className="row gap">
            <button type="button" onClick={download} data-testid="pack-download">Download the pack</button>
            {admin && (
              <button type="button" disabled={share.isPending} onClick={() => share.mutate()} data-testid="pack-share">
                Add to the organisation&apos;s gallery</button>
            )}
          </div>
          {(error || share.error) && <p className="error-text" role="alert">{error ?? (share.error as Error).message}</p>}
        </div>
      )}
    </div>
  );
}
