"""IETF RFC 8484 DNS-over-HTTPS (DoH) Wireformat Encoder/Decoder & Zero-Leak Hostname Resolver."""

from __future__ import annotations





import base64

from dataclasses import dataclass

import socket

import struct

from typing import List









QTYPE_A = 1
QTYPE_AAAA = 28
QTYPE_HTTPS = 65

DEFAULT_DOH_ENDPOINTS: List[str] = [
    "https://cloudflare-dns.com/dns-query",  # 1.1.1.1
    "https://dns.google/dns-query",          # 8.8.8.8
    "https://dns.quad9.net/dns-query",       # 9.9.9.9
]









@dataclass(frozen=True)

class DoHWirePacket:

    domain: str

    qtype: int

    wire_bytes: bytes

    doh_get_url: str









class RFC8484DoHResolver:

    """Encodes and decodes IETF RFC 8484 application/dns-message wireformat queries to prevent ISP DNS leaks."""





    def __init__(
        self,
        endpoint: str = "https://cloudflare-dns.com/dns-query",
        fallback_endpoints: List[str] | None = None,
    ) -> None:
        self.endpoint = endpoint.rstrip("?")
        if fallback_endpoints is not None:
            self.fallback_endpoints = [ep.rstrip("?") for ep in fallback_endpoints]
        else:
            self.fallback_endpoints = [
                ep for ep in DEFAULT_DOH_ENDPOINTS if ep.rstrip("?") != self.endpoint
            ]

    def get_failover_chain(self) -> List[str]:
        """Returns the ordered list of DoH endpoints for failover."""
        chain = [self.endpoint]
        for ep in self.fallback_endpoints:
            if ep not in chain:
                chain.append(ep)
        return chain

    async def resolve_with_failover(
        self,
        domain: str,
        qtype: int = QTYPE_A,
        http_client: Any = None,
        timeout_per_endpoint: float = 6.0,
    ) -> tuple[List[str], str]:
        """Queries DoH endpoints in sequence (1.1.1.1 -> 8.8.8.8 -> 9.9.9.9) until a successful response is received.

        Returns (resolved_ips, successful_endpoint).
        """
        import httpx

        chain = self.get_failover_chain()
        last_error = None

        for ep in chain:
            query = self.build_doh_query(domain, qtype=qtype)
            wire_b64 = base64.urlsafe_b64encode(query.wire_bytes).rstrip(b"=").decode("ascii")
            doh_url = f"{ep}?dns={wire_b64}"
            headers = {"accept": "application/dns-message", "User-Agent": "CortexaDoH/1.0"}

            try:
                if http_client is not None and hasattr(http_client, "get"):
                    resp = await http_client.get(doh_url, headers=headers)
                else:
                    async with httpx.AsyncClient(timeout=timeout_per_endpoint) as client:
                        resp = await client.get(doh_url, headers=headers)

                if resp.status_code == 200:
                    if qtype == QTYPE_AAAA:
                        records = self.parse_aaaa_records_from_response(resp.content)
                    else:
                        records = self.parse_a_records_from_response(resp.content)
                    return records, ep
            except Exception as exc:
                last_error = exc
                continue

        if last_error is not None:
            raise RuntimeError(f"All DoH endpoints failed in chain {chain}: {last_error}")
        return [], ""





    @staticmethod

    def encode_qname(domain: str) -> bytes:

        raw_domain = (domain or "").strip()

        clean = raw_domain[:-1] if raw_domain.endswith(".") else raw_domain

        if not clean:

            raise ValueError("Empty domain name")

        parts = clean.split(".")

        out = bytearray()

        for label in parts:

            if not label:

                raise ValueError(f"Empty DNS label in domain: {domain}")

            if len(label) > 63:

                raise ValueError(f"DNS label exceeds 63 bytes: {label}")

            try:

                raw = label.encode("idna")

            except Exception:

                raise ValueError(f"DNS label exceeds 63 bytes: {label}")

            if len(raw) > 63:

                raise ValueError(f"DNS label exceeds 63 bytes: {label}")

            out.append(len(raw))

            out.extend(raw)

        out.append(0)

        return bytes(out)





    def build_doh_query(self, domain: str, qtype: int = QTYPE_A) -> DoHWirePacket:

        header = struct.pack(">HHHHHH", 0, 0x0100, 1, 0, 0, 0)

        question = self.encode_qname(domain) + struct.pack(">HH", int(qtype), 1)

        wire = header + question

        b64_param = base64.urlsafe_b64encode(wire).rstrip(b"=").decode("ascii")

        url = f"{self.endpoint}?dns={b64_param}"

        return DoHWirePacket(

            domain=domain, qtype=int(qtype), wire_bytes=wire, doh_get_url=url

        )





    @staticmethod

    def build_minimal_a_response(query_wire: bytes, ipv4_str: str, ttl: int = 300) -> bytes:

        tx_id = struct.unpack(">H", query_wire[:2])[0]

        header = struct.pack(">HHHHHH", tx_id, 0x8180, 1, 1, 0, 0)

        question = query_wire[12:]

        rdata = socket.inet_aton(ipv4_str)

        answer = struct.pack(">HHHIH", 0xC00C, QTYPE_A, 1, int(ttl), 4) + rdata

        return header + question + answer





    @staticmethod
    def _advance_dns_name(resp_wire: bytes, offset: int) -> int:
        n = len(resp_wire)
        pos = offset
        hops = 0
        while True:
            if pos >= n:
                raise ValueError("Truncated DNS name in wire packet")
            length = resp_wire[pos]
            if length == 0:
                return pos + 1
            if (length & 0xC0) == 0xC0:
                if pos + 2 > n:
                    raise ValueError("Truncated DNS compression pointer")
                ptr = ((length & 0x3F) << 8) | resp_wire[pos + 1]
                if ptr >= n:
                    raise ValueError("Out-of-bounds DNS compression pointer")
                hops += 1
                if hops > 16:
                    raise ValueError("DNS compression pointer loop exceeded 16 hops")
                return pos + 2
            if length > 63 or pos + 1 + length > n:
                raise ValueError("Malformed or truncated DNS label length")
            pos += 1 + length

    @classmethod

    def parse_a_records_from_response(cls, resp_wire: bytes) -> List[str]:

        if len(resp_wire) < 12:

            raise ValueError("DNS response too short")

        qdcount, ancount = struct.unpack(">HH", resp_wire[4:8])

        offset = 12

        for _ in range(qdcount):

            offset = cls._advance_dns_name(resp_wire, offset)

            if offset + 4 > len(resp_wire):

                raise ValueError("Truncated DNS question section")

            offset += 4





        ips: List[str] = []

        for _ in range(ancount):

            offset = cls._advance_dns_name(resp_wire, offset)

            if offset + 10 > len(resp_wire):

                raise ValueError("Truncated DNS resource record header")

            rtype, rclass, _, rdlen = struct.unpack(

                ">HHIH", resp_wire[offset : offset + 10]

            )

            offset += 10

            if offset + rdlen > len(resp_wire):

                raise ValueError("Truncated DNS resource record rdata")

            rdata = resp_wire[offset : offset + rdlen]

            offset += rdlen

            if rtype == QTYPE_A and rclass == 1 and len(rdata) == 4:
                ips.append(socket.inet_ntoa(rdata))

        return ips

    @staticmethod
    def build_minimal_aaaa_response(query_wire: bytes, ipv6_str: str, ttl: int = 300) -> bytes:
        tx_id = struct.unpack(">H", query_wire[:2])[0]
        header = struct.pack(">HHHHHH", tx_id, 0x8180, 1, 1, 0, 0)
        question = query_wire[12:]
        rdata = socket.inet_pton(socket.AF_INET6, ipv6_str)
        answer = struct.pack(">HHHIH", 0xC00C, QTYPE_AAAA, 1, int(ttl), 16) + rdata
        return header + question + answer

    @classmethod
    def parse_aaaa_records_from_response(cls, resp_wire: bytes) -> List[str]:
        if len(resp_wire) < 12:
            raise ValueError("DNS response too short")

        qdcount, ancount = struct.unpack(">HH", resp_wire[4:8])
        offset = 12

        for _ in range(qdcount):
            offset = cls._advance_dns_name(resp_wire, offset)
            if offset + 4 > len(resp_wire):
                raise ValueError("Truncated DNS question section")
            offset += 4

        ips: List[str] = []
        for _ in range(ancount):
            offset = cls._advance_dns_name(resp_wire, offset)
            if offset + 10 > len(resp_wire):
                raise ValueError("Truncated DNS resource record header")

            rtype, rclass, _, rdlen = struct.unpack(
                ">HHIH", resp_wire[offset : offset + 10]
            )
            offset += 10

            if offset + rdlen > len(resp_wire):
                raise ValueError("Truncated DNS resource record rdata")

            rdata = resp_wire[offset : offset + rdlen]
            offset += rdlen

            if rtype == QTYPE_AAAA and rclass == 1 and len(rdata) == 16:
                ips.append(socket.inet_ntop(socket.AF_INET6, rdata))

        return ips
