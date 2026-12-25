// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it } from "vitest";
import { HelpText } from "./HelpText";

afterEach(cleanup);

describe("HelpText", () => {
  it("links to the page where the problem is fixed when the help names one", () => {
    render(<MemoryRouter><HelpText help={{ what: "No key.", fix: "Add it.", link: { to: "/settings/secrets", label: "Open Secrets" } }} /></MemoryRouter>);
    expect(screen.getByTestId("error-help-link").getAttribute("href")).toBe("/settings/secrets");
    expect(screen.getByTestId("error-help").textContent).toContain("Add it. Open Secrets");
  });

  it("links with a plain link outside the app's pages, instead of failing to render", () => {
    render(<HelpText help={{ what: "No key.", fix: "Add it.", link: { to: "/settings/secrets", label: "Open Secrets" } }} />);
    expect(screen.getByTestId("error-help-link").getAttribute("href")).toBe("/settings/secrets");
  });

  it("shows no link when there is none", () => {
    render(<MemoryRouter><HelpText help={{ what: "Oops.", fix: "Retry." }} /></MemoryRouter>);
    expect(screen.queryByTestId("error-help-link")).toBeNull();
  });
});
