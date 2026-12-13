# Cortexa

> **Autonomous Zero-Token Web Scraping, Host-Aware Crawling, Human Biomechanical Browser Engine & 40-Tool MCP Server**

[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![MCP 2026-07-28](https://img.shields.io/badge/MCP-JSON--RPC%202.0-purple.svg)](src/cortexa/gateways/mcp_server.py)
[![Tests](https://img.shields.io/badge/tests-1000%20passed-brightgreen.svg)](tests/)

---

## Overview

**Cortexa** is a modular Python automation, crawling, and browser-orchestration engine engineered for zero-token HTML distillation, resilient multi-tier transport, biomechanical browser interaction, and Model Context Protocol (MCP) agent integration.

### Core Capabilities

- **Zero-Token Scraping & Distillation:** Extracts clean, honeypot-free, prompt-injection-sanitized `fit_markdown` and structured metadata from raw HTML or live pages (`scrape_page`, `cortexa_scrape_html`, `extract_metadata`, `rag_chunk`).
- **Host-Aware Crawling:** Priority frontier crawling with SimHash deduplication and sitemap/domain mapping (`crawl_domain`, `crawl`, `map_site`).
- **40-Tool MCP Server (`cortexa-mcp`):** Full JSON-RPC 2.0 Model Context Protocol server with built-in SSRF outbound URL protection, compact tool profiles, and interactive browser sessions.
- **Biomechanical Browser & CDP Orchestration:** Shared Chrome CDP hub, human kinematics verification, ARIA snapshots, and interactive browser controls (`stealth_open_page`, `stealth_get_snapshot`, `stealth_click`, `stealth_type`, `take_screenshot`).
- **Auditors, SEO & Automation Intelligence:** Live funnel auditing, GDPR Consent Mode v2 & Meta EMQ scoring, `Decimal`-precise campaign ROAS/fatigue auditing, GraphQL & page security auditing, and n8n/GHL automation inspection.
- **Hybrid Auth & Resilient Transport:** 4-layer `HybridAuthSessionManager`, `DotEnvCredentialVault`, multi-tier routing, and bandit proxy rotation.

---

## Architecture

```text
src/cortexa/
├── brain/        # Auditors (ROAS, Consent/EMQ, Funnel), Expert Council, n8n Step Planner
├── contracts/    # Typed DTOs, n8n UI models, mutation testing contracts
├── core/         # Core configuration, exceptions, and shared primitives
├── crawl/        # Mother crawler, priority crawl frontier, SimHash deduplication
├── crawler/      # Domain crawling utilities
├── distill/      # Zero-token HTML-to-markdown distillation & sanitization
├── extraction/   # RAG chunking and document OCR
├── gateways/     # CLI, SDK, REST API, MCP Server (40 tools), Firecrawl compat, n8n operator
├── infra/        # Task queue and infrastructure adapters
├── kinematics/   # Human kinematics verifier and keystroke dynamics
├── knowledge/    # Knowledge and playbook utilities
├── providers/    # Live provider registry and matrix
├── runtime/      # Resilience subsystem and runtime guards
├── selectors/    # Topological DOM graph and selector playbooks
├── session/      # Shared Chrome CDP hub, Hybrid Auth Manager, Live MCP Session
├── stealth/      # Browser context guards and coherent session profiles
└── transport/    # Multi-tier router, clearance bridge, bandit proxy rotator
```

---

## Quickstart

### 1. Install

```bash
git clone https://github.com/sadik004/cortexa.git
cd cortexa

# Core + test dependencies
pip install -e ".[dev]"

# Optional: browser automation extras (Playwright / Patchright / curl_cffi)
pip install -e ".[browser]"
```

### 2. Configure Environment

Copy `.env.example` to `.env` and set any required local variables (never commit `.env`):

```bash
cp .env.example .env
```

### 3. Entrypoints

Cortexa installs three CLI entrypoints via `pyproject.toml`:

| Command | Entrypoint | Description |
| :--- | :--- | :--- |
| `cortexa` | `cortexa.gateways.cli:main` | Core CLI interface |
| `cortexa-mcp` | `cortexa.gateways.mcp_server:main` | JSON-RPC 2.0 Stdio MCP server (40 tools) |
| `cortexa-serve` | `cortexa.gateways.rest_api:main` | REST API server |

---

## MCP Client Configuration (`cortexa-mcp`)

Add Cortexa to your MCP client configuration (e.g., Antigravity, Claude Desktop, or Cursor):

```json
{
  "mcpServers": {
    "cortexa": {
      "command": "cortexa-mcp",
      "args": []
    }
  }
}
```

Or invoke directly via Python:

```json
{
  "mcpServers": {
    "cortexa": {
      "command": "python",
      "args": ["-m", "cortexa.gateways.mcp_server"],
      "env": {
        "PYTHONPATH": "src"
      }
    }
  }
}
```

---

## Running Tests

```bash
# Run the full unit test suite (958 tests)
pytest -q --ignore=tests/integration
```

---

## Documentation

- [DESIGN.md](DESIGN.md) — System design and architectural decisions
- [ROADMAP.md](ROADMAP.md) — Engineering roadmap and milestone tracking
- [CORTEXA_MANIFEST.md](CORTEXA_MANIFEST.md) — Core MCP capabilities and verified skills summary
- [AGENTS.md](AGENTS.md) — Repository agent governance and workflow guidelines

---

## Responsible Use & Security

- Outbound requests in `cortexa-mcp` enforce strict SSRF protection against private, loopback, and link-local addresses unless explicitly opted in for local development (`CORTEXA_ALLOW_PRIVATE_NET=1`).
- Use Cortexa only on systems, APIs, and websites you own or have explicit authorization to test or automate.

## License

Licensed under the [MIT License](LICENSE).
