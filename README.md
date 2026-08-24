# GenLayer API Contract Compliance Adjudicator

[![GenLayer Intelligent Contract](https://img.shields.io/badge/GenLayer-Intelligent%20Contract-blueviolet)](https://genlayer.com)
[![GenVM Python](https://img.shields.io/badge/GenVM-Python%203.13-blue)](https://docs.genlayer.com)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

A reusable, decentralized **Intelligent Contract primitive** on the **GenLayer blockchain** that enables multi-party verification and consensus-backed adjudication of API specifications against execution evidence.

---

## 1. Problem

Traditional smart contracts are fundamentally restricted to strict deterministic computation. While they can perform simple primitive checks:
```python
if response.status_code == 200 and response.body.get("active") is True:
    return True
```
Real-world API service level agreements (SLAs) and API contracts contain **semantic requirements** that deterministic code alone cannot evaluate:

- *"The endpoint must return an active account in good standing and must not leak internal authentication secrets or password hashes."*
- *"The returned product description must accurately describe the requested item and not contain generic placeholder lorem-ipsum text."*
- *"The payload must not expose sensitive PII or credentials under nested arbitrary keys."*

Consider an API returning:
```json
{
  "status": 200,
  "body": {
    "id": 123,
    "email": "alice@example.com",
    "active": true,
    "account_state": "permanently_suspended_for_fraud",
    "password_hash": "$2a$12$e8Y7Yx9Qp1Kz7Yq..."
  }
}
```
A deterministic contract checking only `status == 200` and `body.active == True` would falsely mark this response as compliant, completely missing the fact that the account is suspended and critical security credentials were leaked.

---

## 2. Solution

The **API Contract Compliance Adjudicator** merges **fast deterministic validation** with **GenLayer's consensus-backed semantic reasoning**:

1. **Deterministic Phase**: Directly verifies status codes, latency thresholds, JSON formatting, primitive field types, required headers, and forbidden credential keys.
2. **Semantic Phase**: Evaluates natural language contract invariants using non-deterministic LLM reasoning executed inside the GenVM validator network.
3. **Equivalence Principle Consensus**: Ensures independent validators verify and reach decentralized agreement on the structured compliance outcome (status, failed requirement IDs, severity classifications) without requiring bit-for-bit identity on free-form reasoning text.
4. **Persistent On-Chain State**: Records verified adjudication decisions and violation reports permanently on the GenLayer ledger for downstream smart contract consumers (e.g., automated SLA payouts, escrow releases, decentralized reputation scores).

---

## 3. Architecture

```
                  +-------------------------------------------------+
                  |      API Contract Compliance Adjudicator        |
                  +-------------------------------------------------+
                                           |
                                [ Evidence Submission ]
                                           |
                    +----------------------+----------------------+
                    |                                             |
                    v                                             v
        [ Deterministic Engine ]                     [ Semantic Reasoning Engine ]
         - HTTP Status Codes                          - Contextual status evaluation
         - Latency / Response Time                    - Complex credential leak analysis
         - Required Fields & Types                    - Domain-specific semantic rules
         - Forbidden Key Leaks                        - Natural language contracts
                    |                                             |
                    +----------------------+----------------------+
                                           |
                                           v
                              +-------------------------+
                              |         Leader          |
                              |  (Proposes Adjudication)|
                              +-------------------------+
                                           |
             +-----------------------------+-----------------------------+
             |                             |                             |
             v                             v                             v
      [ Validator A ]               [ Validator B ]               [ Validator C ]
    (Independent Eval)            (Independent Eval)            (Independent Eval)
             |                             |                             |
             +-----------------------------+-----------------------------+
                                           |
                                           v
                             [ Equivalence Principle ]
                      * Strict match on overall status
                      * Exact match on failed requirement IDs
                      * Severity classification parity
                      * Fuzzy tolerance on textual reasoning
                                           |
                                           v
                                   [ Consensus State ]
                      * Persistent Adjudication Record (TreeMap)
                      * Indexed per Contract & Adjudication ID
```

---

## 4. Why GenLayer (vs. Centralized LLM Backend)

| Feature | Centralized Backend + LLM | GenLayer Intelligent Contract |
| :--- | :--- | :--- |
| **Trust Model** | Single point of failure; operator can manipulate prompts or results | Decentralized multi-validator consensus with economic security |
| **Consensus Mechanism** | None; single LLM output | Optimistic Democracy with Equivalence Principle |
| **Composability** | Off-chain; requires custom webhooks/bridges to trigger Web3 actions | Direct on-chain composability with DeFi, DAOs, and Escrow contracts |
| **Auditability** | Ephemeral or private database logs | Immutable on-chain ledger history of every adjudication and rule set |
| **Censorship Resistance** | API provider or host can censor adverse compliance findings | Transparent and permissionless contract execution |

---

## 5. Contract API Reference

The contract is implemented in `contracts/api_contract_adjudicator.py` and inherits from `gl.Contract`.

### Public Write Methods

#### `register_contract`
Registers a new API specification on-chain.
```python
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
) -> str
```
- **Parameters**:
  - `contract_id`: Unique identifier (e.g. `"user_service_v1"`).
  - `name`: Human-readable title for the API service.
  - `endpoint`: API route pattern (e.g. `"/users/{id}"`).
  - `http_method`: HTTP method (`"GET"`, `"POST"`, `"PUT"`, `"DELETE"`).
  - `deterministic_rules_json`: JSON string specifying deterministic constraints (status, latency, required fields, forbidden fields, required headers).
  - `semantic_rules_json`: JSON string list of natural language rules with unique requirement IDs and severities.
  - `description`: Optional documentation or metadata.
- **Returns**: Registered `contract_id`.

#### `adjudicate`
Adjudicates an API execution evidence against the registered contract rules.
```python
@gl.public.write
def adjudicate(
    self,
    contract_id: str,
    evidence_json: str,
) -> str
```
- **Parameters**:
  - `contract_id`: Identifier of the registered contract.
  - `evidence_json`: JSON string containing request, response, latency, and timestamp evidence.
- **Returns**: Unique `adjudication_id` (e.g. `"adj_user_service_v1_1"`).

---

### Public View Methods

#### `get_contract`
Retrieves full specification details for a contract.
```python
@gl.public.view
def get_contract(self, contract_id: str) -> dict
```

#### `get_adjudication`
Retrieves the complete adjudication record, status, and violation breakdown.
```python
@gl.public.view
def get_adjudication(self, adjudication_id: str) -> dict
```

#### `get_contract_adjudications`
Returns a list of all adjudication IDs associated with a given contract.
```python
@gl.public.view
def get_contract_adjudications(self, contract_id: str) -> list[str]
```

#### `is_compliant`
Convenience check returning `True` if the adjudication resulted in `COMPLIANT`.
```python
@gl.public.view
def is_compliant(self, adjudication_id: str) -> bool
```

#### `get_stats`
Returns system statistics including total contracts, total adjudications, and owner address.
```python
@gl.public.view
def get_stats(self) -> dict
```

---

## 6. State Model

To optimize storage cost and maintain GenVM compatibility, storage is structured using GenLayer's storage types:

```python
class ApiContractComplianceAdjudicator(gl.Contract):
    contracts: TreeMap[str, str]               # contract_id -> JSON string of APIContract
    adjudications: TreeMap[str, str]           # adjudication_id -> JSON string of AdjudicationRecord
    contract_adjudications: TreeMap[str, str]  # contract_id -> JSON string list of adjudication_ids
    contract_count: u256                       # Total contracts registered
    adjudication_count: u256                   # Total adjudications executed
    owner: Address                             # Contract deployer
```

- **TreeMap**: Used for key-value lookups (`contracts`, `adjudications`, and secondary indices).
- **JSON Serialization**: Enforces deterministic key order (`sort_keys=True`) ensuring reproducible storage representation.
- **u256 Counters**: Tracks totals using GenVM integer primitives.

---

## 7. Consensus & Equivalence Principle Design

Natural language outputs generated by LLMs are inherently non-deterministic; comparing raw string representations between validators (`leader_output == validator_output`) will cause consensus failures due to subtle wording variations.

### Equivalence Principle Implementation
The contract utilizes `gl.vm.run_nondet_unsafe` with a custom `validator_fn`:

```python
def validator_fn(leader_result) -> bool:
    if not isinstance(leader_result, glvm.Return):
        return False

    leader_data = leader_result.calldata
    v_eval = execute_semantic_eval()  # Independent validator execution

    # 1. Strict Status Agreement
    if leader_data.get("status") != v_eval.get("status"):
        return False

    # 2. Failed Requirement IDs Agreement
    leader_req_ids = sorted([str(v.get("requirement_id", "")) for v in leader_data.get("violations", [])])
    v_req_ids = sorted([str(v.get("requirement_id", "")) for v in v_eval.get("violations", [])])
    if leader_req_ids != v_req_ids:
        return False

    # 3. Severity Classification Parity
    leader_severities = {str(v.get("requirement_id")): v.get("severity") for v in leader_data.get("violations", [])}
    v_severities = {str(v.get("requirement_id")): v.get("severity") for v in v_eval.get("violations", [])}
    for req_id, l_sev in leader_severities.items():
        if v_severities.get(req_id) != l_sev:
            return False

    # Explanatory text (observed, reasoning, summary) is allowed to vary
    return True
```

### Validator Independence
1. **Leader Phase**: The leader node evaluates the evidence and proposes a structured adjudication.
2. **Validator Verification**: Each validator independently executes the prompt with the exact same inputs (contract specification + evidence).
3. **Consensus Validation**: The validator verifies that the leader's proposal aligns with its independent findings on all structural criteria. If the leader attempts to fabricate or omit violations, validators reject the proposal.

---

## 8. Security & Trust Model

### What This Contract Proves
- **Evidence Adjudication**: Proves whether the **submitted evidence** complies with the registered API contract specification according to consensus-backed deterministic and semantic evaluation.

### What This Contract Does NOT Claim
- It does **not** claim cryptographically verified API execution (TLSNotary / zkTLS) unless the evidence itself is accompanied by cryptographic proofs or fetched directly via `gl.nondet.web` in a deterministic environment.
- Malicious actors submitting fabricated evidence will be adjudicated strictly on the basis of what was submitted.

### Missing Evidence Handling
If a contract mandates a specific metric (e.g. `max_latency_ms <= 500`) and the submitter omits `response_time_ms` from the evidence, the contract marks the adjudication as:
```
STATUS = "INSUFFICIENT_EVIDENCE"
```
The contract never allows an LLM to hallucinate missing data.

---

## 9. Example Scenarios

Six complete scenario files are available in `examples/`:

1. **`01_compliant_user_api.json`**: All deterministic and semantic requirements met.
   - Status: `COMPLIANT`
2. **`02_sensitive_leak_violation.json`**: Body contains `password_hash` and `auth_token`.
   - Status: `NON_COMPLIANT` (Deterministic Critical Violations)
3. **`03_semantic_user_status_violation.json`**: HTTP 200 OK, but account state is suspended.
   - Status: `NON_COMPLIANT` (Semantic High Violation)
4. **`04_insufficient_latency_evidence.json`**: Latency required but omitted in evidence.
   - Status: `INSUFFICIENT_EVIDENCE`
5. **`05_type_mismatch_violation.json`**: Field `id` is a string instead of integer.
   - Status: `NON_COMPLIANT` (Deterministic Type Mismatch)
6. **`06_missing_required_field_violation.json`**: Required field `email` missing from body.
   - Status: `NON_COMPLIANT` (Deterministic Missing Field)

---

## 10. Testing & Verification

### Running Automated Tests

Run the full pytest suite:
```bash
python -m pytest tests/ -v
```

Output:
```
tests/test_consensus.py::TestSemanticAndConsensus::test_semantic_compliant_agreement PASSED
tests/test_consensus.py::TestSemanticAndConsensus::test_semantic_violation_active_user PASSED
tests/test_consensus.py::TestSemanticAndConsensus::test_equivalence_principle_tolerates_different_reasoning_text PASSED
tests/test_consensus.py::TestSemanticAndConsensus::test_validator_rejects_status_disagreement PASSED
tests/test_consensus.py::TestSemanticAndConsensus::test_validator_rejects_requirement_id_mismatch PASSED
tests/test_contract.py::TestContractLifecycleAndState::test_register_and_retrieve_contract PASSED
tests/test_contract.py::TestContractLifecycleAndState::test_duplicate_registration_fails PASSED
tests/test_contract.py::TestContractLifecycleAndState::test_adjudications_indexing_and_history PASSED
tests/test_contract.py::TestContractLifecycleAndState::test_get_nonexistent_contract_or_adjudication PASSED
tests/test_validation.py::TestDeterministicValidation::test_compliant_response PASSED
tests/test_validation.py::TestDeterministicValidation::test_http_status_code_mismatch PASSED
tests/test_validation.py::TestDeterministicValidation::test_missing_required_field PASSED
tests/test_validation.py::TestDeterministicValidation::test_field_type_mismatch PASSED
tests/test_validation.py::TestDeterministicValidation::test_sensitive_field_exposure PASSED
tests/test_validation.py::TestDeterministicValidation::test_latency_threshold_exceeded PASSED
tests/test_validation.py::TestDeterministicValidation::test_missing_latency_evidence_returns_insufficient_evidence PASSED
tests/test_validation.py::TestDeterministicValidation::test_multiple_simultaneous_violations PASSED

============================= 17 passed in 0.10s ==============================
```

### Running the End-to-End Demo Script

```bash
python scripts/demo_adjudication.py
```

---

## 11. Deployment Guide (GenLayer Studio)

1. **Launch GenLayer Studio**:
   ```bash
   genlayer studio
   # Open browser at http://localhost:4000
   ```

2. **Load Contract**:
   - In Studio, create a new Intelligent Contract and paste `contracts/api_contract_adjudicator.py`.
   - Ensure the runner dependency header is set:
     ```python
     # { "Depends": "py-genlayer:9b8kjyda2ycxyq4ea6g4yfpnydxhd52gqba5rb8dw7krkh5mn9p0" }
     ```

3. **Deploy**:
   - Click **Deploy Contract**.
   - Note the deployed contract address.

4. **Register & Adjudicate**:
   - Call `register_contract` passing the contract specification JSON.
   - Call `adjudicate` passing the evidence JSON.
   - Query `get_adjudication` to view the consensus-backed adjudication report.

---

## 12. GenLayer APIs Reference

| GenLayer SDK API | Usage Description | Official Documentation URL |
| :--- | :--- | :--- |
| `gl.Contract` | Base class for Intelligent Contracts | [GenLayer Contracts](https://docs.genlayer.com/developers/intelligent-contracts/introduction) |
| `@gl.public.write` | Method decorator for state-modifying transactions | [Contract Methods](https://docs.genlayer.com/developers/intelligent-contracts/introduction) |
| `@gl.public.view` | Method decorator for read-only contract calls | [Contract Methods](https://docs.genlayer.com/developers/intelligent-contracts/introduction) |
| `gl.nondet.exec_prompt` | Executes LLM prompts with structured JSON output | [Crafting Prompts](https://docs.genlayer.com/developers/intelligent-contracts/crafting-prompts) |
| `gl.vm.run_nondet_unsafe` | Executes leader/validator consensus with Equivalence Principle | [Equivalence Principle](https://docs.genlayer.com/developers/intelligent-contracts/introduction) |
| `gl.vm.Return` | Wrapper type representing successful leader output | [GenLayer VM API](https://sdk.genlayer.com/main/_static/ai/api.txt) |
| `gl.vm.UserError` | VM error raised when preconditions or validations fail | [GenLayer VM API](https://sdk.genlayer.com/main/_static/ai/api.txt) |
| `TreeMap` | Persistent key-value storage collection in GenVM | [GenLayer Storage](https://docs.genlayer.com/developers/intelligent-contracts/storage) |
| `Address` | EVM/GenLayer 20-byte address wrapper | [GenLayer Types](https://docs.genlayer.com/developers/intelligent-contracts/storage) |
| `u256` | 256-bit unsigned integer storage primitive | [GenLayer Storage](https://docs.genlayer.com/developers/intelligent-contracts/storage) |

---

## License

This project is licensed under the [MIT License](LICENSE).
