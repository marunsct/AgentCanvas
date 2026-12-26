/** Choosing the app's language: in the person's menu and under Settings › Appearance. Saved with the account. */
import { useQueryClient } from "@tanstack/react-query";
import { savePreference } from "../api/preferences";
import { type Locale, LOCALES, setLocale, useI18n, useT } from ".";

export function LanguageSwitcher({ testId }: { testId: string }) {
  const t = useT();
  const qc = useQueryClient();
  const locale = useI18n((s) => s.locale);
  return (
    <select aria-label={t("shell.languageLabel")} data-testid={testId} value={locale === "pseudo" ? "en" : locale}
      onChange={(e) => {
        void setLocale(e.target.value);
        // then what the server wrote for the person (a wizard's questions, who decides an item) comes again, in it
        void savePreference({ locale: e.target.value as Locale }).then(() => qc.invalidateQueries());
      }}>
      {LOCALES.map((l) => <option key={l.id} value={l.id} lang={l.id}>{l.label}</option>)}
    </select>
  );
}
