/** What the Run tab holds between two looks at it, per workflow while the browser tab is open: its mode, an edited JSON
 * input, the attached files, "continue thread", the chat message being typed and the run going on. Kept in the tab itself, all of it was
 * gone after a look at another side tab (the form's fields are kept in InputForm.tsx). */
import { create } from "zustand";
import type { FileRef } from "../ir/files";

export type RunMode = "form" | "json" | "chat";

export interface RunTabState {
  mode?: RunMode;
  json?: string | null; // null: the form's input, until the JSON is edited
  files?: Record<string, FileRef[]>;
  cont?: boolean;
  chat?: string;
  live?: string | null; // the conversation whose run goes on or waits here: followed again after a reload
}

const KEY = "agentcanvas.runTab";

function load(): Record<string, RunTabState> {
  try {
    const v: unknown = JSON.parse(sessionStorage.getItem(KEY) ?? "{}");
    return v && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, RunTabState>) : {};
  } catch {
    return {}; // storage blocked or garbled: start empty
  }
}

export const useRunTab = create<{ byWf: Record<string, RunTabState> }>(() => ({ byWf: load() }));

export function keepRunTab(wfId: string, change: RunTabState): void {
  useRunTab.setState(({ byWf }) => ({ byWf: { ...byWf, [wfId]: { ...byWf[wfId], ...change } } }));
  try { sessionStorage.setItem(KEY, JSON.stringify(useRunTab.getState().byWf)); } catch { /* blocked: in memory only */ }
}
