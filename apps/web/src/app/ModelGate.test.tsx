// @vitest-environment jsdom
import { cleanup, render } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, expect, it, vi } from "vitest";
import { ModelGate } from "./ModelGate";

afterEach(() => { cleanup(); delete (Element.prototype as { scrollIntoView?: unknown }).scrollIntoView; });

it("goes away without crashing the page in a browser whose scrollIntoView answers with a promise", () => {
  const scroll = vi.fn(() => Promise.resolve());
  Element.prototype.scrollIntoView = scroll as never;
  const { unmount } = render(<MemoryRouter><ModelGate what="This template" /></MemoryRouter>);
  expect(scroll).toHaveBeenCalled();
  expect(() => unmount()).not.toThrow(); // "Use it anyway" showed "This page crashed"
});
