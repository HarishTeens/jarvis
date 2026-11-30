"""Opens a tab in the operator's default browser. Opening an address sends it to that site,
so only plain web addresses are opened, and the screen shows each one in full."""

from __future__ import annotations

import re
import subprocess
import sys
import webbrowser
from urllib.parse import quote_plus, urlsplit, urlunsplit

from .hub import HubError

SEARCH = "https://www.google.com/search?q="
URL_CHARS = 1000  # an address that is longer is likely to carry data
SEARCH_CHARS = 200
HERE = ("localhost", "127.0.0.1")


def address(wanted: str) -> str:
    """What was asked for as a web address, with https:// when no kind was given (http://
    for this computer). Raises for anything that is not a plain web address."""
    url = wanted.strip()
    if not url or len(url) > URL_CHARS:
        raise HubError(f"An address is 1 to {URL_CHARS} characters.")
    if re.search(r"[\s\\\x00-\x1f\x7f]", url):
        raise HubError("An address has no spaces, backslashes or control characters.")
    if not re.match(r"[a-z][a-z0-9+.-]*://", url, re.IGNORECASE):
        local = url.split("/")[0].split(":")[0].lower() in HERE
        url = f"{'http' if local else 'https'}://{url}"
    try:
        parts = urlsplit(url)
        host, _ = parts.hostname or "", parts.port  # the port is checked as it is read
    except ValueError:
        raise HubError("That is not a web address.") from None
    if parts.scheme.lower() not in ("http", "https"):
        raise HubError("Only http and https addresses can be opened.")
    if parts.username is not None or parts.password is not None:
        # "https://google.com@evil.example" goes to evil.example
        raise HubError("An address with a user name or password in it is not opened.")
    if not host.isascii():
        # letters of other alphabets can make a name look like another site's
        raise HubError("A site name with letters outside English is not opened.")
    if host not in HERE and not re.fullmatch(r"([a-z0-9_-]+\.)+[a-z0-9-]{2,}", host):
        raise HubError(f"{host or 'That'} is not a site name. Give the whole address.")
    return urlunsplit(parts)


def search(query: str) -> str:
    """The address of a web search."""
    query = " ".join(query.split())
    if not query or len(query) > SEARCH_CHARS:
        raise HubError(f"A search is 1 to {SEARCH_CHARS} characters.")
    return SEARCH + quote_plus(query)


def launch(url: str) -> None:
    """Opens a checked address. Blocks until the browser has it."""
    try:
        if sys.platform == "darwin":
            # an argument of its own: no shell and no script reads the address
            subprocess.run(["open", url], check=True, capture_output=True, timeout=15)
        elif not webbrowser.open_new_tab(url):
            raise HubError("No browser could be opened.")
    except (OSError, subprocess.SubprocessError) as error:
        raise HubError(f"The browser did not open: {type(error).__name__}.") from None
