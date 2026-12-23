# Running the company agent in Docker

The image runs the company agent in a Linux container, either as a web app
(`server.py`: FastAPI + AG-UI, the default) or as the terminal chat (`company_agent.py`).
The `claude-agent-sdk` package already includes the Claude Code CLI, so the image
needs only Python and `pip install -r requirements.txt`. The Dockerfile makes the
bundled CLI available as the `claude` command.

Files:

- `Dockerfile` – the image
- `requirements.txt` – pins `ag-ui-claude-sdk==0.3.1`, which pulls in
  `claude-agent-sdk`, FastAPI and uvicorn
- `.dockerignore` – keeps `.venv`, `*.env` files and this guide out of the image

## Can I use my Claude subscription inside Docker?

Yes. Create a long-lived login token with `claude setup-token` and pass it to the
container as the `CLAUDE_CODE_OAUTH_TOKEN` environment variable. The SDK then uses
your subscription instead of an API key. Interactive mode (`docker run -it`) works
with the script's `You:` chat loop.

## Steps (CMD, in the project folder)

1. **Build the image:**

   ```cmd
   docker build -t company-agent .
   ```

2. **Test the data.gov.lv tools first (no Claude call, no login needed):**

   ```cmd
   docker run -it --rm company-agent python company_agent.py --check
   ```

3. **Get a token (once).** This prints a URL. Open it in your browser, log in,
   paste the code back, and it prints a token starting with `sk-ant-oat01-...`:

   ```cmd
   docker run -it --rm company-agent claude setup-token
   ```

4. **Run the web app (default):**

   ```cmd
   set CLAUDE_CODE_OAUTH_TOKEN=sk-ant-oat01-...your-token...
   docker run -it --rm -p 127.0.0.1:8000:8000 -e CLAUDE_CODE_OAUTH_TOKEN company-agent
   ```

   Open <http://localhost:8000> in your browser. Quick check: <http://localhost:8000/agent/health>.
   Stop the server with `Ctrl+C`.

   `-p 127.0.0.1:8000:8000` makes the app reachable only from your own computer. The
   agent runs on your Claude login, so don't publish it as plain `-p 8000:8000`, which
   would make it reachable from your network too.

5. **Or run the terminal chat:**

   ```cmd
   docker run -it --rm -e CLAUDE_CODE_OAUTH_TOKEN company-agent python company_agent.py
   ```

   To see every tool call:

   ```cmd
   docker run -it --rm -e CLAUDE_CODE_OAUTH_TOKEN company-agent python company_agent.py --tools
   ```

To use less of your plan's usage, add `-e AGENT_MODEL=haiku` to either command, for example:

```cmd
docker run -it --rm -p 127.0.0.1:8000:8000 -e CLAUDE_CODE_OAUTH_TOKEN -e AGENT_MODEL=haiku company-agent
```

The web app reads `AGENT_MODEL` once, at startup.

### Keeping the token in a file

Instead of `set`, you can put the token in a file such as `agent.env`, with one line:

```
CLAUDE_CODE_OAUTH_TOKEN=sk-ant-oat01-...your-token...
```

Then run:

```cmd
docker run -it --rm -p 127.0.0.1:8000:8000 --env-file agent.env company-agent
```

`.dockerignore` keeps `*.env` files out of the image. Don't commit this file to git.

## Things to know

- **Don't set `ANTHROPIC_API_KEY`** in the container. If it's set, the SDK uses and
  bills the API key instead of your subscription, and the script warns you about this.
- **Where the MCP block comes from matters.** On your laptop the block probably comes
  from managed settings on the machine, which don't exist inside the container. But if
  your admin set the policy on your Claude account (a Team or Enterprise organization),
  it may still apply after you log in from Docker. If the agent still refuses the
  tools in the container, that's the cause.
- **Company policy:** running in Docker works around a restriction your admin set.
  Check that this is acceptable before you rely on it.
- **Personal use only:** your own subscription is fine for your own testing. If you
  later share this agent with other people, Anthropic's terms say it should use an
  API key, not your claude.ai login.
