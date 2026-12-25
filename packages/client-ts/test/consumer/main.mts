// The types a customer's TypeScript sees (package.test.ts checks this with the packed client installed).
import { AgentCanvasClient, workloadToken, type ApiResult, type WorkflowOut } from "@agentcanvas/client";

const api = new AgentCanvasClient({ baseUrl: "https://agentcanvas.example.com/api", timeoutMs: 60_000 });
export const workflow: WorkflowOut = await api.getWorkflow("wf_1");
export const result: ApiResult = await api.apiRunWait("dep_1", { input: {} }, { timeoutMs: 1000, idempotencyKey: "k" });
export const token: () => Promise<string> = workloadToken({ service_account_id: "sa_1", subject_token: "jwt" });
// @ts-expect-error the types are the API's, not `any`
export const wrong: number = workflow.name;
