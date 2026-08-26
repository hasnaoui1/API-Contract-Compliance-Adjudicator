# { "Depends": "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6" }
"""
API Contract Compliance Adjudicator  v2
----------------------------------------
A reusable GenLayer Intelligent Contract primitive that:

  1. Stores registered API specifications on-chain.
  2. On adjudication, fetches the LIVE API endpoint inside the GenVM
     consensus loop so every validator independently verifies the same
     live resource — no caller-supplied evidence is ever trusted.
  3. Deterministic body checks (required fields, types, forbidden keys)
     run identically on every node with no LLM involved.
  4. Semantic rules are evaluated by each validator via gl.nondet.exec_prompt
     called DIRECTLY inside leader_fn / validator_fn, satisfying the GenVM
     Equivalence-Principle lint requirement.
  5. Consensus is enforced on structured outcomes (violation IDs + severities)
     while free-form text (observed / summary) may vary between validators.
"""

import json
import re
from genlayer import *
import genlayer.gl as gl
import genlayer.gl.vm as glvm

# ---------------------------------------------------------------------------
# Status / severity constants
# ---------------------------------------------------------------------------

STATUS_COMPLIANT             = "COMPLIANT"
STATUS_NON_COMPLIANT         = "NON_COMPLIANT"
STATUS_INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"

SEVERITY_LOW      = "LOW"
SEVERITY_MEDIUM   = "MEDIUM"
SEVERITY_HIGH     = "HIGH"
SEVERITY_CRITICAL = "CRITICAL"


# ---------------------------------------------------------------------------
# Pure deterministic helpers  (no LLM, no network I/O)
# ---------------------------------------------------------------------------

def _parse_json_safe(text: str) -> dict:
    """
    Extract a JSON object from LLM output.
    Strips markdown code fences and surrounding prose before parsing.
    """
    if isinstance(text, dict):
        return text
    s = str(text).strip().replace("```json", "").replace("```", "").strip()
    first = s.find("{")
    last  = s.rfind("}")
    if first == -1 or last == -1 or last <= first:
        return {}
    cleaned = s[first : last + 1]
    cleaned = re.sub(r",(?!\s*?[\{\[\"\'|\w])", "", cleaned)
    try:
        return json.loads(cleaned)
    except Exception:
        return {}


def _check_primitive_type(val, expected_type: str) -> bool:
    """Deterministic primitive-type check."""
    t = expected_type.strip().lower()
    if t in ("int", "integer"):  return isinstance(val, int)  and not isinstance(val, bool)
    if t in ("str", "string"):   return isinstance(val, str)
    if t in ("bool", "boolean"): return isinstance(val, bool)
    if t in ("float", "number"): return isinstance(val, (int, float)) and not isinstance(val, bool)
    if t in ("list", "array"):   return isinstance(val, list)
    if t in ("dict", "object"):  return isinstance(val, dict)
    return True


def _find_forbidden_keys(data, forbidden: list) -> list:
    """Recursively locate forbidden / sensitive keys in a parsed JSON object."""
    found          = []
    forbidden_lower = [k.strip().lower() for k in forbidden if k.strip()]
    if not forbidden_lower:
        return found

    def walk(obj, path=""):
        if isinstance(obj, dict):
            for k, v in obj.items():
                cur = f"{path}.{k}" if path else k
                for f in forbidden_lower:
                    if f in k.lower():
                        found.append(cur)
                walk(v, cur)
        elif isinstance(obj, list):
            for i, item in enumerate(obj):
                walk(item, f"{path}[{i}]")

    walk(data)
    return list(set(found))


def _evaluate_body_rules(det_rules: dict, body: dict) -> list:
    """
    Pure deterministic evaluation of response-body rules.
    Inspects only the parsed JSON body — no network or LLM calls.
    Returns a list of violation dicts.
    """
    violations = []

    # 1. Required fields + optional type checks
    for req in det_rules.get("required_fields", []):
        if isinstance(req, str):
            field_name, field_type = req, None
        elif isinstance(req, dict):
            field_name = req.get("field", "")
            field_type = req.get("type")
        else:
            continue
        if not field_name:
            continue

        if field_name not in body:
            violations.append({
                "rule_type":      "DETERMINISTIC",
                "requirement_id": f"det_field_{field_name}",
                "observed":       f"Required field '{field_name}' is absent from the response body",
                "severity":       SEVERITY_HIGH,
            })
        elif field_type and not _check_primitive_type(body[field_name], field_type):
            violations.append({
                "rule_type":      "DETERMINISTIC",
                "requirement_id": f"det_field_type_{field_name}",
                "observed":       (
                    f"Field '{field_name}': expected {field_type}, "
                    f"got {type(body[field_name]).__name__}"
                ),
                "severity": SEVERITY_HIGH,
            })

    # 2. Forbidden / sensitive key leakage
    leaks = _find_forbidden_keys(body, det_rules.get("forbidden_fields", []))
    for leak in leaks:
        safe_id = leak.replace(".", "_").replace("[", "_").replace("]", "")
        violations.append({
            "rule_type":      "DETERMINISTIC",
            "requirement_id": f"det_forbidden_{safe_id}",
            "observed":       f"Sensitive/forbidden key '{leak}' exposed in response body",
            "severity":       SEVERITY_CRITICAL,
        })

    return violations


def _build_semantic_prompt(
    c_name: str,
    c_method: str,
    c_endpoint: str,
    sem_rules_str: str,
    body_str: str,
    target_url: str,
) -> str:
    """
    Build the semantic-evaluation prompt.
    This is a pure string-builder — no LLM call here.
    The actual exec_prompt call lives directly in leader_fn / validator_fn.
    """
    return (
        "You are a GenLayer Validator performing API Contract Compliance adjudication.\n\n"
        f"API Specification:\n"
        f"  Name    : {c_name}\n"
        f"  Method  : {c_method}\n"
        f"  Endpoint: {c_endpoint}\n\n"
        f"Semantic Requirements:\n{sem_rules_str}\n\n"
        f"Live API Response Body fetched from {target_url}:\n{body_str}\n\n"
        "Task: Evaluate the response body strictly against each semantic requirement.\n"
        "- If the body lacks information to judge a requirement, use INSUFFICIENT_EVIDENCE.\n"
        "- Include violated requirements in the violations array.\n\n"
        "Reply ONLY with valid JSON — no markdown, no prose:\n"
        "{\n"
        '  "status": "COMPLIANT" | "NON_COMPLIANT" | "INSUFFICIENT_EVIDENCE",\n'
        '  "violations": [\n'
        '    {\n'
        '      "requirement_id": "<id matching a requirement>",\n'
        '      "severity": "LOW" | "MEDIUM" | "HIGH" | "CRITICAL",\n'
        '      "observed": "<concise factual observation>"\n'
        '    }\n'
        '  ],\n'
        '  "summary": "<one-sentence summary>"\n'
        "}"
    )


# ---------------------------------------------------------------------------
# Intelligent Contract
# ---------------------------------------------------------------------------

class ApiContractComplianceAdjudicator(gl.Contract):
    """
    GenLayer Intelligent Contract — API Contract Compliance Adjudicator.

    Flow
    ~~~~
    1. ``register_contract``  — store an API specification on-chain.
    2. ``adjudicate``         — each validator independently fetches the live
       API URL and evaluates it; consensus is required on violation IDs and
       severities (not on free-form text).
    3. View methods           — retrieve specs, verdicts, and stats.
    """

    contracts:              TreeMap[str, str]   # contract_id  → spec JSON
    adjudications:          TreeMap[str, str]   # adj_id       → record JSON
    contract_adjudications: TreeMap[str, str]   # contract_id  → [adj_id] JSON
    contract_count:         u256
    adjudication_count:     u256
    owner:                  Address

    def __init__(self):
        self.contracts              = TreeMap()
        self.adjudications          = TreeMap()
        self.contract_adjudications = TreeMap()
        self.contract_count         = u256(0)
        self.adjudication_count     = u256(0)
        self.owner                  = gl.message.sender_address

    # -----------------------------------------------------------------------
    # Registration
    # -----------------------------------------------------------------------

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
        Register a new API specification on-chain.

        deterministic_rules_json schema
        --------------------------------
        {
          "required_fields": [
            {"field": "id",    "type": "integer"},
            {"field": "email", "type": "string"}
          ],
          "forbidden_fields": ["password", "token", "secret", "private_key"]
        }

        semantic_rules_json schema
        ---------------------------
        [
          {
            "id":       "sem_active_user",
            "rule":     "The response must represent an active, non-deleted user",
            "severity": "HIGH"
          }
        ]
        """
        c_id = contract_id.strip()
        if not c_id:
            raise glvm.UserError("contract_id cannot be empty")
        if c_id in self.contracts:
            raise glvm.UserError(f"Contract '{c_id}' is already registered")

        try:
            det_rules = json.loads(deterministic_rules_json) if deterministic_rules_json.strip() else {}
        except Exception:
            raise glvm.UserError("deterministic_rules_json is not valid JSON")

        try:
            sem_rules = json.loads(semantic_rules_json) if semantic_rules_json.strip() else []
        except Exception:
            raise glvm.UserError("semantic_rules_json is not valid JSON")

        sender  = gl.message.sender_address
        creator = sender.as_hex if hasattr(sender, "as_hex") else str(sender)

        spec = {
            "contract_id":          c_id,
            "name":                 name.strip(),
            "endpoint":             endpoint.strip(),
            "http_method":          http_method.strip().upper(),
            "deterministic_rules":  det_rules,
            "semantic_rules":       sem_rules,
            "description":          description.strip(),
            "creator":              creator,
            "is_active":            True,
        }

        self.contracts[c_id]              = json.dumps(spec, sort_keys=True)
        self.contract_adjudications[c_id] = json.dumps([])
        self.contract_count = u256(int(self.contract_count) + 1)
        return c_id

    # -----------------------------------------------------------------------
    # Adjudication  (GenVM consensus entry-point)
    # -----------------------------------------------------------------------

    @gl.public.write
    def adjudicate(self, contract_id: str, target_url: str) -> str:
        """
        Adjudicate API compliance by fetching the live endpoint.

        Parameters
        ----------
        contract_id : str
            ID of a previously registered API specification.
        target_url : str
            The live URL to fetch.  Every validator node independently fetches
            this URL — no caller-supplied response data is ever trusted.

        Returns
        -------
        str
            Adjudication ID.  Call ``get_adjudication(adj_id)`` for the full
            verdict JSON.
        """
        c_id = contract_id.strip()
        if c_id not in self.contracts:
            raise glvm.UserError(f"Contract '{c_id}' not found")

        contract_spec = json.loads(self.contracts[c_id])
        if not contract_spec.get("is_active", True):
            raise glvm.UserError(f"Contract '{c_id}' is deactivated")

        # Capture immutable spec fields for closure
        det_rules     = contract_spec.get("deterministic_rules", {})
        sem_rules     = contract_spec.get("semantic_rules", [])
        c_name        = contract_spec.get("name", c_id)
        c_endpoint    = contract_spec.get("endpoint", "")
        c_method      = contract_spec.get("http_method", "GET")
        sem_rules_str = json.dumps(sem_rules, indent=2)
        url           = target_url.strip()

        # -------------------------------------------------------------------
        # leader_fn — executes on the leader validator
        # -------------------------------------------------------------------
        def leader_fn() -> dict:
            # Step 1: fetch the live API (non-deterministic I/O)
            raw = gl.nondet.get_webpage(url, mode="text")

            # Step 2: parse JSON body
            try:
                body = json.loads(raw)
                body = body if isinstance(body, dict) else {"_value": body}
            except Exception:
                body = {"_raw": str(raw)[:1000]}

            body_str = json.dumps(body, indent=2)[:3000]

            # Step 3: deterministic body checks — pure, no LLM
            det_violations = _evaluate_body_rules(det_rules, body)

            # Step 4: semantic LLM evaluation
            # exec_prompt is called DIRECTLY here (not delegated to a helper)
            # so the GenVM lint can identify this as the non-deterministic site.
            sem_status     = STATUS_COMPLIANT
            sem_summary    = "No semantic rules defined."
            sem_violations = []

            if sem_rules:
                prompt  = _build_semantic_prompt(
                    c_name, c_method, c_endpoint,
                    sem_rules_str, body_str, url,
                )
                raw_llm    = gl.nondet.exec_prompt(prompt, response_format="json")
                sem_result = _parse_json_safe(raw_llm)

                sem_status = sem_result.get("status", STATUS_COMPLIANT)
                if sem_status not in (STATUS_COMPLIANT, STATUS_NON_COMPLIANT,
                                      STATUS_INSUFFICIENT_EVIDENCE):
                    sem_status = STATUS_INSUFFICIENT_EVIDENCE

                sem_summary    = sem_result.get("summary", "")
                sem_violations = [
                    dict(v, rule_type="SEMANTIC")
                    for v in sem_result.get("violations", [])
                    if isinstance(v, dict) and v.get("requirement_id")
                ]

            return {
                "det_violations": det_violations,
                "sem_violations": sem_violations,
                "sem_status":     sem_status,
                "sem_summary":    sem_summary,
                "body_snapshot":  {k: body[k] for k in list(body.keys())[:10]},
            }

        # -------------------------------------------------------------------
        # validator_fn — executes independently on every other validator
        # -------------------------------------------------------------------
        def validator_fn(leader_result: glvm.Return) -> bool:
            """
            Equivalence Principle implementation.

            Each validator independently:
              (a) Fetches the same live URL via get_webpage.
              (b) Re-runs the identical deterministic checks.
              (c) Re-runs the semantic LLM prompt via exec_prompt.
            Consensus is required on violation requirement_ids and severities;
            free-form text (observed, summary) may legitimately differ.
            """
            if not isinstance(leader_result, glvm.Return):
                return False
            leader_data = leader_result.calldata
            if not isinstance(leader_data, dict):
                return False

            # (a) Independently fetch the live API
            raw = gl.nondet.get_webpage(url, mode="text")
            try:
                body = json.loads(raw)
                body = body if isinstance(body, dict) else {"_value": body}
            except Exception:
                body = {"_raw": str(raw)[:1000]}

            body_str = json.dumps(body, indent=2)[:3000]

            # (b) Re-run deterministic checks; violation IDs must match leader
            v_det        = _evaluate_body_rules(det_rules, body)
            leader_d_ids = sorted(v.get("requirement_id", "") for v in leader_data.get("det_violations", []))
            v_d_ids      = sorted(v.get("requirement_id", "") for v in v_det)
            if leader_d_ids != v_d_ids:
                return False

            # (c) Re-run semantic prompt DIRECTLY in validator_fn body
            if sem_rules:
                prompt = _build_semantic_prompt(
                    c_name, c_method, c_endpoint,
                    sem_rules_str, body_str, url,
                )
                raw_llm = gl.nondet.exec_prompt(prompt, response_format="json")
                v_sem   = _parse_json_safe(raw_llm)

                # Consensus gate 1: overall semantic verdict
                if v_sem.get("status") != leader_data.get("sem_status"):
                    return False

                # Consensus gate 2: violated requirement IDs
                leader_s_ids = sorted(
                    v.get("requirement_id", "")
                    for v in leader_data.get("sem_violations", [])
                )
                v_s_ids = sorted(
                    v.get("requirement_id", "")
                    for v in v_sem.get("violations", [])
                    if isinstance(v, dict)
                )
                if leader_s_ids != v_s_ids:
                    return False

                # Consensus gate 3: severity per requirement_id
                leader_sev = {
                    v.get("requirement_id"): v.get("severity")
                    for v in leader_data.get("sem_violations", [])
                }
                v_sev = {
                    v.get("requirement_id"): v.get("severity")
                    for v in v_sem.get("violations", [])
                    if isinstance(v, dict)
                }
                if leader_sev != v_sev:
                    return False

            return True

        # Run GenVM consensus
        result = glvm.run_nondet_unsafe(leader_fn, validator_fn)

        # -------------------------------------------------------------------
        # Persist the adjudication record
        # -------------------------------------------------------------------
        all_violations = result.get("det_violations", []) + result.get("sem_violations", [])
        sem_s          = result.get("sem_status", STATUS_COMPLIANT)

        if sem_s == STATUS_INSUFFICIENT_EVIDENCE:
            final_status = STATUS_INSUFFICIENT_EVIDENCE
        elif all_violations:
            final_status = STATUS_NON_COMPLIANT
        else:
            final_status = STATUS_COMPLIANT

        n      = int(self.adjudication_count) + 1
        adj_id = f"adj_{c_id}_{n}"

        sender = gl.message.sender_address
        caller = sender.as_hex if hasattr(sender, "as_hex") else str(sender)

        record = {
            "adjudication_id":       adj_id,
            "contract_id":           c_id,
            "adjudicator":           caller,
            "target_url":            url,
            "status":                final_status,
            "violations_count":      len(all_violations),
            "det_violations_count":  len(result.get("det_violations", [])),
            "sem_violations_count":  len(result.get("sem_violations", [])),
            "violations":            all_violations,
            "semantic_summary":      result.get("sem_summary", ""),
            "body_snapshot":         result.get("body_snapshot", {}),
        }

        self.adjudications[adj_id]        = json.dumps(record, sort_keys=True)
        self.adjudication_count           = u256(n)

        adj_list = json.loads(self.contract_adjudications.get(c_id) or "[]")
        adj_list.append(adj_id)
        self.contract_adjudications[c_id] = json.dumps(adj_list)

        return adj_id

    # -----------------------------------------------------------------------
    # Deactivation
    # -----------------------------------------------------------------------

    @gl.public.write
    def deactivate_contract(self, contract_id: str) -> None:
        """Deactivate a contract spec (owner or original creator only)."""
        c_id = contract_id.strip()
        if c_id not in self.contracts:
            raise glvm.UserError(f"Contract '{c_id}' not found")
        spec   = json.loads(self.contracts[c_id])
        sender = gl.message.sender_address
        caller = sender.as_hex if hasattr(sender, "as_hex") else str(sender)
        owner  = self.owner.as_hex if hasattr(self.owner, "as_hex") else str(self.owner)
        if caller != spec.get("creator") and caller != owner:
            raise glvm.UserError("Only the creator or owner may deactivate this contract")
        spec["is_active"] = False
        self.contracts[c_id] = json.dumps(spec, sort_keys=True)

    # -----------------------------------------------------------------------
    # View methods  (all return str — required for GenVM schema compatibility)
    # -----------------------------------------------------------------------

    @gl.public.view
    def get_contract(self, contract_id: str) -> str:
        """Return the registered API specification as a JSON string."""
        data = self.contracts.get(contract_id.strip())
        if not data:
            raise glvm.UserError(f"Contract '{contract_id}' not found")
        return data

    @gl.public.view
    def get_adjudication(self, adjudication_id: str) -> str:
        """Return the full adjudication record as a JSON string."""
        data = self.adjudications.get(adjudication_id.strip())
        if not data:
            raise glvm.UserError(f"Adjudication '{adjudication_id}' not found")
        return data

    @gl.public.view
    def get_contract_adjudications(self, contract_id: str) -> str:
        """Return a JSON array of adjudication IDs for the given contract."""
        data = self.contract_adjudications.get(contract_id.strip())
        return data if data else "[]"

    @gl.public.view
    def is_compliant(self, adjudication_id: str) -> bool:
        """Return True if the adjudication status is COMPLIANT."""
        data = self.adjudications.get(adjudication_id.strip())
        if not data:
            raise glvm.UserError(f"Adjudication '{adjudication_id}' not found")
        return json.loads(data).get("status") == STATUS_COMPLIANT

    @gl.public.view
    def get_stats(self) -> str:
        """Return contract and adjudication counts as a JSON string."""
        owner = self.owner.as_hex if hasattr(self.owner, "as_hex") else str(self.owner)
        return json.dumps({
            "total_contracts":     int(self.contract_count),
            "total_adjudications": int(self.adjudication_count),
            "owner":               owner,
        })
