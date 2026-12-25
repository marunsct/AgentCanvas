// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { ErrorWithHelp } from "./RunError";

afterEach(cleanup);

describe("an error of a run or a model call", () => {
  it("is said in words, not as the browser's TypeError", () => {
    render(<ErrorWithHelp error={new TypeError("Failed to fetch")} />);
    expect(screen.getByRole("alert").textContent).toBe("the API cannot be reached — is the server running?");
  });

  it("says what a known failure means and how to fix it", () => {
    render(<ErrorWithHelp error={new Error("AnthropicConnectionError: Connection error.")} />);
    expect(screen.getByTestId("error-help").textContent).toMatch(/What happened:.*How to fix:/);
  });
});
