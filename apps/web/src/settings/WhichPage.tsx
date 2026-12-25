/** Three pages of Settings connect to something: a project's mailboxes and webhooks, the organisation's business
 * connectors and a person's own sign-ins. Each says what the other two are for. */
import { Link } from "react-router";
import { rich, useT } from "../i18n";

export function WhichPage({ here }: { here: "mail" | "connectors" | "signins" }) {
  const t = useT();
  const to = {
    mail: <Link to="/settings/action-connections">{t("settings.nav.action-connections")}</Link>,
    connectors: <Link to="/settings/connectors">{t("settings.nav.connectors")}</Link>,
    signins: <Link to="/settings/connections">{t("settings.nav.connections")}</Link>,
  };
  const text = { mail: rich("settings.which.mail", to), connectors: rich("settings.which.connectors", to), signins: rich("settings.which.signins", to) };
  return <p className="muted small" data-testid="which-page">{text[here]}</p>;
}
