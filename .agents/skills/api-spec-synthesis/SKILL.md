name: api-spec-synthesis
description: Discover, synthesize, and execute legitimate public or authorized REST and GraphQL APIs in Cortexa and Nodas using typed ApiEndpointSpec contracts, decoupled vault credentials, and an httpx.AsyncClient fast-path before Playwright fallback.
API Spec Synthesis (Cortexa & Nodas)
Scope & Policy Boundary

Apply ONLY to legitimate public APIs and explicitly authorized REST/GraphQL web application endpoints.

Never use this workflow for DRM/paywall/CAPTCHA/authentication bypass, pirated content extraction, or unauthorized scraping.

Prefer official OpenAPI/Swagger specifications or documented SDKs whenever available; use network capture only for authorized endpoints lacking published specs.

1. End-to-End Workflow

Spec Discovery:

Check for an official OpenAPI/Swagger document or GraphQL introspection schema first.

If unavailable for an authorized target, capture traffic using src/cortexa/distill/xhr_sniffer.py (REST/XHR/Fetch) or src/cortexa/extraction/graphql_reverse_parser.py (GraphQL operations and variables).

Typed Spec Synthesis:

Convert the schema or captured trace via src/cortexa/api/spec_synthesizer.py into a versioned Pydantic ApiEndpointSpec JSON artifact (HTTP method, canonical URL template, headers, query/body schema, pagination strategy, rate-limit policy, and expected response shape).

Mandatory Token & PII Redaction:

Strip all live bearer tokens, API keys, session cookies, signatures, and PII from captured headers, query strings, and payloads before persisting to disk.

Replace sensitive auth values strictly with vault placeholders in ${vault:provider.key} format.

Fast-Path Execution:

Execute synthesized specs through src/cortexa/api/api_client.py (httpx.AsyncClient) exposed via call_api() on src/cortexa/cortexa_facade.py.

Reserve Playwright (scrape_live()) strictly as a fallback when no authorized API path exists or when interactive DOM rendering is genuinely required.

2. Strict Engineering Rules

Decoupled Vault Boundary (src/cortexa/session/vault_bridge.py):

Implement a CredentialProvider Protocol rather than directly importing nodas.credentials.vault_manager across repositories.

NodasCliVaultProvider must pass provider/key lookup payloads to the Nodas DPAPI CLI via stdin JSON only—never via CLI argv, environment dumps, or log output.

Provide EnvVaultProvider as a clean fallback for CI and headless environments.

Guard OAuth2 token refreshes with a per-provider asyncio.Lock (single-flight refresh) to prevent concurrent refresh races.

Resilience & Rate Limiting (src/cortexa/api/api_client.py):

Honor Retry-After headers (both delta-seconds and HTTP-date) with bounded jittered exponential backoff on HTTP 429 and 503.

Distinguish transient 429 throttling from hard quota exhaustion and fail-closed on non-retryable 4xx errors.

Pagination Safety:

Enforce an explicit max_pages cap and duplicate-cursor detector on every cursor, offset, or link-header pagination loop to prevent infinite loops.

GraphQL Fail-Fast:

Inspect every GraphQL 200 OK JSON body for a non-empty errors array; raise a typed GraphQLExecutionError immediately rather than silently returning partial data unless partial tolerance is explicitly opted in.

Zero Secret Leakage:

Zero hardcoded secrets in code, tests, fixtures, or synthesized specs.

Scrub Authorization, Cookie, X-API-Key, and query token parameters from all structured logs and exception tracebacks.

3. Verification Checklist

[ ] tests/test_vault_bridge.py: Verify CredentialProvider Protocol compliance, stdin-only CLI invocation (assert no secrets in argv), fail-closed behavior on missing secrets or DPAPI timeout, and single-flight OAuth2 refresh under concurrent coroutines.

[ ] tests/test_api_client.py: Verify via respx mocks that 429/503 honors Retry-After, pagination halts cleanly at max_pages or repeated cursor, and GraphQL 200 OK with errors[] fails fast.

[ ] tests/test_spec_synthesizer.py: Verify captured xhr_sniffer.py / graphql_reverse_parser.py fixtures compile into valid ApiEndpointSpec JSON with zero raw tokens remaining and replay cleanly against a local mock endpoint.

[ ] cortexa_facade.py routing test: Confirm call_api() executes on the httpx.AsyncClient fast-path without launching a Playwright browser instance.

[ ] Static secret scan: Confirm no live keys, cookies, or PII appear in generated specs, git diff, or test logs.
