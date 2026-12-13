# Cortexa — Consolidated Enterprise Automation, Stealth & Distributed Crawling Architecture (`DESIGN.md`)

**Document Status**: Production Architecture Baseline (Phases 1–5 Consolidated & Distributed Upgrade)  
**Repository**: `E:\Cortexa`  
**Package Root**: `src/cortexa/`  
**Verification Gates**:
- `python scripts/verify_94_bugs_harness.py` (`23/23` Mathematical, Protocol, Stealth Node/Chromium & Anti-Gaming Gates)
- `python scripts/verify_5_phase_upgrade_harness.py` (`5/5` Legacy Consolidation, Distributed Queue, Bandit, Clearance, Bulkhead & MCP Gates)
- `python -m pytest -q --tb=short` (Unit + Distributed Integration Suites)

---

## 1. Architectural Overview & Consolidated Module Topology

Following Phase 1 consolidation (`~18,291` lines of legacy `# === UNABRIDGED BEHAVIORAL_PLAYWRIGHT ... ===` copy-paste bloat removed across 34 modules), Cortexa enforces a layered DAG architecture (`contracts/arch_gate.py`):

```mermaid
flowchart TD
    subgraph L5["Layer 5: Gateways & Interfaces (src/cortexa/gateways/, cortexa_facade.py)"]
        Facade["Cortexa / BP Facade (cortexa_facade.py & gateways/sdk.py)"]
        MCP["CortexaMCPServer - 34 Tools (gateways/mcp_server.py)"]
        API["FastAPI / SaaS ASGI Gateway (gateways/rest_api.py, api_server.py)"]
    end

    subgraph L4["Layer 4: Transport, Crawling & Acquisition (transport/, crawler/, crawl/)"]
        Router["FourTierAcquisitionRouter + TieredConcurrencyBulkhead (transport/tier_router.py)"]
        Bridge["BrowserClearanceBridge + Shared Store Sync (transport/clearance_bridge.py)"]
        Bandit["BanditProxyRotator - RLock + Discounted Beta (transport/bandit_proxy_rotator.py)"]
        Crawler["PriorityCrawlFrontier, SimHashDeduplicator, DeltaCrawlStore, InstantSiteMapper"]
    end

    subgraph L3["Layer 3: Extraction, Distillation, Kinematics & Stealth"]
        Distill["FitMarkdownDistiller, TruthAndPromptQuarantineGate, HierarchicalRAGChunker"]
        Stealth["CDPWeakMapShield, Mulberry32CanvasSpoofer, V8BytecodeAndStackShield, WorkerUniversalShield"]
        Kinematics["NeuromuscularTremorEngine (OU), CostelloSaccadicBezierEngine, WeibullKeystrokeEngine, CognitiveGazePhysics"]
        PID["ChromiumMemoryPIDController & ResolvedChromiumMemoryPIDController"]
    end

    subgraph L1L0["Layer 1 & L0: Pluggable Distributed Infrastructure & Contracts"]
        Queue["BaseTaskQueue: SQLiteTaskQueue (WAL) | RedisTaskQueue (Lua/ZSET) | PostgresTaskQueue (SKIP LOCKED)"]
        Contracts["ClearanceLease, CortexaError, ArchitectureAndAntiGamingGate, AuditReport"]
    end

    L5 --> L4
    L5 --> L3
    L4 --> L3
    L4 --> L1L0
    L3 --> L1L0
```

---

## 2. Distributed Reliability & Scalability Subsystems (Phases 2–4)

### 2.1 Pluggable Distributed Task Queue & Zombie Lease Reaper (`src/cortexa/infra/task_queue.py`)
- **`BaseTaskQueue`**: Enforces `lease_timeout_sec` visibility leases, `heartbeat_task(task_id, extend_sec)`, `reclaim_expired_leases(max_retries=3)`, `get_task_status()`, and `count_pending()`.
- **`create_task_queue(connection_uri, lease_timeout_sec=60.0)` Precedence**:
  1. Explicit `connection_uri`
  2. `CORTEXA_QUEUE_URI` environment variable
  3. `BP_QUEUE_URI` environment variable
  4. `REDIS_URL` environment variable
  5. `DATABASE_URL` environment variable
  6. Default `sqlite:///cortexa_tasks.db`
- **Backend Atomicity & Recovery**:
  - **`SQLiteTaskQueue`**: `PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;`, `BEGIN IMMEDIATE` write-lock reservation, automatic `leased_until` schema migration, and jittered exponential retry on lock contention.
  - **`RedisTaskQueue`**: Negated `-priority` ZSET scores so `ZPOPMIN` (atomic Lua script `POP_LUA_SCRIPT`) and the optimistic `ZRANGE` + `ZREM` fallback both dequeue the highest-priority task atomically across concurrent workers.
  - **`PostgresTaskQueue`**: Parameterized `SELECT ... FOR UPDATE SKIP LOCKED` dequeue and `reclaim_expired_leases()` transitions from `running` / `running:N` $\rightarrow$ `retry:(N+1)` (if $N + 1 < \text{max\_retries}$) or `failed:lease_expired`.

### 2.2 Thread-Safe Non-Stationary Bandit Proxy Router (`src/cortexa/transport/bandit_proxy_rotator.py`)
- Guarded by `threading.RLock()` across all reads and mutations (`select_proxy`, `compute_ucb1_score`, `sample_thompson_score`, `record_outcome`, `record_feedback`, `export_state`, `import_state`).
- **Discounted Beta Posterior** (`decay_gamma` $\in (0, 1]$, default `0.98`):
  - Success: $\alpha_i \leftarrow \max(1.0, \gamma \alpha_i) + 1.0$, $\beta_i \leftarrow \max(1.0, \gamma \beta_i)$.
  - Challenge / Failure: $\alpha_i \leftarrow \max(1.0, \gamma \alpha_i)$, $\beta_i \leftarrow \max(1.0, \gamma \beta_i) + \text{penalty}$.
  - Exponential latency scaling in Thompson Sampling: $\theta_i \cdot \exp(-\max(1.0, \text{ewma\_rtt\_ms}_i) / \tau_{\text{latency\_ms}})$.
- **Safety Invariants**: Preserves `+inf` cold-start exploration when `arm.pulls <= 0` in `compute_ucb1_score()` and `min(30, ...)` cooldown exponent clamping to prevent `OverflowError`.
- **Cross-Worker Sync**: `export_state()` and `import_state(state_map, blend_weight)` synchronize posteriors across worker processes via convex combination.

### 2.3 Cross-Worker Clearance Lease Bridge (`src/cortexa/transport/clearance_bridge.py`)
- Guarded by `threading.Lock()`, fixes bare-domain normalization (`extract_domain("example.com") == "example.com"`).
- Supports read-through / write-through JSON persistence to `shared_store` (`cortexa:lease:{domain}` & `bp:lease:{domain}`) with automatic eviction of expired shared entries, `export_leases()`, `import_leases()`, and automated `proxy_rotator` reward/challenge feedback in `fetch_with_promotion()`.

### 2.4 Hierarchical Concurrency Bulkheads (`src/cortexa/transport/tier_router.py`)
- **`TieredConcurrencyBulkhead`**: Isolates lightweight network tiers (`max_network_concurrency=128`) from memory-heavy browser tiers (`max_browser_concurrency=8`).
- Uses lazy per-event-loop `asyncio.Semaphore` bindings, non-blocking `threading.Lock()` for metrics (`active_network`, `active_browser`, `peak_network`, `peak_browser`, `rejected_timeouts`), `asyncio.wait_for(..., timeout)` backpressure raising `TimeoutError`, and cancellation-safe `try ... finally: sem.release()`.
- Integrated into `FourTierAcquisitionRouter` (`self.bulkhead`, `execute_cascade_async`).

### 2.5 Expanded JSON-RPC 2.0 MCP Server (`src/cortexa/gateways/mcp_server.py`)
- Exposes **35 tools** under `MCP 2026-07-28` (`tools/list` and `tools/call`) backed directly by Cortexa's distillation, crawling, site mapping, stealth profile/kinematics, biometric validation, Chromium memory PID, SERP/PAA/CSR drift/cannibalization, GraphQL/DOM security auditing, Decimal PIT quant alignment, Postgres JSONB DDL, RAG chunking, live HTTP POST `trigger_webhook`, and workflow engines.

### 2.6 Live Tier-2/Tier-3 Providers, Rate Limiter & End-to-End Facade Wiring (Phase 6)
- **`CurlCffiNetworkProvider` ([`src/cortexa/providers/live_providers.py`](file:///e:/Cortexa/src/cortexa/providers/live_providers.py))**: BoringSSL HTTP/2 + TLS/JA4 (`impersonate="chrome124"`) transport via `curl_cffi.requests.AsyncSession` with automatic stdlib `urllib.request` fallback.
- **`PlaywrightBrowserPoolProvider` ([`src/cortexa/providers/live_providers.py`](file:///e:/Cortexa/src/cortexa/providers/live_providers.py))**: Enforces **Single-Browser Multi-Context Pooling** (launches Chromium once per provider instance), attaches `BandwidthResourceBlocker` route interception to abort images/fonts/media/trackers, injects Cortexa Stealth Rule #4 scripts, and harvests live JS-solved `ClearanceLease` cookies with event-driven waits (zero magic sleeps).
- **`TokenBucketRateLimiter` ([`src/cortexa/transport/tier_router.py`](file:///e:/Cortexa/src/cortexa/transport/tier_router.py))**: Per-domain async token-bucket rate limiter isolating per-host throttling via independent domain locks, wired into `FourTierAcquisitionRouter.execute_cascade_async()` and `Cortexa.scrape(..., options=ScrapeOptions(live=True))` / `Cortexa.scrape_live()`.
- **End-to-End Facade Pipeline ([`src/cortexa/cortexa_facade.py`](file:///e:/Cortexa/src/cortexa/cortexa_facade.py))**: `Cortexa` wires `rate_limiter` $\rightarrow$ `proxy_rotator` $\rightarrow$ `acquisition_router.bulkhead` $\rightarrow$ `clearance_bridge` + `network_provider` $\rightarrow$ `browser_provider` (on 403/WAF challenge) $\rightarrow$ `shared_store` write-through $\rightarrow$ `DOMToMarkdownSimplifier` + `ShannonEntropyGuard`, with clean browser teardown in `await app.close()`.

---

## 3. Mathematical, Statistical & Stealth Invariants

1. **Exact 1D Wasserstein ($W_1$)**: Integrates quantile step functions over merged sorted support.
2. **Ornstein-Uhlenbeck & Costello Saccadic Kinematics**: Exact step-size $\Delta t$ transition density ($e^{-\theta \Delta t}$) with $\sin(\pi \tau)$ terminal taper so click endpoints match target coordinates.
3. **PID Memory Controller**: First-step `d_term = 0.0` (no derivative kick), clamped anti-windup integral, rising RSS triggers reclamation (`TRIGGER_V8_GC`).
4. **Stealth Rule #4 Compliance**: All init-scripts compile under Node `vm.Script` and execute in live Playwright Chromium with `0` enumerable `window.__cortexa*` globals, `0` cross-realm `iframe` `Function.prototype.toString` leaks, coherent `Canvas` / `OffscreenCanvas` noise via Mulberry32, and safe Worker profile propagation.

---

## 4. Protocol Flows & State Lifecycles

### 4.1 Task Lease & Zombie Reaper State Machine (`infra/task_queue.py`)

```mermaid
stateDiagram-v2
    [*] --> pending : push_task(url, op, priority)
    pending --> running : pop_task() sets leased_until = now + lease_timeout_sec
    running --> running : heartbeat_task(task_id, extend_sec) extends leased_until
    running --> completed : complete_task(task_id) clears leased_until = 0.0
    running --> retry_N : fail_task() or reclaim_expired_leases() when retries < max_retries
    retry_N --> running_N : pop_task() sets leased_until = now + lease_timeout_sec
    running_N --> completed : complete_task(task_id)
    running_N --> failed_lease_expired : reclaim_expired_leases() when retries >= max_retries
    running_N --> failed : fail_task() when retries >= max_retries
```

### 4.2 Cross-Worker Clearance Promotion Flow (`transport/clearance_bridge.py`)

```mermaid
sequenceDiagram
    participant W1 as Worker 1 (BrowserClearanceBridge)
    participant Store as shared_store (Redis / Dict)
    participant Target as HTTP Server / Origin
    participant Bandit as BanditProxyRotator
    participant W2 as Worker 2 (BrowserClearanceBridge)

    W1->>Store: get_valid_lease("example.com") [miss]
    W1->>Target: HTTP fetch (no clearance)
    Target-->>W1: 403 Challenge (cf-mitigated)
    W1->>Bandit: report_failure(proxy, is_challenge=True)
    W1->>W1: browser_clearance_solver(url) -> ClearanceLease
    W1->>Store: write-through JSON (cortexa:lease:example.com)
    W1->>Target: HTTP replay with harvested Cookie & headers
    Target-->>W1: 200 OK
    W1->>Bandit: report_success(proxy, latency_ms)

    W2->>Store: get_valid_lease("example.com") [read-through hit]
    Store-->>W2: Active ClearanceLease (0 browser solves)
    W2->>Target: HTTP fetch with reused ClearanceLease
    Target-->>W2: 200 OK (clearance_reused=True)
```

---

## 5. Facade Namespace Composition & MCP Surface

| Component / Namespace | Source File | Responsibility |
| :--- | :--- | :--- |
| `Cortexa` / `BP` | [`src/cortexa/cortexa_facade.py`](file:///e:/Cortexa/src/cortexa/cortexa_facade.py) | Master facade wiring `web`, `infrastructure`/`infra`, `observability`, `network`, `ai`, `intelligence`, `powerplay`, `security`, `mining`/`seo`, `edgar_pit`, `providers`, and `get_task_queue()`. |
| `Cortexa` (Modular SDK) | [`src/cortexa/gateways/sdk.py`](file:///e:/Cortexa/src/cortexa/gateways/sdk.py) | Async/sync lightweight SDK (`scrape`, `scrape_html`, `learn_schema`, `extract_with_schema`, `build_client_preview`). |
| `CortexaMCPServer` | [`src/cortexa/gateways/mcp_server.py`](file:///e:/Cortexa/src/cortexa/gateways/mcp_server.py) | JSON-RPC 2.0 server (`PROTOCOL_VERSION = "2026-07-28"`) dispatching 35 live Cortexa tools over stdio and Streamable HTTP. |
| `LiveMCPSessionManager` | [`src/cortexa/session/live_mcp_session.py`](file:///e:/Cortexa/src/cortexa/session/live_mcp_session.py) | Stateful live interactive Chrome/Playwright session bridge with hybrid CDP probing, persistent profile storage, indexed element snapshots (`[1]`, `[2]`), and kinematic pointer/keystroke execution. |
| `CortexaSaaSGateway` | [`src/cortexa/gateways/api_server.py`](file:///e:/Cortexa/src/cortexa/gateways/api_server.py) | Multi-tenant SaaS ASGI Gateway with `POST /v1/scrape`, `POST /v1/hunt-clients`, and zero-cold-start `POST /mcp` (Streamable HTTP) endpoint. |
| `ArchitectureAndAntiGamingGate` | [`src/cortexa/contracts/arch_gate.py`](file:///e:/Cortexa/src/cortexa/contracts/arch_gate.py) | AST & layer-purity static gate banning `unittest.mock`, silent `except: pass`, unimplemented stubs, and L0 driver leakage. |

---

## 6. Automated Verification Matrix

| Suite | Scope | Verification Method |
| :--- | :--- | :--- |
| `scripts/verify_94_bugs_harness.py` | Mathematical, SDE, Protocol, Stealth & Meta-Rules | Live math assertions, Node `vm.Script`, Playwright headless Chromium iframe/Worker checks, AST gates (`23/23`). |
| `scripts/verify_5_phase_upgrade_harness.py` | Phases 1–5 Consolidation, Queues, Bandit, Clearance, Bulkhead & MCP | Line-count & marker checks, 16-thread SQLite WAL & Redis contention, `TCPServer` clearance sharing, semaphore timeout/cap checks, live MCP calls. |
| `scripts/verify_phase_6_live_pipeline_harness.py` | Phase 6 Live Pipeline Wiring & Real Providers | Static AST anti-cheat, live `CurlCffiNetworkProvider`, live `PlaywrightBrowserPoolProvider`, per-domain `TokenBucketRateLimiter`, 2-worker auto-escalation, live `trigger_webhook`. |
| `tests/integration/test_distributed_reliability_scalability.py` | Distributed Scalability Integration | Pytest execution of SQLite/Redis/Postgres queues, 16-thread Bandit contention, live `TCPServer`, cancellation-safe bulkheads, and 15+ MCP tools. |
| `tests/integration/test_live_end_to_end_pipeline.py` | Live Pipeline End-to-End Integration | Live `curl_cffi`, live single-browser Playwright pool, token-bucket rate limiter, 2-worker shared clearance, live `trigger_webhook`. |
| `tests/integration/test_live_interactive_mcp.py` | Live Interactive MCP & Streamable HTTP | Live interactive Chrome session lifecycle, indexed element ref_id typing/clicking, sensitive action guardrail, and `POST /mcp` ASGI endpoint. |

