import { describe, expect, it } from "vitest";
import type { FormShape, ResultItem } from "../api/generated";
import { inputFields } from "../run/inputForm";
import { asText, categories, fileRefs, formWorkflow, primaryFields, tableColumns } from "./shape";

const form: FormShape = {
  fields: [
    { name: "topic", type: { type: "string" }, io: "inout", primary: true },
    { name: "count", type: { type: "integer" }, io: "inout", primary: false, description: "how many" },
  ],
  sample: { topic: "Tea" },
  attachments: null,
};

describe("an app's form (HELP-6)", () => {
  it("reads as a workflow without steps, kept apart from the editor's drafts", () => {
    const wf = formWorkflow({ id: "dep_1", title: "Ideas", form });
    expect(wf.id).toBe("app:dep_1");
    expect(wf.nodes).toEqual([]);
    expect(inputFields(wf).map((f) => [f.name, f.kind])).toEqual([["topic", "string"], ["count", "integer"]]);
    expect(wf.metadata?.sample_input).toEqual({ topic: "Tea" });
    expect(primaryFields(form)).toEqual(["topic"]);
  });

  it("copies a result as text: a table as tab-separated rows", () => {
    const table: ResultItem = { field: "rows", label: "Rows", kind: "table", value: [{ a: 1, b: "x" }, { b: "y", c: true }] as never };
    expect(tableColumns(table.value as never)).toEqual(["a", "b", "c"]);
    expect(asText(table)).toBe("a\tb\tc\n1\tx\t\n\ty\ttrue");
    expect(asText({ field: "t", label: "T", kind: "text", value: "hi" as never })).toBe("hi");
    expect(asText({ field: "j", label: "J", kind: "json", value: { k: 1 } as never })).toBe('{\n  "k": 1\n}');
  });

  it("finds file references and the gallery's categories", () => {
    const ref = { kind: "file", id: "fil_1", name: "a.pdf", media_type: "application/pdf", size: 3 };
    expect(fileRefs(ref)).toEqual([ref]);
    expect(fileRefs([ref, { id: "x" }, "y"])).toEqual([ref]);
    expect(fileRefs("nope")).toEqual([]);
    expect(categories([{ category: "" }, { category: "HR" }, { category: " Sales " }, { category: "HR" }])).toEqual(["HR", "Sales", ""]);
  });
});
