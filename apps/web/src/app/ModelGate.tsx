/** Before a template, the guided build or the Copilot makes a workflow: is there a model to run it? Without a
 * project default model (setup skipped, or never done) the templates keep their own Claude or GPT models, which fail
 * without a key — so ask to set one up first, and let people go ahead when the server has keys of its own. */
import { Link } from "react-router";
import { useSetup } from "../api/queries";

/** True when the project has a default model, false when it has none, undefined while that is not known yet. */
export function useModelReady(): { ready: boolean | undefined; model: string | null } {
  const setup = useSetup();
  if (!setup.data) return { ready: setup.isError ? true : undefined, model: null }; // unknown: never block
  const model = setup.data.default_model?.model ?? null;
  return { ready: model !== null, model };
}

export function ModelGate({ what, onAnyway, anyway = "Continue anyway", testId = "model-gate" }: {
  what: string; onAnyway: () => void; anyway?: string; testId?: string;
}) {
  return (
    <div className="model-gate" role="alert" data-testid={testId}>
      <p><b>Set up a model first.</b> {what} needs an AI model, and this project has none yet: without one its runs fail.</p>
      <div className="row gap">
        <Link to="/settings/models" className="button primary" data-testid="model-gate-setup">Set up a model</Link>
        <button type="button" onClick={onAnyway} data-testid="model-gate-anyway"
          title="The server may have keys of its own (environment variables) that the template's models use">{anyway}</button>
      </div>
    </div>
  );
}
