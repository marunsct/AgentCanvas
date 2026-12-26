// @vitest-environment jsdom
import { cleanup, render } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, expect, it } from "vitest";
import { PageHeader } from "./PageHeader";

afterEach(cleanup);

it("names the tab after the page, and gives the name back when the page is left", () => {
  document.title = "AgentCanvas";
  render(<MemoryRouter><PageHeader title="Runs" /></MemoryRouter>);
  expect(document.title).toBe("Runs · AgentCanvas");
  cleanup();
  expect(document.title).toBe("AgentCanvas");
});
