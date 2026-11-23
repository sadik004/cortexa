"""Native Cryptographic SHA-256 Proof-of-Work (PoW) Leading-Zero Bit Puzzle Solver."""

from __future__ import annotations





from dataclasses import dataclass

import hashlib









@dataclass(frozen=True)

class PoWSolution:

    challenge_prefix: str

    nonce: int

    digest_hex: str

    difficulty_bits: int









class NativePoWChallengeSolver:

    """Solves SHA-256 leading-zero-bit and target-digest Proof-of-Work challenges natively in C-backed hashlib."""





    @staticmethod

    def verify_leading_zero_bits(digest_bytes: bytes, difficulty_bits: int) -> bool:

        if not isinstance(digest_bytes, (bytes, bytearray)) or len(digest_bytes) != 32:

            raise ValueError("digest_bytes must be a 32-byte SHA-256 digest")

        bits = int(difficulty_bits)

        if bits < 0 or bits > 256:

            raise ValueError("difficulty_bits must be between 0 and 256")

        if bits == 0:

            return True

        val = int.from_bytes(digest_bytes, "big")

        return (val >> (256 - bits)) == 0





    def solve_leading_zero_bits(

        self,

        challenge_prefix: str,

        difficulty_bits: int = 12,

        max_iterations: int = 2_000_000,

    ) -> PoWSolution:

        diff = int(difficulty_bits)

        if diff < 0 or diff > 256:

            raise ValueError("difficulty_bits must be between 0 and 256")

        prefix_bytes = challenge_prefix.encode("utf-8")

        for nonce in range(max(1, int(max_iterations))):

            digest = hashlib.sha256(prefix_bytes + str(nonce).encode("ascii")).digest()

            if self.verify_leading_zero_bits(digest, diff):

                return PoWSolution(

                    challenge_prefix=challenge_prefix,

                    nonce=nonce,

                    digest_hex=digest.hex(),

                    difficulty_bits=diff,

                )

        raise RuntimeError(f"PoW nonce not found within {max_iterations} iterations")
