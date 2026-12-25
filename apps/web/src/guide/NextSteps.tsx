/** "Make it do real work": what comes after a first run, in the order people need it — steps that act, the
 * connections they use, starting a workflow from outside, hearing how its runs went, and the tables it fills. On
 * Home, in the beginner guide and at the end of the guided build. In the editor (`onPublish`) the trigger and alert
 * lines open the Publish drawer on their tab; elsewhere they lead to the user guide. */
import { Link } from "react-router";

type PublishTab = "triggers" | "notify";

export function NextSteps({ onPublish, compact = false }: { onPublish?: (tab: PublishTab) => void; compact?: boolean }) {
  const publish = (tab: PublishTab, text: string, guide: string) => onPublish
    ? <button type="button" className="link" onClick={() => onPublish(tab)} data-testid={`next-${tab}`}>{text}</button>
    : <Link to={guide} data-testid={`next-${tab}`}>{text}</Link>;
  return (
    <ul className={`next-steps${compact ? " small" : ""}`} data-testid="next-steps">
      <li>
        <b>Make it act.</b> Add a <i>Send email</i>, <i>Post message</i> (Slack, Teams), <i>Add row</i> or <i>HTTP
        request</i> step from the palette's <b>Actions</b>. ▶ Run sends for real; tick <b>Dry run</b> (or use a test case)
        to see only what it would send.{" "}
        <Link to="/guide/actions" data-testid="next-actions">How</Link>
      </li>
      <li>
        <b>Connect what it uses.</b> A mail server, a web API's sign-in, Slack or Teams in{" "}
        <Link to="/settings/action-connections" data-testid="next-connections">Mailboxes and webhooks</Link>; Gmail, Google Sheets,
        Drive, Jira, HubSpot, Slack or GitHub in <Link to="/settings/connectors" data-testid="next-connectors">Business connectors</Link>.
      </li>
      <li>
        <b>Start it from outside.</b> {publish("triggers", "A webhook or a schedule", "/guide/publish#triggers")}: any app
        can call it (GitHub, Stripe, a form tool…), or it runs every morning.
      </li>
      <li>
        <b>Hear how it went.</b> {publish("notify", "Results and failure alerts", "/guide/publish#results-and-alerts")} by
        e-mail, Slack, Teams or a webhook.
      </li>
      <li>
        <b>Keep what it collects.</b> The <i>Add row</i> step fills a table on the{" "}
        <Link to="/tables" data-testid="next-tables">Tables</Link> page (download it as CSV).
      </li>
    </ul>
  );
}
