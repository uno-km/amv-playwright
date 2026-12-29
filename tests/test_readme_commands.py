# SPDX-License-Identifier: Apache-2.0 OR Commercial-License
"""The commands in the READMEs are installed by pip and accepted by the real argument parser. Nothing is executed."""
import argparse
import importlib
import re
import shlex
from pathlib import Path

import pytest

from amv_playwright import cli_protocol

ROOT = Path(__file__).resolve().parents[1]
READMES = ("README.md", "README.pypi.md")


class _Parsed(BaseException):
    pass


def _lines(prefix):
    found = []
    for name in READMES:
        text = (ROOT / name).read_text(encoding="utf-8")
        for block in re.findall(r"```bash\n(.*?)```", text, re.S):
            found += [line for line in block.replace("\\\n", " ").splitlines() if line.startswith(prefix)]
    return found


def _scripts():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    section = text.split("[project.scripts]", 1)[1].split("\n[", 1)[0]
    return dict(re.findall(r'^([\w-]+) *= *"([\w.]+:\w+)"', section, re.M))


def test_every_command_in_the_readmes_is_a_declared_script():
    scripts = _scripts()
    assert {line.split()[0] for line in _lines("amv-playwright")} - set(scripts) == set()
    for target in scripts.values():
        module, function = target.split(":")
        assert callable(getattr(importlib.import_module(module), function))


@pytest.mark.parametrize("line", _lines("amv-playwright "))
def test_command_parses(monkeypatch, line):
    real = argparse.ArgumentParser.parse_args

    def parse_and_stop(self, *args, **kwargs):
        raise _Parsed(real(self, *args, **kwargs))

    monkeypatch.setattr(argparse.ArgumentParser, "parse_args", parse_and_stop)
    with pytest.raises(_Parsed) as parsed:
        cli_protocol.main(shlex.split(line, comments=True)[1:])
    assert parsed.value.args[0].command


@pytest.mark.parametrize("healthy,status", [(True, 0), (False, 1)])
def test_doctor_command_exit_status(monkeypatch, healthy, status):
    from amv_playwright import installer

    monkeypatch.setattr(installer, "doctor", lambda: healthy)
    monkeypatch.setattr("sys.argv", ["amv-playwright-doctor"])  # it now parses its arguments
    assert installer.doctor_command() == status
