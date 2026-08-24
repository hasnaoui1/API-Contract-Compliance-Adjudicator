"""
Tests for deterministic validation rules in ApiContractComplianceAdjudicator.
Covers:
- HTTP status code validation
- Latency threshold checks and missing latency evidence handling
- Required fields existence and primitive type validation
- Forbidden sensitive field leakage (passwords, tokens, secret keys)
- Response headers validation
- Malformed evidence handling
"""

import json
import pytest
from contracts.api_contract_adjudicator import (
    ApiContractComplianceAdjudicator,
    STATUS_COMPLIANT,
    STATUS_NON_COMPLIANT,
    STATUS_INSUFFICIENT_EVIDENCE,
    SEVERITY_CRITICAL,
    SEVERITY_HIGH,
    SEVERITY_MEDIUM,
)


class TestDeterministicValidation:
    """Test deterministic rule adjudication."""

    @pytest.fixture
    def setup_user_contract(self, adjudicator_contract):
        """Register a standard user API contract with deterministic rules."""
        det_rules = {
            "expected_status": 200,
            "max_latency_ms": 500,
            "required_fields": [
                {"field": "id", "type": "integer"},
                {"field": "email", "type": "string"},
                {"field": "active", "type": "boolean"},
            ],
            "forbidden_fields": ["password", "password_hash", "auth_token", "secret"],
            "required_headers": {"content-type": "application/json"},
        }
        adjudicator_contract.register_contract(
            contract_id="user_api_v1",
            name="User Management API",
            endpoint="/users/{id}",
            http_method="GET",
            deterministic_rules_json=json.dumps(det_rules),
            semantic_rules_json="[]",
            description="API specification for user profile endpoint",
        )
        return adjudicator_contract

    def test_compliant_response(self, setup_user_contract):
        """A valid compliant response passes all deterministic rules."""
        evidence = {
            "request": {"method": "GET", "url": "https://api.example.com/users/123"},
            "response": {
                "status": 200,
                "headers": {"content-type": "application/json; charset=utf-8"},
                "body": {"id": 123, "email": "alice@example.com", "active": True},
            },
            "response_time_ms": 145,
        }
        adj_id = setup_user_contract.adjudicate("user_api_v1", json.dumps(evidence))
        res = setup_user_contract.get_adjudication(adj_id)

        assert res["status"] == STATUS_COMPLIANT
        assert res["violations_count"] == 0
        assert len(res["violations"]) == 0
        assert setup_user_contract.is_compliant(adj_id) is True

    def test_http_status_code_mismatch(self, setup_user_contract):
        """Non-matching status code is flagged as a high severity violation."""
        evidence = {
            "request": {"method": "GET", "url": "https://api.example.com/users/123"},
            "response": {
                "status": 404,
                "headers": {"content-type": "application/json"},
                "body": {"id": 123, "email": "alice@example.com", "active": True},
            },
            "response_time_ms": 120,
        }
        adj_id = setup_user_contract.adjudicate("user_api_v1", json.dumps(evidence))
        res = setup_user_contract.get_adjudication(adj_id)

        assert res["status"] == STATUS_NON_COMPLIANT
        assert any(v["requirement_id"] == "det_http_status" for v in res["violations"])

    def test_missing_required_field(self, setup_user_contract):
        """Missing required field ('email') is detected and reported."""
        evidence = {
            "request": {"method": "GET", "url": "https://api.example.com/users/123"},
            "response": {
                "status": 200,
                "headers": {"content-type": "application/json"},
                "body": {"id": 123, "active": True},  # missing email
            },
            "response_time_ms": 110,
        }
        adj_id = setup_user_contract.adjudicate("user_api_v1", json.dumps(evidence))
        res = setup_user_contract.get_adjudication(adj_id)

        assert res["status"] == STATUS_NON_COMPLIANT
        missing_violation = next(v for v in res["violations"] if "email" in v["requirement_id"])
        assert missing_violation["severity"] == SEVERITY_HIGH

    def test_field_type_mismatch(self, setup_user_contract):
        """Field type mismatch ('id' as string '123' instead of int) is caught."""
        evidence = {
            "request": {"method": "GET", "url": "https://api.example.com/users/123"},
            "response": {
                "status": 200,
                "headers": {"content-type": "application/json"},
                "body": {"id": "123", "email": "alice@example.com", "active": True},  # string id
            },
            "response_time_ms": 150,
        }
        adj_id = setup_user_contract.adjudicate("user_api_v1", json.dumps(evidence))
        res = setup_user_contract.get_adjudication(adj_id)

        assert res["status"] == STATUS_NON_COMPLIANT
        type_violation = next(v for v in res["violations"] if "det_field_type_id" in v["requirement_id"])
        assert type_violation["severity"] == SEVERITY_HIGH

    def test_sensitive_field_exposure(self, setup_user_contract):
        """Exposing forbidden fields like password_hash or auth_token triggers critical violations."""
        evidence = {
            "request": {"method": "GET", "url": "https://api.example.com/users/123"},
            "response": {
                "status": 200,
                "headers": {"content-type": "application/json"},
                "body": {
                    "id": 123,
                    "email": "alice@example.com",
                    "active": True,
                    "password_hash": "sha256$abc123secret",
                    "auth_token": "bearer-xyz",
                },
            },
            "response_time_ms": 200,
        }
        adj_id = setup_user_contract.adjudicate("user_api_v1", json.dumps(evidence))
        res = setup_user_contract.get_adjudication(adj_id)

        assert res["status"] == STATUS_NON_COMPLIANT
        leak_violations = [v for v in res["violations"] if "det_forbidden_field_leak" in v["requirement_id"]]
        assert len(leak_violations) == 2
        for v in leak_violations:
            assert v["severity"] == SEVERITY_CRITICAL

    def test_latency_threshold_exceeded(self, setup_user_contract):
        """Latency exceeding configured limit (650ms > 500ms) is recorded as violation."""
        evidence = {
            "request": {"method": "GET", "url": "https://api.example.com/users/123"},
            "response": {
                "status": 200,
                "headers": {"content-type": "application/json"},
                "body": {"id": 123, "email": "alice@example.com", "active": True},
            },
            "response_time_ms": 650,
        }
        adj_id = setup_user_contract.adjudicate("user_api_v1", json.dumps(evidence))
        res = setup_user_contract.get_adjudication(adj_id)

        assert res["status"] == STATUS_NON_COMPLIANT
        assert any(v["requirement_id"] == "det_max_latency" for v in res["violations"])

    def test_missing_latency_evidence_returns_insufficient_evidence(self, setup_user_contract):
        """When max_latency_ms is specified but response_time_ms is omitted, return INSUFFICIENT_EVIDENCE."""
        evidence = {
            "request": {"method": "GET", "url": "https://api.example.com/users/123"},
            "response": {
                "status": 200,
                "headers": {"content-type": "application/json"},
                "body": {"id": 123, "email": "alice@example.com", "active": True},
            },
            # response_time_ms missing!
        }
        adj_id = setup_user_contract.adjudicate("user_api_v1", json.dumps(evidence))
        res = setup_user_contract.get_adjudication(adj_id)

        assert res["status"] == STATUS_INSUFFICIENT_EVIDENCE
        assert any(v["requirement_id"] == "det_latency_missing" for v in res["violations"])

    def test_multiple_simultaneous_violations(self, setup_user_contract):
        """Multiple distinct violations are aggregated in a structured violation report."""
        evidence = {
            "request": {"method": "GET", "url": "https://api.example.com/users/123"},
            "response": {
                "status": 500,  # wrong status
                "headers": {},   # missing content-type header
                "body": {
                    "id": "not_an_int",  # wrong type
                    "password_hash": "leak",  # sensitive leak
                },
            },
            "response_time_ms": 800,  # exceeded latency
        }
        adj_id = setup_user_contract.adjudicate("user_api_v1", json.dumps(evidence))
        res = setup_user_contract.get_adjudication(adj_id)

        assert res["status"] == STATUS_NON_COMPLIANT
        assert res["violations_count"] >= 4
        req_ids = [v["requirement_id"] for v in res["violations"]]
        assert "det_http_status" in req_ids
        assert "det_max_latency" in req_ids
        assert "det_field_missing_email" in req_ids
        assert "det_field_type_id" in req_ids
