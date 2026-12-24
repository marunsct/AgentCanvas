/** What a version saved before versions kept it goes on following (services/version_code.py, version_model.py): the
 *  workspace's code, the project's model, or both. One sentence and one badge, whichever it is; none: null. */
import { msg } from "../i18n";

export function unpinned(d: { runs_live_code?: boolean; follows_project_model?: boolean }): { text: string; badge: string } | null {
  if (d.runs_live_code && d.follows_project_model) return { text: msg("release.unpinned.bothText"), badge: msg("release.unpinned.bothBadge") };
  if (d.follows_project_model) return { text: msg("release.unpinned.modelText"), badge: msg("release.unpinned.modelBadge") };
  if (d.runs_live_code) return { text: msg("release.unpinned.text"), badge: msg("release.unpinned.badge") };
  return null;
}
