/** What is wrong with a block's settings, at the setting it is about: what the inspector marks in red. */
import { type ErrorSchema, ErrorSchemaBuilder, type RJSFSchema, type RJSFValidationError } from "@rjsf/utils";
import type { Diagnostic } from "../api/types";
import { validator } from "../ui/validator";

const FILL_IN = "Fill this in.";

/** A required setting with no value says so in plain words instead of naming its key. */
const plain = (errors: RJSFValidationError[]): RJSFValidationError[] =>
  errors.map((e) => (e.name === "required" || (e.name === "minLength" && / \(0 < /.test(e.message ?? "")) ? { ...e, message: FILL_IN } : e));

/** `config.cases[0].when` -> `["cases", 0, "when"]`. */
export function configPath(path: string | null | undefined): (string | number)[] | null {
  if (!path?.startsWith("config.")) return null;
  return [...path.slice("config.".length).matchAll(/[^.[\]]+/g)].map(([p], i) => (i > 0 && /^\d+$/.test(p) ? Number(p) : p));
}

/**
 * The errors of `config` by setting: its schema's, checked here so that they show at once, and the server's E004 for
 * what a schema cannot say (a pattern that does not compile, a model that is not plugged in), whose help says the
 * setting is marked in red.
 */
export function configErrors(schema: RJSFSchema, config: Record<string, unknown>, diagnostics: Diagnostic[] = []): ErrorSchema {
  const own = validator.validateFormData(config, schema, undefined, plain).errorSchema;
  const builder = new ErrorSchemaBuilder(own);
  for (const d of diagnostics) {
    const path = d.code === "E004" ? configPath(d.path) : null;
    if (!path?.length) continue;
    const at = path.reduce<ErrorSchema | undefined>((s, p) => (s as Record<string | number, ErrorSchema> | undefined)?.[p], own);
    const said = / needs “[^”]*”$/.test(d.message) ? FILL_IN : d.message.replace(/^'[^']*': /, "");
    if (!at?.__errors?.length) builder.addErrors(said, path);
  }
  return builder.ErrorSchema;
}
