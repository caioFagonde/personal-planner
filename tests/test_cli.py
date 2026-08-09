from pathlib import Path

from typer.testing import CliRunner

from ascend.cli import app

runner = CliRunner()


def test_cli_init_and_seed(tmp_path: Path, monkeypatch: any) -> None:
    monkeypatch.setenv("ASCEND_HOME", str(tmp_path))
    res_init = runner.invoke(app, ["init"])
    assert res_init.exit_code == 0
    assert "ASCEND INITIALIZED" in res_init.stdout

    res_seed = runner.invoke(app, ["seed-demo"])
    assert res_seed.exit_code == 0
    assert "DEMO SEED COMPLETE" in res_seed.stdout


def test_cli_task_commands(tmp_path: Path, monkeypatch: any) -> None:
    monkeypatch.setenv("ASCEND_HOME", str(tmp_path))
    runner.invoke(app, ["init"])
    res_add = runner.invoke(app, ["task", "add", "CLI Integration Task", "--priority", "high"])
    assert res_add.exit_code == 0
    assert "TASK ADDED" in res_add.stdout

    res_list = runner.invoke(app, ["task", "list"])
    assert res_list.exit_code == 0
    assert "CLI Integration Task" in res_list.stdout


def test_cli_note_commands_and_search(tmp_path: Path, monkeypatch: any) -> None:
    monkeypatch.setenv("ASCEND_HOME", str(tmp_path))
    res_note = runner.invoke(
        app,
        ["note", "add", "CLI Note Title", "--content", "Secret note body", "--tags", "cli,test"],
    )
    assert res_note.exit_code == 0
    assert "NOTE CREATED" in res_note.stdout

    res_search = runner.invoke(app, ["search", "Secret"])
    assert res_search.exit_code == 0
    assert "CLI Note Title" in res_search.stdout
