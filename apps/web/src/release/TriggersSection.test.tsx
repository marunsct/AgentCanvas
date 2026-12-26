// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

let deployments: unknown[] = [];
let bound: string | null = null; // the deployment the schedule runs
let rule: unknown = { draft_triggers: "unless_rules", needs_environment: false, why: null, environments: [] };
vi.mock("../api/client", () => ({
  API_BASE: "/api/v1",
  apiFetch: vi.fn(async (path: string) =>
    path.endsWith("/triggers") ? [{ id: "tr1", kind: "cron", enabled: true, config: { schedule: "0 9 * * 1-5", timezone: "Europe/Berlin" },
      deployment_id: bound, environment: bound && "staging", last_error: "the trigger's deployment is unpublished", failures: 3,
      next_runs: ["2027-01-18T08:00:00Z", "2027-01-19T08:00:00Z", "2027-01-20T08:00:00Z"],
      last_fired: "2027-01-15T08:00:00Z", last_run_status: "error",
      warnings: ["'github' signs in as the person who started the run, but a trigger's runs have no person"] }]
      : path.endsWith("/trigger-rule") ? rule : path.endsWith("/deployments") ? deployments : []),
}));

const { TriggersSection } = await import("./TriggersSection");
const { zoneProblem } = await import("./ScheduleTrigger");
const { useEditor } = await import("../editor/store");
const { useInputDrafts } = await import("../run/InputForm");
const { normalize } = await import("../ir/model");

afterEach(cleanup);

describe("TriggersSection (C-10)", () => {
  it("says which time zone a schedule runs in, and sends the one chosen", async () => {
    render(<QueryClientProvider client={new QueryClient()}><TriggersSection wfId="wf_1" /></QueryClientProvider>);
    expect((await screen.findByTestId("trigger-cron")).textContent).toContain("0 9 * * 1-5 Europe/Berlin");
    const tz = screen.getByLabelText("cron time zone") as HTMLInputElement;
    expect(tz.value).toBe(Intl.DateTimeFormat().resolvedOptions().timeZone); // the person's own, not always UTC
    fireEvent.change(tz, { target: { value: "America/New_York" } });
    fireEvent.click(screen.getByRole("button", { name: "+ Schedule" }));
    const { apiFetch } = await import("../api/client");
    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/workflows/wf_1/triggers", expect.objectContaining({
      method: "POST", json: expect.objectContaining({ config: expect.objectContaining({ timezone: "America/New_York" }) }),
    })));
  });

  it("shows what would stop a trigger's runs from working (N-5)", async () => {
    render(<QueryClientProvider client={new QueryClient()}><TriggersSection wfId="wf_1" /></QueryClientProvider>);
    expect((await screen.findByRole("note")).textContent).toContain("'github' signs in as the person who started the run");
  });

  it("shows a schedule whose runs keep failing to start, and why", async () => {
    render(<QueryClientProvider client={new QueryClient()}><TriggersSection wfId="wf_1" /></QueryClientProvider>);
    expect((await screen.findByRole("status")).textContent).toContain(
      "The last 3 scheduled runs could not start: the trigger's deployment is unpublished",
    );
  });

  it("builds a schedule from plain choices and says what it means and when it runs", async () => {
    render(<QueryClientProvider client={new QueryClient()}><TriggersSection wfId="wf_1" /></QueryClientProvider>);
    const cron = screen.getByLabelText("cron schedule") as HTMLInputElement;
    const preview = screen.getByTestId("cron-preview");
    expect(cron.value).toBe("0 9 * * 1-5");
    expect(preview.textContent).toMatch(/^Every weekday \(Monday to Friday\) at 09:00, .+ time\. Next: .+ · .+ · .+\.$/);
    fireEvent.change(screen.getByLabelText("how often"), { target: { value: "weekly" } });
    fireEvent.change(screen.getByLabelText("day of the week"), { target: { value: "0" } });
    fireEvent.change(screen.getByLabelText("at time"), { target: { value: "18:30" } });
    expect(cron.value).toBe("30 18 * * 0");
    expect(preview.textContent).toContain("Every Sunday at 18:30");
    fireEvent.change(screen.getByLabelText("how often"), { target: { value: "minutes" } });
    fireEvent.change(screen.getByLabelText("every how many minutes"), { target: { value: "15" } });
    expect(cron.value).toBe("*/15 * * * *");
    fireEvent.change(cron, { target: { value: "0 9 1 * *" } }); // written by hand: the builder steps aside
    expect((screen.getByLabelText("how often") as HTMLSelectElement).value).toBe("custom");
    expect(preview.textContent).toContain("Custom schedule");
    fireEvent.change(cron, { target: { value: "0 9 * *" } });
    expect(preview.textContent).toContain("Not a schedule yet: a schedule has 5 fields");
  });

  it("shows a schedule's next runs, its last run and that it runs the draft", async () => {
    render(<QueryClientProvider client={new QueryClient()}><TriggersSection wfId="wf_1" /></QueryClientProvider>);
    const row = await screen.findByTestId("trigger-cron");
    expect(row.textContent).toContain("Every weekday (Monday to Friday) at 09:00");
    const times = screen.getByTestId("trigger-times").textContent!;
    expect(times).toMatch(/^Next: .+ · .+ · .+\. Last ran .+ · error$/);
    expect(times).toContain("09:00"); // shown in the schedule's own time zone (08:00 UTC is 09:00 in Berlin)
    expect(row.textContent).toContain("Runs the unpublished draft");
    expect(screen.getByTestId("trigger-draft-note").textContent).toContain("Nothing is published");
  });

  it("says nothing about the draft once a version is published", async () => {
    deployments = [{ id: "d1", environment: "prod", semver: "1.0.0", active: true }];
    render(<QueryClientProvider client={new QueryClient()}><TriggersSection wfId="wf_1" /></QueryClientProvider>);
    expect(await screen.findByText("run prod v1.0.0")).toBeTruthy();
    expect(screen.queryByTestId("trigger-draft-note")).toBeNull();
    deployments = [];
  });

  it("points a new trigger at prod, not at the first environment", async () => {
    deployments = [{ id: "d0", environment: "dev", semver: "1.1.0", active: true }, { id: "d1", environment: "prod", semver: "1.0.0", active: true }];
    render(<QueryClientProvider client={new QueryClient()}><TriggersSection wfId="wf_1" /></QueryClientProvider>);
    expect(await screen.findByText("run prod v1.0.0")).toBeTruthy();
    expect((screen.getByTestId("trigger-environment") as HTMLSelectElement).value).toBe("prod");
    deployments = [];
  });

  it("says that a trigger of an unpublished environment starts nothing", async () => {
    deployments = [{ id: "d2", environment: "staging", semver: "1.0.0", active: false }];
    bound = "d2";
    render(<QueryClientProvider client={new QueryClient()}><TriggersSection wfId="wf_1" /></QueryClientProvider>);
    expect((await screen.findByTestId("trigger-gone-tr1")).textContent).toContain("Starts nothing: staging is unpublished");
    expect(screen.queryByText(/Runs what/)).toBeNull();
    deployments = [];
    bound = null;
  });

  it("does not take a schedule that never runs", async () => {
    render(<QueryClientProvider client={new QueryClient()}><TriggersSection wfId="wf_1" /></QueryClientProvider>);
    const add = await screen.findByTestId("add-schedule") as HTMLButtonElement;
    fireEvent.change(screen.getByLabelText("cron schedule"), { target: { value: "0 0 31 2 *" } });
    expect(add.disabled).toBe(true);
    expect(screen.getByTestId("cron-preview").textContent).toBe("This schedule never runs: no date fits it.");
    fireEvent.change(screen.getByLabelText("cron schedule"), { target: { value: "0 0 29 2 *" } }); // some years have it
    expect(add.disabled).toBe(false);
  });

  it("waits for a schedule, a time zone and an input it can read before + Schedule (HELP-10)", async () => {
    expect(zoneProblem("Europe/Berlin")).toBeNull();
    expect(zoneProblem("")).toBeNull(); // empty: UTC
    expect(zoneProblem("Mars/Olympus")).toContain("is not a time zone");
    render(<QueryClientProvider client={new QueryClient()}><TriggersSection wfId="wf_1" /></QueryClientProvider>);
    const add = await screen.findByTestId("add-schedule") as HTMLButtonElement;
    expect(add.disabled).toBe(false);
    fireEvent.change(screen.getByLabelText("cron time zone"), { target: { value: "Mars/Olympus" } });
    expect(add.disabled).toBe(true);
    expect(screen.getByTestId("cron-preview").textContent).toContain("“Mars/Olympus” is not a time zone");
    fireEvent.change(screen.getByLabelText("cron time zone"), { target: { value: "UTC" } });
    fireEvent.change(screen.getByLabelText("cron schedule"), { target: { value: "99 * * * *" } });
    expect(add.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("cron schedule"), { target: { value: "0 8 * * *" } });
    fireEvent.change(screen.getByLabelText("cron input"), { target: { value: "{not json" } });
    expect(add.disabled).toBe(true);
    expect(screen.getByRole("alert").textContent).toContain("The input is not JSON");
  });

  it("asks for a schedule's input with the workflow's own form, filled with what the Run tab tried", async () => {
    useInputDrafts.setState({ byWf: { wf_1: { audience: "the board" } } });
    useEditor.setState({ wf: normalize({ id: "wf_1", name: "report", state: { channels: [
      { name: "audience", type: { type: "string" }, io: "in", description: "Who reads the report" }] } }) });
    render(<QueryClientProvider client={new QueryClient()}><TriggersSection wfId="wf_1" /></QueryClientProvider>);
    const box = await screen.findByLabelText(/^audience/) as HTMLTextAreaElement;
    expect(box.value).toBe("the board");
    expect(screen.getByText("Who reads the report")).toBeTruthy();
    fireEvent.change(box, { target: { value: "the team" } });
    fireEvent.click(screen.getByTestId("add-schedule"));
    const { apiFetch } = await import("../api/client");
    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/workflows/wf_1/triggers", expect.objectContaining({
      json: expect.objectContaining({ config: expect.objectContaining({ input: { audience: "the team" } }) }),
    })));
    expect(useInputDrafts.getState().byWf.wf_1.audience).toBe("the team"); // the Run tab sees it too
    useEditor.setState({ wf: null });
  });

  it("binds a trigger that runs the draft to an environment in one step (N1)", async () => {
    rule = { draft_triggers: "unless_rules", needs_environment: true, why: "prod has a release gate in this project",
      environments: [{ environment: "prod", deployment_id: "d1", semver: "1.0.0" }] };
    render(<QueryClientProvider client={new QueryClient()}><TriggersSection wfId="wf_1" /></QueryClientProvider>);
    const row = await screen.findByTestId("trigger-on-draft");
    await waitFor(() => expect(row.textContent).toContain("goes past your release rules (prod has a release gate in this project)"));
    fireEvent.click(screen.getByRole("button", { name: "Run prod v1.0.0 instead" }));
    const { apiFetch } = await import("../api/client");
    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/triggers/tr1", { method: "PATCH", json: { environment: "prod" } }));
  });

  it("makes a trigger on the environment chosen, when more than one serves the workflow (N1)", async () => {
    deployments = [{ id: "d1", environment: "prod", semver: "1.0.0", active: true }, { id: "d2", environment: "staging", semver: "1.1.0", active: true }];
    render(<QueryClientProvider client={new QueryClient()}><TriggersSection wfId="wf_1" /></QueryClientProvider>);
    fireEvent.change(await screen.findByTestId("trigger-environment"), { target: { value: "staging" } });
    fireEvent.click(screen.getByRole("button", { name: "+ Schedule" }));
    const { apiFetch } = await import("../api/client");
    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/workflows/wf_1/triggers", expect.objectContaining({
      json: expect.objectContaining({ deployment_id: "d2" }),
    })));
    deployments = [];
  });
});
