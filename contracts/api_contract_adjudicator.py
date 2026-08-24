# { "Depends": "py-genlayer:9b8kjyda2ycxyq4ea6g4yfpnydxhd52gqba5rb8dw7krkh5mn9p0" }
"""
API Contract Compliance Adjudicator
------------------------------------
A reusable GenLayer Intelligent Contract primitive that evaluates API responses
against registered API specifications combining deterministic validations and
consensus-backed semantic reasoning via GenLayer's Equivalence Principle.
"""

import json
import re
from genlayer import *
import genlayer.gl as gl
import genlayer.gl.vm as glvm

# Status constants
STATUS_COMPLIANT = "COMPLIANT"
STATUS_NON_COMPLIANT = "NON_COMPLIANT"
STATUS_INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"

# Severity levels
SEVERITY_LOW = "LOW"
SEVERITY_MEDIUM = "MEDIUM"
SEVERITY_HIGH = "HIGH"
SEVERITY_CRITICAL = "CRITICAL"


def _parse_json_dict(json_str: str) -> dict:
    """
    Safely extract and parse JSON from LLM or external responses.
    Handles Markdown code blocks and extraneous pre/post text.
    """
    if isinstance(json_str, dict):
        return json_str

    s = str(json_str).strip()
    s = s.replace("```json", "").replace("```", "").strip()
    first_brace = s.find("{")
    last_brace = s.rfind("}")
    if first_brace == -1 or last_brace == -1 or last_brace <= first_brace:
        return {}
    cleaned = s[first_brace : last_brace + 1]
    # Remove trailing commas before closing braces/brackets
    cleaned = re.sub(r",(?!\s*?[\{\[\"\'\w])", "", cleaned)
    try:
        return json.loads(cleaned)
    except Exception:
        return {}


def _check_primitive_type(val, expected_type: str) -> bool:
    """Check primitive data types deterministically."""
    t = expected_type.strip().lower()
    if t in ("int", "integer"):
        return isinstance(val, int) and not isinstance(val, bool)
    elif t in ("str", "string"):
        return isinstance(val, str)
    elif t in ("bool", "boolean"):
        return isinstance(val, bool)
    elif t in ("float", "number"):
        return (isinstance(val, (int, float))) and not isinstance(val, bool)
    elif t in ("list", "array"):
        return isinstance(val, list)
    elif t in ("dict", "object"):
        return isinstance(val, dict)
    return True


def _find_forbidden_keys(data, forbidden_keys: list[str]) -> list[str]:
    """Recursively search for forbidden / sensitive keys in dictionary/list."""
    found = []
    forbidden_lower = [k.strip().lower() for k in forbidden_keys if k.strip()]
    if not forbidden_lower:
        return found

    def _walk(obj, path=""):
        if isinstance(obj, dict):
            for k, v in obj.items():
                current_path = f"{path}.{k}" if path else k
                for forbidden in forbidden_lower:
                    if forbidden in k.lower():
                        found.append(current_path)
                _walk(v, current_path)
        elif isinstance(obj, list):
            for i, item in enumerate(obj):
                _walk(item, f"{path}[{i}]")

    _walk(data)
    return list(set(found))


class ApiContractComplianceAdjudicator(gl.Contract):
    """
    GenLayer Intelligent Contract for API compliance adjudication.
    """

    # Contract specifications: contract_id -> JSON string of APIContract
    contracts: TreeMap[str, str]

    # Adjudication records: adjudication_id -> JSON string of AdjudicationRecord
    adjudications: TreeMap[str, str]

    # Index mapping: contract_id -> JSON string list of adjudication_ids
    contract_adjudications: TreeMap[str, str]

    # Counters
    contract_count: u256
    adjudication_count: u256

    # Creator
    owner: Address

    def __init__(self):
        self.contracts = TreeMap()
        self.adjudications = TreeMap()
        self.contract_adjudications = TreeMap()
        self.contract_count = u256(0)
        self.adjudication_count = u256(0)
        self.owner = gl.message.sender_address

    # =========================================================================
    # CONTRACT REGISTRATION
    # =========================================================================

    @gl.public.write
    def register_contract(
        self,
        contract_id: str,
        name: str,
        endpoint: str,
        http_method: str,
        deterministic_rules_json: str,
        semantic_rules_json: str,
        description: str = "",
    ) -> str:
        """
        Register a new API contract / specification.
        deterministic_rules_json schema:
        {
            "expected_status": 200,
            "max_latency_ms": 500,
            "required_fields": [{"field": "id", "type": "integer"}, {"field": "email", "type": "string"}],
            "forbidden_fields": ["password", "token", "secret", "private_key"],
            "required_headers": {"content-type": "application/json"}
        }
        semantic_rules_json schema:
        [
            {"id": "sem_active_user", "rule": "The endpoint must represent an active user", "severity": "HIGH"}
        ]
        """
        c_id = contract_id.strip()
        if not c_id:
            raise glvm.UserError("contract_id cannot be empty")
        if c_id in self.contracts:
            raise glvm.UserError(f"Contract with id '{c_id}' already registered")

        # Validate JSON formats
        try:
            det_rules = json.loads(deterministic_rules_json) if deterministic_rules_json else {}
        except Exception:
            raise glvm.UserError("Invalid JSON for deterministic_rules_json")

        try:
            sem_rules = json.loads(semantic_rules_json) if semantic_rules_json else []
        except Exception:
            raise glvm.UserError("Invalid JSON for semantic_rules_json")

        sender_addr = gl.message.sender_address
        creator_str = sender_addr.as_hex if hasattr(sender_addr, "as_hex") else str(sender_addr)

        spec_data = {
            "contract_id": c_id,
            "name": name.strip(),
            "endpoint": endpoint.strip(),
            "http_method": http_method.strip().upper(),
            "deterministic_rules": det_rules,
            "semantic_rules": sem_rules,
            "description": description.strip(),
            "creator": creator_str,
            "is_active": True,
        }

        self.contracts[c_id] = json.dumps(spec_data, sort_keys=True)
        self.contract_adjudications[c_id] = json.dumps([])
        self.contract_count = u256(int(self.contract_count) + 1)
        return c_id

    # =========================================================================
    # DETERMINISTIC VALIDATION ENGINE
    # =========================================================================

    def _evaluate_deterministic_rules(
        self, det_rules: dict, evidence: dict
    ) -> tuple[list[dict], bool]:
        """
        Evaluate deterministic rules strictly without LLM nondeterminism.
        Returns: (violations_list, is_insufficient_evidence)
        """
        violations = []
        is_insufficient = False

        resp = evidence.get("response", {})
        if not isinstance(resp, dict):
            violations.append({
                "rule_type": "DETERMINISTIC",
                "requirement_id": "det_response_object",
                "observed": "Evidence does not contain a valid response object",
                "severity": SEVERITY_CRITICAL,
            })
            return violations, is_insufficient

        # 1. HTTP Status Check
        expected_status = det_rules.get("expected_status")
        if expected_status is not None:
            actual_status = resp.get("status")
            if actual_status is None:
                violations.append({
                    "rule_type": "DETERMINISTIC",
                    "requirement_id": "det_http_status_missing",
                    "observed": "HTTP status missing in response evidence",
                    "severity": SEVERITY_CRITICAL,
                })
                is_insufficient = True
            elif int(actual_status) != int(expected_status):
                violations.append({
                    "rule_type": "DETERMINISTIC",
                    "requirement_id": "det_http_status",
                    "observed": f"Expected HTTP status {expected_status}, received {actual_status}",
                    "severity": SEVERITY_HIGH,
                })

        # 2. Latency / Response Time Check
        max_latency = det_rules.get("max_latency_ms")
        if max_latency is not None:
            actual_latency = evidence.get("response_time_ms")
            if actual_latency is None:
                violations.append({
                    "rule_type": "DETERMINISTIC",
                    "requirement_id": "det_latency_missing",
                    "observed": f"Requirement requires latency <= {max_latency}ms, but response_time_ms was omitted from evidence",
                    "severity": SEVERITY_HIGH,
                })
                is_insufficient = True
            elif float(actual_latency) > float(max_latency):
                violations.append({
                    "rule_type": "DETERMINISTIC",
                    "requirement_id": "det_max_latency",
                    "observed": f"Response time {actual_latency}ms exceeded threshold of {max_latency}ms",
                    "severity": SEVERITY_MEDIUM,
                })

        # 3. Response Headers Check
        required_headers = det_rules.get("required_headers", {})
        if isinstance(required_headers, dict) and required_headers:
            resp_headers = resp.get("headers", {})
            normalized_resp_headers = {k.lower(): str(v).lower() for k, v in resp_headers.items()} if isinstance(resp_headers, dict) else {}
            for h_key, h_val in required_headers.items():
                k_lower = h_key.lower()
                if k_lower not in normalized_resp_headers:
                    violations.append({
                        "rule_type": "DETERMINISTIC",
                        "requirement_id": f"det_header_missing_{k_lower}",
                        "observed": f"Required header '{h_key}' missing from response",
                        "severity": SEVERITY_MEDIUM,
                    })
                elif h_val and (str(h_val).lower() not in normalized_resp_headers[k_lower]):
                    violations.append({
                        "rule_type": "DETERMINISTIC",
                        "requirement_id": f"det_header_value_{k_lower}",
                        "observed": f"Header '{h_key}' value mismatch. Expected '{h_val}', got '{normalized_resp_headers[k_lower]}'",
                        "severity": SEVERITY_LOW,
                    })

        # 4. Response Body & Field Type Check
        body = resp.get("body")
        required_fields = det_rules.get("required_fields", [])
        if isinstance(required_fields, list) and required_fields:
            if not isinstance(body, dict):
                violations.append({
                    "rule_type": "DETERMINISTIC",
                    "requirement_id": "det_body_json",
                    "observed": "Response body must be a JSON object to validate required fields",
                    "severity": SEVERITY_CRITICAL,
                })
            else:
                for req in required_fields:
                    if isinstance(req, str):
                        field_name = req
                        field_type = None
                    elif isinstance(req, dict):
                        field_name = req.get("field", "")
                        field_type = req.get("type")
                    else:
                        continue

                    if not field_name:
                        continue

                    if field_name not in body:
                        violations.append({
                            "rule_type": "DETERMINISTIC",
                            "requirement_id": f"det_field_missing_{field_name}",
                            "observed": f"Required field '{field_name}' is missing in response body",
                            "severity": SEVERITY_HIGH,
                        })
                    elif field_type:
                        val = body[field_name]
                        if not _check_primitive_type(val, field_type):
                            violations.append({
                                "rule_type": "DETERMINISTIC",
                                "requirement_id": f"det_field_type_{field_name}",
                                "observed": f"Field '{field_name}' type mismatch. Expected {field_type}, got {type(val).__name__}",
                                "severity": SEVERITY_HIGH,
                            })

        # 5. Forbidden / Sensitive Field Leakage
        forbidden_fields = det_rules.get("forbidden_fields", [])
        if isinstance(forbidden_fields, list) and forbidden_fields and body:
            leaks = _find_forbidden_keys(body, forbidden_fields)
            for leak in leaks:
                violations.append({
                    "rule_type": "DETERMINISTIC",
                    "requirement_id": f"det_forbidden_field_leak_{leak.replace('.', '_')}",
                    "observed": f"Sensitive/forbidden field '{leak}' exposed in response body",
                    "severity": SEVERITY_CRITICAL,
                })

        return violations, is_insufficient

    # =========================================================================
    # ADJUDICATION WITH EQUIVALENCE PRINCIPLE
    # =========================================================================

    @gl.public.write
    def adjudicate(
        self,
        contract_id: str,
        evidence_json: str,
    ) -> str:
        """
        Adjudicate API compliance for submitted evidence against registered contract rules.
        Combines deterministic checks with GenLayer consensus for semantic rules.
        """
        c_id = contract_id.strip()
        if c_id not in self.contracts:
            raise glvm.UserError(f"Contract '{c_id}' not found")

        contract_spec = json.loads(self.contracts[c_id])
        if not contract_spec.get("is_active", True):
            raise glvm.UserError(f"Contract '{c_id}' is inactive")

        try:
            evidence = json.loads(evidence_json)
        except Exception:
            raise glvm.UserError("Invalid JSON for evidence_json")

        det_rules = contract_spec.get("deterministic_rules", {})
        sem_rules = contract_spec.get("semantic_rules", [])

        # Phase 1: Deterministic validation
        det_violations, is_insufficient = self._evaluate_deterministic_rules(det_rules, evidence)

        # Phase 2: Semantic validation via GenLayer Equivalence Principle (if semantic rules exist)
        sem_violations = []
        semantic_summary = "No semantic rules specified."

        if sem_rules and len(sem_rules) > 0:
            evidence_str = json.dumps(evidence, indent=2)
            sem_rules_str = json.dumps(sem_rules, indent=2)
            c_name = contract_spec.get("name", c_id)
            c_endpoint = contract_spec.get("endpoint", "")
            c_method = contract_spec.get("http_method", "GET")

            def execute_semantic_eval() -> dict:
                prompt = f"""You are a GenLayer Validator adjudicating API Contract Compliance.

API Specification:
- Name: {c_name}
- Endpoint: {c_method} {c_endpoint}

Semantic Requirements to Verify:
{sem_rules_str}

API Invocation Evidence:
{evidence_str}

Evaluate the evidence strictly against each semantic requirement.
Determine if the API response complies with semantic meaning (e.g. active state, credentials safety, contextual accuracy).
If evidence is missing required information to evaluate a semantic rule, mark as INSUFFICIENT_EVIDENCE.
If any requirement is breached, list the violation with requirement_id, severity, and explanation.

Respond ONLY with a JSON object matching this schema:
{{
    "status": "COMPLIANT" | "NON_COMPLIANT" | "INSUFFICIENT_EVIDENCE",
    "violations": [
        {{
            "requirement_id": "string id matching the requirement",
            "severity": "LOW" | "MEDIUM" | "HIGH" | "CRITICAL",
            "observed": "Brief factual description of what was observed",
            "reasoning": "Explanation of the non-compliance"
        }}
    ],
    "summary": "Concise summary of semantic adjudication"
}}
"""
                raw_llm = gl.nondet.exec_prompt(prompt, response_format="json")
                return _parse_json_dict(raw_llm)

            def leader_fn() -> dict:
                return execute_semantic_eval()

            def validator_fn(leader_result) -> bool:
                """
                Equivalence Principle:
                Validators independently evaluate semantic requirements and verify
                consensus on structural outcomes (status, failed requirement IDs, and severity)
                while permitting minor phrasing variance in free-form reasoning.
                """
                if not isinstance(leader_result, glvm.Return):
                    return False

                leader_data = leader_result.calldata
                if not isinstance(leader_data, dict):
                    return False

                leader_status = leader_data.get("status")
                if leader_status not in (STATUS_COMPLIANT, STATUS_NON_COMPLIANT, STATUS_INSUFFICIENT_EVIDENCE):
                    return False

                # Independent validator execution
                v_eval = execute_semantic_eval()
                v_status = v_eval.get("status")

                # Consensus Requirement 1: Overall status must strictly match
                if leader_status != v_status:
                    return False

                # Consensus Requirement 2: Failed requirement IDs must match
                leader_req_ids = sorted([str(v.get("requirement_id", "")) for v in leader_data.get("violations", []) if isinstance(v, dict)])
                v_req_ids = sorted([str(v.get("requirement_id", "")) for v in v_eval.get("violations", []) if isinstance(v, dict)])
                if leader_req_ids != v_req_ids:
                    return False

                # Consensus Requirement 3: Severity levels for corresponding violations must match
                leader_severities = {str(v.get("requirement_id")): v.get("severity") for v in leader_data.get("violations", []) if isinstance(v, dict)}
                v_severities = {str(v.get("requirement_id")): v.get("severity") for v in v_eval.get("violations", []) if isinstance(v, dict)}
                for req_id, l_sev in leader_severities.items():
                    if v_severities.get(req_id) != l_sev:
                        return False

                # Free-form textual descriptions (observed, reasoning, summary) are allowed to vary
                return True

            sem_result = glvm.run_nondet_unsafe(leader_fn, validator_fn)
            if isinstance(sem_result, dict):
                semantic_summary = sem_result.get("summary", "")
                sem_status = sem_result.get("status")
                if sem_status == STATUS_INSUFFICIENT_EVIDENCE:
                    is_insufficient = True
                for v in sem_result.get("violations", []):
                    if isinstance(v, dict):
                        v_copy = dict(v)
                        v_copy["rule_type"] = "SEMANTIC"
                        sem_violations.append(v_copy)

        # Phase 3: Synthesize final adjudication
        all_violations = det_violations + sem_violations

        if is_insufficient:
            final_status = STATUS_INSUFFICIENT_EVIDENCE
        elif len(all_violations) > 0:
            final_status = STATUS_NON_COMPLIANT
        else:
            final_status = STATUS_COMPLIANT

        # Generate adjudication ID
        current_adjudication_num = int(self.adjudication_count) + 1
        adj_id = f"adj_{c_id}_{current_adjudication_num}"

        sender_addr = gl.message.sender_address
        caller_hex = sender_addr.as_hex if hasattr(sender_addr, "as_hex") else str(sender_addr)

        record = {
            "adjudication_id": adj_id,
            "contract_id": c_id,
            "adjudicator": caller_hex,
            "status": final_status,
            "violations_count": len(all_violations),
            "deterministic_violations_count": len(det_violations),
            "semantic_violations_count": len(sem_violations),
            "violations": all_violations,
            "semantic_summary": semantic_summary,
            "evidence_snapshot": {
                "request": evidence.get("request", {}),
                "response_status": evidence.get("response", {}).get("status") if isinstance(evidence.get("response"), dict) else None,
                "response_time_ms": evidence.get("response_time_ms"),
            },
        }

        # Store persistent state
        self.adjudications[adj_id] = json.dumps(record, sort_keys=True)
        self.adjudication_count = u256(current_adjudication_num)

        # Update contract adjudication index
        adj_list = json.loads(self.contract_adjudications.get(c_id) or "[]")
        adj_list.append(adj_id)
        self.contract_adjudications[c_id] = json.dumps(adj_list, sort_keys=True)

        return adj_id

    # =========================================================================
    # PUBLIC VIEW INTERFACES
    # =========================================================================

    @gl.public.view
    def get_contract(self, contract_id: str) -> dict:
        """Retrieve registered contract specification."""
        c_id = contract_id.strip()
        data = self.contracts.get(c_id)
        if not data:
            raise glvm.UserError(f"Contract '{c_id}' not found")
        return json.loads(data)

    @gl.public.view
    def get_adjudication(self, adjudication_id: str) -> dict:
        """Retrieve adjudication result and violation report."""
        adj_id = adjudication_id.strip()
        data = self.adjudications.get(adj_id)
        if not data:
            raise glvm.UserError(f"Adjudication '{adj_id}' not found")
        return json.loads(data)

    @gl.public.view
    def get_contract_adjudications(self, contract_id: str) -> list:
        """List all adjudication IDs performed for a given contract."""
        c_id = contract_id.strip()
        data = self.contract_adjudications.get(c_id)
        if not data:
            return []
        return json.loads(data)

    @gl.public.view
    def is_compliant(self, adjudication_id: str) -> bool:
        """Check if an adjudication resulted in COMPLIANT status."""
        data = self.get_adjudication(adjudication_id)
        return data.get("status") == STATUS_COMPLIANT

    @gl.public.view
    def get_stats(self) -> dict:
        """Get total contract and adjudication counts."""
        owner_str = self.owner.as_hex if hasattr(self.owner, "as_hex") else str(self.owner)
        return {
            "total_contracts": int(self.contract_count),
            "total_adjudications": int(self.adjudication_count),
            "owner": owner_str,
        }
