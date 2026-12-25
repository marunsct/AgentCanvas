import { describe, expect, it } from "vitest";
import { sourceLabel } from "./runs";

describe("the Runs page's From column", () => {
  it("names where a conversation came from: a trigger, a share link, an app, a channel", () => {
    expect(sourceLabel({ source: "trigger" })).toBe("Trigger");
    expect(sourceLabel({ source: "share", deployment_id: "d1" })).toBe("Share link");
    expect(sourceLabel({ source: "slack" })).toBe("Slack");
    expect(sourceLabel({ source: "api", deployment_id: "d1" })).toBe("API");
    expect(sourceLabel({ source: "editor" })).toBe("Editor");
  });

  it("falls back to API or Editor from an older server", () => {
    expect(sourceLabel({ deployment_id: "d1" })).toBe("API");
    expect(sourceLabel({ deployment_id: null })).toBe("Editor");
  });
});
