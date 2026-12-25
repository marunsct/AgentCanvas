/** An app's form (HELP-6): the shared input form (run/InputForm.tsx) over the app's input fields, the files it takes,
 * and its button. Used by an app's page, a form share link and the builder's preview in the Publish drawer. */
import { useMemo, useState } from "react";
import type { FormShape } from "../api/generated";
import type { FileRef } from "../ir/files";
import { useInputForm } from "../run/InputForm";
import { useT } from "../i18n";
import { FilePicker } from "../ui/FilePicker";
import { formWorkflow, primaryFields } from "./shape";

export function AppForm({ id, title, form, submitLabel, busy, disabled, onSubmit, upload, testId = "app-form" }: {
  id: string;
  title: string;
  form: FormShape;
  submitLabel?: string;
  busy?: boolean;
  /** the button is shown but does nothing (the builder's preview) */
  disabled?: boolean;
  onSubmit: (input: Record<string, unknown>, files: FileRef[]) => void;
  upload?: (file: File) => Promise<FileRef>;
  testId?: string;
}) {
  const t = useT();
  const wf = useMemo(() => formWorkflow({ id, title, form }), [id, title, form]);
  const primary = useMemo(() => primaryFields(form), [form]);
  const { input, problem, view } = useInputForm(wf, {
    json: false, id: testId, label: t("apps.inputLabel", { title }), primary,
    empty: <p className="muted small">{t("apps.nothingToFill")}</p>,
  });
  const [files, setFiles] = useState<FileRef[]>([]);
  const attach = form.attachments;
  return (
    <form className="app-form" data-testid={testId} onSubmit={(e) => {
      e.preventDefault();
      if (input && !busy && !disabled) onSubmit(input, files);
    }}>
      {view}
      {attach && upload && (
        <FilePicker label={attach.field} accept={attach.accept ?? undefined} multiple={attach.multiple ?? false}
          value={files} upload={upload} onChange={setFiles} disabled={busy || disabled} />
      )}
      {problem && <p className="error-text small" role="alert">{problem}</p>}
      <div className="row gap">
        <button type="submit" className="primary" disabled={busy || disabled || input === null} data-testid={`${testId}-submit`}>
          {busy ? t("apps.running") : submitLabel || t("apps.run")}
        </button>
      </div>
    </form>
  );
}
