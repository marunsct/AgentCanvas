import { currentLocale } from "../i18n";

/** `READER` in the API's agentcanvas/i18n. */
export const LOCALE_HEADER = "X-AgentCanvas-Locale";

/** The page's language, for what the server says on the way (why it refused something): English unless said. */
export function localeHeaders(): Record<string, string> {
  const locale = currentLocale();
  return locale !== "en" && locale !== "pseudo" ? { [LOCALE_HEADER]: locale } : {};
}
