"""Name validation. The caller is supposed to have lowercased and punycoded already."""

import pytest
from names import is_valid_dns_name

_VALID = [
    "example.com",
    "a",
    "a-b.example",
    "a--b.example",
    "xn--bcher-kva.example",
    "123.example",
    "a" * 63,
    "a" * 63 + "." + "b" * 63 + "." + "c" * 61,
]

_INVALID = [
    "",
    "Example.COM",
    "example.com.",
    ".example.com",
    "example..com",
    "..",
    ".",
    "-a.com",
    "a-.com",
    "ex_ample.com",
    "bücher.example",
    " ",
    "*.example.com",
    "example.com/foo",
    "example.com:443",
    "a" * 64,
    "a" * 254,
    "example.com ",
    "example.com\n",
]


@pytest.mark.parametrize("name", _VALID)
def test_accepts_normalised_ldh_names(name):
    assert is_valid_dns_name(name)


@pytest.mark.parametrize("name", _INVALID)
def test_rejects_anything_else(name):
    assert not is_valid_dns_name(name)


def test_rejects_non_strings():
    assert not is_valid_dns_name(None)
    assert not is_valid_dns_name(b"example.com")
