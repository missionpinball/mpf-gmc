"""CLI entry point for the Mission Pinball Framework Godot Media Controller (GMC)."""

import argparse
import importlib.metadata
import os
import sys
from importlib.resources import files
from pathlib import Path

from . import init as init_cmd


def resolve_source_addon() -> str:
    """Locates the embedded mpf-gmc addon directory inside the installed wheel or editable repo."""
    try:
        pkg_root = files("mpf_gmc")
        embedded = Path(str(pkg_root.joinpath("addons", "mpf-gmc")))
        if embedded.is_dir():
            return str(embedded.resolve())
    except ModuleNotFoundError:
        pass

    # Local repo fallback: repo root is two levels above mpf_gmc/cli/
    repo_addon = Path(__file__).resolve().parent.parent.parent / "addons" / "mpf-gmc"
    if repo_addon.is_dir():
        return str(repo_addon)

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
            if not first_arg.startswith("-"):
                candidate = Path(first_arg)
                if candidate.exists() or "/" in first_arg or "\\" in first_arg:
                    machine_path = raw_args.pop(0)

        cls(machine_path=machine_path, args=raw_args)

    def __init__(self, machine_path=None, args=None):
        self.machine_path = os.path.abspath(machine_path) if machine_path else None

        parser = argparse.ArgumentParser(
            prog="mpf-gmc",
            description="Management CLI and component engine for the Mission Pinball Framework - Godot Media Controller (MPF GMC).",
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )
        parser.add_argument(
            "--version", "-V",
            action="version",
            version=f"%(prog)s {get_cli_version()}",
        )
        subparsers = parser.add_subparsers(dest="command", metavar="{init}")
        init_cmd.register(subparsers)

        parsed_args = parser.parse_args(args)
        if not parsed_args.command:
            parser.print_help()
            return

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
