from __future__ import annotations





import ast

from dataclasses import dataclass

from typing import Callable, List





@dataclass

class MutationTrialReport:

    total_mutants: int

    killed_mutants: int

    survived_mutants: int

    mutation_kill_score_pct: float

    passed_gate: bool





class _SingleOperatorMutator(ast.NodeTransformer):

    """Flips the target_index-th comparison or arithmetic operator in an AST."""





    def __init__(self, target_index: int) -> None:

        self.target_index = target_index

        self.current_index = 0

        self.mutated = False





    def visit_BinOp(self, node: ast.BinOp) -> ast.AST:

        self.generic_visit(node)

        if isinstance(node.op, (ast.Add, ast.Sub, ast.Mult)):

            if self.current_index == self.target_index:

                self.mutated = True

                self.current_index += 1

                new_op: ast.operator = ast.Sub() if isinstance(node.op, ast.Add) else ast.Add()

                return ast.copy_location(ast.BinOp(left=node.left, op=new_op, right=node.right), node)

            self.current_index += 1

        return node





    def visit_Compare(self, node: ast.Compare) -> ast.AST:

        self.generic_visit(node)

        if len(node.ops) == 1 and isinstance(node.ops[0], (ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.Eq, ast.NotEq)):

            if self.current_index == self.target_index:

                self.mutated = True

                self.current_index += 1

                op0 = node.ops[0]

                if isinstance(op0, ast.Lt):

                    rep: ast.cmpop = ast.GtE()

                elif isinstance(op0, ast.Gt):

                    rep = ast.LtE()

                elif isinstance(op0, ast.Eq):

                    rep = ast.NotEq()

                else:

                    rep = ast.Eq()

                return ast.copy_location(ast.Compare(left=node.left, ops=[rep], comparators=node.comparators), node)

            self.current_index += 1

        return node





class AdversarialMutationTestingBattery:

    """AST-level adversarial mutation testing framework verifying that unit assertions kill mutated logic."""





    def __init__(self, min_kill_score_pct: float = 95.0) -> None:

        self.min_kill_score_pct = min_kill_score_pct





    _MUTANT_CACHE: dict[str, List[str]] = {}





    def generate_mutants(self, source_code: str) -> List[str]:

        # [AI_SLOT_START: GENERATE_AST_OPERATOR_MUTANTS]

        if not source_code or not source_code.strip():

            return []

        cached = self._MUTANT_CACHE.get(source_code)

        if cached is not None:

            return list(cached)

        mutants: List[str] = []

        for idx in range(32):

            tree = ast.parse(source_code)

            mutator = _SingleOperatorMutator(target_index=idx)

            mutated_tree = ast.fix_missing_locations(mutator.visit(tree))

            if not mutator.mutated:

                break

            mutants.append(ast.unparse(mutated_tree))

        self._MUTANT_CACHE[source_code] = mutants

        return list(mutants)

        # [AI_SLOT_END: GENERATE_AST_OPERATOR_MUTANTS]





    def evaluate_test_suite(

        self,

        source_code: str,

        oracle_verifier: Callable[[dict[str, object]], None],

    ) -> MutationTrialReport:

        # [AI_SLOT_START: EXECUTE_ADVERSARIAL_MUTATION_BATTERY]

        # Verify baseline oracle passes on unmutated source before scoring mutants
        base_ns: dict[str, object] = {}
        exec(compile(source_code, "<baseline>", "exec"), base_ns)
        try:
            oracle_verifier(base_ns)
        except Exception as exc:
            raise ValueError(f"Oracle verifier failed on unmutated baseline source: {exc}") from exc

        mutants = self.generate_mutants(source_code)

        if not mutants:
            is_empty_source = not source_code or not source_code.strip()
            return MutationTrialReport(
                total_mutants=0,
                killed_mutants=0,
                survived_mutants=0,
                mutation_kill_score_pct=100.0 if is_empty_source else 0.0,
                passed_gate=is_empty_source,
            )





        killed = 0

        survived = 0

        for m_src in mutants:

            ns: dict[str, object] = {}

            exec(compile(m_src, "<mutant>", "exec"), ns)

            try:

                oracle_verifier(ns)

                survived += 1

            except Exception:

                killed += 1





        total = len(mutants)

        score = round((killed / float(total)) * 100.0, 2)

        return MutationTrialReport(

            total_mutants=total,

            killed_mutants=killed,

            survived_mutants=survived,

            mutation_kill_score_pct=score,

            passed_gate=(score >= self.min_kill_score_pct),

        )

        # [AI_SLOT_END: EXECUTE_ADVERSARIAL_MUTATION_BATTERY]
