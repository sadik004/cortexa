"""RFC 3986 URL Canonicalizer & 64-Bit Charikar SimHash 4-Band LSH Deduplicator."""
from __future__ import annotations

import hashlib
import re
from typing import Dict, List, Optional, Set, Tuple
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

_TRACKING_PARAMS = frozenset(
    {
        "utm_source",
        "utm_medium",
        "utm_campaign",
        "utm_term",
        "utm_content",
        "utm_id",
        "fbclid",
        "gclid",
        "msclkid",
        "dclid",
        "twclid",
        "_ga",
        "_gl",
        "mc_cid",
        "mc_eid",
        "ref",
        "ref_src",
        "spm",
        "sessionid",
        "phpsessid",
    }
)


def canonicalize_url(url: str, base_url: Optional[str] = None) -> str:
    """Canonicalize URL per RFC 3986 and strip tracking query parameters."""
    raw = (url or "").strip()
    if not raw:
        return ""
    resolved = urljoin(base_url, raw) if base_url else raw
    parts = urlsplit(resolved)
    scheme = (parts.scheme or "https").lower()
    netloc = parts.netloc.lower()

    if netloc.endswith(":80") and scheme == "http":
        netloc = netloc[:-3]
    elif netloc.endswith(":443") and scheme == "https":
        netloc = netloc[:-4]

    path = re.sub(r"/+", "/", parts.path or "/")
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")

    filtered_q = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=False)
        if k.lower() not in _TRACKING_PARAMS and not k.lower().startswith("utm_")
    ]
    filtered_q.sort(key=lambda item: (item[0], item[1]))
    query_str = urlencode(filtered_q, doseq=True)
    return urlunsplit((scheme, netloc, path, query_str, ""))


_TOKEN_RE = re.compile(r"[^\W_]+", flags=re.UNICODE)
_CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]+")
_BIT_MASKS = [1 << i for i in range(64)]


def compute_simhash_64(text: str, shingle_size: int = 2) -> int:
    """Compute 64-bit Charikar SimHash fingerprint over Unicode word & CJK shingles."""
    raw = (text or "").lower()
    raw_tokens = _TOKEN_RE.findall(raw)
    tokens: List[str] = []
    for tok in raw_tokens:
        if _CJK_RUN_RE.fullmatch(tok) and len(tok) >= 2:
            tokens.extend(tok[i : i + 2] for i in range(len(tok) - 1))
        else:
            tokens.append(tok)
    if not tokens:
        return 0
    n = len(tokens)
    shingles = (
        [" ".join(tokens)]
        if n < shingle_size
        else [" ".join(tokens[i : i + shingle_size]) for i in range(n - shingle_size + 1)]
    )
    v = [0] * 64
    for sh in shingles:
        digest = hashlib.blake2b(sh.encode("utf-8"), digest_size=8).digest()
        h = int.from_bytes(digest, byteorder="big", signed=False)
        for bit_idx, mask in enumerate(_BIT_MASKS):
            if h & mask:
                v[bit_idx] += 1
            else:
                v[bit_idx] -= 1
    fp = 0
    for bit_idx, mask in enumerate(_BIT_MASKS):
        if v[bit_idx] > 0:
            fp |= mask
    return fp


def hamming_distance_64(hash_a: int, hash_b: int) -> int:
    """Compute 64-bit Hamming distance between two integer fingerprints."""
    return ((int(hash_a) ^ int(hash_b)) & ((1 << 64) - 1)).bit_count()


class SimHashDeduplicator:
    """4-Band LSH indexed 64-bit SimHash near-duplicate detector & URL canonical deduplicator."""

    def __init__(self, max_hamming_distance: int = 3) -> None:
        self.max_hamming_distance = int(max_hamming_distance)
        self._seen_urls: Set[str] = set()
        self._hashes: List[Tuple[int, str]] = []
        self._bands: Dict[Tuple[int, int], List[int]] = {}

    def mark_url_seen(self, url: str, base_url: Optional[str] = None) -> Tuple[bool, str]:
        """Record canonicalized URL and return (already_seen, canonical_url)."""
        canon = canonicalize_url(url, base_url=base_url)
        if canon in self._seen_urls:
            return (True, canon)
        self._seen_urls.add(canon)
        return (False, canon)

    def check_and_add_content(
        self,
        text: str,
        url: str = "",
        max_hamming_distance: Optional[int] = None,
    ) -> Tuple[bool, int, int, Optional[str]]:
        """Check for near-duplicate content fingerprint using 4-band LSH indexing."""
        threshold = self.max_hamming_distance if max_hamming_distance is None else int(max_hamming_distance)
        sh = compute_simhash_64(text)

        candidates: Set[int] = set()
        for band_idx in range(4):
            band_val = (sh >> (band_idx * 16)) & 0xFFFF
            for cand_idx in self._bands.get((band_idx, band_val), ()):
                candidates.add(cand_idx)

        iterable_indices = candidates if threshold <= 3 else range(len(self._hashes))
        min_dist = 65
        matched_url: Optional[str] = None
        for idx in iterable_indices:
            existing_hash, existing_url = self._hashes[idx]
            dist = hamming_distance_64(sh, existing_hash)
            if dist < min_dist:
                min_dist = dist
                matched_url = existing_url
            if dist <= threshold:
                return (True, sh, dist, existing_url)

        new_idx = len(self._hashes)
        self._hashes.append((sh, url))
        for band_idx in range(4):
            band_val = (sh >> (band_idx * 16)) & 0xFFFF
            self._bands.setdefault((band_idx, band_val), []).append(new_idx)
        return (False, sh, (0 if min_dist == 65 else min_dist), matched_url)
