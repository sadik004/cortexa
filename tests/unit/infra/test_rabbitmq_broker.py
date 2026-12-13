"""Locked 5-Gate Verification Suite for TAB 71: RabbitMQ AMQP Task Broker & Dead-Letter Exchange."""
from pathlib import Path
import time
import tracemalloc

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.infra.rabbitmq_broker import AMQPTaskBrokerWithDLX


def test_gate_a_functional_happy_path() -> None:
    broker = AMQPTaskBrokerWithDLX(max_retries=2)
    broker.publish("scrape.jobs", {"url": "https://a.io/low"}, priority=2)
    broker.publish("scrape.jobs", {"url": "https://a.io/urgent"}, priority=9)

    msg = broker.consume_one("scrape.jobs")
    assert msg is not None
    assert msg.payload["url"] == "https://a.io/urgent"
    assert broker.ack(msg.delivery_tag) is True


def test_gate_b_edge_case_and_adversarial() -> None:
    broker = AMQPTaskBrokerWithDLX(max_retries=1)
    assert broker.consume_one("empty.queue") is None
    assert broker.nack("unknown_tag") == "NOT_FOUND"


def test_gate_c_sota_mathematical_invariant() -> None:
    broker = AMQPTaskBrokerWithDLX(max_retries=2)
    broker.publish("scrape.jobs", {"url": "https://poison.io"}, priority=5)

    m1 = broker.consume_one("scrape.jobs")
    assert m1 is not None and broker.nack(m1.delivery_tag, requeue=True) == "REQUEUED"

    m2 = broker.consume_one("scrape.jobs")
    assert m2 is not None and broker.nack(m2.delivery_tag, requeue=True) == "REQUEUED"

    m3 = broker.consume_one("scrape.jobs")
    assert m3 is not None and broker.nack(m3.delivery_tag, requeue=True) == "DEAD_LETTERED"
    assert len(broker.dead_letter_queue) == 1
    assert broker.dead_letter_queue[0].x_death_reason == "max_retries_exceeded"


def test_gate_d_latency_and_memory_leak_guard() -> None:
    broker = AMQPTaskBrokerWithDLX()
    tracemalloc.start()
    t0 = time.perf_counter()
    for i in range(400):
        broker.publish("q", {"i": i}, priority=i % 10)
    while True:
        m = broker.consume_one("q")
        if m is None:
            break
        broker.ack(m.delivery_tag)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert elapsed_ms < 250.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"

