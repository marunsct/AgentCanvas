import { useState } from "react";

/** `open` of a `<details>` that opens by itself while `active` (Slack is connected, say) and then stays as the reader
 *  leaves it: switching the thing off must not close the section over the message that says so. */
export function useStaysOpen(active: boolean): true | undefined {
  const [opened, setOpened] = useState(active);
  if (active && !opened) setOpened(true);
  return opened || undefined;
}
