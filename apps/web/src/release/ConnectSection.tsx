/** Use a deployment from other agents (S15) and agent front ends (F-8): its MCP server, A2A agent and AG-UI
 * addresses, ready to paste. */
import type { DeploymentOut } from "../api/generated";
import { rich, useT } from "../i18n";

export function connectSnippets(base: string, depId: string, key: string) {
  const mcp = `${base}/v1/deployments/${depId}/mcp`;
  const a2a = `${base}/v1/deployments/${depId}/a2a`;
  const agui = `${base}/v1/deployments/${depId}/ag-ui`;
  const claudeDesktop = JSON.stringify(
    { mcpServers: { [`agentcanvas-${depId}`]: { command: "npx", args: ["-y", "mcp-remote", mcp, "--header", `Authorization: Bearer ${key}`] } } },
    null, 2,
  );
  return { mcp, a2a, agui, card: `${a2a}/.well-known/agent-card.json`, claudeDesktop };
}

export function ConnectSection({ deployment, apiKey }: { deployment: DeploymentOut; apiKey?: string }) {
  const t = useT();
  const yours = t("connect.yourKey");
  const s = connectSnippets(`${location.origin}/api`, deployment.id, apiKey ?? yours);
  const id = `connect-${deployment.id}`;
  return (
    <details className="connect small" data-testid={`connect-${deployment.environment}`}>
      <summary>{t("connect.title")}</summary>
      <p>
        {rich("connect.intro", { mcp: <b>{t("connect.mcp")}</b>, a2a: <b>{t("connect.a2a")}</b>, agui: <b>{t("connect.agui")}</b> })}
        {(deployment as DeploymentOut & { oauth?: boolean }).oauth && (
          <> {rich("connect.oauth", { signIn: <b>{t("connect.oauthSignIn")}</b> })}</>
        )}
      </p>
      <p id={`${id}-mcp`} className="connect-label">{t("connect.mcpLabel")}</p>
      <code className="mono" aria-labelledby={`${id}-mcp`} data-testid="connect-mcp">{s.mcp}</code>
      <p id={`${id}-a2a`} className="connect-label">{t("connect.cardLabel")}</p>
      <code className="mono" aria-labelledby={`${id}-a2a`}>{s.card}</code>
      <p id={`${id}-agui`} className="connect-label">{t("connect.aguiLabel")}</p>
      <code className="mono" aria-labelledby={`${id}-agui`} data-testid="connect-agui">{s.agui}</code>
      <p id={`${id}-claude`} className="connect-label">{t("connect.claudeLabel")}</p>
      <pre className="json small" aria-labelledby={`${id}-claude`} data-testid="connect-claude">{s.claudeDesktop}</pre>
      {!apiKey && <p className="muted">{t("connect.replaceKey", { placeholder: yours })}</p>}
    </details>
  );
}
