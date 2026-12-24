/** Apps (HELP-6): the apps shared with the signed-in person (`/apps`), what one asks for, running it and reading their
 * own runs of it. Everything here needs only the `apps.use` permission, which the run-only `user` role has. */
import { API_BASE, apiDownload, authFetch, failed } from "../api/client";
import type { ResultItem } from "../api/generated";
import type { FileRef } from "../ir/files";
import { postStream } from "../run/sse";

/** What an app's run stream carries (the server keeps step names, state and error details to itself). */
export type AppEvent =
  | { type: "RUN_STARTED"; runId: string; threadId: string }
  | { type: "PROGRESS"; steps: number }
  | { type: "TEXT_MESSAGE_CONTENT"; delta: string }
  | {
    type: "RUN_FINISHED"; runId: string; threadId: string; status: string; result: ResultItem[]; answer: string;
    questions: AppQuestion[]; waiting: "approval" | "timer" | null; note: string | null;
  }
  | { type: "RUN_ERROR"; runId?: string; message: string };

export interface AppQuestion { id: string; question: string }

const path = (id: string) => `/apps/${encodeURIComponent(id)}`;

export function runApp(
  id: string, body: { input?: Record<string, unknown>; message?: string; thread_id?: string | null; files?: string[] },
  onEvent: (e: AppEvent) => void, signal?: AbortSignal,
): Promise<void> {
  const clean = { ...body, ...(body.thread_id ? {} : { thread_id: undefined }) };
  return postStream(`${path(id)}/runs/stream`, clean, onEvent as (e: unknown) => void, signal);
}

export function answerApp(
  id: string, threadId: string, question: AppQuestion, text: string, onEvent: (e: AppEvent) => void, signal?: AbortSignal,
): Promise<void> {
  return postStream(`${path(id)}/threads/${encodeURIComponent(threadId)}/resume`, { interrupt_id: question.id, text },
    onEvent as (e: unknown) => void, signal);
}

export async function uploadAppFile(id: string, file: File): Promise<FileRef> {
  const form = new FormData();
  form.append("file", file);
  const res = await authFetch(`${API_BASE}${path(id)}/files`, { method: "POST", body: form });
  if (!res.ok) throw await failed(res);
  return (await res.json()) as FileRef;
}

/** Download a file a run's result shows. */
export function downloadResultFile(id: string, runId: string, file: FileRef): Promise<void> {
  return apiDownload(`${path(id)}/runs/${encodeURIComponent(runId)}/files/${encodeURIComponent(file.id)}`, file.name);
}
