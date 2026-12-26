// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useSubmitOnce } from "./useSubmitOnce";

afterEach(cleanup);

function Form({ run }: { run: () => Promise<unknown> }) {
  return <form {...useSubmitOnce(run)}><button type="submit">Make</button></form>;
}

it("runs once for a double click, whether or not the server has answered in between", async () => {
  let answer = () => {};
  const run = vi.fn(() => new Promise<void>((ok) => { answer = ok; }));
  render(<Form run={run} />);
  const button = screen.getByRole("button");
  fireEvent.click(button, { detail: 1 });
  fireEvent.click(button); // Enter pressed meanwhile
  expect(run).toHaveBeenCalledTimes(1);
  await act(async () => answer());
  fireEvent.click(button, { detail: 2 }); // the first is done already: still the same double click
  expect(run).toHaveBeenCalledTimes(1);
  fireEvent.click(button, { detail: 1 });
  expect(run).toHaveBeenCalledTimes(2);
});

it("can be sent again after a refusal", async () => {
  const run = vi.fn(async () => { throw new Error("refused"); });
  render(<Form run={run} />);
  await act(async () => { fireEvent.click(screen.getByRole("button"), { detail: 1 }); });
  await act(async () => { fireEvent.click(screen.getByRole("button"), { detail: 1 }); });
  expect(run).toHaveBeenCalledTimes(2);
});
