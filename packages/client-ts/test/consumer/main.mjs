// A customer's plain JavaScript (package.test.ts runs it with the packed client installed): a server on this computer
// stands in for AgentCanvas.
import { createServer } from "node:http";
import { AgentCanvasClient, ApiError, VERSION } from "@agentcanvas/client";

const server = createServer((request, response) => {
  if (request.url === "/v1/workflows/wf_1") {
    response.writeHead(200, { "content-type": "application/json" }).end('{"id": "wf_1", "name": "Greeter"}');
  } else if (request.url === "/v1/deployments/dep_1/runs/stream") {
    response.writeHead(200, { "content-type": "text/event-stream" });
    response.end('data: {"type": "RUN_STARTED"}\n\ndata: {"type": "RUN_FINISHED"}\n\n');
  } else {
    const problem = { type: "https://agentcanvas.dev/errors/not-found", title: "Not found", status: 404 };
    response.writeHead(404, { "content-type": "application/problem+json" }).end(JSON.stringify(problem));
  }
});
await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
const api = new AgentCanvasClient({ baseUrl: `http://127.0.0.1:${server.address().port}`, token: "act_test" });

const workflow = (await api.getWorkflow("wf_1")).name;
const error = await api.getWorkflow("wf_2").catch((e) => (e instanceof ApiError ? e.code : String(e)));
const events = [];
for await (const event of await api.apiRunStream("dep_1", { input: {} })) events.push(event.json().type);
console.log(JSON.stringify({ version: VERSION, workflow, error, events }));
server.close();
