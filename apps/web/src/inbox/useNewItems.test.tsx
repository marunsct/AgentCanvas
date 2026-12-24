// @vitest-environment jsdom
import { renderHook } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import type { InboxItem } from "../api/queries";
import { useNewItems } from "./useNewItems";

describe("useNewItems", () => {
  it("leaves the top bar up when the Inbox answers with something that is no list", () => {
    const wrong = { detail: "a proxy's own answer" } as unknown as InboxItem[];
    expect(() => renderHook(() => useNewItems(wrong), { wrapper: MemoryRouter })).not.toThrow();
  });
});
