"""Sandbox command tests without Docker: exec is replaced by a recorder."""

from __future__ import annotations

from autopilot.sandbox import IGNORE_INSTALL_ARTIFACTS, CmdResult, Sandbox


class RecordingSandbox(Sandbox):
    """A Sandbox whose exec only records commands (no Docker client, no container)."""

    def __init__(self) -> None:  # skip Docker setup on purpose
        self.commands: list[str] = []

    def exec(self, cmd: str, workdir: str = "", timeout: int = 120) -> CmdResult:
        self.commands.append(cmd)
        return CmdResult(0, "")


def test_install_hides_files_the_install_created_from_the_diff() -> None:
    """Baseline inflect-242: the build tooling wrote an untracked LICENSE during install, and the
    verifier counted it as the agent's source change."""
    sb = RecordingSandbox()
    assert sb.install().ok
    assert len(sb.commands) == 2 and "pip install" in sb.commands[0]
    assert sb.commands[1] == IGNORE_INSTALL_ARTIFACTS
    assert "git ls-files --others --exclude-standard" in IGNORE_INSTALL_ARTIFACTS
    assert ".git/info/exclude" in IGNORE_INSTALL_ARTIFACTS
