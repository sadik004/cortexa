"""Production Docker Compose Stack Generator (`shm_size: 2gb`) & Topology Validator."""

from __future__ import annotations

from typing import Any, Dict, List


class ProductionStackOrchestrator:
    """Generates and validates the production multi-container Docker Compose topology for Cortexa."""

    def build_compose_dict(self, worker_replicas: int = 2, api_port: int = 8000) -> Dict[str, Any]:
        # [AI_SLOT_START: BUILD_PRODUCTION_DOCKER_COMPOSE_TOPOLOGY]
        # IMPLEMENTATION BLUEPRINT:
        # 1. Define `postgres`, `redis`, `rabbitmq`, `cortexa-api`, and `cortexa-worker` services.
        # 2. Enforce `shm_size: "2gb"` on `cortexa-worker` to prevent Chromium `/dev/shm` crashes, and attach healthchecks to `postgres`, `redis`, and `rabbitmq`.
        reps = max(1, int(worker_replicas))
        return {
            "version": "3.9",
            "services": {
                "postgres": {
                    "image": "postgres:18-alpine",
                    "environment": {
                        "POSTGRES_USER": "cortexa",
                        "POSTGRES_PASSWORD": "cortexa_prod_password",
                        "POSTGRES_DB": "cortexa",
                    },
                    "healthcheck": {"test": ["CMD-SHELL", "pg_isready -U cortexa"], "interval": "5s", "retries": 5},
                },
                "redis": {
                    "image": "redis:8-alpine",
                    "command": "redis-server --appendonly yes",
                    "healthcheck": {"test": ["CMD", "redis-cli", "ping"], "interval": "5s", "retries": 5},
                },
                "rabbitmq": {
                    "image": "rabbitmq:4-management-alpine",
                    "healthcheck": {"test": ["CMD", "rabbitmq-diagnostics", "-q", "ping"], "interval": "10s", "retries": 5},
                },
                "cortexa-api": {
                    "build": ".",
                    "command": f"cortexa-serve --host 0.0.0.0 --port {int(api_port)}",
                    "ports": [f"{int(api_port)}:{int(api_port)}"],
                    "depends_on": ["postgres", "redis", "rabbitmq"],
                },
                "cortexa-worker": {
                    "build": ".",
                    "command": "cortexa worker --concurrency 4",
                    "shm_size": "2gb",
                    "deploy": {"replicas": reps},
                    "depends_on": ["postgres", "redis", "rabbitmq"],
                },
            },
        }
        # [AI_SLOT_END: BUILD_PRODUCTION_DOCKER_COMPOSE_TOPOLOGY]

    @staticmethod
    def validate_stack(compose_spec: Dict[str, Any]) -> Dict[str, Any]:
        services = compose_spec.get("services", {})
        errors: List[str] = []
        for req_svc in ("postgres", "redis", "rabbitmq", "cortexa-api", "cortexa-worker"):
            if req_svc not in services:
                errors.append(f"missing_service:{req_svc}")

        worker = services.get("cortexa-worker", {})
        if worker.get("shm_size") != "2gb":
            errors.append("worker_missing_2gb_shm_size")

        for stateful in ("postgres", "redis", "rabbitmq"):
            if stateful in services and "healthcheck" not in services[stateful]:
                errors.append(f"missing_healthcheck:{stateful}")

        for name, cfg in services.items():
            for dep in cfg.get("depends_on", []):
                if dep not in services:
                    errors.append(f"broken_dependency:{name}->{dep}")

        return {"valid": len(errors) == 0, "errors": errors, "service_count": len(services)}

