// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it } from "vitest";
import type { ModelHealth } from "../api/generated";
import { setLocale } from "../i18n";
import { ModelStatus } from "./ModelStatus";

afterEach(cleanup);

describe("ModelStatus", () => {
  it("says a model has no key, why, and links to where the key goes", () => {
    render(<MemoryRouter><ModelStatus health={{ model: "anthropic:claude-haiku-5-5", status: "no_key", detail: "ANTHROPIC_API_KEY is not set", local: false }} /></MemoryRouter>);
    expect(screen.getByTestId("model-status").textContent).toContain("No key ANTHROPIC_API_KEY is not set");
    expect(screen.getByRole("link", { name: "Add the key" }).getAttribute("href")).toBe("/settings/secrets");
  });

  it("an answering model is one quiet badge", () => {
    render(<MemoryRouter><ModelStatus health={{ model: "ollama:qwen3", status: "ready", detail: "the server answers", local: true }} /></MemoryRouter>);
    expect(screen.getByTestId("model-status").textContent).toBe("Answering");
  });
});

it("says it in the reader's language: 'Answering' stood in the German home page", async () => {
  await setLocale("de");
  try {
    render(<MemoryRouter><ModelStatus health={{ model: "m", status: "ready", detail: "" } as ModelHealth} /></MemoryRouter>);
    expect(screen.getByTestId("model-status").textContent).toBe("Antwortet");
  } finally { await setLocale("en"); }
});
