# Cortexa Agent Rules (Ultra-Slim)

1. **Context Discipline**: Start by reading ONLY `CORTEXA_MANIFEST.md`. Never sweep `docs/archive/` or full files; read 80–120 line slices.
2. **Hard `arch_gate` Rules**:
   - Zero `unittest.mock`, `MagicMock`, or `AsyncMock`
   - Zero `except: pass` / silent exception swallowing
   - Zero `time.sleep` or `wait_for_timeout`
   - `models.py` must use stdlib + `Decimal` only
3. **Token Discipline**: Run ONLY targeted `pytest -q tests/test_<target>.py` during edits; run full `pytest -q` ONLY once at final verification.
4. **Tooling & Profile**: Use `aci-gate` (`repo_map`, `edit_and_gate_tool`, `run_ticket_gate_tool`) and keep `CORTEXA_MCP_PROFILE=core`.
