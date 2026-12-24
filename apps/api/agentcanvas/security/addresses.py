"""Which IP addresses count as public: the one check every outbound connection uses (RT-15).

`ipaddress`'s `is_global` alone is not enough. Several IPv6 forms carry an IPv4 address that the network delivers
to: NAT64 (64:ff9b::/96 is "global", yet 64:ff9b::a9fe:a9fe reaches 169.254.169.254 through a NAT64 gateway),
IPv4-compatible (::a.b.c.d), IPv4-mapped (::ffff:a.b.c.d), 6to4 (2002::/16) and Teredo (2001::/32). An address is
public only when it and the IPv4 address inside it, if any, both are. Shipped with exports: standard library only.
"""

from __future__ import annotations

import asyncio
import ipaddress
from collections.abc import Sequence
from itertools import zip_longest

IP = ipaddress.IPv4Address | ipaddress.IPv6Address
NAT64 = (ipaddress.ip_network("64:ff9b::/96"), ipaddress.ip_network("64:ff9b:1::/48"))
_COMPATIBLE = ipaddress.ip_network("::/96")
# cloud metadata addresses that are not link-local: AWS's IPv6 one (IPv4's is link-local) and Alibaba Cloud's
METADATA = (ipaddress.ip_network("fd00:ec2::254/128"), ipaddress.ip_network("100.100.100.200/32"))


def parse(address: str) -> IP:
    """An address as a resolver or a URL gives it: brackets and an IPv6 zone (`%eth0`) are dropped."""
    return ipaddress.ip_address(address.strip().strip("[]").split("%")[0])


def embedded_ipv4(ip: IP) -> ipaddress.IPv4Address | None:
    """The IPv4 address an IPv6 address carries (mapped, compatible, NAT64, 6to4 or Teredo), or None."""
    if isinstance(ip, ipaddress.IPv4Address):
        return None
    if ip.ipv4_mapped is not None:
        return ip.ipv4_mapped
    if ip.sixtofour is not None:
        return ip.sixtofour
    if ip.teredo is not None:
        return ip.teredo[1]  # the client's address
    low32 = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
    if any(ip in net for net in NAT64):
        return low32
    if ip in _COMPATIBLE and int(ip) > 1:  # not :: or ::1, which have their own meaning
        return low32
    return None


def effective(address: str | IP) -> IP:
    """The address a connection really reaches: the embedded IPv4 address when there is one."""
    ip = parse(address) if isinstance(address, str) else address
    return embedded_ipv4(ip) or ip


def is_public(address: str | IP) -> bool:
    """A globally reachable unicast address, also counting the IPv4 address inside an IPv6 one."""
    ip = parse(address) if isinstance(address, str) else address
    inner = embedded_ipv4(ip)
    for candidate in (ip, inner) if inner is not None else (ip,):
        if not candidate.is_global or candidate.is_multicast:
            return False
    return True


def is_metadata(address: str | IP) -> bool:
    """Link-local (cloud metadata services: 169.254.169.254), unspecified or a metadata address, also inside an IPv6
    one: never reachable, even where private addresses are allowed. From a server it hands out the node's cloud
    credentials."""
    ip = effective(address)
    return ip.is_link_local or ip.is_unspecified or any(ip in net for net in METADATA)


# ------------------------------------------------------------- a name with more than one address ----
# A name may have an IPv6 and an IPv4 address of which only one is reachable from here (Docker Desktop's
# host.docker.internal; a server without an IPv6 route). A client given the name tries them all; one given a single
# checked address has to be given one that answers.
MAX_TRIES = 4
TRY_S = 2.0  # how long one address may take before the next one's turn; the last one may take all that is left


def in_turn(addresses: Sequence[str]) -> list[str]:
    """The addresses to try, at most `MAX_TRIES`: the resolver's order, each family in turn, so that one family that
    does not work here cannot use up every try."""
    unique = list(dict.fromkeys(addresses))
    if not unique:
        return []
    first = ":" in unique[0]
    same = [a for a in unique if (":" in a) == first]
    other = [a for a in unique if (":" in a) != first]
    return [a for pair in zip_longest(same, other) for a in pair if a is not None][:MAX_TRIES]


async def answering(addresses: Sequence[str], port: int, wait: float = TRY_S) -> str:
    """The first of `addresses` (already checked) that takes a connection, for a client that is given one address. Only
    asked when there are both IPv6 and IPv4 ones: otherwise, or when none answers, the first."""
    tries = in_turn(addresses)
    if len({":" in a for a in tries}) < 2:
        return tries[0]
    for address in tries:
        try:
            _, writer = await asyncio.wait_for(asyncio.open_connection(address, port), wait)
        except OSError:  # refused, no route, or too slow (TimeoutError is one)
            continue
        writer.close()
        return address
    return tries[0]
