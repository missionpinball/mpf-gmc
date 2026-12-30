"""'init' subcommand to link or copy GMC framework into a game directory."""

import argparse
import os
import sys
from pathlib import Path

from .core import (
    find_gmc_project_root,
    find_mpf_root,
    initialize_gmc,
)


def register(subparsers):
    """Register the 'init' subcommand on the CLI parser."""
    init_parser = subparsers.add_parser(
        "init",
        help="Link or copy GMC framework into your game directory.",
        description="Link or copy GMC framework into your game directory.",
        epilog="Note: 'init' linking creates a symbolic link pointing into your active Python package environment. You may need to relink after updating versions.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    init_parser.add_argument(
        "path",
        nargs="?",
        default=None,
        help="Target GMC project directory (e.g., 'gmc'). Auto-detects via gmc.cfg if omitted.",
    )
    init_parser.add_argument(
        "--copy", "-c",
        action="store_true",
        help="Hard copy the addon code into your project instead of symlinking. This is harder to upgrade over time.",
    )
    init_parser.add_argument(
        "--force", "-f",
        action="store_true",
        help="Wipe and overwrite any existing assets or links at the target path to perform a clean repair or upgrade.",
    )
    init_parser.set_defaults(func=execute, needs_addon=True)


def execute(command, args, source_addon_path):
    """Execute the 'init' subcommand."""
    base_dir = command.machine_path or os.getcwd()
    mpf_root = find_mpf_root(base_dir)

    if args.path:
        target = Path(args.path)
        gmc_root = target.resolve() if target.is_absolute() else (Path(base_dir) / target).resolve()
    else:
        gmc_root = find_gmc_project_root(base_dir, allow_project_godot_fallback=True)
        if not gmc_root:
            if mpf_root and (mpf_root / "config").is_dir():
                gmc_root = (mpf_root / "gmc").resolve()
                print(f"MPF machine root detected. Initializing GMC inside isolated folder: {gmc_root}")
            else:
                print("Error: Could not detect an existing GMC or MPF project in this directory.", file=sys.stderr)
                print("Specify a target directory explicitly (e.g., 'mpf-gmc init gmc' or 'mpf-gmc init .').", file=sys.stderr)
                sys.exit(1)

    initialize_gmc(source_addon_path, str(gmc_root), force_copy=args.copy, force=args.force)
