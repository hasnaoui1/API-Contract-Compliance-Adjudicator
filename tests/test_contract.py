"""
Tests for contract lifecycle, persistent state storage, and view functions
in ApiContractComplianceAdjudicator.
"""

import json
import pytest
from contracts.api_contract_adjudicator import (
    ApiContractComplianceAdjudicator,
    STATUS_COMPLIANT,
    STATUS_NON_COMPLIANT,
)


class TestContractLifecycleAndState:
    """Test registration, indexing, view methods, and stats."""

    def test_register_and_retrieve_contract(self, adjudicator_contract):
        """Registering a contract creates persistent specification state."""
        det_rules = {
            "expected_status": 200,
            "required_fields": [{"field": "data", "type": "object"}],
        }
        sem_rules = [{"id": "rule_1", "rule": "Semantic requirement", "severity": "MEDIUM"}]

        c_id = adjudicator_contract.register_contract(
            contract_id="api_service_v1",
            name="Data API",
            endpoint="/api/v1/data",
            http_method="POST",
            deterministic_rules_json=json.dumps(det_rules),
            semantic_rules_json=json.dumps(sem_rules),
            description="Service description",
        )

        assert c_id == "api_service_v1"
        spec = adjudicator_contract.get_contract("api_service_v1")

        assert spec["contract_id"] == "api_service_v1"
        assert spec["name"] == "Data API"
        assert spec["http_method"] == "POST"
        assert spec["deterministic_rules"]["expected_status"] == 200
        assert len(spec["semantic_rules"]) == 1
        assert spec["is_active"] is True

        stats = adjudicator_contract.get_stats()
        assert stats["total_contracts"] == 1
        assert stats["total_adjudications"] == 0

    def test_duplicate_registration_fails(self, adjudicator_contract):
        """Attempting to register with an existing contract_id raises an error."""
        adjudicator_contract.register_contract(
            contract_id="contract_abc",
            name="ABC API",
            endpoint="/abc",
            http_method="GET",
            deterministic_rules_json="{}",
            semantic_rules_json="[]",
        )

        with pytest.raises(Exception, match="already registered"):
            adjudicator_contract.register_contract(
                contract_id="contract_abc",
                name="Duplicate ABC API",
                endpoint="/abc",
                http_method="GET",
                deterministic_rules_json="{}",
                semantic_rules_json="[]",
            )

    def test_adjudications_indexing_and_history(self, adjudicator_contract):
        """Multiple adjudications on a contract are correctly indexed and counted."""
        adjudicator_contract.register_contract(
            contract_id="products_api",
            name="Products API",
            endpoint="/products",
            http_method="GET",
            deterministic_rules_json=json.dumps({
                "expected_status": 200,
                "required_fields": [{"field": "items", "type": "list"}],
            }),
            semantic_rules_json="[]",
        )

        # Adjudication 1: Compliant
        ev1 = {
            "request": {"method": "GET", "url": "https://api.example.com/products"},
            "response": {"status": 200, "body": {"items": ["item1", "item2"]}},
        }
        adj_id_1 = adjudicator_contract.adjudicate("products_api", json.dumps(ev1))

        # Adjudication 2: Non-compliant (wrong status)
        ev2 = {
            "request": {"method": "GET", "url": "https://api.example.com/products"},
            "response": {"status": 500, "body": {}},
        }
        adj_id_2 = adjudicator_contract.adjudicate("products_api", json.dumps(ev2))

        # Check index
        adj_list = adjudicator_contract.get_contract_adjudications("products_api")
        assert len(adj_list) == 2
        assert adj_id_1 in adj_list
        assert adj_id_2 in adj_list

        # Check records
        r1 = adjudicator_contract.get_adjudication(adj_id_1)
        assert r1["status"] == STATUS_COMPLIANT

        r2 = adjudicator_contract.get_adjudication(adj_id_2)
        assert r2["status"] == STATUS_NON_COMPLIANT

        stats = adjudicator_contract.get_stats()
        assert stats["total_contracts"] == 1
        assert stats["total_adjudications"] == 2

    def test_get_nonexistent_contract_or_adjudication(self, adjudicator_contract):
        """Querying non-existent contract or adjudication raises an error."""
        with pytest.raises(Exception, match="not found"):
            adjudicator_contract.get_contract("nonexistent_id")

        with pytest.raises(Exception, match="not found"):
            adjudicator_contract.get_adjudication("adj_nonexistent_1")
