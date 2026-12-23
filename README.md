# Latvian company agent

A small chat agent built with the [Claude Agent SDK for Python](https://docs.claude.com/en/docs/agent-sdk/overview).
Ask about a Latvian company in plain language, in Latvian or English, and the agent
looks it up in the open data of the Latvian Company Register (Uzņēmumu reģistrs) on
[data.gov.lv](https://data.gov.lv). It then tells you:

- who owns the company (shareholders and beneficial owners)
- the figures from its latest annual report

```
You: Who owns Tet and how did it do last year?
You: Kas ir SIA "Tet" īpašnieki?
You: Show me company 50008325331
```

## How it works

The agent has three custom tools. Each one is a plain Python function that calls the
CKAN DataStore API on data.gov.lv (no API key needed):

| Tool | What it returns |
|---|---|
| `search_companies` | Up to 20 matches by name, part of a name or 11-digit registration number, with legal form, address, registration date and status |
| `get_company_owners` | Shareholders (shares, % of capital) and beneficial owners |
| `get_latest_financials` | Latest two years: turnover, profit or loss, total assets, equity, liabilities, cash, employees |

The tools are registered as an in-process SDK MCP server (`create_sdk_mcp_server`), so
no separate server process is started. The system prompt tells Claude to:

1. Always search first.
2. Ask which company you mean when the name matches several, instead of guessing.
3. Fetch owners and financials only once the company is clear.
4. Answer only from the tool data, in your language.

Safety settings in `build_options()`:

- built-in tools such as Bash, file edits and web access are turned off (`tools=[]`)
- only the three company tools are allowed (`permission_mode="dontAsk"`)
- your local CLAUDE.md, skills and hooks are ignored (`setting_sources=[]`)
- the agent loop stops after 12 turns (`max_turns=12`)

### Data sources (data.gov.lv DataStore resources)

| Dataset | Resource id |
|---|---|
| Company Register (`register.csv`) | `25e80bf3-f107-4ab4-89ef-251b5b9374e9` |
| Shareholders (`members.csv`) | `837b451a-4833-4fd1-bfdd-b45b35a994fd` |
| Beneficial owners (`beneficial_owners.csv`) | `20a9b26d-d056-4dbb-ae18-9ff23c87bdee` |
| Annual report basics (`financial_statements.csv`) | `27fcc5ec-c63b-4bfd-bb08-01f073a52d04` |
| Income statements (`income_statements.csv`) | `d5fd17ef-d32e-40cb-8399-82b780095af0` |
| Balance sheets (`balance_sheets.csv`) | `50ef4f26-f410-4007-b296-22043ca3dc43` |

## Project files

| File | Purpose |
|---|---|
| `company_agent.py` | The agent: tools, system prompt, options and terminal chat loop |
| `server.py` | FastAPI web server: serves the frontend at `/` and the agent at `POST /agent` (AG-UI events) |
| `static/index.html` | Browser chat frontend |
| `requirements.txt` | Python dependencies (`ag-ui-claude-sdk`, which pulls in `claude-agent-sdk`, FastAPI and uvicorn) |
| `Dockerfile` | Container image for running the agent |
| `.dockerignore` | Keeps `.venv`, `*.env` files and docs out of the image |
| `DOCKER.md` | Step-by-step guide for running the agent in Docker |

## Requirements

- Python 3.10+
- A Claude subscription (Pro or Max) or an Anthropic API key
- Internet access to `data.gov.lv` and the Claude API

The `claude-agent-sdk` package ships the Claude Code CLI, so you don't need to install
Claude Code separately.

## Run locally (Windows, CMD)

```cmd
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

Log in with your Claude subscription once:

```cmd
claude auth login
```

Then run:

```cmd
python company_agent.py            :: chat with the agent
python company_agent.py --tools    :: chat and show every tool call
python company_agent.py --check    :: test the data.gov.lv tools only, no Claude call
```

`--check` accepts a search term, for example `python company_agent.py --check Tet`.
Type `exit`, `quit`, `q` or `beigt` to end the chat.

## Run in Docker

If MCP servers are blocked in your local Claude Code settings, or you just want an
isolated environment, run the agent in Docker. Quick start:

```cmd
docker build -t company-agent .
docker run -it --rm company-agent claude setup-token
set CLAUDE_CODE_OAUTH_TOKEN=sk-ant-oat01-...your-token...
docker run -it --rm -p 127.0.0.1:8000:8000 -e CLAUDE_CODE_OAUTH_TOKEN company-agent
```

Then open <http://localhost:8000>. For the terminal chat instead, add
`python company_agent.py` at the end of the last command.

See [DOCKER.md](DOCKER.md) for the full guide.

## Configuration

| Variable | Effect |
|---|---|
| `AGENT_MODEL` | Model to use, e.g. `haiku` or `sonnet`. Default: your plan's default model. |
| `CLAUDE_CODE_OAUTH_TOKEN` | Subscription token from `claude setup-token` (used in Docker or other headless setups). |
| `ANTHROPIC_API_KEY` | If set, the SDK uses and bills this API key **instead of** your subscription. The agent prints a warning when it's set. |

## Notes and limitations

- Data comes only from data.gov.lv open data. Some companies have gaps; for example,
  joint-stock companies (AS) usually have no shareholder list in this dataset. The
  agent says so when data is missing.
- If `rounded_to` is `THOUSANDS`, financial figures are in thousands.
- Owner names are personal data from a public register. The agent shows them as given
  and is instructed never to look up more about private persons.
- Using your own Claude subscription is fine for personal testing. If you share this
  agent with other people, it should use an Anthropic API key instead of your
  claude.ai login, as required by Anthropic's terms.
- Never commit tokens or API keys. Keep them in environment variables or in an
  `*.env` file that git ignores.
