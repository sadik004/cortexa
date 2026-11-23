"""Deterministic Precondition-Gated DAG Workflow Orchestrator & SHA-256 Provenance Chain."""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import heapq
import json
from typing import Any, Callable, Dict, List, Optional, Sequence


@dataclass
class WorkflowStepSpec:
    step_id: str
    action: str
    params: Dict[str, Any] = field(default_factory=dict)
    required_context_keys: Sequence[str] = ()
    depends_on: Sequence[str] = ()


@dataclass
class WorkflowExecutionResult:
    workflow_id: str
    status: str  # "COMPLETED" | "FAILED"
    step_outputs: Dict[str, Any]
    provenance_hash: str
    provenance_chain: List[Dict[str, str]]
    failed_step_id: Optional[str] = None
    error: Optional[str] = None


class DeterministicWorkflowOrchestrator:
    """Executes multi-step workflows with precondition gates and SHA-256 provenance chaining."""

    def __init__(self, step_handler: Optional[Callable[[WorkflowStepSpec, Dict[str, Any]], Dict[str, Any]]] = None) -> None:
        self._handler = step_handler or self._default_handler

    @staticmethod
    def _default_handler(step: WorkflowStepSpec, context: Dict[str, Any]) -> Dict[str, Any]:
        context.update(step.params)
        return {"step_id": step.step_id, "action": step.action, "applied": dict(step.params)}

    def execute_workflow(
        self,
        workflow_id: str,
        steps: Sequence[WorkflowStepSpec],
        initial_context: Optional[Dict[str, Any]] = None,
    ) -> WorkflowExecutionResult:
        # [AI_SLOT_START: EXECUTE_PRECONDITION_GATED_WORKFLOW_DAG]
        # IMPLEMENTATION BLUEPRINT:
        # 1. Topologically sort `steps` honoring `depends_on` (detect cycles), preserving input index order when independent.
        # 2. Before each step, verify all `step.required_context_keys` are present and non-None in `ctx` (`0` and `False` allowed).
        # 3. Execute `self._handler(step, ctx)`, compute SHA-256 provenance link, and return `WorkflowExecutionResult`.
        ctx: Dict[str, Any] = dict(initial_context or {})
        step_outputs: Dict[str, Any] = {}
        latest_hash = "0" * 64
        chain: List[Dict[str, str]] = []

        index_by_id: Dict[str, int] = {}
        step_by_id: Dict[str, WorkflowStepSpec] = {}
        for idx, st in enumerate(steps):
            if st.step_id in step_by_id:
                return WorkflowExecutionResult(
                    workflow_id=workflow_id,
                    status="FAILED",
                    step_outputs=step_outputs,
                    provenance_hash=latest_hash,
                    provenance_chain=chain,
                    failed_step_id=st.step_id,
                    error=f"duplicate_step_id:{st.step_id}",
                )
            index_by_id[st.step_id] = idx
            step_by_id[st.step_id] = st

        in_degree: Dict[str, int] = {st.step_id: 0 for st in steps}
        dependents: Dict[str, List[str]] = {st.step_id: [] for st in steps}
        for st in steps:
            for dep_id in st.depends_on:
                if dep_id not in step_by_id:
                    return WorkflowExecutionResult(
                        workflow_id=workflow_id,
                        status="FAILED",
                        step_outputs=step_outputs,
                        provenance_hash=latest_hash,
                        provenance_chain=chain,
                        failed_step_id=st.step_id,
                        error=f"missing_dependency:{dep_id}",
                    )
                dependents[dep_id].append(st.step_id)
                in_degree[st.step_id] += 1

        ready_heap: List[tuple[int, str]] = [
            (index_by_id[sid], sid) for sid, deg in in_degree.items() if deg == 0
        ]
        heapq.heapify(ready_heap)
        ordered_steps: List[WorkflowStepSpec] = []
        while ready_heap:
            _, sid = heapq.heappop(ready_heap)
            ordered_steps.append(step_by_id[sid])
            for nxt in dependents[sid]:
                in_degree[nxt] -= 1
                if in_degree[nxt] == 0:
                    heapq.heappush(ready_heap, (index_by_id[nxt], nxt))

        if len(ordered_steps) != len(steps):
            blocked_ids = [st.step_id for st in steps if in_degree[st.step_id] > 0]
            return WorkflowExecutionResult(
                workflow_id=workflow_id,
                status="FAILED",
                step_outputs=step_outputs,
                provenance_hash=latest_hash,
                provenance_chain=chain,
                failed_step_id=blocked_ids[0] if blocked_ids else None,
                error=f"cycle_detected:{','.join(blocked_ids)}",
            )

        for step in ordered_steps:
            for req_key in step.required_context_keys:
                if req_key not in ctx or ctx[req_key] is None:
                    return WorkflowExecutionResult(
                        workflow_id=workflow_id,
                        status="FAILED",
                        step_outputs=step_outputs,
                        provenance_hash=latest_hash,
                        provenance_chain=chain,
                        failed_step_id=step.step_id,
                        error=f"missing_precondition:{req_key}",
                    )

            out = self._handler(step, ctx)
            step_outputs[step.step_id] = out
            link_payload = json.dumps(
                {"prev": latest_hash, "step_id": step.step_id, "action": step.action, "output": out},
                sort_keys=True,
                default=str,
            )
            latest_hash = hashlib.sha256(link_payload.encode("utf-8")).hexdigest()
            chain.append({"step_id": step.step_id, "action": step.action, "hash": latest_hash})

        return WorkflowExecutionResult(
            workflow_id=workflow_id,
            status="COMPLETED",
            step_outputs=step_outputs,
            provenance_hash=latest_hash,
            provenance_chain=chain,
        )
        # [AI_SLOT_END: EXECUTE_PRECONDITION_GATED_WORKFLOW_DAG]

