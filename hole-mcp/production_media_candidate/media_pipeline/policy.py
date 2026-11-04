from __future__ import annotations

import ipaddress
import re
import socket
from dataclasses import dataclass, field
from urllib.parse import urlsplit


class MediaError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


HOST = re.compile(r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?$")
BLOCK_V4 = tuple(ipaddress.ip_network(x) for x in (
    "0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16",
    "172.16.0.0/12", "192.0.0.0/24", "192.0.2.0/24", "192.88.99.0/24", "192.168.0.0/16",
    "198.18.0.0/15", "198.51.100.0/24", "203.0.113.0/24", "224.0.0.0/4", "240.0.0.0/4"))
BLOCK_V6 = tuple(ipaddress.ip_network(x) for x in (
    "::/96", "::ffff:0:0/96", "64:ff9b::/96", "64:ff9b:1::/48", "100::/64",
    "2001::/23", "2001:db8::/32", "2002::/16", "3fff::/20", "5f00::/16",
    "fc00::/7", "fe80::/10", "fec0::/10", "ff00::/8"))
V6_UNICAST = ipaddress.ip_network("2000::/3")


def public_ip(value):
    try:
        if not isinstance(value, str) or "%" in value:
            raise ValueError()
        address = ipaddress.ip_address(value)
    except ValueError:
        raise MediaError("invalid_dns_address") from None
    blocks = BLOCK_V4 if address.version == 4 else BLOCK_V6
    if (not address.is_global or address.is_private or address.is_loopback or address.is_link_local or
            address.is_multicast or address.is_reserved or address.is_unspecified or
            any(address in network for network in blocks) or
            (address.version == 6 and address not in V6_UNICAST)):
        raise MediaError("non_public_dns_address")
    return address


@dataclass(frozen=True)
class Endpoint:
    family: int
    address: str


def validate_endpoints(answers):
    if not isinstance(answers, (list, tuple)) or not 1 <= len(answers) <= 16:
        raise MediaError("dns_answer_limit")
    result = []
    for answer in answers:
        if not isinstance(answer, Endpoint):
            raise MediaError("invalid_dns_answer")
        address = public_ip(answer.address)
        expected_family = socket.AF_INET if address.version == 4 else socket.AF_INET6
        if answer.family != expected_family:
            raise MediaError("dns_address_family_mismatch")
        normalized = Endpoint(answer.family, str(address))
        if normalized not in result:
            result.append(normalized)
    return tuple(result)


@dataclass(frozen=True)
class Destination:
    host: str
    host_header: str
    target: str = field(repr=False)  # signed query/path must never enter logs
    url: str = field(repr=False)


class ExactHosts:
    def __init__(self, hosts):
        if not isinstance(hosts, (tuple, list, set, frozenset)):
            raise MediaError("exact_host_allowlist_required")
        for host in hosts:
            if not isinstance(host, str) or not HOST.fullmatch(host) or host != host.lower():
                raise MediaError("invalid_operator_host_allowlist")
        self.hosts = frozenset(hosts)

    def destination(self, url):
        if (not isinstance(url, str) or len(url) > 8192 or not url.isascii() or
                any(ord(ch) <= 32 or ord(ch) == 127 for ch in url) or "\\" in url):
            raise MediaError("invalid_media_url")
        try:
            parts = urlsplit(url)
            host, port = parts.hostname, parts.port
            if (parts.scheme != "https" or not host or not HOST.fullmatch(host) or
                    parts.username is not None or parts.password is not None or
                    port not in (None, 443) or parts.fragment or host not in self.hosts):
                raise MediaError("media_destination_not_allowed")
            # No IP literal, local hostname, wildcard, suffix/substring matching,
            # escaped authority, alternate port or caller-selected proxy.
            if "%" in parts.netloc or "@" in parts.netloc:
                raise MediaError("media_destination_not_allowed")
            target = parts.path or "/"
            if not target.startswith("/") or target.startswith("//"):
                raise MediaError("invalid_media_target")
            if parts.query:
                target += "?" + parts.query
            return Destination(host, parts.netloc, target, url)
        except ValueError:
            raise MediaError("invalid_media_url") from None


@dataclass(frozen=True)
class Limits:
    max_bytes: int = 64 * 1024 * 1024
    total_seconds: float = 60
    idle_seconds: float = 10
    dns_seconds: float = 3
    connect_seconds: float = 5
    max_redirects: int = 3
    header_bytes: int = 16384
    chunk_bytes: int = 65536

    def __post_init__(self):
        if type(self.max_bytes) is not int or not 1 <= self.max_bytes <= 512 * 1024 * 1024:
            raise MediaError("invalid_byte_limit")
        for value in (self.total_seconds, self.idle_seconds, self.dns_seconds, self.connect_seconds):
            if type(value) not in (float, int) or not 0 < value <= 300:
                raise MediaError("invalid_time_limit")
        if type(self.max_redirects) is not int or not 0 <= self.max_redirects <= 5:
            raise MediaError("invalid_redirect_limit")
        if type(self.header_bytes) is not int or not 1024 <= self.header_bytes <= 32768:
            raise MediaError("invalid_header_limit")
        if type(self.chunk_bytes) is not int or not 1 <= self.chunk_bytes <= 1048576:
            raise MediaError("invalid_chunk_limit")
