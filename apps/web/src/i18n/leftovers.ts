/** For the pseudo-locale tests: the plain words a page shows that came from no message. */
const ATTRS = ["title", "aria-label", "placeholder", "alt"];

/** Words outside any message, once `data` (the fixture's own text) is taken out. */
export function leftovers(root: HTMLElement, data: string[]): string[] {
  const texts = [root.textContent ?? "", ...[...root.querySelectorAll("*")].flatMap((el) =>
    ATTRS.map((a) => el.getAttribute(a)).filter((v): v is string => Boolean(v)))];
  return texts.flatMap((raw) => {
    let s = raw;
    for (const d of [...data].sort((a, b) => b.length - a.length)) s = s.split(d).join(" ");
    for (let prev = ""; prev !== s;) { prev = s; s = s.replace(/⟦[^⟦⟧]*⟧/g, " "); }
    // dates and times follow the browser in the pseudo-locale (as in English): their AM/PM is not a message
    return (s.match(/[A-Za-z]{2,}/g) ?? []).filter((w) => w !== "AM" && w !== "PM");
  });
}
