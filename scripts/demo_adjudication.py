"""
Standalone Demonstration Script for GenLayer API Contract Compliance Adjudicator.
Runs end-to-end registration and adjudication across all example scenarios.
"""

import json
import os
import sys
from pathlib import Path

# Ensure root workspace is in sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

# Import conftest to bootstrap mock runtime if running outside GenVM
import tests.conftest
import genlayer.gl as gl
from contracts.api_contract_adjudicator import ApiContractComplianceAdjudicator


def run_demo():
    print("=" * 80)
    print(" GENLAYER INTELLIGENT CONTRACT: API CONTRACT COMPLIANCE ADJUDICATOR ")
    print("=" * 80)
    print()

    # 1. Instantiate Contract
    contract = ApiContractComplianceAdjudicator()
    print("[1] Contract initialized. Owner:", contract.owner)

    # 2. Register API Specification
    contract_id = "user_service_v1"
    det_rules = {
        "expected_status": 200,
        "max_latency_ms": 500,
        "required_fields": [
            {"field": "id", "type": "integer"},
            {"field": "email", "type": "string"},
            {"field": "active", "type": "boolean"},
        ],
        "forbidden_fields": ["password", "password_hash", "auth_token", "secret", "private_key"],
        "required_headers": {"content-type": "application/json"},
    }
    sem_rules = [
        {
            "id": "sem_active_user",
            "rule": "The endpoint must represent an active, non-suspended user account with valid standing.",
            "severity": "HIGH",
        },
        {
            "id": "sem_no_credentials",
            "rule": "The endpoint response must not expose passwords, authorization tokens, or secrets in any format.",
            "severity": "CRITICAL",
        },
    ]

    print(f"[2] Registering API Contract '{contract_id}'...")
    contract.register_contract(
        contract_id=contract_id,
        name="User Profile Service",
        endpoint="/users/{id}",
        http_method="GET",
        deterministic_rules_json=json.dumps(det_rules),
        semantic_rules_json=json.dumps(sem_rules),
        description="Public User API specification with data protection and active-state guarantees",
    )
    print("    Registered successfully on-chain.")
    print()

    # Setup LLM mock responses for demo
    def mock_llm_handler(prompt):
        if "permanently_suspended_for_fraud" in prompt:
            return json.dumps({
                "status": "NON_COMPLIANT",
                "violations": [
                    {
                        "requirement_id": "sem_active_user",
                        "severity": "HIGH",
                        "observed": "User profile contains 'permanently_suspended_for_fraud'",
                        "reasoning": "Context indicates account is suspended despite 200 OK status.",
                    }
                ],
                "summary": "Suspended account detected via semantic reasoning.",
            })
        return json.dumps({
            "status": "COMPLIANT",
            "violations": [],
            "summary": "Response satisfies all semantic invariants.",
        })

    gl.nondet._llm_handler = mock_llm_handler

    # 3. Iterate through examples
    examples_dir = BASE_DIR / "examples"
    example_files = sorted(examples_dir.glob("*.json"))

    print(f"[3] Running Adjudications across {len(example_files)} Scenarios:")
    print("-" * 80)

    for ex_path in example_files:
        with open(ex_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        evidence = data.get("evidence", {})
        print(f"\n Scenario: {ex_path.name}")
        print(f" Request:  {evidence.get('request', {}).get('method', 'GET')} {evidence.get('request', {}).get('url')}")

        adj_id = contract.adjudicate(contract_id, json.dumps(evidence))
        result = contract.get_adjudication(adj_id)

        status = result["status"]
        status_color = "\033[92m" if status == "COMPLIANT" else ("\033[93m" if status == "INSUFFICIENT_EVIDENCE" else "\033[91m")
        reset_color = "\033[0m"

        print(f" Adjudication ID: {adj_id}")
        print(f" Final Status:    {status_color}{status}{reset_color}")
        print(f" Total Violations: {result['violations_count']} (Deterministic: {result['deterministic_violations_count']}, Semantic: {result['semantic_violations_count']})")

        if result["violations"]:
            print(" Violations Breakdown:")
            for v in result["violations"]:
                sev = v.get("severity", "INFO")
                req = v.get("requirement_id", "")
                obs = v.get("observed", "")
                rule_type = v.get("rule_type", "")
                print(f"   - [{rule_type}][{sev}] {req}: {obs}")

    print("\n" + "=" * 80)
    stats = contract.get_stats()
    print(f" ADJUDICATION SUMMARY: Total Contracts: {stats['total_contracts']} | Total Adjudications: {stats['total_adjudications']}")
    print("=" * 80)


if __name__ == "__main__":
    run_demo()
