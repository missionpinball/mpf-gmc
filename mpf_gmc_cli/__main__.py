import argparse
import importlib.metadata
import os
import shutil
import subprocess
import sys
from importlib.resources import files
from pathlib import Path

from .core import (
    find_gmc_project_root,
    find_mpf_root,
    get_config_path,
    initialize_gmc,
    load_config,
    run_diagnostics,
    save_config,
    verify_link_integrity,
)


def resolve_source_addon() -> str:
    """Locates the embedded mpf-gmc addon directory inside the installed wheel or editable repo."""
    try:
        pkg_root = files("mpf_gmc")
        embedded = Path(str(pkg_root.joinpath("addons", "mpf-gmc")))
        if embedded.is_dir():
            return str(embedded.resolve())
    except ModuleNotFoundError:
        pass

    # Local repo fallback: repo root is one level above mpf_gmc_cli/
    repo_addon = Path(__file__).resolve().parent.parent / "addons" / "mpf-gmc"
    if repo_addon.is_dir():
        return str(repo_addon)

    raise FileNotFoundError(f"Could not locate GMC addon directory in package resources or at: {repo_addon}")


def resolve_godot_executable(raw_path: str) -> str:
    """Resolves a user-supplied Godot binary path, including PATH names and macOS .app bundles."""
    if not any(sep in raw_path for sep in ("/", "\\")) and not raw_path.startswith("~"):
        which_path = shutil.which(raw_path)
        if which_path:
            return str(Path(which_path).resolve())

    path = Path(raw_path).expanduser().resolve()
    if sys.platform == "darwin" and path.suffix == ".app" and path.is_dir():
        macos_dir = path / "Contents" / "MacOS"
        if macos_dir.is_dir():
            candidates = sorted(
                p for p in macos_dir.iterdir()
                if not p.name.startswith(".") and p.is_file() and os.access(p, os.X_OK)
            )
            if candidates:
                return str(candidates[0])
    return str(path)


def get_cli_version() -> str:
    try:
        return importlib.metadata.version("mpf-gmc")
    except importlib.metadata.PackageNotFoundError:
        return "dev"


def main():
    parser = argparse.ArgumentParser(
        prog="mpf-gmc",
        description="Management CLI and component engine for the Mission Pinball Framework - Godot Media Controller (GMC).",
        epilog="Run 'mpf-gmc' (no arguments) for health check, paths, version info, and symlink integrity.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--version", "-V",
        action="version",
        version=f"%(prog)s {get_cli_version()}",
    )
    parser.set_defaults(func=handle_default, needs_addon=True)
    subparsers = parser.add_subparsers(dest="command", metavar="{init,config,run}")

    # Init subcommand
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
    init_parser.set_defaults(func=handle_init, needs_addon=True)

    # Config subcommand
    config_parser = subparsers.add_parser(
        "config",
        help="Read or modify local machine overrides (such as the Godot binary path).",
        description="Read or modify local machine overrides (such as the Godot binary path).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    config_parser.add_argument(
        "--godot", "-g",
        metavar="PATH",
        help="Manually specify and save the path to your local 'godot' engine binary executable.",
    )
    config_parser.set_defaults(func=handle_config, needs_addon=False)

    # Run subcommand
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
    run_parser.set_defaults(func=handle_run, needs_addon=False)

    args = parser.parse_args()

    source_addon_path = None
    if args.needs_addon:
        try:
            source_addon_path = resolve_source_addon()
        except FileNotFoundError as exc:
            print(f"Fatal Error locating internal wheel assets: {exc}", file=sys.stderr)
            sys.exit(1)

    args.func(args, source_addon_path)


def handle_default(args, source_addon_path):
    """Handles running the CLI with no subcommands (diagnostics and link checks)."""
    gmc_root = run_diagnostics()
    if not gmc_root:
        sys.exit(1)

    if verify_link_integrity(source_addon_path, gmc_root=gmc_root) is False:
        sys.exit(1)


def handle_init(args, source_addon_path):
    """Handles the 'init' subcommand to link or copy GMC into the target or discovered directory."""
    mpf_root = find_mpf_root()

    if args.path:
        gmc_root = Path(args.path).resolve()
    else:
        gmc_root = find_gmc_project_root(allow_project_godot_fallback=True)
        if not gmc_root:
            if mpf_root and (mpf_root / "config").is_dir():
                gmc_root = (mpf_root / "gmc").resolve()
                print(f"MPF machine root detected. Initializing GMC inside isolated folder: {gmc_root}")
            else:
                print("Error: Could not detect an existing GMC or MPF project in this directory.", file=sys.stderr)
                print("Specify a target directory explicitly (e.g., 'mpf-gmc init gmc' or 'mpf-gmc init .').", file=sys.stderr)
                sys.exit(1)

    initialize_gmc(source_addon_path, str(gmc_root), force_copy=args.copy, force=args.force)

    # Sync gmc_dir in root .mpf-gmc when initialized inside an MPF project tree
    if mpf_root and (gmc_root == mpf_root or mpf_root in gmc_root.parents):
        rel_dir = gmc_root.relative_to(mpf_root).as_posix()
        config = load_config(mpf_root)
        if rel_dir not in (".", "gmc"):
            if config.get("gmc_dir") != rel_dir:
                config["gmc_dir"] = rel_dir
                save_config(config, mpf_root)
        elif "gmc_dir" in config:
            del config["gmc_dir"]
            save_config(config, mpf_root)


def handle_config(args, source_addon_path):
    """Handles the 'config' subcommand to read or update local overrides at the MPF root."""
    mpf_root = find_mpf_root() or Path.cwd().resolve()
    config = load_config(mpf_root)

    if args.godot:
        resolved_godot = resolve_godot_executable(args.godot)
        if not Path(resolved_godot).is_file():
            print(f"Warning: Specified Godot binary does not exist on disk: {resolved_godot}", file=sys.stderr)
        config["godot_path"] = resolved_godot
        save_config(config, mpf_root)
        print(f"Config successfully written: godot_path -> {config['godot_path']}")
    else:
        cfg_path = get_config_path(mpf_root)
        if not config:
            print(f"No local overrides configured ({cfg_path} not created).")
        else:
            print(f"Current Local Overrides ({cfg_path}):")
            for key, val in config.items():
                print(f"  {key}: {val}")


def handle_run(args, source_addon_path):
    """Handles the 'run' subcommand to launch the Godot engine targeted at the GMC root."""
    gmc_root = find_gmc_project_root(allow_project_godot_fallback=True)
    if not gmc_root:
        print("Error: Could not locate 'gmc.cfg' or 'project.godot' in current or child directories.", file=sys.stderr)
        sys.exit(1)

    mpf_root = find_mpf_root()
    config = load_config(mpf_root) if mpf_root else {}
    configured_godot = config.get("godot_path")
    godot_bin = resolve_godot_executable(configured_godot) if configured_godot else shutil.which("godot")

    if not godot_bin or not Path(godot_bin).is_file():
        print("Error: Godot executable path could not be resolved or does not exist.", file=sys.stderr)
        print("Please configure manually: mpf-gmc config --godot /path/to/godot", file=sys.stderr)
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

    print(f"Spawning async graphical interface for '{gmc_root}' via: {subprocess.list2cmdline(cmd)} ...")
    try:
        subprocess.Popen(cmd, **popen_kwargs)
    except OSError as exc:
        print(f"Execution Error: Subprocess failed to initialize engine: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
