"""server.py - puts the company agent behind a web endpoint (session 11, Easy level).

Browser  --POST /agent-->  FastAPI  -->  ag-ui-claude-sdk  -->  your agent
Browser  <--AG-UI events--  (streamed while the agent works)
"""
import os
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from ag_ui_claude_sdk import ClaudeAgentAdapter, add_claude_fastapi_endpoint
from fastapi import FastAPI
from fastapi.responses import FileResponse

from company_agent import build_options  # your agent from session 10, unchanged

INDEX = Path(__file__).parent / "static" / "index.html"

# The adapter runs the agent and translates its messages into AG-UI events.
adapter = ClaudeAgentAdapter(
    name="company_agent",
    options=build_options(os.environ.get("AGENT_MODEL")),
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await adapter.shutdown()  # close open agent sessions when the server stops


app = FastAPI(title="Company agent", lifespan=lifespan)

# Adds POST /agent (the chat) and GET /agent/health (a quick check).
add_claude_fastapi_endpoint(app=app, adapter=adapter, path="/agent")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(INDEX)


if __name__ == "__main__":
    # 127.0.0.1 = only this computer. The agent runs on YOUR Claude login.
    uvicorn.run(app, host="127.0.0.1", port=8000)
