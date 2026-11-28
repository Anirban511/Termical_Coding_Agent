from typer.testing import CliRunner
from forge.cli import app

runner = CliRunner()


def test_cli_help() -> None:
    """Check that forge --help lists all 4 required subcommands."""
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "run" in result.output
    assert "tools" in result.output
    assert "serve" in result.output
    assert "eval" in result.output


def test_cli_tools_lists_the_registered_tools() -> None:
    result = runner.invoke(app, ["tools"])
    assert result.exit_code == 0
    for name in ("read_file", "edit_file", "run_tests", "finish"):
        assert name in result.output
