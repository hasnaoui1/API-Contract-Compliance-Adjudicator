"""
Test fixtures and mock VM harness for GenLayer Intelligent Contract testing.
Allows fast in-memory execution and unit testing of ApiContractComplianceAdjudicator.
"""

import sys
import types
import json
import pytest
from dataclasses import dataclass


# -----------------------------------------------------------------------------
# Standalone Mock GenLayer Runtime for In-Memory Unit/Integration Testing
# -----------------------------------------------------------------------------

class MockAddress:
    def __init__(self, val="0x1111111111111111111111111111111111111111"):
        if isinstance(val, MockAddress):
            self.hex_val = val.hex_val
        elif isinstance(val, bytes):
            self.hex_val = "0x" + val.hex()
        else:
            self.hex_val = str(val)

    @property
    def as_hex(self):
        return self.hex_val

    def __str__(self):
        return self.hex_val

    def __repr__(self):
        return f"Address('{self.hex_val}')"

    def __eq__(self, other):
        if isinstance(other, MockAddress):
            return self.hex_val.lower() == other.hex_val.lower()
        if isinstance(other, str):
            return self.hex_val.lower() == other.lower()
        return False

    def __hash__(self):
        return hash(self.hex_val.lower())


class MockUserError(Exception):
    pass


class MockReturn:
    def __init__(self, calldata):
        self.calldata = calldata


class MockTreeMap(dict):
    """Dictionary mimicking GenLayer TreeMap in-memory storage."""
    def get_or_insert_default(self, key, default_fn=None):
        if key not in self:
            self[key] = default_fn() if default_fn else MockTreeMap()
        return self[key]


class MockDynArray(list):
    """List mimicking GenLayer DynArray."""
    pass


class MockU256(int):
    """Integer mimicking GenLayer u256."""
    def __new__(cls, val=0):
        return super().__new__(cls, int(val))


class MockPublic:
    @staticmethod
    def write(fn):
        return fn

    @staticmethod
    def view(fn):
        return fn


class MockMessage:
    sender_address = MockAddress("0xAlice00000000000000000000000000000000000")


class MockNondet:
    _llm_responses = []
    _llm_handler = None

    @classmethod
    def exec_prompt(cls, prompt: str, *, response_format="json", **kwargs):
        if cls._llm_handler:
            return cls._llm_handler(prompt)
        if cls._llm_responses:
            resp = cls._llm_responses.pop(0)
            if callable(resp):
                return resp(prompt)
            return resp
        return "{}"


class MockVM:
    UserError = MockUserError
    Return = MockReturn

    @staticmethod
    def run_nondet_unsafe(leader_fn, validator_fn):
        leader_output = leader_fn()
        leader_return = MockReturn(leader_output)
        is_valid = validator_fn(leader_return)
        if not is_valid:
            raise MockUserError("Equivalence Principle: Validators rejected leader proposal.")
        return leader_output

    @staticmethod
    def run_nondet(leader_fn, validator_fn):
        return MockVM.run_nondet_unsafe(leader_fn, validator_fn)


# Register mock genlayer module in sys.modules if not present
if "genlayer" not in sys.modules:
    genlayer_mod = types.ModuleType("genlayer")
    gl_mod = types.ModuleType("genlayer.gl")
    glvm_mod = types.ModuleType("genlayer.gl.vm")
    gleq_mod = types.ModuleType("genlayer.gl.eq_principle")

    class MockContract:
        pass

    genlayer_mod.Address = MockAddress
    genlayer_mod.u256 = MockU256
    genlayer_mod.i256 = int
    genlayer_mod.TreeMap = MockTreeMap
    genlayer_mod.DynArray = MockDynArray
    genlayer_mod.allow_storage = lambda cls: cls

    gl_mod.Contract = MockContract
    gl_mod.public = MockPublic
    gl_mod.message = MockMessage
    gl_mod.nondet = MockNondet
    gl_mod.vm = MockVM
    gl_mod.eq_principle = gleq_mod

    glvm_mod.UserError = MockUserError
    glvm_mod.Return = MockReturn
    glvm_mod.run_nondet_unsafe = MockVM.run_nondet_unsafe
    glvm_mod.run_nondet = MockVM.run_nondet

    genlayer_mod.gl = gl_mod
    sys.modules["genlayer"] = genlayer_mod
    sys.modules["genlayer.gl"] = gl_mod
    sys.modules["genlayer.gl.vm"] = glvm_mod
    sys.modules["genlayer.gl.eq_principle"] = gleq_mod


@pytest.fixture(autouse=True)
def reset_mock_state():
    """Reset mock LLM state and sender before each test."""
    import genlayer.gl as gl
    gl.nondet._llm_responses.clear()
    gl.nondet._llm_handler = None
    gl.message.sender_address = MockAddress("0xAlice00000000000000000000000000000000000")
    yield
    gl.nondet._llm_responses.clear()
    gl.nondet._llm_handler = None


class DirectVMHelper:
    def mock_llm(self, handler):
        import genlayer.gl as gl
        if callable(handler):
            gl.nondet._llm_handler = handler
        else:
            gl.nondet._llm_handler = lambda prompt: handler

    def clear_mocks(self):
        import genlayer.gl as gl
        gl.nondet._llm_handler = None
        gl.nondet._llm_responses.clear()


@pytest.fixture
def direct_vm():
    vm = DirectVMHelper()
    yield vm
    vm.clear_mocks()


@pytest.fixture
def adjudicator_contract():
    """Instantiate a fresh contract instance."""
    from contracts.api_contract_adjudicator import ApiContractComplianceAdjudicator
    return ApiContractComplianceAdjudicator()

