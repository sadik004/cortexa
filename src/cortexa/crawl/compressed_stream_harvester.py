"""Streaming Gzip / Deflate Sitemap Index & Bulk Data Decompressor with Bomb Guard."""

from __future__ import annotations





from dataclasses import dataclass, field

import gzip

import logging

import re

import zlib


_logger = logging.getLogger(__name__)

from typing import Any, AsyncIterator, Dict, Iterable, List, Optional









SITEMAP_BLOCK_RE = re.compile(

    r"<sitemap>(?:(?!</sitemap>).)*?<loc>\s*([^<\s]+)\s*</loc>(?:(?!</sitemap>).)*?</sitemap>",

    re.IGNORECASE | re.DOTALL,

)

URL_BLOCK_RE = re.compile(

    r"<url>(?:(?!</url>).)*?<loc>\s*([^<\s]+)\s*</loc>(?:(?!</url>).)*?</url>",

    re.IGNORECASE | re.DOTALL,

)









@dataclass(frozen=True)

class SitemapParseResult:

    child_sitemaps: List[str] = field(default_factory=list)

    leaf_urls: List[str] = field(default_factory=list)

    decompressed_bytes: int = 0









class CompressedStreamHarvester:

    """Decompresses RFC 1952 GZIP streams with decompression-bomb bounds and parses XML sitemap trees."""





    def __init__(self, max_decompressed_bytes: int = 50 * 1024 * 1024) -> None:

        self.max_decompressed_bytes = max(1024, int(max_decompressed_bytes))





    def safe_decompress(self, payload: bytes) -> bytes:

        if not payload:

            return b""

        if len(payload) >= 2 and payload[:2] == b"\x1f\x8b":

            out = bytearray()

            cursor = payload

            chunk_size = 65536

            while cursor:

                if len(cursor) >= 2 and cursor[:2] == b"\x1f\x8b":

                    decompressor = zlib.decompressobj(16 + zlib.MAX_WBITS)

                else:

                    if len(out) + len(cursor) > self.max_decompressed_bytes:

                        raise ValueError("Payload exceeds max_decompressed_bytes limit")

                    out.extend(cursor)

                    break

                consumed_member = False

                for i in range(0, len(cursor), chunk_size):

                    chunk = cursor[i : i + chunk_size]

                    remaining = self.max_decompressed_bytes - len(out) + 1

                    part = decompressor.decompress(chunk, remaining)

                    out.extend(part)

                    if len(out) > self.max_decompressed_bytes:

                        raise ValueError("GZIP stream exceeded max_decompressed_bytes bomb guard")

                    if decompressor.eof:

                        consumed_member = True

                        unused_tail = decompressor.unused_data + cursor[i + chunk_size :]

                        break

                if not consumed_member:

                    out.extend(decompressor.flush())

                    if len(out) > self.max_decompressed_bytes:

                        raise ValueError("GZIP stream exceeded max_decompressed_bytes bomb guard")

                    unused_tail = decompressor.unused_data

                cursor = unused_tail

            return bytes(out)

        if not payload.lstrip()[:1] == b"<":

            for wbits in (-zlib.MAX_WBITS, zlib.MAX_WBITS):

                try:

                    dec = zlib.decompressobj(wbits)

                    out_def = bytearray(dec.decompress(payload, self.max_decompressed_bytes + 1))

                    if len(out_def) > self.max_decompressed_bytes:

                        raise ValueError("Deflate stream exceeded max_decompressed_bytes bomb guard")

                    out_def.extend(dec.flush())

                    if len(out_def) > self.max_decompressed_bytes:

                        raise ValueError("Deflate stream exceeded max_decompressed_bytes bomb guard")

                    if dec.eof:

                        return bytes(out_def)

                except zlib.error as exc:

                    _logger.debug("Deflate probe wbits=%s mismatch: %s", wbits, exc)

                    continue

        if len(payload) > self.max_decompressed_bytes:
            raise ValueError("Payload exceeds max_decompressed_bytes limit")
        return payload

    async def stream_fetch_and_decompress(
        self,
        url_or_stream: Any,
        http_client: Any = None,
        max_compressed_bytes: int = 25 * 1024 * 1024,
        max_decompressed_bytes: Optional[int] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> bytes:
        """Stream-downloads and incrementally decompresses gzip content with early-abort guards.

        Guards against:
        1. Network-layer compression bombs where compressed stream exceeds max_compressed_bytes.
        2. Memory-layer decompression bombs where inflated bytes exceed max_decompressed_bytes.
        Aborts stream download immediately upon breach, preventing full memory buffering in httpx.
        """
        limit_decompressed = (
            self.max_decompressed_bytes
            if max_decompressed_bytes is None
            else int(max_decompressed_bytes)
        )
        limit_compressed = int(max_compressed_bytes)

        out = bytearray()
        compressed_bytes_received = 0
        decompressor = None
        is_gzip = None

        def _feed_chunk(chunk: bytes) -> None:
            nonlocal compressed_bytes_received, decompressor, is_gzip
            if not chunk:
                return
            compressed_bytes_received += len(chunk)
            if compressed_bytes_received > limit_compressed:
                raise ValueError(
                    f"GZIP network stream exceeded max_compressed_bytes limit ({compressed_bytes_received} > {limit_compressed})"
                )

            if is_gzip is None:
                if len(chunk) >= 2 and chunk[:2] == b"\x1f\x8b":
                    is_gzip = True
                    decompressor = zlib.decompressobj(16 + zlib.MAX_WBITS)
                else:
                    is_gzip = False

            if is_gzip and decompressor is not None:
                remaining_quota = limit_decompressed - len(out) + 1
                part = decompressor.decompress(chunk, remaining_quota)
                out.extend(part)
                if len(out) > limit_decompressed:
                    raise ValueError(
                        f"GZIP stream exceeded max_decompressed_bytes bomb guard ({len(out)} > {limit_decompressed})"
                    )
            else:
                out.extend(chunk)
                if len(out) > limit_decompressed:
                    raise ValueError(
                        f"Stream exceeded max_decompressed_bytes bomb guard ({len(out)} > {limit_decompressed})"
                    )

        if isinstance(url_or_stream, str):
            url = url_or_stream
            req_headers = {"Accept-Encoding": "identity", **(headers or {})}
            if http_client is not None and hasattr(http_client, "stream"):
                async with http_client.stream("GET", url, headers=req_headers) as resp:
                    async for chunk in resp.aiter_bytes():
                        _feed_chunk(chunk)
            else:
                import httpx
                async with httpx.AsyncClient(timeout=30) as client:
                    async with client.stream("GET", url, headers=req_headers) as resp:
                        async for chunk in resp.aiter_bytes():
                            _feed_chunk(chunk)
        elif isinstance(url_or_stream, (bytes, bytearray, memoryview)):
            view = memoryview(url_or_stream)
            for i in range(0, len(view), 65536):
                _feed_chunk(bytes(view[i : i + 65536]))
        elif hasattr(url_or_stream, "__aiter__"):
            async for chunk in url_or_stream:
                _feed_chunk(chunk)
        elif hasattr(url_or_stream, "__iter__"):
            for chunk in url_or_stream:
                _feed_chunk(chunk)

        if decompressor is not None:
            tail = decompressor.flush()
            out.extend(tail)
            if len(out) > limit_decompressed:
                raise ValueError(
                    f"GZIP stream exceeded max_decompressed_bytes bomb guard ({len(out)} > {limit_decompressed})"
                )

        return bytes(out)





    def parse_sitemap_payload(self, raw_or_gz: bytes) -> SitemapParseResult:

        xml_bytes = self.safe_decompress(raw_or_gz)

        xml_text = xml_bytes.decode("utf-8", errors="replace")

        child_sitemaps = [m.strip() for m in SITEMAP_BLOCK_RE.findall(xml_text)]

        leaf_urls = [m.strip() for m in URL_BLOCK_RE.findall(xml_text)]

        return SitemapParseResult(

            child_sitemaps=child_sitemaps,

            leaf_urls=leaf_urls,

            decompressed_bytes=len(xml_bytes),

        )





    @staticmethod

    def compress_gzip(text: str) -> bytes:

        return gzip.compress(text.encode("utf-8"))
