/** "What went wrong / how to fix it" line under an error, with a link to the page where it is fixed when there is
 * one (Settings › Secrets for a missing key…). */
import { Link } from "react-router";
import type { Help } from "./diagnostics";

export function HelpText({ help, className = "diag-help" }: { help: Help | undefined; className?: string }) {
  if (!help) return null;
  return (
    <span className={className} data-testid="error-help">
      <b>What happened:</b> {help.what} <b>How to fix:</b> {help.fix}
      {help.link && <> <Link to={help.link.to} data-testid="error-help-link">{help.link.label}</Link></>}
    </span>
  );
}
