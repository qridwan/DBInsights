"""`collector_enabled_in_container`'s override: the dashboard's own container has no Docker
socket to ask a sibling container directly, so it asserts the answer instead — this must never
silently change what the real ablation harness (run on the host, `docker` available) does."""

from unittest.mock import patch

from experiments.load.harness import collector_enabled_in_container


def test_without_the_override_it_shells_out_to_docker():
    with patch("subprocess.run") as run:
        run.return_value.stdout = "http://collector:8700/v1/operations\n"
        assert collector_enabled_in_container("ecommerce") is True
        run.assert_called_once()
        assert run.call_args.args[0][:3] == ["docker", "compose", "exec"]


def test_the_override_true_values_skip_the_docker_call_entirely():
    with patch("subprocess.run") as run:
        with patch.dict("os.environ", {"DBINSIGHT_COLLECTOR_ENABLED": "1"}):
            assert collector_enabled_in_container("ecommerce") is True
        run.assert_not_called()


def test_the_override_false_values_also_skip_the_docker_call():
    with patch("subprocess.run") as run:
        for value in ("0", "false", ""):
            with patch.dict("os.environ", {"DBINSIGHT_COLLECTOR_ENABLED": value}):
                assert collector_enabled_in_container("ecommerce") is False
        run.assert_not_called()


def test_an_absent_override_falls_back_to_the_real_docker_based_check():
    with patch("subprocess.run") as run:
        run.return_value.stdout = ""
        with patch.dict("os.environ", {}, clear=False):
            import os

            os.environ.pop("DBINSIGHT_COLLECTOR_ENABLED", None)
            assert collector_enabled_in_container("blog") is False
        run.assert_called_once()
