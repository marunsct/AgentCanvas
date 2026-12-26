// @vitest-environment jsdom
import { act, cleanup, render } from "@testing-library/react";
import { createMemoryRouter, Outlet, RouterProvider } from "react-router";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { usePageTop } from "./usePageTop";

const Frame = () => { usePageTop(); return <Outlet />; };
const scrollTo = vi.fn();
beforeEach(() => { vi.stubGlobal("scrollTo", scrollTo.mockReset()); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("opens another page at its top, and leaves filters, sections and Back where they are", async () => {
  const router = createMemoryRouter([{ element: <Frame />, children: [{ path: "*", element: <p>page</p> }] }], { initialEntries: ["/"] });
  render(<RouterProvider router={router} />);
  expect(scrollTo).not.toHaveBeenCalled(); // a reload keeps its place
  await act(() => router.navigate("/settings/models"));
  expect(scrollTo).toHaveBeenCalledExactlyOnceWith(0, 0);
  await act(() => router.navigate("/settings/models?q=key"));
  await act(() => router.navigate("/guide/models#local-models"));
  expect(scrollTo).toHaveBeenCalledTimes(1);
  await act(() => router.navigate(-1));
  expect(scrollTo).toHaveBeenCalledTimes(1);
  await act(() => router.navigate("/runs", { replace: true })); // a redirect is another page too
  expect(scrollTo).toHaveBeenCalledTimes(2);
});
