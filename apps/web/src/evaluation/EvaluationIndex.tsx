/** Evaluation, from the top bar: what it is for, and each workflow of the project with its datasets and experiments
 * and its red team one click away. Evaluation itself stays per workflow (/workflows/:id/evaluation): this page is
 * how people find it without opening a workflow first. */
import { FlaskConical } from "lucide-react";
import { Link } from "react-router";
import { PROJECT_NAME, useWorkflows } from "../api/queries";
import { EmptyState } from "../ui/EmptyState";
import { PageHeader } from "../ui/PageHeader";
import { QueryStatus } from "../ui/QueryStatus";

export function EvaluationIndex() {
  const workflows = useWorkflows();
  const items = workflows.data?.items ?? [];
  return (
    <div className="page evaluation-index">
      <PageHeader title="Evaluation" description={`Check the answers of ${PROJECT_NAME}'s workflows before and after you publish them.`} />
      <ul className="small muted evaluation-what">
        <li><b>Datasets and experiments</b>: inputs with the answers you expect, run against a version (or two, side by side) and scored.</li>
        <li><b>Release gates</b>: a version whose scores drop is not published.</li>
        <li><b>Red team</b>: attacks (prompt injection, jailbreaks, getting personal data out, going off topic) run against the workflow, each judged by a model.</li>
        <li><b>Production</b>: scores of live runs, annotation queues and fine-tuning data.</li>
      </ul>
      <p className="small muted">A failed run on the <Link to="/runs">Runs</Link> page can go into a dataset (Add to dataset), so it is checked from then on.</p>
      <QueryStatus q={workflows} what="the workflows" />
      {workflows.data && items.length === 0 && (
        <EmptyState icon={FlaskConical} title="No workflows yet" action={<Link to="/" className="button primary">Workflows</Link>}>
          Build a workflow first; then check its answers here.</EmptyState>
      )}
      {items.length > 0 && (
        <table className="table" data-testid="evaluation-index">
          <thead><tr><th>Workflow</th><th>Check it</th></tr></thead>
          <tbody>
            {items.map((w) => (
              <tr key={w.id}>
                <td><Link to={`/workflows/${w.id}`}>{w.name}</Link></td>
                <td className="row gap">
                  <Link to={`/workflows/${w.id}/evaluation`} data-testid={`evaluate-${w.id}`}>Datasets &amp; experiments</Link>
                  <Link to={`/workflows/${w.id}/evaluation?tab=experiments&red_team=1`} data-testid={`red-team-${w.id}`}>Red team</Link>
                  <Link to={`/workflows/${w.id}/evaluation?tab=gates`}>Release gates</Link>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
