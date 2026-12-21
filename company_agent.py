"""
company_agent.py - Latvian company lookup agent
Built with the Claude Agent SDK for Python (session 10, Easy level).

Ask about a Latvian company in plain language, for example:
    Who owns <COMPANY NAME> and how did it do last year?
    Kas ir SIA "Tet" īpašnieki?
    Show me company 50008325331

The agent:
  1. searches the Company Register (Uzņēmumu reģistrs) on data.gov.lv,
  2. asks you which company you mean when the name matches several,
  3. fetches the owners (shareholders + beneficial owners) and the latest
     annual report figures, and answers in your language.

Data: data.gov.lv CKAN DataStore API, no API key needed.
Claude: uses your own Claude subscription login (run `claude auth login` once).

Run:
    python company_agent.py            # chat with the agent
    python company_agent.py --check    # test the data.gov.lv tools only, no Claude call
    python company_agent.py --tools    # chat and show every tool call

Requires Python 3.10+ and:  pip install claude-agent-sdk
"""

import asyncio
import json
import os
import re
import sys
import urllib.error
import urllib.request
from typing import Any

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    ResultMessage,
    TextBlock,
    ToolUseBlock,
    create_sdk_mcp_server,
    tool,
)

# --------------------------------------------------------------------------
# 1. data.gov.lv: where the data lives
# --------------------------------------------------------------------------

API_URL = "https://data.gov.lv/dati/lv/api/3/action/datastore_search"

# Resource ids of the DataStore tables (the last part of a resource page URL)
RES_REGISTER = "25e80bf3-f107-4ab4-89ef-251b5b9374e9"    # Uzņēmumu reģistra atvērtie dati (register.csv)
RES_MEMBERS = "837b451a-4833-4fd1-bfdd-b45b35a994fd"     # Dalībnieki / shareholders (members.csv)
RES_BENEFICIAL = "20a9b26d-d056-4dbb-ae18-9ff23c87bdee"  # Patiesie labuma guvēji (beneficial_owners.csv)
RES_STATEMENTS = "27fcc5ec-c63b-4bfd-bb08-01f073a52d04"  # Gada pārskatu pamatinformācija (financial_statements.csv)
RES_INCOME = "d5fd17ef-d32e-40cb-8399-82b780095af0"      # Peļņas vai zaudējumu aprēķini (income_statements.csv)
RES_BALANCE = "50ef4f26-f410-4007-b296-22043ca3dc43"     # Bilances (balance_sheets.csv)

REGCODE = re.compile(r"^\d{11}$")


def ckan_search(
    resource_id: str,
    *,
    filters: dict[str, Any] | None = None,
    q: str | None = None,
    fields: list[str] | None = None,
    sort: str | None = None,
    limit: int = 20,
) -> list[dict[str, Any]]:
    """One POST to the CKAN datastore_search endpoint. Returns the records."""
    body: dict[str, Any] = {"resource_id": resource_id, "limit": limit}
    if filters:
        body["filters"] = filters
    if q:
        body["q"] = q
    if fields:
        body["fields"] = fields
    if sort:
        body["sort"] = sort

    request = urllib.request.Request(
        API_URL,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "company-agent-student/1.0"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        data = json.load(response)
    if not data.get("success"):
        raise RuntimeError(f"data.gov.lv error: {data.get('error')}")
    return data["result"]["records"]


async def ckan(resource_id: str, **kwargs: Any) -> list[dict[str, Any]]:
    """Run the blocking HTTP call in a thread so the agent loop is not blocked."""
    return await asyncio.to_thread(ckan_search, resource_id, **kwargs)


def day(value: Any) -> str | None:
    """'2007-03-21T00:00:00' -> '2007-03-21'."""
    return str(value)[:10] if value else None


def as_text(payload: Any) -> dict[str, Any]:
    """Wrap a Python object as the tool result Claude reads."""
    return {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=1)}]}


def as_error(message: str) -> dict[str, Any]:
    """A tool error Claude can read and react to (instead of a crash)."""
    return {"content": [{"type": "text", "text": message}], "is_error": True}


def company_status(record: dict[str, Any]) -> str:
    closed = (record.get("closed") or "").strip()
    terminated = day(record.get("terminated"))
    if not closed and not terminated:
        return "active"
    return f"not active (closed code {closed or '?'}, since {terminated or 'unknown date'})"


# --------------------------------------------------------------------------
# 2. Tools: plain Python functions that Claude may call
# --------------------------------------------------------------------------

@tool(
    "search_companies",
    "Search the Latvian Company Register (Uzņēmumu reģistrs) by company name, part of a name, "
    "or an 11-digit registration number. Returns up to 20 matches with registration number, "
    "name, legal form, address, registration date and status (active / not active). "
    "Always call this first to find the registration number of the company the user means.",
    {"query": str},
)
async def search_companies(args: dict[str, Any]) -> dict[str, Any]:
    query = str(args.get("query", "")).strip()
    if len(query) < 2:
        return as_error("Give at least 2 characters of a company name or an 11-digit registration number.")
    fields = ["regcode", "name", "type_text", "address", "registered", "terminated", "closed"]
    try:
        if REGCODE.match(query):
            records = await ckan(RES_REGISTER, filters={"regcode": query}, fields=fields, limit=5)
        else:
            records = await ckan(RES_REGISTER, q=query, fields=fields, limit=20)
    except (urllib.error.URLError, TimeoutError, RuntimeError) as error:
        return as_error(f"Company Register search failed: {error}. Try again in a moment.")

    matches = [
        {
            "registration_number": str(r.get("regcode")),
            "name": r.get("name"),
            "legal_form": r.get("type_text"),
            "address": r.get("address"),
            "registered": day(r.get("registered")),
            "status": company_status(r),
        }
        for r in records
    ]
    # Active companies first: they are what people usually mean
    matches.sort(key=lambda m: m["status"] != "active")
    return as_text({"query": query, "match_count": len(matches), "matches": matches})


@tool(
    "get_company_owners",
    "Get the owners of a Latvian company by its 11-digit registration number: shareholders "
    "(dalībnieki, with number of shares and share of capital) and beneficial owners "
    "(patiesie labuma guvēji). Call only after the company is clear.",
    {"registration_number": str},
)
async def get_company_owners(args: dict[str, Any]) -> dict[str, Any]:
    regcode = str(args.get("registration_number", "")).strip()
    if not REGCODE.match(regcode):
        return as_error("registration_number must be exactly 11 digits. Use search_companies first.")
    try:
        members = await ckan(
            RES_MEMBERS,
            filters={"at_legal_entity_registration_number": regcode},
            fields=["entity_type", "name", "legal_entity_registration_number",
                    "number_of_shares", "share_nominal_value", "share_currency", "date_from"],
            limit=100,
        )
        beneficial = await ckan(
            RES_BENEFICIAL,
            filters={"legal_entity_registration_number": regcode},
            fields=["forename", "surname", "nationality", "residence", "registered_on"],
            limit=50,
        )
    except (urllib.error.URLError, TimeoutError, RuntimeError) as error:
        return as_error(f"Owner lookup failed: {error}. Try again in a moment.")

    def capital(m: dict[str, Any]) -> float:
        return float(m.get("number_of_shares") or 0) * float(m.get("share_nominal_value") or 0)

    total_capital = sum(capital(m) for m in members)
    shareholders = []
    for m in members:
        entry = {
            "name": m.get("name"),
            "type": m.get("entity_type"),  # NATURAL_PERSON or LEGAL_ENTITY (or foreign entity)
            "shares": m.get("number_of_shares"),
            "nominal_value": m.get("share_nominal_value"),
            "currency": m.get("share_currency"),
            "share_of_capital_pct": round(100 * capital(m) / total_capital, 1) if total_capital else None,
            "owner_since": day(m.get("date_from")),
        }
        if m.get("legal_entity_registration_number"):
            entry["owner_registration_number"] = str(m["legal_entity_registration_number"])
        shareholders.append(entry)

    beneficial_owners = [
        {
            "name": f"{b.get('forename') or ''} {b.get('surname') or ''}".strip(),
            "nationality": b.get("nationality"),
            "residence": b.get("residence"),
            "registered_on": day(b.get("registered_on")),
        }
        for b in beneficial
    ]
    return as_text({
        "registration_number": regcode,
        "shareholders": shareholders,
        "beneficial_owners": beneficial_owners,
        "note": "Joint-stock companies (AS) usually have no shareholder list in this dataset. "
                "Names are personal data from a public register: show them, do not look up more.",
    })


@tool(
    "get_latest_financials",
    "Get the latest annual report figures of a Latvian company by its 11-digit registration "
    "number: year, employees, net turnover, net profit or loss, total assets, equity, "
    "liabilities and cash, plus the previous year for comparison. Call only after the company is clear.",
    {"registration_number": str},
)
async def get_latest_financials(args: dict[str, Any]) -> dict[str, Any]:
    regcode = str(args.get("registration_number", "")).strip()
    if not REGCODE.match(regcode):
        return as_error("registration_number must be exactly 11 digits. Use search_companies first.")
    try:
        statements = await ckan(
            RES_STATEMENTS,
            filters={"legal_entity_registration_number": regcode},
            sort="year desc, created_at desc",
            limit=30,
        )
    except (urllib.error.URLError, TimeoutError, RuntimeError) as error:
        return as_error(f"Annual report lookup failed: {error}. Try again in a moment.")
    if not statements:
        return as_text({"registration_number": regcode, "years": [],
                        "note": "No annual reports found in the open data for this company."})

    # One statement per year: the newest submission, preferring the company's own
    # report (UGP) over a consolidated group report.
    by_year: dict[int, dict[str, Any]] = {}
    for s in statements:
        year = int(s["year"])
        current = by_year.get(year)
        if current is None or (current.get("source_type") != "UGP" and s.get("source_type") == "UGP"):
            by_year[year] = s
    latest_years = sorted(by_year, reverse=True)[:2]

    years = []
    for year in latest_years:
        s = by_year[year]
        statement_id = str(s["id"])
        try:
            income = await ckan(RES_INCOME, filters={"statement_id": statement_id}, limit=1)
            balance = await ckan(RES_BALANCE, filters={"statement_id": statement_id}, limit=1)
        except (urllib.error.URLError, TimeoutError, RuntimeError) as error:
            return as_error(f"Annual report figures failed: {error}. Try again in a moment.")
        i = income[0] if income else {}
        b = balance[0] if balance else {}
        years.append({
            "year": year,
            "period": f"{day(s.get('year_started_on'))} to {day(s.get('year_ended_on'))}",
            "report_type": s.get("source_type"),
            "currency": s.get("currency"),
            "rounded_to": s.get("rounded_to_nearest"),  # ONES or THOUSANDS
            "employees": s.get("employees"),
            "net_turnover": i.get("net_turnover"),
            "profit_before_tax": i.get("income_before_income_taxes"),
            "net_profit_or_loss": i.get("net_income"),
            "total_assets": b.get("total_assets"),
            "equity": b.get("equity"),
            "current_liabilities": b.get("current_liabilities"),
            "non_current_liabilities": b.get("non_current_liabilities"),
            "cash": b.get("cash"),
        })
    return as_text({"registration_number": regcode, "years": years})


TOOLS = [search_companies, get_company_owners, get_latest_financials]
company_server = create_sdk_mcp_server(name="company", version="1.0.0", tools=TOOLS)


# --------------------------------------------------------------------------
# 3. The agent: system prompt + options
# --------------------------------------------------------------------------

SYSTEM_PROMPT = """\
You are a Latvian company information assistant. Your only data source is the
open data on data.gov.lv, reached through your three tools. Never answer company
facts from memory.

How to work:
1. When the user names a company (full name, part of a name or an 11-digit
   registration number), call search_companies first.
2. Decide if the company is clear:
   - One match, or the user gave the registration number -> it is clear.
   - Several matches that could be the one the user means -> do NOT guess and
     do NOT call the other tools yet. Show a short numbered list (name,
     registration number, status, city) of at most 8 likely matches, active
     companies first, and ask which one they mean. Wait for the answer.
   - No match -> say so and suggest another spelling or the registration number.
3. When the company is clear, call get_company_owners and get_latest_financials.
4. Answer briefly:
   - Company: name, registration number, legal form, status, address.
   - Owners: shareholders with share of capital (%) and beneficial owners.
     If a list is empty, say that the open data has none.
   - Latest financial year: year, turnover, net profit or loss, total assets,
     equity, employees, with currency. Compare with the previous year if given.
     If rounded_to is THOUSANDS, say the figures are in thousands.
5. Use only data from the tools. If something is missing, say so.
6. Reply in the user's language (Latvian or English).
7. Owner names are personal data from a public register: show them as given,
   never try to find more about a private person.
"""


def build_options(model: str | None = None) -> ClaudeAgentOptions:
    return ClaudeAgentOptions(
        system_prompt=SYSTEM_PROMPT,
        mcp_servers={"company": company_server},
        # Tool names: mcp__<server name>__<tool name>. Listed tools run without asking.
        allowed_tools=[
            "mcp__company__search_companies",
            "mcp__company__get_company_owners",
            "mcp__company__get_latest_financials",
        ],
        tools=[],                       # no built-in tools: no Bash, no file edits, no web
        permission_mode="dontAsk",      # anything not allowed above is refused, not asked
        setting_sources=[],             # ignore your CLAUDE.md, skills, hooks from earlier sessions
        max_turns=12,                   # safety stop for the agent loop
        env={"ENABLE_TOOL_SEARCH": "false"},  # only 3 tools: load them all up front
        model=model,                    # None = default model of your plan
    )


# --------------------------------------------------------------------------
# 4. Chat loop
# --------------------------------------------------------------------------

def print_response_header() -> None:
    print("\nAgent: ", end="", flush=True)


async def chat(show_tools: bool) -> None:
    if os.environ.get("ANTHROPIC_API_KEY"):
        print("WARNING: ANTHROPIC_API_KEY is set. The SDK will use (and bill) this API key "
              "instead of your Claude subscription. Unset it to use your subscription.\n")

    model = os.environ.get("AGENT_MODEL")  # e.g. AGENT_MODEL=haiku to save usage
    print("Latvian company agent. Ask about a company (type 'exit' to quit).")
    print("Example: Who owns <COMPANY NAME> and what was its turnover last year?")

    async with ClaudeSDKClient(options=build_options(model)) as client:
        while True:
            try:
                question = (await asyncio.to_thread(input, "\nYou: ")).strip()
            except (EOFError, KeyboardInterrupt):
                break
            if not question:
                continue
            if question.lower() in {"exit", "quit", "q", "beigt"}:
                break

            await client.query(question)   # same session: the agent remembers earlier turns
            print_response_header()
            async for message in client.receive_response():
                if isinstance(message, AssistantMessage):
                    for block in message.content:
                        if isinstance(block, TextBlock):
                            print(block.text, flush=True)
                        elif isinstance(block, ToolUseBlock) and show_tools:
                            print(f"  [tool] {block.name} {json.dumps(block.input, ensure_ascii=False)}",
                                  flush=True)
                elif isinstance(message, ResultMessage):
                    cost = f", ~${message.total_cost_usd:.4f} API-equivalent" if message.total_cost_usd else ""
                    print(f"  ({message.num_turns} turns, {message.duration_ms / 1000:.1f} s{cost})")
                    if message.is_error:
                        print(f"  Run ended with an error: {message.subtype} {message.errors or ''}")
    print("Bye!")


async def check_tools(query: str) -> None:
    """Call the tools directly, without Claude: tests data.gov.lv and your code for free."""
    print(f"search_companies({query!r})")
    found = await search_companies.handler({"query": query})
    print(found["content"][0]["text"][:1500])
    matches = json.loads(found["content"][0]["text"]).get("matches", []) if not found.get("is_error") else []
    if not matches:
        return
    regcode = matches[0]["registration_number"]
    for t in (get_company_owners, get_latest_financials):
        print(f"\n{t.name}({regcode})")
        result = await t.handler({"registration_number": regcode})
        print(result["content"][0]["text"][:1500])


def main() -> None:
    try:  # Latvian letters in Windows terminals
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    args = sys.argv[1:]
    if args and args[0] == "--check":
        asyncio.run(check_tools(" ".join(args[1:]) or "Tech Education Foundation"))
    else:
        asyncio.run(chat(show_tools="--tools" in args))


if __name__ == "__main__":
    main()
