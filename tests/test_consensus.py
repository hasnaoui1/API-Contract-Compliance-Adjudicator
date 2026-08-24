"""
Tests for semantic validation and Equivalence Principle consensus in ApiContractComplianceAdjudicator.
Covers:
- Semantic compliance and violation adjudication
- Equivalence Principle logic (status match, requirement ID set match, severity match)
- Semantic phrasing tolerance (differing natural language explanations still reach consensus)
- Validator disagreement / malicious leader detection and revert
- Malformed LLM response handling
"""

import json
import pytest
from contracts.api_contract_adjudicator import (
    ApiContractComplianceAdjudicator,
    STATUS_COMPLIANT,
    STATUS_NON_COMPLIANT,
    STATUS_INSUFFICIENT_EVIDENCE,
    SEVERITY_HIGH,
    SEVERITY_CRITICAL,
)


class TestSemanticAndConsensus:
    """Test GenLayer semantic validation and Equivalence Principle consensus."""

    @pytest.fixture
    def setup_semantic_contract(self, adjudicator_contract):
        """Register a contract with both deterministic and semantic rules."""
        det_rules = {
            "expected_status": 200,
            "required_fields": [{"field": "id", "type": "integer"}],
        }
        sem_rules = [
            {
                "id": "sem_active_account",
                "rule": "The returned profile must represent an active, non-suspended account in good standing.",
                "severity": "HIGH",
            },
            {
                "id": "sem_no_credential_leak",
                "rule": "The payload must not expose any authentication tokens, passwords, or cryptographic secrets in any form.",
                "severity": "CRITICAL",
            },
        ]
        adjudicator_contract.register_contract(
            contract_id="user_semantic_v1",
            name="Semantic User Service",
            endpoint="/users/{id}",
            http_method="GET",
            deterministic_rules_json=json.dumps(det_rules),
            semantic_rules_json=json.dumps(sem_rules),
            description="User endpoint with semantic status and privacy invariants",
        )
        return adjudicator_contract

    def test_semantic_compliant_agreement(self, setup_semantic_contract, direct_vm):
        """
        Leader and validator both determine the response is semantically compliant.
        Equivalence Principle passes even if phrasing differs.
        """
        def llm_handler(prompt):
            return json.dumps({
                "status": "COMPLIANT",
                "violations": [],
                "summary": "User is active and no credentials leaked.",
            })

        direct_vm.mock_llm(llm_handler)

        evidence = {
            "request": {"method": "GET", "url": "https://api.example.com/users/123"},
            "response": {
                "status": 200,
                "body": {"id": 123, "name": "Alice", "status": "active_subscriber"},
            },
            "response_time_ms": 130,
        }

        adj_id = setup_semantic_contract.adjudicate("user_semantic_v1", json.dumps(evidence))
        res = setup_semantic_contract.get_adjudication(adj_id)

        assert res["status"] == STATUS_COMPLIANT
        assert res["violations_count"] == 0
        assert res["semantic_violations_count"] == 0

    def test_semantic_violation_active_user(self, setup_semantic_contract, direct_vm):
        """
        Deterministic checks pass (HTTP 200, valid JSON), but response semantically indicates
        a suspended user. LLM catches the violation and validators agree.
        """
        def llm_handler(prompt):
            return json.dumps({
                "status": "NON_COMPLIANT",
                "violations": [
                    {
                        "requirement_id": "sem_active_account",
                        "severity": "HIGH",
                        "observed": "The user object contains status: 'suspended_pending_review'",
                        "reasoning": "The contract requires an active user in good standing, but status is suspended.",
                    }
                ],
                "summary": "Suspended user detected.",
            })

        direct_vm.mock_llm(llm_handler)

        evidence = {
            "request": {"method": "GET", "url": "https://api.example.com/users/123"},
            "response": {
                "status": 200,  # HTTP 200 OK deterministically
                "body": {"id": 123, "name": "Alice", "status": "suspended_pending_review"},
            },
            "response_time_ms": 140,
        }

        adj_id = setup_semantic_contract.adjudicate("user_semantic_v1", json.dumps(evidence))
        res = setup_semantic_contract.get_adjudication(adj_id)

        assert res["status"] == STATUS_NON_COMPLIANT
        assert res["semantic_violations_count"] == 1
        v = res["violations"][0]
        assert v["requirement_id"] == "sem_active_account"
        assert v["severity"] == SEVERITY_HIGH
        assert v["rule_type"] == "SEMANTIC"

    def test_equivalence_principle_tolerates_different_reasoning_text(self, setup_semantic_contract, direct_vm):
        """
        Leader and validator produce slightly different explanatory text,
        but identical status, requirement_id, and severity.
        Consensus must succeed.
        """
        call_count = 0

        def llm_handler(prompt):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                # Leader output
                return json.dumps({
                    "status": "NON_COMPLIANT",
                    "violations": [{
                        "requirement_id": "sem_active_account",
                        "severity": "HIGH",
                        "observed": "Leader observation: Account is disabled",
                        "reasoning": "Leader reasoning: Disabled account violates active rule",
                    }],
                    "summary": "Leader summary",
                })
            else:
                # Validator output
                return json.dumps({
                    "status": "NON_COMPLIANT",
                    "violations": [{
                        "requirement_id": "sem_active_account",
                        "severity": "HIGH",
                        "observed": "Validator observation: Account status indicates deactivated user",
                        "reasoning": "Validator reasoning: User cannot be in suspended state",
                    }],
                    "summary": "Validator summary",
                })

        direct_vm.mock_llm(llm_handler)

        evidence = {
            "request": {"method": "GET", "url": "https://api.example.com/users/123"},
            "response": {
                "status": 200,
                "body": {"id": 123, "status": "disabled"},
            },
            "response_time_ms": 100,
        }

        adj_id = setup_semantic_contract.adjudicate("user_semantic_v1", json.dumps(evidence))
        res = setup_semantic_contract.get_adjudication(adj_id)

        assert res["status"] == STATUS_NON_COMPLIANT
        assert res["violations"][0]["requirement_id"] == "sem_active_account"

    def test_validator_rejects_status_disagreement(self, setup_semantic_contract, direct_vm):
        """
        If leader falsely proposes COMPLIANT when the validator evaluates NON_COMPLIANT,
        the Equivalence Principle rejects the leader proposal and raises an error.
        """
        call_count = 0

        def llm_handler(prompt):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                # Malicious or faulty leader says COMPLIANT
                return json.dumps({
                    "status": "COMPLIANT",
                    "violations": [],
                    "summary": "Leader says compliant",
                })
            else:
                # Honest validator says NON_COMPLIANT
                return json.dumps({
                    "status": "NON_COMPLIANT",
                    "violations": [{
                        "requirement_id": "sem_active_account",
                        "severity": "HIGH",
                        "observed": "Account is blocked",
                        "reasoning": "Blocked account",
                    }],
                    "summary": "Validator says non-compliant",
                })

        direct_vm.mock_llm(llm_handler)

        evidence = {
            "request": {"method": "GET", "url": "https://api.example.com/users/123"},
            "response": {
                "status": 200,
                "body": {"id": 123, "status": "blocked"},
            },
            "response_time_ms": 100,
        }

        with pytest.raises(Exception, match="Equivalence Principle: Validators rejected leader proposal"):
            setup_semantic_contract.adjudicate("user_semantic_v1", json.dumps(evidence))

    def test_validator_rejects_requirement_id_mismatch(self, setup_semantic_contract, direct_vm):
        """
        If leader attributes violation to wrong requirement ID, validator rejects proposal.
        """
        call_count = 0

        def llm_handler(prompt):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                # Leader points to wrong requirement_id
                return json.dumps({
                    "status": "NON_COMPLIANT",
                    "violations": [{
                        "requirement_id": "sem_no_credential_leak",
                        "severity": "HIGH",
                        "observed": "Observed X",
                        "reasoning": "Reason Y",
                    }],
                    "summary": "Leader summary",
                })
            else:
                # Validator points to correct requirement_id
                return json.dumps({
                    "status": "NON_COMPLIANT",
                    "violations": [{
                        "requirement_id": "sem_active_account",
                        "severity": "HIGH",
                        "observed": "Observed X",
                        "reasoning": "Reason Y",
                    }],
                    "summary": "Validator summary",
                })

        direct_vm.mock_llm(llm_handler)

        evidence = {
            "request": {"method": "GET", "url": "https://api.example.com/users/123"},
            "response": {
                "status": 200,
                "body": {"id": 123, "status": "blocked"},
            },
            "response_time_ms": 100,
        }

        with pytest.raises(Exception, match="Equivalence Principle: Validators rejected leader proposal"):
            setup_semantic_contract.adjudicate("user_semantic_v1", json.dumps(evidence))
