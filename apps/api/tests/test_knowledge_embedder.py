"""What a provider's embeddings API is really sent: OpenAI, Azure and OpenAI-compatible servers refuse a request with
an argument they do not know (422)."""

from __future__ import annotations

import base64
import json
import struct
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from agentcanvas.adapters.langchain.nodes import knowledge_embedder

# https://platform.openai.com/docs/api-reference/embeddings/create
KNOWN = {"input", "model", "encoding_format", "dimensions", "user"}


@pytest.fixture
def server():
    asked: list[tuple[str, dict]] = []

    class Api(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            asked.append((self.path, body))
            unknown = set(body) - KNOWN
            texts = body["input"] if isinstance(body["input"], list) else [body["input"]]
            packed = base64.b64encode(struct.pack("<2f", 0.5, 0.25)).decode()
            as_text = body.get("encoding_format") == "base64"
            data = [{"object": "embedding", "index": i, "embedding": packed if as_text else [0.5, 0.25]}
                    for i in range(len(texts))]  # fmt: skip
            answer = {"object": "list", "data": data, "model": "m", "usage": {"prompt_tokens": 1, "total_tokens": 1}}
            if unknown:
                answer = {"error": {"message": f"extra fields not permitted: {sorted(unknown)}"}}
            raw = json.dumps(answer).encode()
            self.send_response(422 if unknown else 200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *_a) -> None:
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Api)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}", asked
    httpd.shutdown()


@pytest.mark.parametrize(
    ("model", "where"),
    [
        ("openai:text-embedding-3-small", {"base_url": "{url}/v1"}),
        ("openai_compatible:embed", {"base_url": "{url}/v1"}),
        ("lmstudio:embed", {"base_url": "{url}/v1"}),
        ("azure_openai:text-embedding-3-small", {"azure_endpoint": "{url}", "api_version": "2024-10-21"}),
    ],
)
async def test_an_embeddings_request_has_only_what_the_api_knows(server, model, where, monkeypatch):
    url, asked = server
    monkeypatch.setenv("TIKTOKEN_CACHE_DIR", "/nonexistent")  # nothing is fetched for a request this short
    where = {k: v.format(url=url) for k, v in where.items()}
    embed = knowledge_embedder({"model": model, "api_key": {"$secret": "KEY"}, **where,
                                "check_embedding_ctx_length": False}, {"KEY": "made-up"})  # fmt: skip
    assert await embed(["one", "two"]) == [[0.5, 0.25], [0.5, 0.25]]
    assert asked and all(set(body) <= KNOWN for _, body in asked)
