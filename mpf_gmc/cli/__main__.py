"""CLI entry point for the Mission Pinball Framework Godot Media Controller (GMC)."""

import argparse
import importlib.metadata
import os
import sys
from pathlib import Path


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
                # Only treat first arg as machine_path if it isn't a subcommand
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

        self.args = parser.parse_args(args)


if __name__ == "__main__":
    Command.from_cli()
