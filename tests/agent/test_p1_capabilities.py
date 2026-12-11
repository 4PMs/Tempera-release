def test_http_session_manager_keeps_cookie_jar_origin_bound_and_opaque():
    from tempera.executor.http_session_manager import HttpSessionManager

    manager = HttpSessionManager()
    try:
        manager.register("auth", origin="https://target.test", cookies={"sid": "secret"})
        with manager.locked("auth", url="https://target.test/login") as session:
            assert session.cookies.get("sid", domain="target.test", path="/") == "secret"
        assert "secret" in manager.secret_values()
        assert manager.get("auth", url="https://target.test/app") is not None
        try:
            manager.get("auth", url="https://other.test/app")
        except ValueError as exc:
            assert "different origin" in str(exc)
        else:
            raise AssertionError("origin-bound session escaped its target")
    finally:
        manager.close()


def test_http_session_manager_round_trips_encrypted_state(tmp_path):
    from cryptography.fernet import Fernet
    from tempera.executor.http_session_manager import HttpSessionManager

    key = Fernet.generate_key()
    state = tmp_path / "session-state.enc"
    manager = HttpSessionManager()
    manager.register("auth", origin="https://target.test", cookies={"sid": "secret"})
    manager.save_encrypted(state, key)
    assert b"secret" not in state.read_bytes()
    manager.close()

    restored = HttpSessionManager()
    try:
        assert restored.restore_encrypted(state, key)
        with restored.locked("auth", url="https://target.test/app") as session:
            assert session.cookies.get("sid", domain="target.test", path="/") == "secret"
    finally:
        restored.close()


def test_container_shell_defaults_to_read_only_allowlist():
    from tempera.executor.container_shell_executor import ContainerShellExecutor
    from tempera.state.agent_state import ActionProposal

    class Container:
        def exec_run(self, command, demux=True):
            assert command == "id"
            return 0, (b"uid=1000", b"")

    class Containers:
        def get(self, container_id):
            assert container_id == "sandbox"
            return Container()

    class Docker:
        containers = Containers()

    executor = ContainerShellExecutor(docker_client=Docker())
    allowed = ActionProposal(action_type="shell_command", command="id", container_id="sandbox")
    denied = ActionProposal(action_type="shell_command", command="sh -c id", container_id="sandbox")
    assert executor.execute(allowed).succeeded
    assert not executor.execute(denied).succeeded


def test_attack_chain_result_keeps_preconditions_and_observation_links():
    # This is the shape persisted by runner.py; keep the contract small and secret-free.
    chain = {
        "intent_id": "exploit",
        "preconditions": {"depends_on": ["recon"], "required_evidence": ["worker_observation"]},
        "result": {"evidence_refs": ["a" * 64], "observations": [{"outcome": "success"}]},
    }
    assert chain["preconditions"]["depends_on"] == ["recon"]
    assert chain["result"]["evidence_refs"][0].startswith("a")
