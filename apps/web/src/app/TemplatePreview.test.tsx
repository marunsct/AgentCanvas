// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { TemplateInfo } from "../api/types";
import { TemplateGallery } from "./TemplateGallery";
import { needsLines, setupNote } from "./TemplatePreview";

afterEach(cleanup);

const NONE = { models: [], tools: [], connectors: [], knowledge: [], approvals: 0, secrets: [], actions: [], connections: [], apps: [], setup: [] };
const tpl = (id: string, needs: Partial<TemplateInfo["needs"]>): TemplateInfo => ({
  id, name: id, description: "", node_count: 1, block_count: 3, tags: [], kit: [], steps: [], needs: { ...NONE, ...needs },
} as unknown as TemplateInfo);

const REPORT = tpl("scheduled_metrics_report", {
  approvals: 1,
  actions: ["posts a message (after a person approves)"],
  connections: ["'Team channel': a Slack, Teams or webhook connection"],
  setup: ["its schedule is created switched off: turn it on under Publish › Triggers & schedules"],
});
const FEEDBACK = tpl("feedback_triage", { actions: ["adds a row to the table 'Feedback'"] });
const DIGEST = tpl("github_issues_to_slack", { actions: ["Slack: post a message"], apps: ["GitHub", "Slack"] });

describe("a template that does real work (HELP-9)", () => {
  it("the preview says what it does, what only previews, and what to set up, with links", () => {
    const lines = needsLines(REPORT, null);
    const by = Object.fromEntries(lines.map((l) => [l.label, l]));
    expect(by.Does.text).toBe("Posts a message (after a person approves) — dry runs and saved tests only show what it would do");
    expect(by["Set up first"]).toEqual({ label: "Set up first", text: "'Team channel': a Slack, Teams or webhook connection", to: "/settings/action-connections" });
    expect(by.Also.text).toContain("switched off");
    expect(needsLines(DIGEST, null).find((l) => l.label === "Business apps")?.to).toBe("/settings/connectors");
    expect(needsLines(tpl("chat", {}), null).map((l) => l.label)).not.toContain("Does");
  });

  it("the card says plainly which connection it needs, else what it does", () => {
    expect(setupNote(REPORT)).toBe("Needs Slack, Teams or webhook connection (Team channel)");
    expect(setupNote(DIGEST)).toBe("Needs GitHub and Slack connected");
    expect(setupNote(FEEDBACK)).toBe("Adds a row to the table 'Feedback'");
    expect(setupNote(tpl("chat", {}))).toBeNull();
  });

  it("shows the line on the gallery card", () => {
    render(<TemplateGallery templates={[REPORT, tpl("chat_assistant", {})]} onPick={() => undefined} />);
    expect(screen.getByTestId("template-setup-scheduled_metrics_report").textContent).toContain("Team channel");
    expect(screen.queryByTestId("template-setup-chat_assistant")).toBeNull();
  });
});
