"""Refuse connections to addresses that are not public unicast."""

import ipaddress
import socket

# NAT64 embeds an IPv4 address in the last four bytes (RFC 6052, RFC 8215).
_NAT64 = (
    ipaddress.ip_network("64:ff9b::/96"),
    ipaddress.ip_network("64:ff9b:1::/48"),
)


class UnsafeAddress(Exception):
    """A resolved address is loopback, private, link-local, or otherwise not public."""


class NameNotFound(Exception):
    """The host name does not exist."""


class ResolveFailed(Exception):
    """The resolver did not answer. The caller should not cache a miss."""


def is_public_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    ip = _canonical(ip)
    # IPv4 multicast reports is_global in current Python, so it is listed on its own.
    return not (ip.is_multicast or ip.is_unspecified or ip.is_loopback or ip.is_link_local or ip.is_private
                or ip.is_reserved or not ip.is_global)


def _canonical(ip: ipaddress.IPv4Address | ipaddress.IPv6Address):
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return ip.ipv4_mapped
        for network in _NAT64:
            if ip in network:
                return ipaddress.IPv4Address(ip.packed[-4:])
    return ip


def ascii_host(host: str) -> str:
    text = host.strip().rstrip(".").lower()
    if not text or any(ord(char) <= 32 or ord(char) == 127 for char in text):
        raise UnsafeAddress()
    try:
        ipaddress.ip_address(text)
    except ValueError:
        pass
    else:
        return text
    try:
        return text.encode("idna").decode("ascii")
    except UnicodeError:
        raise UnsafeAddress() from None


def resolve_public(host: str, port: int) -> tuple[str, list[tuple[int, tuple]]]:
    """Resolve ``host`` and return ``(ascii host, [(family, sockaddr), ...])``.

    Every address must be public. A mix of public and non-public answers is refused.
    """
    encoded = ascii_host(host)
    try:
        infos = socket.getaddrinfo(encoded, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        if exc.errno in (socket.EAI_NONAME, getattr(socket, "EAI_NODATA", -1)):
            raise NameNotFound() from None
        raise ResolveFailed() from None
    if not infos:
        raise NameNotFound()

    chosen = []
    for family, _socktype, _proto, _canon, sockaddr in infos:
        ip_text = str(sockaddr[0]).split("%", 1)[0]
        try:
            ip = ipaddress.ip_address(ip_text)
        except ValueError:
            raise UnsafeAddress() from None
        if not is_public_ip(ip):
            raise UnsafeAddress()
        chosen.append((family, sockaddr))
    return encoded, chosen
