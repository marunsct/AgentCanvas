/** Node runtime policies (FR-NODE-07): retry, timeout, cache, error route, trace, bypass. */
import { useEditor } from "../editor/store";
import type { IRNode, NodePolicies } from "../ir/model";
import { NumberSetting } from "./SettingInput";

/** Retries, timeout and cache: what a block has of its own and what the workflow gives every block (`node_defaults`). */
export function PolicyFields({ p, update }: { p: NodePolicies; update: (patch: Record<string, unknown>) => void }) {
  return (
    <>
      <NumberSetting label="Retries (max attempts)" placeholder="off" value={p.retry?.max_attempts} rule={{ min: 1, max: 20, whole: true }}
        onNumber={(n) => update({ retry: n === null ? null : { max_attempts: n } })} />
      <NumberSetting label="Timeout (seconds)" placeholder="none" step="any" value={p.timeout?.run_timeout} rule={{ min: 0, above: true }}
        onNumber={(n) => update({ timeout: n === null ? null : { run_timeout: n } })} />
      <NumberSetting label="Cache TTL (seconds)" placeholder="no cache" value={p.cache?.ttl} rule={{ min: 1, whole: true }}
        onNumber={(n) => update({ cache: n === null ? null : { ttl: n } })} />
    </>
  );
}

export function PoliciesEditor({ node }: { node: IRNode }) {
  const wf = useEditor((s) => s.wf);
  const dispatch = useEditor((s) => s.dispatch);
  const p: NodePolicies = node.policies ?? {};
  const update = (patch: Record<string, unknown>) =>
    dispatch([{ op: "UpdateNode", id: node.id, patch: { policies: patch } }], { debounceMs: 400 });

  return (
    <fieldset className="policies">
      <legend>Runtime policies</legend>
      <PolicyFields p={p} update={update} />
      <label>
        On error, go to
        <select value={p.error_route ?? ""} onChange={(e) => update({ error_route: e.target.value || null })}>
          <option value="">— fail the run —</option>
          {wf?.nodes.filter((n) => n.id !== node.id).map((n) => <option key={n.id} value={n.id}>{n.label || n.name}</option>)}
        </select>
      </label>
      <label>
        Tracing
        <select value={p.trace ?? "full"} onChange={(e) => update({ trace: e.target.value })}>
          <option value="full">full inputs & outputs</option>
          <option value="summarize">summarize (shapes, no content)</option>
          <option value="omit_inputs">omit inputs</option>
          <option value="omit_outputs">omit outputs</option>
          <option value="omit">omit both</option>
        </select>
      </label>
      <label className="row">
        <input type="checkbox" checked={Boolean(node.disabled)}
          onChange={(e) => dispatch([{ op: "UpdateNode", id: node.id, patch: { disabled: e.target.checked } }])} />
        Bypass this node (passes state through)
      </label>
    </fieldset>
  );
}
