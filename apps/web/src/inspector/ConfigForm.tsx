/** Config form generated from a node type's JSON Schema (RJSF, M2-T7). Edits become merge-patch commands. */
import Form from "@rjsf/core";
import { getDefaultFormState, type RJSFSchema } from "@rjsf/utils";
import { BUTTON_TEMPLATES, withItemDefaults } from "../ui/rjsfTemplates";
import { validator } from "../ui/validator";
import { useMemo } from "react";
import type { Diagnostic, NodeManifest } from "../api/types";
import { routeEdgeChanges } from "../canvas/connect";
import { useEditor } from "../editor/store";
import type { IRNode, IRResource } from "../ir/model";
import { KeyValuesField } from "./ActionFields";
import { ConnectorActionsField, ConnectorArgsField } from "./ConnectorFields";
import { JsonSchemaField } from "./JsonSchemaField";
import { SecretRefField } from "./SecretRefField";
import { SubgraphField } from "./SubgraphField";
import { configErrors } from "./configErrors";
import { diffToMergePatch, uiSchemaFromFormats } from "./schema";
import { waitUi } from "./wait";
import { WIDGETS } from "./widgets";

const FIELDS = {
  json_schema: JsonSchemaField, subgraph: SubgraphField, secret_ref: SecretRefField,
  connector_actions: ConnectorActionsField, connector_args: ConnectorArgsField, key_values: KeyValuesField,
};
const NONE: Diagnostic[] = [];
const text = (v: unknown) => (typeof v === "string" ? v : undefined);

/** `readonly`: a viewer sees the settings but cannot change them (the form used to accept edits the server refused). */
export function ConfigForm({ element, manifest, isResource, readonly = false }: {
  element: IRNode | IRResource; manifest: NodeManifest; isResource: boolean; readonly?: boolean;
}) {
  const dispatch = useEditor((s) => s.dispatch);
  const schema = useMemo(() => withItemDefaults(manifest.config_schema as Record<string, unknown>), [manifest.config_schema]);
  const config = (element.config ?? {}) as Record<string, unknown>;
  const waiting = manifest.type === "core.wait" ? config.mode : undefined; // its way of waiting picks its settings
  const uiSchema = useMemo(() => ({
    ...uiSchemaFromFormats(schema), ...(manifest.type === "core.wait" ? waitUi({ mode: waiting }) : {}),
    "ui:submitButtonOptions": { norender: true },
  }), [schema, manifest.type, waiting]);
  // the config with the schema's defaults filled in, as the form shows it: the form reports it when it mounts, and
  // that used to save it (a save and an undo step for merely selecting the block)
  const filled = useMemo(
    () => getDefaultFormState(validator, schema as RJSFSchema, element.config ?? {}) as Record<string, unknown>,
    [schema, element.config]);
  // the server's findings are about the settings as they were saved: none while an edit is on its way
  const saved = useEditor((s) => (s.pending.length || s.inflight ? NONE : s.diagnostics));
  const errors = useMemo(
    () => configErrors(schema as RJSFSchema, element.config ?? {}, saved.filter((d) => d.node_id === element.id)),
    [schema, element.config, element.id, saved]);

  return (
    <Form
      schema={schema} uiSchema={uiSchema} formData={config} validator={validator} widgets={WIDGETS} fields={FIELDS}
      formContext={{
        timezone: text(config.timezone), connector: text(config.connector), identity: text(config.identity), action: text(config.action), connection: text(config.connection), nodeType: manifest.type,
        elementId: isResource ? undefined : element.id,
      }}
      templates={{ ButtonTemplates: BUTTON_TEMPLATES }}
      extraErrors={errors} showErrorList={false} noHtml5Validate idPrefix={`cfg_${element.id}`} readonly={readonly}
      onChange={(e) => {
        if (readonly) return;
        const next = (e.formData ?? {}) as Record<string, unknown>;
        if (!Object.keys(diffToMergePatch(filled, next)).length) return; // nothing the person changed
        const patch = diffToMergePatch(config, next);
        if (!Object.keys(patch).length) return;
        const cmd = isResource
          ? { op: "UpdateResource" as const, id: element.id, patch: { config: patch } }
          : { op: "UpdateNode" as const, id: element.id, patch: { config: patch } };
        // a router's arrows follow its renamed paths and go with its removed ones, in the same undo step
        const wf = useEditor.getState().wf;
        const edges = !isResource && manifest.dynamic_outputs === "routes" && wf ? routeEdgeChanges(wf, element as IRNode, next) : [];
        dispatch([cmd, ...edges], { debounceMs: 400 });
      }}
    />
  );
}
