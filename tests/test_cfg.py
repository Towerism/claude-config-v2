"""cfg deploys, reports drift and rolls back, always into a temporary Claude home."""

import json
import shutil
import subprocess

import pytest

from tests.conftest import ROOT, load

cfg = load(ROOT / "tools" / "cfg.py", "cfg")
REAL_ORIGIN_URL = cfg.origin_url
FRAGMENT_ENV = {"OMC_GIT_GUARDRAILS": "0", "SLASH_COMMAND_TOOL_CHAR_BUDGET": "45000"}


@pytest.fixture(scope="session")
def local_origin(tmp_path_factory):
    """A bare repo holding this checkout's HEAD as main: the sync clone's origin in these tests."""
    bare = tmp_path_factory.mktemp("origin") / "claude-config.git"
    env = {"PATH": "/usr/bin:/bin", "HOME": "/nonexistent"}
    for argv in (
        ["git", "init", "-q", "--bare", "-b", "main", str(bare)],
        ["git", "-C", str(bare), "config", "receive.shallowUpdate", "true"],  # CI checks out shallow
        ["git", "-C", str(ROOT), "push", "-q", str(bare), "HEAD:refs/heads/main"],
    ):
        subprocess.run(argv, check=True, capture_output=True, env=env)
    return bare


@pytest.fixture(autouse=True)
def offline(local_origin, monkeypatch):
    """A deploy clones from the local bare repo, never from this checkout's real origin."""
    monkeypatch.setattr(cfg, "origin_url", lambda: str(local_origin))


def run(home, *args):
    return cfg.main([*args, "--target", str(home)])


@pytest.fixture
def home(tmp_path):
    return tmp_path / "claude"


def test_first_deploy_needs_a_host(home, capsys):
    assert run(home, "deploy") == 2
    assert "--host" in capsys.readouterr().err


def test_unknown_host(home, capsys):
    assert run(home, "plan", "--host", "nope") == 2
    assert "no host profile" in capsys.readouterr().err


def test_deploy_without_yes_changes_nothing(home, capsys):
    assert run(home, "deploy", "--host", "personal") == 0
    assert "dry run" in capsys.readouterr().out
    assert not home.exists()


def test_deploy_installs_everything_the_host_selects(home):
    assert run(home, "deploy", "--host", "work", "--yes") == 0
    host = json.loads((ROOT / "hosts" / "work.json").read_text())
    for skill in host["skills"]:
        assert (home / "skills" / skill / "SKILL.md").is_file()
    for hook in host["hooks"]:
        assert (home / "hooks" / hook).is_file()
    settings = json.loads((home / "settings.json").read_text())
    assert settings["enabledPlugins"] == {"oh-my-claudecode@omc": True}
    commands = [h["command"] for g in settings["hooks"]["SubagentStart"] for h in g["hooks"]]
    assert commands == [f"python3 -I {home}/hooks/host_default.py"]
    assert "bash_guard.py" not in json.dumps(settings)
    state = json.loads((home / "claude-config" / "state.json").read_text())
    assert state["host"] == "work" and state["defaultTracker"] == "jira"
    assert "{claude_home}" not in (home / "settings.json").read_text()


def test_keybindings_deploy_on_every_host_and_roll_back(home):
    """ctrl+t opens a browser tab in a web terminal, so pinning a session also has ctrl+p."""
    assert run(home, "deploy", "--host", "personal", "--yes") == 0
    agents = [b for b in json.loads((home / "keybindings.json").read_text())["bindings"] if b["context"] == "Agents"]
    assert agents[0]["bindings"]["ctrl+p"] == "agents:togglePin"
    assert run(home, "rollback") == 0
    assert not (home / "keybindings.json").exists()


def test_deployed_blocks_are_identical_across_hosts(tmp_path):
    blocks = []
    for host in ("personal", "work"):
        home = tmp_path / host
        assert run(home, "deploy", "--host", host, "--yes") == 0
        md = (home / "CLAUDE.md").read_text()
        blocks.append(md[md.index(cfg.START):md.index(cfg.END)])
    assert blocks[0] == blocks[1] and "## Rules" in blocks[0]


def test_deploy_is_idempotent(home, capsys):
    run(home, "deploy", "--host", "personal", "--yes")
    before = (home / "settings.json").read_bytes(), (home / "CLAUDE.md").read_bytes()
    capsys.readouterr()
    assert run(home, "deploy", "--yes") == 0
    assert "nothing to change" in capsys.readouterr().out
    assert before == ((home / "settings.json").read_bytes(), (home / "CLAUDE.md").read_bytes())


def test_existing_settings_and_omc_block_survive(home):
    home.mkdir()
    (home / "settings.json").write_text(json.dumps({"theme": "dark", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "x"}]}]}}))
    (home / "CLAUDE.md").write_text("<!-- OMC:START -->\nomc rules\n<!-- OMC:END -->\n")
    run(home, "deploy", "--host", "personal", "--yes")
    settings = json.loads((home / "settings.json").read_text())
    assert settings["theme"] == "dark" and "Stop" in settings["hooks"]
    md = (home / "CLAUDE.md").read_text()
    assert md.startswith("<!-- OMC:START -->\nomc rules\n<!-- OMC:END -->")
    assert md.count(cfg.START) == 1 and "## Rules" in md


def test_claude_md_block_is_replaced_not_duplicated(home):
    home.mkdir()
    (home / "CLAUDE.md").write_text(f"top\n\n{cfg.START}\nSTALE-BLOCK\n{cfg.END}\nbottom\n")
    run(home, "deploy", "--host", "personal", "--yes")
    md = (home / "CLAUDE.md").read_text()
    assert md.startswith("top\n") and md.endswith("bottom\n") and "STALE-BLOCK" not in md


def test_switching_host_removes_what_the_new_host_lacks(home, tmp_path, monkeypatch):
    hosts = tmp_path / "repo" / "hosts"
    hosts.mkdir(parents=True)
    small = json.loads((ROOT / "hosts" / "personal.json").read_text())
    small.update(name="small", skills=["linux-troubleshooting"], hooks=["host_default.py"])
    (hosts / "small.json").write_text(json.dumps(small))
    run(home, "deploy", "--host", "personal", "--yes")
    assert (home / "skills" / "issue-lifecycle" / "SKILL.md").is_file()
    monkeypatch.setattr(cfg, "ROOT", ROOT)
    real = cfg.load_host
    monkeypatch.setattr(cfg, "load_host", lambda name: small if name == "small" else real(name))
    assert run(home, "deploy", "--host", "small", "--yes") == 0
    assert not (home / "skills" / "issue-lifecycle").exists()
    assert not (home / "hooks" / "auto_sync.py").exists()
    settings = json.loads((home / "settings.json").read_text())
    assert "auto_sync.py" not in json.dumps(settings)
    commands = [h["command"] for g in settings["hooks"]["SessionStart"] for h in g["hooks"]]
    assert commands == [f"python3 -I {home}/hooks/host_default.py"]


def test_deploy_removes_a_hook_the_profile_no_longer_lists(home, tmp_path, monkeypatch):
    # An older checkout: the same config plus a third hook, bash_guard.py, in the profile and fragment.
    old = tmp_path / "old"
    shutil.copytree(ROOT / "config", old / "config", ignore=shutil.ignore_patterns("__pycache__"))
    (old / "config" / "hooks" / "bash_guard.py").write_text("import sys\nsys.exit(0)\n")
    fragment = json.loads((old / "config" / "settings.fragment.json").read_text())
    guard = {"type": "command", "command": "python3 -I {claude_home}/hooks/bash_guard.py", "timeout": 10}
    fragment["hooks"]["PreToolUse"] = [{"matcher": "Bash", "hooks": [guard]}]
    (old / "config" / "settings.fragment.json").write_text(json.dumps(fragment))
    (old / "hosts").mkdir()
    profile = json.loads((ROOT / "hosts" / "personal.json").read_text())
    profile["hooks"] = ["host_default.py", "auto_sync.py", "bash_guard.py"]
    (old / "hosts" / "personal.json").write_text(json.dumps(profile))
    monkeypatch.setattr(cfg, "ROOT", old)
    assert run(home, "deploy", "--host", "personal", "--yes") == 0
    assert (home / "hooks" / "bash_guard.py").is_file()
    assert "bash_guard.py" in (home / "settings.json").read_text()
    monkeypatch.setattr(cfg, "ROOT", ROOT)
    assert run(home, "deploy", "--host", "personal", "--yes") == 0
    assert not (home / "hooks" / "bash_guard.py").exists()
    settings = json.loads((home / "settings.json").read_text())
    assert "bash_guard.py" not in json.dumps(settings)
    bash_groups = [g for g in settings["hooks"]["PreToolUse"] if g.get("matcher") == "Bash"]
    assert [h["command"].split("/")[-1] for g in bash_groups for h in g["hooks"]] == ["zsh_guard.py", "commit_reminder.py"]
    commands = [h["command"] for groups in settings["hooks"].values() for g in groups for h in g["hooks"]]
    assert sorted(c.split("/")[-1] for c in commands) == [
        "auto_sync.py", "commit_reminder.py", *["global_memory.py"] * 8, "handoff_stop.py", "host_default.py",
        "host_default.py", "zsh_guard.py",
    ]  # global_memory: session start and end, prompt, two after a write, three before a read or write


def test_locally_edited_file_is_a_conflict(home, capsys):
    run(home, "deploy", "--host", "personal", "--yes")
    skill = home / "skills" / "linux-troubleshooting" / "SKILL.md"
    skill.write_text("my edit")
    assert run(home, "plan") == 1
    assert "CONFLICT" in capsys.readouterr().out
    assert run(home, "deploy", "--yes") == 1
    assert skill.read_text() == "my edit"
    assert run(home, "deploy", "--yes", "--force") == 0
    assert skill.read_text() != "my edit"


def test_status_reports_modified_missing_and_sync(home, capsys):
    run(home, "deploy", "--host", "personal", "--yes")
    capsys.readouterr()
    run(home, "status")
    assert "in sync" in capsys.readouterr().out
    (home / "hooks" / "host_default.py").write_text("x")
    (home / "skills" / "linux-troubleshooting" / "SKILL.md").unlink()
    run(home, "status")
    out = capsys.readouterr().out
    assert "modified  hooks/host_default.py" in out and "missing   skills/linux-troubleshooting/SKILL.md" in out


def test_deploy_wires_auto_sync_for_new_sessions_only(home):
    run(home, "deploy", "--host", "personal", "--yes")
    settings = json.loads((home / "settings.json").read_text())
    [group] = [g for g in settings["hooks"]["SessionStart"] if g.get("matcher") == "startup"]
    [entry] = group["hooks"]
    assert entry["command"] == f"python3 -I {home}/hooks/auto_sync.py"
    assert entry["statusMessage"] == "Syncing claude-config…" and entry["timeout"] == 120


def test_status_shows_the_last_sync_log_line(home, capsys):
    run(home, "deploy", "--host", "personal", "--yes")
    (home / "claude-config" / "sync.log").write_text("2026-01-01T00:00:00Z timeout\n2026-01-02T00:00:00Z diverged\n")
    capsys.readouterr()
    run(home, "status")
    out = capsys.readouterr().out
    assert "last sync failure: 2026-01-02T00:00:00Z diverged" in out and "timeout" not in out


def test_deploy_without_a_git_checkout_warns_and_records_no_clone(home, tmp_path, monkeypatch, capsys):
    plain = tmp_path / "plain"
    for part in ("config", "hosts"):
        shutil.copytree(ROOT / part, plain / part, ignore=shutil.ignore_patterns("__pycache__", ".omc"))
    monkeypatch.setattr(cfg, "ROOT", plain)
    monkeypatch.setattr(cfg, "origin_url", REAL_ORIGIN_URL)
    assert run(home, "deploy", "--host", "personal", "--yes") == 0
    assert "warning" in capsys.readouterr().out
    assert "syncClone" not in json.loads((home / "claude-config" / "state.json").read_text())


def test_rollback_of_an_interrupted_deploy_restores_settings_whole(home, tmp_path, monkeypatch):
    run(home, "deploy", "--host", "personal", "--yes")
    before = {rel: (home / rel).read_bytes() for rel in ("settings.json", "CLAUDE.md", "claude-config/state.json")}
    # A newer config whose deploy rewrites settings.json, then fails writing CLAUDE.md.
    newer = tmp_path / "newer"
    for part in ("config", "hosts"):
        shutil.copytree(ROOT / part, newer / part, ignore=shutil.ignore_patterns("__pycache__", ".omc"))
    fragment = newer / "config" / "settings.fragment.json"
    fragment.write_text(fragment.read_text().replace('"timeout": 10 }', '"timeout": 11 }', 1))
    (newer / "config" / "CLAUDE.global.md").write_text("## Newer rules\n")
    monkeypatch.setattr(cfg, "ROOT", newer)
    real = cfg.write_atomic

    def flaky(path, data, follow=False):
        if path.name == "CLAUDE.md":
            raise PermissionError("denied")
        real(path, data, follow)

    monkeypatch.setattr(cfg, "write_atomic", flaky)
    assert run(home, "deploy", "--yes") == 3
    assert (home / "settings.json").read_bytes() != before["settings.json"]
    monkeypatch.setattr(cfg, "write_atomic", real)
    assert run(home, "rollback") == 0
    assert {rel: (home / rel).read_bytes() for rel in before} == before


def test_plan_says_when_a_deploy_will_make_the_sync_clone(home, capsys):
    run(home, "plan", "--host", "personal")
    assert "sync clone" in capsys.readouterr().out
    run(home, "deploy", "--host", "personal", "--yes")
    capsys.readouterr()
    run(home, "plan")
    out = capsys.readouterr().out
    assert "sync clone" not in out and "nothing to change" in out


def test_status_without_a_deploy(home, capsys):
    run(home, "status")
    assert "no deploy recorded" in capsys.readouterr().out


def test_rollback_restores_the_previous_state(home):
    home.mkdir()
    (home / "settings.json").write_text('{"theme": "dark"}\n')
    run(home, "deploy", "--host", "personal", "--yes")
    run(home, "rollback")
    assert (home / "settings.json").read_text() == '{"theme": "dark"}\n'
    assert not (home / "skills").exists() and not (home / "hooks").exists()
    assert not (home / "agents").exists()
    assert not (home / "CLAUDE.md").exists()
    assert not (home / "claude-config" / "state.json").exists()


def test_rollback_undoes_only_the_last_deploy(home):
    run(home, "deploy", "--host", "personal", "--yes")
    first = (home / "settings.json").read_bytes()
    (home / "skills" / "linux-troubleshooting" / "SKILL.md").write_text("edit")
    run(home, "deploy", "--yes", "--force")
    run(home, "rollback")
    assert (home / "skills" / "linux-troubleshooting" / "SKILL.md").read_text() == "edit"
    assert (home / "settings.json").read_bytes() == first


def test_rollback_with_no_backup(home, capsys):
    assert run(home, "rollback") == 2
    assert "no backup" in capsys.readouterr().err


def test_old_backups_are_pruned(home):
    run(home, "deploy", "--host", "personal", "--yes")
    for i in range(cfg.KEEP_BACKUPS + 2):
        (home / "hooks" / "host_default.py").write_text(str(i))
        run(home, "deploy", "--yes", "--force")
    assert len(list((home / "claude-config" / "backups").iterdir())) == cfg.KEEP_BACKUPS


def test_invalid_settings_json_is_reported(home, capsys):
    home.mkdir()
    (home / "settings.json").write_text("{nope")
    assert run(home, "deploy", "--host", "personal", "--yes") == 2
    assert "not valid JSON" in capsys.readouterr().err


# --- regressions found in review ---------------------------------------------------------


def backups(home):
    root = home / "claude-config" / "backups"
    return sorted(p.name for p in root.iterdir()) if root.exists() else []


def test_a_deploy_that_changes_nothing_leaves_no_backup(home):
    run(home, "deploy", "--host", "personal", "--yes")
    for _ in range(cfg.KEEP_BACKUPS + 1):
        run(home, "deploy", "--yes")
    assert len(backups(home)) == 1
    run(home, "rollback")
    assert not (home / "skills").exists()


def test_rollback_keeps_settings_changed_after_the_deploy(home):
    home.mkdir()
    (home / "settings.json").write_text('{"theme": "dark"}\n')
    run(home, "deploy", "--host", "personal", "--yes")
    settings = json.loads((home / "settings.json").read_text())
    settings["permissions"] = {"allow": ["Bash(ls)"]}
    (home / "settings.json").write_text(json.dumps(settings))
    assert run(home, "rollback") == 0
    after = json.loads((home / "settings.json").read_text())
    assert after["theme"] == "dark" and after["permissions"] == {"allow": ["Bash(ls)"]}
    assert "hooks" not in after
    assert "oh-my-claudecode@omc" in after["enabledPlugins"]  # plugins are only ever added


def test_deploy_sets_the_fragment_env_and_keeps_other_keys(home, capsys):
    home.mkdir()
    (home / "settings.json").write_text('{"env": {"KEEP": "1"}}\n')
    run(home, "deploy", "--host", "personal", "--yes")
    assert json.loads((home / "settings.json").read_text())["env"] == {"KEEP": "1", **FRAGMENT_ENV}
    assert json.loads((home / "claude-config" / "state.json").read_text())["envKeys"] == list(FRAGMENT_ENV)
    capsys.readouterr()
    run(home, "deploy", "--yes")
    assert "nothing to change" in capsys.readouterr().out


def test_deploy_overwrites_a_fragment_env_key(home):
    home.mkdir()
    (home / "settings.json").write_text('{"env": {"OMC_GIT_GUARDRAILS": "1"}}\n')
    run(home, "deploy", "--host", "personal", "--yes")
    assert json.loads((home / "settings.json").read_text())["env"] == FRAGMENT_ENV


def test_rollback_removes_only_our_env_keys(home):
    home.mkdir()
    (home / "settings.json").write_text('{"env": {"KEEP": "1"}}\n')
    run(home, "deploy", "--host", "personal", "--yes")
    settings = json.loads((home / "settings.json").read_text())
    settings["theme"] = "dark"  # changed after the deploy, so rollback strips our part instead of restoring
    (home / "settings.json").write_text(json.dumps(settings))
    run(home, "rollback")
    after = json.loads((home / "settings.json").read_text())
    assert after["env"] == {"KEEP": "1"} and after["theme"] == "dark"


def test_deploy_removes_an_env_key_the_fragment_no_longer_sets(home):
    run(home, "deploy", "--host", "personal", "--yes")
    state_path = home / "claude-config" / "state.json"
    state = json.loads(state_path.read_text())
    state["envKeys"].append("GONE")
    state_path.write_text(json.dumps(state))
    settings = json.loads((home / "settings.json").read_text())
    settings["env"].update({"GONE": "1", "KEEP": "1"})
    (home / "settings.json").write_text(json.dumps(settings))
    run(home, "deploy", "--yes")
    assert json.loads((home / "settings.json").read_text())["env"] == {"KEEP": "1", **FRAGMENT_ENV}


def test_a_non_object_env_is_reported(home, capsys):
    home.mkdir()
    (home / "settings.json").write_text('{"env": null}\n')
    assert run(home, "deploy", "--host", "personal", "--yes") == 2
    assert "'env' must be an object" in capsys.readouterr().err


def test_rollback_of_unchanged_settings_restores_an_overwritten_env_value(home):
    home.mkdir()
    (home / "settings.json").write_text('{"env": {"OMC_GIT_GUARDRAILS": "1"}}\n')
    run(home, "deploy", "--host", "personal", "--yes")
    run(home, "rollback")
    assert (home / "settings.json").read_text() == '{"env": {"OMC_GIT_GUARDRAILS": "1"}}\n'


def test_rollback_drops_an_env_left_empty(home):
    run(home, "deploy", "--host", "personal", "--yes")
    settings = json.loads((home / "settings.json").read_text())
    settings["theme"] = "dark"
    (home / "settings.json").write_text(json.dumps(settings))
    run(home, "rollback")
    assert "env" not in json.loads((home / "settings.json").read_text())


def test_rollback_keeps_an_omc_block_added_after_a_first_deploy(home):
    run(home, "deploy", "--host", "personal", "--yes")
    md = home / "CLAUDE.md"
    md.write_text("<!-- OMC:START -->\nomc\n<!-- OMC:END -->\n\n" + md.read_text())
    run(home, "rollback")
    assert md.read_text().strip() == "<!-- OMC:START -->\nomc\n<!-- OMC:END -->"
    assert cfg.START not in md.read_text()


@pytest.mark.parametrize("text", [
    f"keep\n{cfg.END}\nmid\n{cfg.START}\ntail\n",
    f"keep\n{cfg.START}\nuser text\n",
    f"{cfg.START}\na\n{cfg.END}\n{cfg.START}\nb\n{cfg.END}\n",
])
def test_damaged_markers_stop_the_deploy_and_lose_nothing(home, text, capsys):
    home.mkdir()
    (home / "CLAUDE.md").write_text(text)
    assert run(home, "deploy", "--host", "personal", "--yes") == 2
    assert (home / "CLAUDE.md").read_text() == text
    assert "CLAUDE.md" in capsys.readouterr().err
    assert not (home / "skills").exists()


def test_retrying_after_a_failed_deploy_does_not_duplicate_hooks(home, monkeypatch):
    real = cfg.write_atomic

    def flaky(path, data, follow=False):
        if path.name == "CLAUDE.md":
            raise PermissionError("denied")
        real(path, data, follow)

    monkeypatch.setattr(cfg, "write_atomic", flaky)
    assert run(home, "deploy", "--host", "personal", "--yes") == 3
    monkeypatch.setattr(cfg, "write_atomic", real)
    assert run(home, "deploy", "--host", "personal", "--yes") == 0
    settings = json.loads((home / "settings.json").read_text())
    assert [len(g["hooks"]) for g in settings["hooks"]["SubagentStart"]] == [1]
    assert "UserPromptExpansion" not in settings["hooks"]
    assert len(settings["hooks"]["SessionStart"]) == 3  # host_default, global_memory, and auto_sync on startup


def test_host_switch_leaves_one_entry_per_hook_and_rolls_back(home, monkeypatch):
    run(home, "deploy", "--host", "personal", "--yes")
    run(home, "deploy", "--host", "work", "--yes")
    state = json.loads((home / "claude-config" / "state.json").read_text())
    assert state["host"] == "work" and state["defaultTracker"] == "jira"
    settings = json.loads((home / "settings.json").read_text())
    assert sum(len(g["hooks"]) for g in settings["hooks"]["SessionStart"]) == 3
    run(home, "rollback")
    assert json.loads((home / "claude-config" / "state.json").read_text())["host"] == "personal"


def test_an_incomplete_backup_is_reported_not_a_traceback(home, capsys):
    run(home, "deploy", "--host", "personal", "--yes")
    (home / "claude-config" / "backups" / backups(home)[-1] / "created.json").unlink()
    assert run(home, "rollback") == 2
    assert "incomplete" in capsys.readouterr().err


def test_backups_sort_in_creation_order_past_ten(home):
    run(home, "deploy", "--host", "personal", "--yes")
    for i in range(12):
        (home / "hooks" / "host_default.py").write_text(str(i))
        run(home, "deploy", "--yes", "--force")
    names = backups(home)
    assert names == sorted(names) and len(names) == cfg.KEEP_BACKUPS
    assert all(n.endswith(tuple(f"-{k:03d}" for k in range(1, 100))) for n in names)


def test_a_symlinked_settings_file_stays_a_symlink(home, tmp_path):
    home.mkdir()
    real = tmp_path / "dotfiles.json"
    real.write_text('{"theme": "dark"}\n')
    (home / "settings.json").symlink_to(real)
    run(home, "deploy", "--host", "personal", "--yes")
    assert (home / "settings.json").is_symlink()
    assert "hooks" in json.loads(real.read_text())


def test_a_home_with_a_space_gets_a_quoted_hook_command(tmp_path):
    spaced = tmp_path / "my claude"
    run(spaced, "deploy", "--host", "personal", "--yes")
    settings = json.loads((spaced / "settings.json").read_text())
    command = settings["hooks"]["SubagentStart"][0]["hooks"][0]["command"]
    import shlex

    assert shlex.split(command) == ["python3", "-I", f"{spaced}/hooks/host_default.py"]


def test_non_ascii_settings_survive(home):
    home.mkdir()
    (home / "settings.json").write_text('{"note": "café"}', encoding="utf-8")
    run(home, "deploy", "--host", "personal", "--yes")
    assert "café" in (home / "settings.json").read_text(encoding="utf-8")


def test_malformed_hooks_in_settings_are_reported(home, capsys):
    home.mkdir()
    (home / "settings.json").write_text('{"hooks": []}')
    assert run(home, "deploy", "--host", "personal", "--yes") == 2
    assert "hooks" in capsys.readouterr().err


def test_agents_deploy_show_in_status_and_leave_with_the_host(home, tmp_path, monkeypatch, capsys):
    """A recorded agents/ file is reported and removed by a host without an agents key: the back-out path."""
    host = json.loads((ROOT / "hosts" / "personal.json").read_text())
    assert host["agents"]
    run(home, "deploy", "--host", "personal", "--yes")
    agents = [home / "agents" / f"{a}.md" for a in host["agents"]]
    assert all(a.is_file() for a in agents)
    agents[0].unlink()
    capsys.readouterr()
    run(home, "status")
    assert f"missing   agents/{agents[0].name}" in capsys.readouterr().out
    bare = {k: v for k, v in host.items() if k != "agents"} | {"name": "bare"}
    real = cfg.load_host
    monkeypatch.setattr(cfg, "load_host", lambda name: bare if name == "bare" else real(name))
    assert run(home, "deploy", "--host", "bare", "--yes") == 0
    assert not (home / "agents").exists() or not any((home / "agents").iterdir())


# --- security regressions ------------------------------------------------------------------


def test_state_paths_cannot_delete_outside_the_home(home, tmp_path):
    run(home, "deploy", "--host", "personal", "--yes")
    victim = tmp_path / "precious.txt"
    victim.write_text("keep")
    state_file = home / "claude-config" / "state.json"
    state = json.loads(state_file.read_text())
    state["files"]["skills/../../precious.txt"] = cfg.sha(b"keep")
    state_file.write_text(json.dumps(state))
    assert run(home, "deploy", "--yes") == 2
    assert victim.read_text() == "keep"


@pytest.mark.parametrize("rel", ["/etc/hostname", "../x", "settings.json/../../x", "notes/x.md", "", "agents", "agents/../x"])
def test_safe_rel_refuses(home, rel):
    with pytest.raises(cfg.CfgError):
        cfg.safe_rel(home, rel)


def test_safe_rel_accepts_an_agent_file(home):
    assert cfg.safe_rel(home, "agents/x.md") == "agents/x.md"


def test_rollback_will_not_delete_outside_the_home(home, tmp_path):
    run(home, "deploy", "--host", "personal", "--yes")
    victim = tmp_path / "p2.txt"
    victim.write_text("keep")
    created = home / "claude-config" / "backups" / backups(home)[-1] / "created.json"
    created.write_text(json.dumps(["../p2.txt"]))
    assert run(home, "rollback") == 2
    assert victim.read_text() == "keep"


def test_a_linked_agents_directory_is_refused(home, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    home.mkdir()
    (home / "agents").symlink_to(outside)
    run(home, "deploy", "--host", "personal", "--yes")
    assert list(outside.iterdir()) == []


def test_a_linked_skills_directory_is_refused(home, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    home.mkdir()
    (home / "skills").symlink_to(outside)
    run(home, "deploy", "--host", "personal", "--yes")
    assert list(outside.iterdir()) == []


@pytest.mark.parametrize("field,value", [("skills", ["../../tools"]), ("hooks", ["../../tools/cfg.py"]), ("skills", ["/etc"]), ("agents", ["../../tools"])])
def test_host_names_cannot_climb(tmp_path, monkeypatch, field, value):
    root = tmp_path / "repo"
    (root / "hosts").mkdir(parents=True)
    host = json.loads((ROOT / "hosts" / "personal.json").read_text())
    host.update(name="evil", **{field: value})
    (root / "hosts" / "evil.json").write_text(json.dumps(host))
    monkeypatch.setattr(cfg, "ROOT", root)
    with pytest.raises(cfg.CfgError, match="invalid skill, hook or agent name"):
        cfg.load_host("evil")


def test_a_host_agent_needs_its_file(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    (root / "hosts").mkdir(parents=True)
    host = json.loads((ROOT / "hosts" / "personal.json").read_text())
    host.update(name="ghost", skills=[], hooks=[], agents=["no-such-agent"])
    (root / "hosts" / "ghost.json").write_text(json.dumps(host))
    monkeypatch.setattr(cfg, "ROOT", root)
    with pytest.raises(cfg.CfgError, match="config/agents/no-such-agent.md"):
        cfg.load_host("ghost")


def test_deploy_skips_omc_state_folders_inside_a_skill(tmp_path, monkeypatch):
    skill = tmp_path / "config" / "skills" / "demo"
    (skill / ".omc" / "state").mkdir(parents=True)
    (skill / "scripts" / ".omc").mkdir(parents=True)
    (skill / "SKILL.md").write_text("demo")
    (skill / ".omc" / "state" / "x.json").write_text("{}")
    (skill / "scripts" / ".omc" / "y.json").write_text("{}")
    (skill / "scripts" / "run.py").write_text("pass")
    (skill / "scripts" / "__pycache__").mkdir()
    (skill / "scripts" / "__pycache__" / "run.pyc").write_text("x")
    (tmp_path / "config" / "keybindings.json").write_text("{}")
    monkeypatch.setattr(cfg, "ROOT", tmp_path)
    assert sorted(cfg.desired_files({"skills": ["demo"], "hooks": []})) == [
        "keybindings.json",
        "skills/demo/SKILL.md",
        "skills/demo/scripts/run.py",
    ]


def test_a_planted_temp_file_symlink_is_not_followed(home, tmp_path):
    home.mkdir()
    victim = tmp_path / "victim"
    victim.write_text("keep")
    victim.chmod(0o600)
    (home / "settings.json.cfg-tmp").symlink_to(victim)
    run(home, "deploy", "--host", "personal", "--yes")
    assert victim.read_text() == "keep" and victim.stat().st_mode & 0o777 == 0o600


def test_settings_mode_is_kept(home):
    home.mkdir()
    (home / "settings.json").write_text("{}")
    (home / "settings.json").chmod(0o600)
    run(home, "deploy", "--host", "personal", "--yes")
    assert (home / "settings.json").stat().st_mode & 0o777 == 0o600


def test_rollback_with_settings_broken_after_deploy_changes_nothing(home, capsys):
    run(home, "deploy", "--host", "personal", "--yes")
    (home / "settings.json").write_text("{broken")
    md_before = (home / "CLAUDE.md").read_text()
    assert run(home, "rollback") == 2
    assert (home / "CLAUDE.md").read_text() == md_before


@pytest.mark.parametrize("name", ["..", "../hosts/personal", "a/../personal", "/tmp/h"])
def test_host_names_are_plain(home, name, capsys):
    assert run(home, "plan", "--host", name) == 2
    assert "invalid host name" in capsys.readouterr().err


# --- the OMC quality gates cfg merges into OMC's user config -------------------------------

# The value the spec's "OMC quality gates" section names, written out here independently.
GATES = {
    "deep-interview": [{"skill": "spec-test-plan", "mode": "blocking"}],
    "ralplan": [{"skill": "spec-test-plan", "mode": "blocking"}],
    "omc-review": [{"skill": "spec-scope", "mode": "advisory"}],
}


def gate_config(home):
    """With --target, the gate config sits under the target, never under $XDG_CONFIG_HOME."""
    return home / ".config" / "claude-omc" / "config.jsonc"


def test_plan_and_deploy_create_a_missing_gate_config(home, capsys):
    run(home, "plan", "--host", "personal")
    assert str(gate_config(home)) in capsys.readouterr().out
    assert run(home, "deploy", "--host", "personal", "--yes") == 0
    assert json.loads(gate_config(home).read_text()) == {"qualityGates": GATES}
    state = json.loads((home / "claude-config" / "state.json").read_text())
    assert state["omcGates"] == {"path": str(gate_config(home)), "hadKey": False, "deployed": GATES}


def test_an_empty_gate_config_counts_as_missing(home):
    gate_config(home).parent.mkdir(parents=True)
    gate_config(home).write_text("")
    assert run(home, "deploy", "--host", "personal", "--yes") == 0
    assert json.loads(gate_config(home).read_text()) == {"qualityGates": GATES}


def test_deploy_merges_the_gates_and_keeps_the_other_keys(home):
    old = {"theme": "x", "qualityGates": {"ralplan": ["mine"]}, "nested": {"a": [1, 2]}}
    gate_config(home).parent.mkdir(parents=True)
    gate_config(home).write_text(json.dumps(old))
    assert run(home, "deploy", "--host", "personal", "--yes") == 0
    new = json.loads(gate_config(home).read_text())
    assert new.pop("qualityGates") == GATES
    assert new == {"theme": "x", "nested": {"a": [1, 2]}}
    state = json.loads((home / "claude-config" / "state.json").read_text())
    assert state["omcGates"]["hadKey"] is True and state["omcGates"]["previous"] == {"ralplan": ["mine"]}


@pytest.mark.parametrize("old,after", [
    ({"theme": "x", "qualityGates": {"ralplan": ["mine"]}}, {"theme": "x", "qualityGates": {"ralplan": ["mine"]}}),
    ({"theme": "x"}, {"theme": "x"}),
], ids=["restores-previous", "removes-added-key"])
def test_rollback_restores_the_gates_from_before_the_deploy(home, old, after):
    gate_config(home).parent.mkdir(parents=True)
    gate_config(home).write_text(json.dumps(old))
    run(home, "deploy", "--host", "personal", "--yes")
    assert run(home, "rollback") == 0
    assert json.loads(gate_config(home).read_text()) == after


def test_rollback_leaves_gates_edited_after_the_deploy(home, capsys):
    run(home, "deploy", "--host", "personal", "--yes")
    gate_config(home).write_text(json.dumps({"qualityGates": {"ralplan": ["edited"]}}))
    capsys.readouterr()
    assert run(home, "rollback") == 0
    assert str(gate_config(home)) in capsys.readouterr().out
    assert json.loads(gate_config(home).read_text()) == {"qualityGates": {"ralplan": ["edited"]}}


def test_status_reports_gate_drift(home, capsys):
    run(home, "deploy", "--host", "personal", "--yes")
    capsys.readouterr()
    run(home, "status")
    assert "in sync" in capsys.readouterr().out
    gate_config(home).write_text(json.dumps({"qualityGates": {}}))
    run(home, "status")
    assert f"modified  {gate_config(home)}" in capsys.readouterr().out
    gate_config(home).unlink()
    run(home, "status")
    assert f"missing   {gate_config(home)}" in capsys.readouterr().out


@pytest.mark.parametrize("text", ['{"theme": }\n', "[1, 2]\n"], ids=["not-json", "not-an-object"])
def test_an_unreadable_gate_config_stops_the_deploy_and_nothing_is_written(home, text, capsys):
    gate_config(home).parent.mkdir(parents=True)
    gate_config(home).write_text(text)
    assert run(home, "deploy", "--host", "personal", "--yes") == 2
    assert str(gate_config(home)) in capsys.readouterr().err
    assert gate_config(home).read_text() == text
    assert sorted(p.name for p in home.iterdir()) == [".config"]


def test_a_target_deploy_never_touches_the_real_gate_config(home, fresh_home):
    assert run(home, "deploy", "--host", "personal", "--yes") == 0
    assert gate_config(home).is_file()
    assert not (fresh_home / ".config" / "claude-omc").exists()


@pytest.mark.parametrize("spelling", ["same", "symlink", "dotdot"])
def test_a_target_that_is_the_real_claude_home_writes_the_gates_where_omc_reads_them(tmp_path, monkeypatch, spelling):
    real = tmp_path / "claude"
    (real / "sub").mkdir(parents=True)
    target = {"same": real, "symlink": tmp_path / "link", "dotdot": real / "sub" / ".."}[spelling]
    if spelling == "symlink":
        target.symlink_to(real)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(real))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    assert run(target, "deploy", "--host", "personal", "--yes") == 0
    path = tmp_path / "xdg" / "claude-omc" / "config.jsonc"
    assert json.loads(path.read_text()) == {"qualityGates": GATES}
    assert json.loads((real / "claude-config" / "state.json").read_text())["omcGates"]["path"] == str(path)
    assert not (real / ".config").exists()


def test_without_a_target_the_gate_config_follows_xdg_config_home(tmp_path, monkeypatch, fresh_home):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    assert cfg.main(["deploy", "--host", "personal", "--yes"]) == 0
    path = tmp_path / "xdg" / "claude-omc" / "config.jsonc"
    assert json.loads(path.read_text()) == {"qualityGates": GATES}
    assert not (fresh_home / ".config" / "claude-omc").exists()


def test_a_relative_target_deploy_can_be_checked_and_rolled_back(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert cfg.main(["deploy", "--host", "personal", "--target", "rel", "--yes"]) == 0
    assert cfg.main(["status", "--target", "rel"]) == 0
    assert "in sync" in capsys.readouterr().out
    assert cfg.main(["rollback", "--target", "rel"]) == 0
    assert json.loads((tmp_path / "rel" / ".config" / "claude-omc" / "config.jsonc").read_text()) == {}


def test_status_and_rollback_name_a_gate_config_that_is_not_valid_json(home, capsys):
    run(home, "deploy", "--host", "personal", "--yes")
    text = '{"qualityGates": \n'
    gate_config(home).write_text(text)
    capsys.readouterr()
    assert run(home, "status") == 0
    assert f"unreadable {gate_config(home)}" in capsys.readouterr().out
    assert run(home, "rollback") == 0
    assert f"{gate_config(home)}: not valid JSON: left as it is" in capsys.readouterr().out
    assert gate_config(home).read_text() == text


def test_a_jsonc_gate_config_is_read_as_omc_reads_it(home, capsys):
    gate_config(home).parent.mkdir(parents=True)
    gate_config(home).write_text('\ufeff// mine\n{"theme": "x // not a comment", /* old */ "nested": [1, 2,],}\n')
    run(home, "plan", "--host", "personal")
    assert "comments" in capsys.readouterr().out
    assert run(home, "deploy", "--host", "personal", "--yes") == 0
    assert json.loads(gate_config(home).read_text()) == {
        "theme": "x // not a comment", "nested": [1, 2], "qualityGates": GATES}


def test_a_failed_rollback_leaves_the_gates_deployed(home):
    run(home, "deploy", "--host", "personal", "--yes")
    (home / "settings.json").write_text(json.dumps({"hooks": []}))
    assert run(home, "rollback") == 2
    assert json.loads(gate_config(home).read_text()) == {"qualityGates": GATES}


@pytest.mark.parametrize("raw", [b"\n", b"\xef\xbb\xbf", b"// { \"qualityGates\": {} }\n"], ids=["blank", "bom", "comments-only"])
def test_a_gate_config_with_nothing_in_it_counts_as_missing(home, raw):
    gate_config(home).parent.mkdir(parents=True)
    gate_config(home).write_bytes(raw)
    assert run(home, "deploy", "--host", "personal", "--yes") == 0
    assert json.loads(gate_config(home).read_text()) == {"qualityGates": GATES}


def test_a_gate_config_that_is_not_utf8_is_a_clean_error(home, capsys):
    gate_config(home).parent.mkdir(parents=True)
    gate_config(home).write_bytes(b'{"theme": "\xe9"}')
    assert run(home, "plan", "--host", "personal") == 2
    assert str(gate_config(home)) in capsys.readouterr().err


def test_a_rollback_whose_gate_step_fails_can_be_retried(home, monkeypatch):
    run(home, "deploy", "--host", "personal", "--yes")
    real = cfg.rollback_gates
    monkeypatch.setattr(cfg, "rollback_gates", lambda state: (_ for _ in ()).throw(cfg.CfgError("disk full")))
    assert run(home, "rollback") == 2
    monkeypatch.setattr(cfg, "rollback_gates", real)
    assert run(home, "rollback") == 0
    assert json.loads(gate_config(home).read_text()) == {}


def test_rollback_leaves_an_unchanged_gate_config_byte_for_byte(home):
    gate_config(home).parent.mkdir(parents=True)
    text = '// mine\n{"qualityGates": {"ralplan": ["mine"]}}\n'
    gate_config(home).write_text(text)
    run(home, "deploy", "--host", "personal", "--yes")
    gate_config(home).write_text('// mine\n{"qualityGates": ' + json.dumps(GATES) + "}\n")
    state = json.loads((home / "claude-config" / "state.json").read_text())
    state["omcGates"]["previous"] = GATES  # the deploy changed nothing
    (home / "claude-config" / "state.json").write_text(json.dumps(state))
    before = gate_config(home).read_text()
    run(home, "rollback")
    assert gate_config(home).read_text() == before


def test_status_names_an_unreadable_gate_config_on_a_state_from_before_the_gates(home, capsys):
    run(home, "deploy", "--host", "personal", "--yes")
    state_file = home / "claude-config" / "state.json"
    state = json.loads(state_file.read_text())
    del state["omcGates"]
    state_file.write_text(json.dumps(state))
    gate_config(home).write_text("{bad")
    capsys.readouterr()
    assert run(home, "status") == 0
    assert f"unreadable {gate_config(home)}" in capsys.readouterr().out


def memory_rules(tmp_path, monkeypatch):
    """The two rules a deploy should add for a memory store under a fresh XDG_DATA_HOME.

    Absolute paths take a leading double slash in Claude Code. Neither rule may reach <store>/.git.
    """
    xdg = tmp_path / "xdg"
    monkeypatch.setenv("XDG_DATA_HOME", str(xdg))
    return [f"Edit(/{xdg}/claude-memory/*.md)", f"Edit(/{xdg}/claude-memory/skills/**/*.md)"]


def test_rollback_removes_only_the_memory_rules_it_added(home, tmp_path, monkeypatch):
    rules = memory_rules(tmp_path, monkeypatch)
    home.mkdir()
    (home / "settings.json").write_text('{"permissions": {"allow": ["Bash(ls:*)"], "deny": ["Read(.env)"]}}\n')
    run(home, "deploy", "--host", "personal", "--yes")
    run(home, "deploy", "--yes")  # a second deploy must not add the rules again
    settings = json.loads((home / "settings.json").read_text())
    assert settings["permissions"]["allow"] == ["Bash(ls:*)", *rules]
    settings["permissions"]["allow"].append("Bash(pwd)")  # changed after the deploy, so rollback strips our part
    (home / "settings.json").write_text(json.dumps(settings))
    run(home, "rollback")
    after = json.loads((home / "settings.json").read_text())
    assert after["permissions"] == {"allow": ["Bash(ls:*)", "Bash(pwd)"], "deny": ["Read(.env)"]}


def test_a_memory_rule_the_user_had_first_survives_rollback(home, tmp_path, monkeypatch):
    rules = memory_rules(tmp_path, monkeypatch)
    home.mkdir()
    (home / "settings.json").write_text(json.dumps({"permissions": {"allow": [rules[0]]}}))
    run(home, "deploy", "--host", "personal", "--yes")
    run(home, "deploy", "--yes")
    settings = json.loads((home / "settings.json").read_text())
    assert settings["permissions"]["allow"] == rules
    settings["theme"] = "dark"
    (home / "settings.json").write_text(json.dumps(settings))
    run(home, "rollback")
    assert json.loads((home / "settings.json").read_text())["permissions"] == {"allow": [rules[0]]}


def test_a_non_list_allow_is_reported_by_deploy_and_rollback(home, tmp_path, monkeypatch, capsys):
    memory_rules(tmp_path, monkeypatch)
    home.mkdir()
    (home / "settings.json").write_text('{"permissions": {"allow": "Bash(ls)"}}\n')
    assert run(home, "deploy", "--host", "personal", "--yes") == 2
    assert "'permissions.allow' must be a list" in capsys.readouterr().err
    (home / "settings.json").write_text("{}\n")
    run(home, "deploy", "--host", "personal", "--yes")
    (home / "settings.json").write_text('{"permissions": {"allow": "Bash(ls)"}}\n')
    assert run(home, "rollback") == 2
    assert "'permissions.allow' must be a list" in capsys.readouterr().err


def memory_hooks(settings):
    """Each deployed global_memory hook object, by event and matcher."""
    return {
        (event, group.get("matcher")): [h for h in group["hooks"] if h["command"].endswith("/global_memory.py")]
        for event, groups in settings["hooks"].items()
        for group in groups
        if any(h["command"].endswith("/global_memory.py") for h in group["hooks"])
    }


def test_memory_hook_conditions_get_the_store_path_and_roll_back_cleanly(home, tmp_path, monkeypatch):
    store = f"/{tmp_path / 'xdg'}/claude-memory"  # absolute path rules start with a double slash
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    mine = {"type": "command", "command": "echo mine"}
    home.mkdir()
    (home / "settings.json").write_text(json.dumps({"hooks": {
        event: [{"matcher": "Write|Edit", "hooks": [mine]}] for event in ("PostToolUse", "PreToolUse", "UserPromptSubmit")
    }}))
    run(home, "deploy", "--host", "personal", "--yes")
    ours = memory_hooks(json.loads((home / "settings.json").read_text()))
    assert {key: [h.get("if") for h in hooks] for key, hooks in ours.items()} == {
        ("SessionStart", None): [None],
        ("PostToolUse", "Write|Edit"): [f"Edit({store}/**)", f"Write({store}/**)"],
        ("PreToolUse", "Read|Write|Edit"): [f"Read({store}/**)", f"Write({store}/**)", f"Edit({store}/**)"],
        ("UserPromptSubmit", None): [None],
        ("SessionEnd", None): [None],
    }
    before = (home / "settings.json").read_text()
    run(home, "deploy", "--yes")  # nothing duplicates
    assert (home / "settings.json").read_text() == before
    settings = json.loads(before)
    settings["theme"] = "dark"  # changed after the deploy, so rollback strips our part
    (home / "settings.json").write_text(json.dumps(settings))
    run(home, "rollback")
    after = json.loads((home / "settings.json").read_text())
    assert memory_hooks(after) == {}
    for event in ("PostToolUse", "PreToolUse", "UserPromptSubmit"):  # the user's own hooks stay
        assert after["hooks"][event] == [{"matcher": "Write|Edit", "hooks": [mine]}]


def test_rollback_drops_permissions_left_empty(home, tmp_path, monkeypatch):
    memory_rules(tmp_path, monkeypatch)
    run(home, "deploy", "--host", "personal", "--yes")
    settings = json.loads((home / "settings.json").read_text())
    settings["theme"] = "dark"
    (home / "settings.json").write_text(json.dumps(settings))
    run(home, "rollback")
    assert "permissions" not in json.loads((home / "settings.json").read_text())
