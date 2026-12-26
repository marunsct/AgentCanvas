/** Which error to show where several actions share one place (a table's Test and Delete, a form's Save). */
interface Action { submittedAt: number; error: unknown }

/** The action started last: an earlier failure is old news once something else was tried. */
export function latest<T extends Action>(...actions: T[]): T {
  return actions.reduce((a, b) => (b.submittedAt > a.submittedAt ? b : a));
}

/** The last action's error, if it failed. */
export function latestError(...actions: Action[]): Error | null {
  return latest(...actions).error as Error | null;
}
