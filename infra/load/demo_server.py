"""The API with demo models that take time to answer, for load tests (OPS-10): agentcanvas.dev.fake_server, whose
demo model answers at once, plus LOAD_MODEL_MS of waiting per model call (default 300), so a run holds
its slot about as long as a short real model call would. No model provider is ever called.

    cd apps/api && LOAD_MODEL_MS=300 uv run uvicorn --app-dir ../../infra/load demo_server:app --port PORT

The wait is asyncio.sleep: the event loop serves other requests meanwhile, as it does while a real provider answers.
"""

from __future__ import annotations

import asyncio
import os
import time
from typing import Any

from agentcanvas.adapters.langchain import testing
from agentcanvas.dev.fake_server import app

DELAY_S = float(os.environ.get("LOAD_MODEL_MS", "300")) / 1000


class SlowDemoChatModel(testing.DemoChatModel):
    """The demo model, answering after DELAY_S."""

    def bind_tools(self, tools: Any, **kwargs: Any) -> SlowDemoChatModel:  # type: ignore[override]
        return SlowDemoChatModel(tool_specs=super().bind_tools(tools, **kwargs).tool_specs, metadata=self.metadata)

    def _generate(self, messages: Any, stop: Any = None, run_manager: Any = None, **kwargs: Any) -> Any:
        time.sleep(DELAY_S)
        return super()._generate(messages, stop, run_manager, **kwargs)

    async def _agenerate(self, messages: Any, stop: Any = None, run_manager: Any = None, **kwargs: Any) -> Any:
        await asyncio.sleep(DELAY_S)
        return super()._generate(messages, stop, None, **kwargs)


testing.DemoChatModel = SlowDemoChatModel  # type: ignore[misc]  # DemoResources looks the name up per model

__all__ = ["app"]
