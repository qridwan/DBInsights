"""Strip anything that looks like a live secret from code before it reaches a model provider.

Runs unconditionally on every code window (DESIGN.md's safety requirement), not opt-in per
fixture or provider: a connection string or token that slips through is an exposure the moment
the API call is made, regardless of which provider receives it. This is a best-effort lexical
filter, not a guarantee — it catches the shapes real repos actually commit (connection strings,
`.env`-style assignments to a secret-looking name, bearer tokens, AWS access keys), not every
possible secret format.
"""

import re

REDACTED = "[REDACTED]"

_CONNECTION_STRING = re.compile(
    r"\b(?:postgres|postgresql|mysql|mongodb(?:\+srv)?|redis|amqp)://\S+",
    re.IGNORECASE,
)
# KEY = "value" / KEY: value, where KEY looks like a secret name — .env lines and config objects.
# No \b before the keyword: "STRIPE_SECRET_KEY" has no word boundary at "SECRET" (underscores are
# word characters), so the keyword only needs to appear as a substring of the identifier.
_SECRET_ASSIGNMENT = re.compile(
    r"(?im)^(?P<prefix>[ \t\w.\[\]'\"]*(?:SECRET|PASSWORD|PASSWD|TOKEN|API_?KEY|PRIVATE_KEY"
    r"|ACCESS_KEY|CLIENT_SECRET)\w*\s*[:=]\s*)(?P<value>['\"`]?\S+['\"`]?)"
)
_BEARER = re.compile(r"\bBearer\s+\S+", re.IGNORECASE)
_AWS_ACCESS_KEY = re.compile(r"\bAKIA[0-9A-Z]{16}\b")


def redact(text: str) -> str:
    text = _CONNECTION_STRING.sub(REDACTED, text)
    text = _BEARER.sub(f"Bearer {REDACTED}", text)
    text = _AWS_ACCESS_KEY.sub(REDACTED, text)
    text = _SECRET_ASSIGNMENT.sub(lambda m: m.group("prefix") + REDACTED, text)
    return text
