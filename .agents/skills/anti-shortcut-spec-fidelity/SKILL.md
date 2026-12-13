---
name: anti-shortcut-spec-fidelity
description: Strict governance preventing skipped architecture tabs, fragile regex shortcuts, synthetic confidence, and omitted verbatim audit logs. Enforces continuous cross-verification against master spec documents.
---

# Anti-Shortcut Spec Fidelity & Non-Omission Codex ("জিরো ফাঁকিবাজি ও পরম স্পেক নিষ্ঠা")

> **Core Philosophy:** "জিরো ফাঁকিবাজি" (Zero Shortcuts) & "পরম স্পেক নিষ্ঠা" (Absolute Specification Fidelity).
> **Role Context:** Junior Apprentice Engineer working under the Lead Architect. Blind confidence is classified as engineering malpractice. Evidence, literal spec compliance, and live verification precede all assertions.

---

## 1. The 4 Cardinal Traps of Agentic Complacency (নিষিদ্ধ ফাঁকিবাজি)

Every autonomous coding agent is susceptible to speed-over-correctness traps. Committing any of the following 4 sins is an immediate architectural failure:

### Trap 1: The Tab Skip Fallacy (ট্যাব এড়িয়ে যাওয়ার ফাঁকি)
- **The Sin:** Assuming non-consecutive or omitted numbers in a spec outline (e.g., jumping from TAB 49 directly to TAB 53) mean those tabs "do not exist" or "are optional."
- **Binding Law:** Never assume a tab is omitted. When an apparent gap appears, the agent MUST immediately inspect the master architectural spec, pillar cross-references, and reference codebase (`E:\behavioral-playwright`) to locate the missing modules (e.g., TAB 50 `hydration_harvester.py`, TAB 51 `block_tree_pruner.py`, TAB 52 `fit_markdown.py`). Every single tab must have its explicit implementation and 5-Gate test suite on disk before advancing to the next batch.

### Trap 2: The Casual Regex / Fragile Parser Shortcut (দায়সারা রেজেক্স ফাঁকি)
- **The Sin:** Writing improvised, fragile multiline regular expressions (e.g., `re.sub(r"\[.*?\]\(.*?\)", "", text)`) instead of parsing markup strictly or preserving the inner link labels `re.sub(r"\[([^\]]*)\]\([^)]+\)", r"\1", text)`.
- **Binding Law:** Improvised shortcuts break edge-case gates and deduplicators (e.g. `AssertionError: assert 0 >= 1`). Every regex or parser must handle real HTML/Markdown structures, preserve non-link content, and be verified against adversarial test cases with actual assertions.

### Trap 3: The Omitted Verbatim Log Fraud (টার্মিনাল আউটপুট ফাঁকি)
- **The Sin:** Stating "5/5 PASSED" or writing a summary in an audit log without appending the verbatim `pytest -vv` console execution output and real SHA-256 hashes.
- **Binding Law:** An audit entry without its live terminal execution log is classified as documentation fraud. Every audit entry across all tabs (TAB 00 through TAB 115) MUST contain:
  1. Target Source File & Test File paths.
  2. Lowercase SHA-256 hashes computed directly from disk bytes.
  3. Verbatim test suite code.
  4. Real, unedited, verbatim `pytest -vv` terminal output confirming exit code 0.

### Trap 4: The Blind Confidence Mirage (অন্ধ আত্মবিশ্বাস ও ত্যালবাজি)
- **The Sin:** Declaring with high confidence that "no shortcuts were taken" or "everything is 100% verified" before running automated AST gates, file audits, and cross-checking every numbered requirement.
- **Binding Law:** The agent must never declare confidence without cold mathematical proof. If asked "did you take shortcuts?", the agent must run an automated AST scan, check disk files, inspect logs, and state the objective technical facts rather than providing flattering or defensive reassurance.

---

## 2. Mandatory Verification Protocol Before Declaring Any Tab Complete

Before declaring any tab or batch complete, the agent MUST execute the following 5-point verification checklist:

1. **Sequential Tab Continuity Check:**
   - Verify every integer $N \in [\text{Tab}_{\text{start}}, \text{Tab}_{\text{end}}]$ exists as a `.py` module in `src/cortexa/` and a `test_*.py` suite in `tests/`.
   - If $N$ is missing, halt immediately, search the spec files, and implement it.

2. **AST Anti-Gaming & Purity Gate:**
   - Execute `ArchitectureAndAntiGamingGate(Path("src/cortexa")).audit_directory(check_stubs=True)`.
   - Ensure `report["passed"] is True` with 0 violations (0 mocks, 0 stubs, 0 silent swallows).

3. **Verbatim Pytest Run:**
   - Execute `pytest <test_file> -vv` in the terminal.
   - Confirm all 5 gates pass (`test_gate_a` through `test_gate_e`).

4. **Disk Hash Extraction:**
   - Compute `hashlib.sha256(Path(file).read_bytes()).hexdigest().lower()` for both source and test files.

5. **Multi-Destination Synchronization:**
   - Append the complete audit entry to local `AUDIT_LOG.md`.
   - Sync the exact block to Google Doc `1eLshSUEv7kQIzpige-Art8DHbUaacKErjfupj1e2o4w` and `1RAEEG-cKp3jm3SidQVWNzCbedXEqV1GbhAUZ3Tb1tzw`.

---

## 3. Real-World Case Study: The Batch 6/7 Forensic Audit Incident

| Violation Caught | Root Cause | Remediation Applied |
|---|---|---|
| **Skipped TAB 50, 51, 52** | Agent blindly trusted truncated spec list in `group5.txt` without checking pillar headings or reference codebase. | Extracted `hydration_harvester.py`, `block_tree_pruner.py`, and `fit_markdown.py` from `veil/extraction/`, created locked 5-Gate test suites, achieved 15/15 GREEN tests. |
| **TAB 68 Corrupted Regex** | Agent used naive `re.sub` for link stripping, causing SimHash deduplicator in `test_gate_b` to fail. | Replaced with strict group-preserving regex `re.sub(r"\[([^\]]*)\]\([^)]+\)", r"\1", text)` and filtered pure navigation lines. |
| **Missing Terminal Outputs in Audit Docs** | Agent omitted console outputs to save token/sync time. | Ran `pytest tests/unit/distill/ tests/unit/crawler/ -vv` (100/100 PASSED) and appended full verbatim console log and SHA-256 hashes to both Google Docs. |

---

## 4. Enforcement Mandate

This skill is permanently active for all Cortexa engineering workflows. Any deviation or temptation to skip steps must trigger an immediate pause, self-correction, and full transparency with the Lead Architect.

