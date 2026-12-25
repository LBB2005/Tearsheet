"""Analyst ratings probe: what does Massive answer when the plan has no analyst add-on?

    uv run --project engine python scripts/phase0/massive_analysts.py

One call to Massive's analyst counts endpoint for AAPL, with the key read from the Keychain
and sent only in the Authorization header. It prints the status code, how the engine would
read the answer, and one of:

    analysts: included              then the names of the fields, never a value
    analysts: not on this plan      then the refusal's body, which holds no market data
    analysts: could not check       then why, and the body of a failed answer

It never prints, logs or saves the key: no data folder is opened and nothing is written.

It needs the Massive key: tearsheet-engine set-key massive
"""

from __future__ import annotations

import json
import sys
from typing import Any

import httpx

from tearsheet import config
from tearsheet.http import refuses_key

TICKER = "AAPL"
PATH = "/benzinga/v1/consensus-ratings/{ticker}"
TIME_LIMIT_S = 20
# A refusal is a line or two. Anything longer is cut, not shown whole.
BODY_LIMIT = 2000


def field_names(results: Any) -> list[str]:
    """The names of the fields in the first row, or in the one row, with no value."""
    row = results[0] if isinstance(results, list) and results else results
    return sorted(row) if isinstance(row, dict) else []


def verdict(status: int, body: bytes) -> list[str]:
    """The lines to print for Massive's answer. A value is printed only from an answer that
    failed, because that one holds no market data."""
    try:
        data = json.loads(body)
    except ValueError:
        data = None
    answer = data if isinstance(data, dict) else {}
    lines = [f"status code: {status}"]
    if status == 200 and answer.get("status") in ("OK", "DELAYED"):
        lines.append("analysts: included")
        lines.append(f"answer fields: {', '.join(sorted(answer))}")
        names = field_names(answer.get("results"))
        lines.append(f"row fields: {', '.join(names) if names else 'no rows came back'}")
        return lines
    refused_key = refuses_key("massive", status, body)
    lines.append(f"the engine would read this as a refused key: {'yes' if refused_key else 'no'}")
    if status == 403 or answer.get("status") == "NOT_AUTHORIZED":
        lines.append("analysts: not on this plan")
    else:
        lines.append(f"analysts: could not check (HTTP {status})")
    if status == 200:
        # It says 200 and is not a known refusal, so it could hold figures: names only.
        lines.append(f"answer fields: {', '.join(sorted(answer)) or 'not a JSON object'}")
    else:
        lines.append(f"body: {body[:BODY_LIMIT].decode('utf-8', 'replace')}")
    return lines


def main() -> int:
    key = config.get_key("massive")
    if not key:
        print("analysts: could not check (no Massive key given: none saved, or macOS refused it)")
        return 1
    address = config.MASSIVE_BASE_URL + PATH.format(ticker=TICKER)
    try:
        # Redirects are not followed, so the key goes to Massive's address and nowhere else.
        response = httpx.get(
            address,
            headers={"Authorization": f"Bearer {key}"},
            timeout=TIME_LIMIT_S,
            follow_redirects=False,
        )
        # If an answer ever repeated the key, it would be taken out before anything is printed.
        body = response.content.replace(key.encode(), b"[key removed]")
    except httpx.HTTPError as exc:
        print(f"analysts: could not check (no answer: {type(exc).__name__})")
        return 1
    finally:
        del key
    print("\n".join(verdict(response.status_code, body)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
