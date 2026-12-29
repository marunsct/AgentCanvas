// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

const apiFetch = vi.hoisted(() => vi.fn());
vi.mock("./client", () => ({ apiFetch }));
vi.mock("./auth", () => ({ portalUrl: () => null }));

const { loadMe, orgPortalUrl, useCan, useCanOrg, useMe } = await import("./session");
const { currentLocale, setLocale } = await import("../i18n");

afterEach(async () => { cleanup(); localStorage.clear(); await setLocale("en"); localStorage.clear(); });

const Who = () => <p>{[useCan("builder"), useCan("admin"), useCanOrg("builder"), useCanOrg("viewer")].join(" ")}</p>;

it("a component may do what the role in the project, or in the organisation, allows: that role and those below", () => {
  useMe.setState((s) => ({ me: { ...s.me, role: "viewer", project_role: "builder" } }));
  render(<Who />);
  expect(screen.getByText("true false false true")).toBeTruthy();
});

it("speaks the person's language, else the organisation's", async () => {
  const me = { id: "u1", email: "a@example.com", org_id: "o1", role: "viewer", memberships: {}, locale: "de" };
  apiFetch.mockResolvedValue(me);
  await loadMe();
  expect(currentLocale()).toBe("de");
  await setLocale("en");
  localStorage.setItem("agentcanvas.locale", "en"); // chosen in this browser
  await loadMe();
  expect(currentLocale()).toBe("en");
  expect(orgPortalUrl("members")).toBeNull(); // no portal known: no link to "null"
});
