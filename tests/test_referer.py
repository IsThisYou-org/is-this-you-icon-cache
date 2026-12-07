import re

import pytest
from referer import nginx_map_entry, referer_domain

_PREVIOUS = '    "~*^https?://([a-z0-9-]+\\.)*isthisyou\\.org(:[0-9]+)?(/.*)?$" 1;'


def _compiled(value):
    line = nginx_map_entry(value).strip()
    assert line.endswith('" 1;')
    expression = line[len('"~*'):-len('" 1;')]
    return re.compile(expression, re.IGNORECASE)


def test_default_domain_is_the_previous_map_line():
    assert nginx_map_entry(None) == _PREVIOUS
    assert nginx_map_entry("") == _PREVIOUS
    assert nginx_map_entry("   ") == _PREVIOUS
    assert referer_domain(None) == "isthisyou.org"


def test_non_default_domain_escapes_every_dot():
    line = nginx_map_entry("example.co.uk")
    assert r"example\.co\.uk" in line
    assert "isthisyou" not in line
    assert nginx_map_entry("Example.ORG") == nginx_map_entry("example.org")


def test_example_org_allows_that_domain_and_its_subdomains():
    pattern = _compiled("example.org")
    assert pattern.search("https://example.org")
    assert pattern.search("https://example.org/")
    assert pattern.search("https://example.org:443/a")
    assert pattern.search("http://www.example.org/search?q=1")
    assert pattern.search("https://WWW.EXAMPLE.ORG/a")
    assert pattern.search("https://icons.example.org/path")
    assert not pattern.search("https://isthisyou.org/")
    assert not pattern.search("https://notexample.org/")
    assert not pattern.search("https://example.org.evil.com/")
    assert not pattern.search("https://evil.example/page")
    assert not pattern.search("https://examplexorg/")


@pytest.mark.parametrize(
    "value",
    [
        "isthisyou.org,evil.com",
        "example.org other.org",
        "isthisyou.org.",
        ".example.org",
        "..",
        "-bad.com",
        "ex_ample.org",
        "https://example.org",
        "example.org/path",
    ],
)
def test_rejects_anything_but_one_domain(value):
    with pytest.raises(ValueError):
        nginx_map_entry(value)
