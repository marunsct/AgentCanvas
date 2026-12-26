import { expect, it } from "vitest";
import { latest, latestError } from "./latest";

const failed = (submittedAt: number, why: string) => ({ submittedAt, error: new Error(why) });

it("shows only what the last action said", () => {
  const save = failed(1, "taken");
  const remove = { submittedAt: 2, error: null };
  expect(latest(save, remove)).toBe(remove);
  expect(latestError(save, remove)).toBeNull(); // the deletion went through: the failed save is old news
  expect(latestError(failed(3, "in use"), save)?.message).toBe("in use");
  expect(latestError({ submittedAt: 0, error: null })).toBeNull(); // nothing tried yet
});
