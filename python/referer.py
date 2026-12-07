"""The one site whose pages may send a Referer.

`start_nginx` writes the nginx map from `nginx_map_entry`. One DNS name, and
its subdomains. Dots are escaped so they stay literal in the regular expression.
"""

from names import is_valid_dns_name

_DEFAULT = "isthisyou.org"


def referer_domain(value: str | None) -> str:
    """`REFERER_DOMAIN`, or `isthisyou.org` when it is missing or blank."""
    text = "" if value is None else value.strip().lower()
    if not text:
        return _DEFAULT
    if not is_valid_dns_name(text):
        raise ValueError("bad referer domain")
    return text


def nginx_map_entry(value: str | None) -> str:
    """One `map` line: the domain and any subdomain, in nginx syntax."""
    escaped = referer_domain(value).replace(".", r"\.")
    return ('    "~*^https?://([a-z0-9-]+\\.)*' + escaped + '(:[0-9]+)?(/.*)?$" 1;')
