"""Reject addresses that are not globally reachable.

Used before every TCP connection, including the address a redirect resolves to.
"""

import ipaddress


def is_public_address(value: str) -> bool:
    """True when `value` is a global unicast address we are willing to connect to."""
    text = value.split("%", 1)[0]
    try:
        address = ipaddress.ip_address(text)
    except ValueError:
        return False
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    blocked = (address.is_multicast or address.is_unspecified or address.is_loopback or address.is_link_local
               or address.is_private or address.is_reserved or not address.is_global)
    return not blocked
