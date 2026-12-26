import { describe, expect, it } from "vitest";
import { collect, readValue } from "./ExampleForm";

describe("collect", () => {
  it("keeps what is typed for a text field, and reads the others", () => {
    const channels = [{ name: "code", type: { type: "string" } }, { name: "n", type: { type: "integer" } },
      { name: "note", type: { anyOf: [{ type: "string" }, { type: "null" }] } }, { name: "any" }];
    expect(collect({ code: "1.50", n: "3", note: "true", any: "3", gone: "" }, channels)).toEqual({ code: "1.50", n: 3, note: "true", any: 3 });
  });
});

describe("readValue", () => {
  it("reads numbers, booleans, lists and objects as JSON and everything else as text", () => {
    expect(readValue("42")).toBe(42);
    expect(readValue("true")).toBe(true);
    expect(readValue('["a", 1]')).toEqual(["a", 1]);
    expect(readValue('{"a": 1}')).toEqual({ a: 1 });
    expect(readValue("Hello Ada")).toBe("Hello Ada");
    expect(readValue("{not json}")).toBe("{not json}");
    expect(readValue("007 is a spy")).toBe("007 is a spy");
  });
});
