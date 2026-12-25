// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, expect, it, vi } from "vitest";
import { NextSteps } from "./NextSteps";

afterEach(cleanup);

it("leads from a first run to the steps that act, their connections, triggers, alerts and tables", () => {
  render(<MemoryRouter><NextSteps /></MemoryRouter>);
  const href = (id: string) => screen.getByTestId(id).getAttribute("href");
  expect(href("next-actions")).toBe("/guide/actions");
  expect(href("next-connections")).toBe("/settings/action-connections");
  expect(href("next-connectors")).toBe("/settings/connectors");
  expect(href("next-triggers")).toBe("/guide/publish#triggers");
  expect(href("next-notify")).toBe("/guide/publish#results-and-alerts");
  expect(href("next-tables")).toBe("/tables");
});

it("in the editor opens the Publish drawer's triggers and alerts", () => {
  const onPublish = vi.fn();
  render(<MemoryRouter><NextSteps onPublish={onPublish} /></MemoryRouter>);
  fireEvent.click(screen.getByTestId("next-notify"));
  fireEvent.click(screen.getByTestId("next-triggers"));
  expect(onPublish.mock.calls).toEqual([["notify"], ["triggers"]]);
});
