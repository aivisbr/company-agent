# Latvian company agent (Claude Agent SDK + FastAPI / AG-UI web frontend) in Docker
#
# Build:   docker build -t company-agent .
# Token:   docker run -it --rm company-agent claude setup-token
# Web UI:  docker run -it --rm -p 127.0.0.1:8000:8000 -e CLAUDE_CODE_OAUTH_TOKEN company-agent
#          then open http://localhost:8000
# Chat:    docker run -it --rm -e CLAUDE_CODE_OAUTH_TOKEN company-agent python company_agent.py
# Tools:   docker run -it --rm -e CLAUDE_CODE_OAUTH_TOKEN company-agent python company_agent.py --tools
# Check:   docker run -it --rm company-agent python company_agent.py --check

FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONIOENCODING=utf-8 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Python dependencies. ag-ui-claude-sdk pulls in claude-agent-sdk, FastAPI and uvicorn.
# The claude-agent-sdk wheel ships the Claude Code CLI itself
# (claude_agent_sdk/_bundled/claude), so no Node.js or separate install is needed.
COPY requirements.txt /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt

# Expose the bundled CLI as `claude`, so `claude setup-token` / `claude --version` work
RUN ln -s "$(python -c 'import pathlib, claude_agent_sdk; print(pathlib.Path(claude_agent_sdk.__file__).parent / "_bundled" / "claude")')" /usr/local/bin/claude \
    && claude --version

# Run as a normal user (Claude Code refuses some modes as root, and it is safer)
RUN useradd --create-home --shell /bin/bash agent \
    && mkdir -p /home/agent/.claude \
    && chown -R agent:agent /home/agent
USER agent
WORKDIR /home/agent/app

COPY --chown=agent:agent company_agent.py server.py ./
COPY --chown=agent:agent static/ ./static/

EXPOSE 8000

# server.py's own __main__ binds 127.0.0.1, which is unreachable from outside a
# container, so start uvicorn directly on 0.0.0.0. Limit access on the host side
# with `-p 127.0.0.1:8000:8000` (only your computer can reach it).
CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8000"]
