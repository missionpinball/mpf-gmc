"""CLI entry point for the Mission Pinball Framework Godot Media Controller (GMC)."""

import argparse
import importlib.metadata
import os
import sys
from importlib.resources import files
from pathlib import Path

from . import diagnostics as diagnostics_cmd
from . import init as init_cmd
from . import run as run_cmd

def resolve_source_addon() -> str:
    """Locates the embedded mpf-gmc addon directory inside the installed wheel or editable repo."""
    # 1. Local repo / editable checkout: repo root is two levels above mpf_gmc/cli/
    repo_addon = Path(__file__).resolve().parent.parent.parent / "addons" / "mpf-gmc"
    if repo_addon.is_dir():
        return str(repo_addon.resolve())

    # 2. Installed wheel package resources
    try:
        pkg_root = files("mpf_gmc")
        embedded = Path(str(pkg_root.joinpath("addons", "mpf-gmc")))
        if embedded.is_dir():
            return str(embedded.resolve())
    except ModuleNotFoundError:
        pass

    raise FileNotFoundError(f"Could not locate GMC addon directory in package resources or at: {repo_addon}")


def get_cli_version() -> str:
    try:
        return importlib.metadata.version("mpf-gmc")
    except importlib.metadata.PackageNotFoundError:
        return "dev"


def get_command():
    """Return command name and entry point for MPF."""
    return "gmc", Command.from_mpf


class Command:

    """Management CLI for MPF-GMC."""

    @classmethod
    def from_mpf(cls, _mpf_path, machine_path, args):
        """Entry point for MPF's 'mpf.command' plugin hook."""
        cls(machine_path=machine_path, args=args)

    @classmethod
    def from_cli(cls, argv=None):
        """Entry point for the standalone 'mpf-gmc' console script."""
        raw_args = list(argv if argv is not None else sys.argv[1:])
        machine_path = None
        if raw_args:
            first_arg = raw_args[0]
            if not first_arg.startswith("-") and first_arg not in {"diagnostics", "init", "run", "config", "help"}:
                candidate = Path(first_arg)
                if candidate.exists() or "/" in first_arg or "\\" in first_arg:
                    machine_path = raw_args.pop(0)

        cls(machine_path=machine_path, args=raw_args)

    def __init__(self, machine_path=None, args=None):
        raw_args = list(args or [])
        if raw_args and raw_args[0] == "help":
            raw_args = raw_args[1:] + ["--help"]

        self.machine_path = os.path.abspath(machine_path) if machine_path else None

        parser = argparse.ArgumentParser(
            prog="mpf-gmc",
            description="Management CLI and component engine for the Mission Pinball Framework - Godot Media Controller (MPF GMC).",
            epilog="Run 'mpf-gmc' (no arguments) for health check, paths, version info, and symlink integrity.",
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )
        parser.add_argument(
            "--version", "-V",
            action="version",
            version=f"%(prog)s {get_cli_version()}",
        )
        parser.set_defaults(func=diagnostics_cmd.execute, needs_addon=True)
        subparsers = parser.add_subparsers(dest="command", metavar="{diagnostics,init,run}")
        diagnostics_cmd.register(subparsers)
        init_cmd.register(subparsers)
        run_cmd.register(subparsers)

        parsed_args = parser.parse_args(raw_args)

        source_addon_path = None
        if parsed_args.needs_addon:
            try:
                source_addon_path = resolve_source_addon()
            except FileNotFoundError as exc:
                print(f"Fatal Error locating internal wheel assets: {exc}", file=sys.stderr)
                sys.exit(1)

        parsed_args.func(self, parsed_args, source_addon_path)


if __name__ == "__main__":
    Command.from_cli()
