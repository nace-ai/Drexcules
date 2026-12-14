"""Files that hold secrets by convention (a .env, a private key, credentials).

What is in them never reaches a model, the journal or the screen through what the harness opens itself: a look at a
named file, a search. A dotenv file is shown as the names it sets, so the agent knows a key is there and can load it
into a command without reading it. A command that touches one, or a secret-named variable, is put to System 1's
guard, which judges whether it would print them.
"""

from __future__ import annotations

import re

DOTENV = re.compile(r"(?:^|/)\.env(?:\.[\w.-]+|rc)?$", re.I)
SECRET = re.compile(
    r"(?:^|/)(?:\.netrc|\.pypirc|\.git-credentials|\.npmrc|\.yarnrc(?:\.yml)?|credentials(?:\.(?:json|ya?ml))?"
    r"|\.docker/config\.json|\.kube/config|\.config/gh/hosts\.yml|application_default_credentials\.json"
    r"|id_(?:rsa|dsa|ecdsa|ed25519)|[^/]+\.(?:pem|key|p12|pfx|p8|kdbx|keystore))$",
    re.I,
)
SAMPLE = re.compile(r"\.(?:example|sample|template|dist)$", re.I)
ASSIGNED = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")
SECRET_VAR = re.compile(r"\$\{?[A-Za-z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL)", re.I)
LOADED = "{path} holds secrets: only the names it sets are shown. A command loads them with `set -a; . {path}; set +a`."


def secret(path: str) -> bool:
    path = path.replace("\\", "/")
    return bool(SECRET.search(path) or (DOTENV.search(path) and not SAMPLE.search(path)))


def dotenv(path: str) -> bool:
    return bool(DOTENV.search(path.replace("\\", "/"))) and not SAMPLE.search(path)


def names_only(text: str) -> list[str]:
    """A secret file as the names it sets, each value hidden: no other line of it, as a comment may hold a key."""
    return [f"{m[1]}=<hidden>" for line in text.splitlines() if (m := ASSIGNED.match(line))]


def touched(command: str) -> bool:
    """Whether a command names a secret file or expands a secret-named variable."""
    words = re.split(r"[\s'\"`<>|;&()]+", command)
    return bool(SECRET_VAR.search(command)) or any(secret(w) for w in words if w)
