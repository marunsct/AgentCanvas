// @vitest-environment jsdom
import Form from "@rjsf/core";
import type { RJSFSchema } from "@rjsf/utils";
import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { BUTTON_TEMPLATES } from "./rjsfTemplates";
import { validator } from "./validator";

const FS = "node:fs"; // vitest gives a style sheet's import no text, and the app has no Node types
const styles = ((await import(/* @vite-ignore */ FS)) as { readFileSync: (p: string, e: string) => string }).readFileSync("src/styles.css", "utf8");

const RULES: RJSFSchema = {
  type: "object",
  properties: { rules: { type: "array", items: { type: "object", properties: { when: { type: "string" }, route: { type: "string" } } } } },
};
const form = (norender: boolean) => (
  <Form schema={RULES} validator={validator} formData={{ rules: [{ when: "a" }, { when: "b" }] }}
    templates={{ ButtonTemplates: BUTTON_TEMPLATES }} uiSchema={{ "ui:submitButtonOptions": { norender } }} />
);

afterEach(cleanup);

describe("RJSF forms", () => {
  it("show a list's items one below the other", () => {
    const style = document.createElement("style");
    style.textContent = styles;
    document.head.append(style);
    try {
      const { container } = render(form(true));
      const items = container.querySelectorAll(".rjsf-array-item");
      expect(items).toHaveLength(2); // the names RJSF gives them, which the styles rely on
      expect(getComputedStyle(items[0].parentElement!).display).toBe("block"); // RJSF calls it `row`: a flex row here
      expect(getComputedStyle(items[0]).flexWrap).toBe("wrap");
    } finally {
      style.remove();
    }
  });
});
