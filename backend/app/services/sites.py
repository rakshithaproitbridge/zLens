"""Website helpers: tracking ids, domain normalisation, snippets."""
import re
import secrets
import string
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Site

_BASE62 = string.ascii_letters + string.digits
_HOSTNAME_RE = re.compile(
    r"^(localhost|(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63})$"
)


def generate_tracking_id(db: Session) -> str:
    """Public id like `zl_8Kq2mXp9LwRt` (62^12 combinations; retry on the tiny chance of a clash)."""
    for _ in range(5):
        candidate = "zl_" + "".join(secrets.choice(_BASE62) for _ in range(12))
        if db.scalar(select(Site.id).where(Site.tracking_id == candidate)) is None:
            return candidate
    raise RuntimeError("Could not generate a unique tracking id")


def normalise_domain(raw: str) -> str:
    """Accept 'https://www.Example.com/path' and return 'example.com'.

    Raises ValueError if the result is not a plausible hostname.
    """
    value = raw.strip().lower()
    if "://" not in value:
        value = "//" + value  # let urlsplit treat it as a host
    host = urlsplit(value).hostname or ""
    if host.startswith("www."):
        host = host[4:]
    if not _HOSTNAME_RE.match(host):
        raise ValueError("Enter a valid domain, e.g. example.com")
    return host


def build_snippet(base_url: str, tracking_id: str) -> str:
    return (
        f'<script defer src="{base_url}/zlens.js" '
        f'data-site-id="{tracking_id}"></script>'
    )
