"""Creative Commons licence URLs to `catalog.licenses` codes. Pure functions, no I/O."""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

_HOSTS = {"creativecommons.org", "www.creativecommons.org"}
_LICENCE_PATH = re.compile(
    r"/licenses/(?P<kind>by|by-sa|by-nd|by-nc|by-nc-sa|by-nc-nd|by-nd-nc)/(?P<version>\d\.\d)"
    r"(?:/(?P<jurisdiction>[a-z]{2}|igo|scotland))?"
    r"(?:/(?:deed|legalcode)(?:\.[a-z_-]+)?)?/?",
    re.IGNORECASE,
)
_CC0_PATH = re.compile(
    r"/publicdomain/zero/1\.0(?:/(?:deed|legalcode)(?:\.[a-z_-]+)?)?/?", re.IGNORECASE
)


@dataclass(frozen=True, slots=True)
class Licence:
    code: str  # key of catalog.licenses, e.g. "CC-BY-SA-3.0"
    url: str  # the licence the artist chose, including a national version such as ".../3.0/fr/"
    label: str  # for people, e.g. "CC BY-SA 3.0 FR"


def normalise_licence_url(url: str) -> Licence | None:
    """Return the licence, or None when the URL is not a CC BY-family or CC0 licence.

    National versions share the code of the international text, because their conditions are the
    same kind. Their own URL is kept, because that is the text the artist actually chose.
    """
    try:
        parts = urlsplit(url.strip())
        host = parts.hostname
    except ValueError:
        return None
    if parts.scheme not in {"http", "https"} or host not in _HOSTS:
        return None
    if _CC0_PATH.fullmatch(parts.path):
        return Licence("CC0-1.0", "https://creativecommons.org/publicdomain/zero/1.0/", "CC0 1.0")
    match = _LICENCE_PATH.fullmatch(parts.path)
    if match is None:
        return None
    slug = match["kind"].lower()
    kind = "BY-NC-ND" if slug == "by-nd-nc" else slug.upper()
    version = match["version"]
    jurisdiction = (match["jurisdiction"] or "").lower()
    return Licence(
        code=f"CC-{kind}-{version}",
        url=f"https://creativecommons.org/licenses/{slug}/{version}/"
        + (f"{jurisdiction}/" if jurisdiction else ""),
        label=f"CC {kind} {version}" + (f" {jurisdiction.upper()}" if jurisdiction else ""),
    )
