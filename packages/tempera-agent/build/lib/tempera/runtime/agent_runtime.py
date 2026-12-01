"""Legacy runtime name for the single-proposal gate and offline run adapter."""

from tempera.runtime.policy_gate import PolicyGate, build_initial_state, load_config

AgentRuntime = PolicyGate

__all__ = ["AgentRuntime", "PolicyGate", "build_initial_state", "load_config"]
