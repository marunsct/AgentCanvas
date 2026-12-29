/** "Can this model answer?" in one line: answering, no key (with where to add it), not reachable, or unknown, with
 * the server's reason on hover and beside it. Used on Home, in Settings › Models and on a model block. */
import { Link } from "react-router";
import type { ModelHealth } from "../api/generated";
import { msg, useT } from "../i18n";
import { Badge, type Tone } from "./Badge";

const SHOWN: Record<ModelHealth["status"], { tone: Tone; text: string }> = {
  ready: { tone: "ok", text: msg("modelStatus.ready") },
  no_key: { tone: "err", text: msg("modelStatus.noKey") },
  unreachable: { tone: "err", text: msg("modelStatus.unreachable") },
  unknown: { tone: "warn", text: msg("modelStatus.unknown") },
  not_set: { tone: "warn", text: msg("modelStatus.notSet") },
};

export function ModelStatus({ health, detail = true }: { health: ModelHealth | undefined; detail?: boolean }) {
  const t = useT();
  const shown = health && SHOWN[health.status];
  if (!health || !shown) return null;
  const { tone, text } = shown;
  const fix = health.status === "no_key" ? "/settings/secrets" : health.status === "not_set" || health.status === "unreachable" ? "/settings/models" : null;
  return (
    <span className="model-status" data-testid="model-status" data-status={health.status}>
      <Badge tone={tone} title={health.detail}>{t(text)}</Badge>
      {detail && health.status !== "ready" && <span className="muted small"> {health.detail}</span>}
      {fix && health.status !== "ready" && <> <Link className="small" to={fix}>{fix.endsWith("secrets") ? t("modelStatus.addKey") : t("modelStatus.openModels")}</Link></>}
    </span>
  );
}
