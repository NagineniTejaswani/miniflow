from typer.testing import CliRunner

import miniflow.cli as cli
from miniflow.executor import FakeExecutor
from tests.test_inputs import INPUT_WF


def test_cli_enforces_and_maps_declared_inputs(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "DockerJobExecutor", lambda **kw: FakeExecutor())
    wf = tmp_path / "wf.yaml"
    wf.write_text(INPUT_WF)
    data = tmp_path / "day1.csv"
    data.write_text("a,b\n1,2\n")
    runs = tmp_path / "runs"
    runner = CliRunner()

    missing = runner.invoke(cli.app, ["run", str(wf), "--runs-dir", str(runs)])
    assert missing.exit_code == 1 and "orders" in missing.output
    assert not runs.exists()                                     # nothing created

    plain = runner.invoke(cli.app, ["run", str(wf), "--input", str(data), "--runs-dir", str(runs)])
    assert plain.exit_code == 1 and "Hint" in plain.output

    ok = runner.invoke(cli.app, ["run", str(wf), "--input", f"orders={data}",
                                 "--set", "region=US", "--runs-dir", str(runs)])
    assert ok.exit_code == 0, ok.output
    workspace = next(runs.glob("*/workspace"))
    assert (workspace / "orders.csv").read_text() == "a,b\n1,2\n"
    assert (workspace / "region.txt").read_text() == "US"