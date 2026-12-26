/** Beside the Dry run box: a run from this panel is real. The panel is called "Test run" and other test runs (test
 * cases, the Copilot's) only show what they would send, so the steps that act are named before Run is pressed. Which
 * ones act is the server's answer (`blast-radius`: the blocks, their tools, apps and subgraphs), as on the canvas. */
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import type { BlastRadius } from "../api/generated";
import { useEditor } from "../editor/store";
import { useT } from "../i18n";
import type { WF } from "../ir/model";

const ACTS = ["external_write", "message_send"]; // what a dry run only records
const NAMED = 3;

export function LiveRunNote({ wf }: { wf: WF }) {
  const t = useT();
  const irHash = useEditor((s) => s.irHash);
  const pins = useEditor((s) => s.pins); // a pinned step is replayed: it sends nothing
  const blast = useQuery({
    queryKey: ["blast", wf.id, irHash],
    queryFn: () => apiFetch<BlastRadius>(`/workflows/${wf.id}/blast-radius`),
    placeholderData: (prev, q) => (q?.queryKey[1] === wf.id ? keepPreviousData(prev) : undefined), // while an edit is read
  });
  const acting = (Array.isArray(blast.data?.nodes) ? blast.data.nodes : [])
    .filter((n) => !(n.node_id in pins) && n.capabilities?.some((c) => ACTS.includes(c.effect)));
  if (acting.length === 0) return null;
  const names = acting.map((n) => `“${wf.nodes.find((x) => x.id === n.node_id)?.label || n.name}”`);
  const more = names.length - NAMED;
  const steps = more > 0 ? t("run.live.more", { steps: names.slice(0, NAMED).join(", "), count: more }) : names.join(", ");
  return <p className="warn-text small" role="note" data-testid="live-run">{t("run.live", { steps, count: names.length })}</p>;
}
