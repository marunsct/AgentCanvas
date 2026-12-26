/** Before a template, the guided build or the Copilot makes a workflow: is there a model to run it, and does it
 * answer? Without a project default model (setup skipped, or never done) the templates keep their own Claude or GPT
 * models, which fail without a key; with one whose key is missing or whose server is down, every run fails too. So
 * ask to fix it first, and let people go ahead where going ahead can work (the server has keys of its own). */
import { useEffect, useRef } from "react";
import { Link } from "react-router";
import type { ModelHealth } from "../api/generated";
import { useModelHealth, useSetup } from "../api/queries";

/** A model that cannot answer now: no key for it, or its server does not answer. "Not checked" never blocks. */
export function dead(health: ModelHealth | undefined): boolean {
  return health?.status === "no_key" || health?.status === "unreachable";
}

/** True when the project has a default model that answers (or is not known not to), false when it has none or it
 * is known not to answer, undefined while that is not known yet. */
export function useModelReady(): { ready: boolean | undefined; model: string | null; health: ModelHealth | undefined } {
  const setup = useSetup();
  const model = setup.data?.default_model?.model ?? null;
  const health = useModelHealth(null, model !== null); // the project's model: one cached probe, shared with Home's banner
  if (!setup.data) return { ready: setup.isError ? true : undefined, model: null, health: undefined }; // unknown: never block
  return { ready: model !== null && !dead(health.data), model, health: health.data };
}

export function ModelGate({ what, onAnyway, anyway = "Continue anyway", testId = "model-gate", health, onCancel, children, stay = false }: {
  what: string;
  children?: React.ReactNode; // more to say, below the buttons
  onAnyway?: () => void; // omitted: going ahead cannot work, so it is not offered
  anyway?: string;
  testId?: string;
  health?: ModelHealth; // the project's model, when it has one that does not answer
  onCancel?: () => void;
  stay?: boolean; // it is part of what was just opened, not the answer to a click: do not scroll to it
}) {
  const broken = health && dead(health) ? health : undefined;
  // it answers a click made elsewhere on the page, and may open below what is on screen: bring it into view, or the
  // button looks dead
  const box = useRef<HTMLDivElement>(null);
  // (in braces: newer browsers answer it with a promise, which React then called as the effect's clean-up and crashed)
  useEffect(() => { if (!stay) box.current?.scrollIntoView?.({ block: "nearest" }); }, [stay]);
  const fix = broken?.status === "no_key" ? { to: "/settings/secrets", text: "Add the key" } : { to: "/settings/models", text: broken ? "Fix the model" : "Set up a model" };
  return (
    <div ref={box} className="model-gate" role="alert" data-testid={testId} data-reason={broken ? broken.status : "no_model"}>
      {broken
        ? <p><b>Your model does not answer.</b> {what} needs an AI model, and <code>{broken.model}</code> cannot answer now: {broken.detail}.</p>
        : <p><b>Set up a model first.</b> {what} needs an AI model, and this project has none yet: without one its runs fail.</p>}
      <div className="row gap">
        <Link to={fix.to} className="button primary" data-testid="model-gate-setup">{fix.text}</Link>
        {onAnyway && (
          <button type="button" onClick={onAnyway} data-testid="model-gate-anyway"
            title="The server may have keys of its own (environment variables) that the models use">{anyway}</button>
        )}
        {onCancel && <button type="button" className="cancel" onClick={onCancel} data-testid="model-gate-cancel">Cancel</button>}
      </div>
      {children}
    </div>
  );
}
