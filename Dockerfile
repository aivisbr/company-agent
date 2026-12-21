# Latvian company agent (Claude Agent SDK) in Docker
#
# Build:   docker build -t company-agent .
# Token:   docker run -it --rm company-agent claude setup-token
# Run:     docker run -it --rm -e CLAUDE_CODE_OAUTH_TOKEN company-agent
# Tools:   docker run -it --rm -e CLAUDE_CODE_OAUTH_TOKEN company-agent python company_agent.py --tools
# Check:   docker run -it --rm company-agent python company_agent.py --check

FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONIOENCODING=utf-8 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Python dependencies. The claude-agent-sdk wheel ships the Claude Code CLI
# itself (claude_agent_sdk/_bundled/claude), so no Node.js or separate install is needed.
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

COPY --chown=agent:agent company_agent.py .

CMD ["python", "company_agent.py"]
