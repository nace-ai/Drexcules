"""Read Python in a project without leaking its compiler warnings into the terminal."""

import ast
import threading
import warnings

# catch_warnings saves process-wide state on Python 3.12. Keep concurrent index
# workers from restoring each other's filters. Match only our synthetic source.
_parse_lock = threading.RLock()


def parse_source(text: str) -> ast.Module:
    with _parse_lock, warnings.catch_warnings():
        warnings.filterwarnings("ignore", category=SyntaxWarning, module=r"^<drexcules-source>$")
        return ast.parse(text, filename="<drexcules-source>")
