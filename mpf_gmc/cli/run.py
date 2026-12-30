"""'run' subcommand to launch the Godot engine for the GMC project."""

import argparse
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from .core import find_gmc_project_root, resolve_godot_executable


def register(subparsers):
    """Register the 'run' subcommand on the CLI parser."""
    run_parser = subparsers.add_parser(
        "run",
        help="Launch the Godot graphical front-end application.",
        description="Triggers process execution for testing and framework launching.",
        epilog="Note: If no arguments are passed, 'run' defaults to launching the Godot application targeted at the discovered GMC project root.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    run_parser.add_argument(
        "--editor", "-e",
        action="store_true",
        help="Open the project in the Godot Editor instead of launching the game window.",
    )
    run_parser.set_defaults(func=execute, needs_addon=False)


def execute(command, args, _source_addon_path):
    """Execute the 'run' subcommand."""
    base_dir = command.machine_path or os.getcwd()
    gmc_root = find_gmc_project_root(base_dir, allow_project_godot_fallback=True)
    if not gmc_root:
        print("Error: Could not locate 'gmc.cfg' or 'project.godot' in current or child directories.", file=sys.stderr)
        sys.exit(1)

    godot_bin = shutil.which("godot")
    if godot_bin:
        godot_bin = resolve_godot_executable(godot_bin)

    if not godot_bin or not Path(godot_bin).is_file():
        print("Error: Godot executable path could not be resolved or does not exist.", file=sys.stderr)
        sys.exit(1)

    cmd = [godot_bin, "--path", str(gmc_root)]
    if args.editor:
        cmd.append("--editor")

    popen_kwargs = {
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }
    if sys.platform == "win32":
        popen_kwargs["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        popen_kwargs["start_new_session"] = True

    formatted_cmd = subprocess.list2cmdline(cmd) if sys.platform == "win32" else shlex.join(cmd)
    print(f"Spawning async graphical interface for '{gmc_root}' via: {formatted_cmd} ...")
    try:
        subprocess.Popen(cmd, **popen_kwargs)
    except OSError as exc:
        print(f"Execution Error: Subprocess failed to initialize engine: {exc}", file=sys.stderr)
        sys.exit(1)
