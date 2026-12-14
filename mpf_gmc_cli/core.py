import importlib.metadata
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

CONFIG_FILE = ".mpf-gmc"
IGNORE_DIRS = {".git", ".venv", "venv", "__pycache__", "node_modules", ".godot", "addons"}


def normalize_path(p) -> Path:
    """Resolves symlinks and strips Windows extended-length \\\\?\\ prefixes."""
    resolved = str(Path(p).resolve())
    if resolved.startswith("\\\\?\\UNC\\"):
        resolved = "\\" + resolved[7:]
    elif resolved.startswith("\\\\?\\"):
        resolved = resolved[4:]
    return Path(resolved)


def find_mpf_root(start_dir=None) -> Path | None:
    """Locates the top-level MPF YAML game root by walking up for .mpf-gmc or config/."""
    base = normalize_path(start_dir or os.getcwd())
    ancestors = [base, *base.parents]

    # Prioritize an explicit .mpf-gmc marker before checking generic config/ folders
    for candidate in ancestors:
        if (candidate / CONFIG_FILE).is_file():
            return candidate

    for candidate in ancestors:
        if (candidate / "config").is_dir():
            return candidate

    return None


def get_config_path(mpf_root=None) -> Path:
    """Returns the path to .mpf-gmc at the MPF machine root (or cwd)."""
    base = normalize_path(mpf_root) if mpf_root else (find_mpf_root() or normalize_path(os.getcwd()))
    return base / CONFIG_FILE


def load_config(mpf_root=None) -> dict:
    """Reads local machine overrides if .mpf-gmc exists at the MPF root."""
    cfg_path = get_config_path(mpf_root)
    if cfg_path.is_file():
        try:
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
            print(f"Warning: Ignoring {cfg_path} because its root JSON value is not an object.", file=sys.stderr)
        except (OSError, json.JSONDecodeError) as exc:
            print(f"Warning: Could not parse {cfg_path}: {exc}", file=sys.stderr)
    return {}


def save_config(config_data: dict, mpf_root=None):
    """Writes non-empty local machine overrides to .mpf-gmc at the MPF root."""
    cfg_path = get_config_path(mpf_root)
    cleaned = {k: v for k, v in config_data.items() if v is not None}
    if not cleaned:
        cfg_path.unlink(missing_ok=True)
        return
    cfg_path.write_text(json.dumps(cleaned, indent=4) + "\n", encoding="utf-8")


def find_gmc_project_root(start_dir=None, allow_project_godot_fallback=True) -> Path | None:
    """Locates the GMC/Godot project root (where gmc.cfg, project.godot, and addons/mpf-gmc live)."""
    base = normalize_path(start_dir or os.getcwd())
    if not base.is_dir():
        return None

    def has_gmc_files(folder: Path) -> bool:
        addon = folder / "addons" / "mpf-gmc"
        return (folder / "gmc.cfg").is_file() or addon.exists() or addon.is_symlink()

    def is_valid_root(folder: Path) -> bool:
        if has_gmc_files(folder):
            return True
        return allow_project_godot_fallback and (folder / "project.godot").is_file()

    mpf_root = find_mpf_root(base)

    # 1. Check if root .mpf-gmc explicitly specifies a custom gmc_dir
    if mpf_root:
        custom_dir = load_config(mpf_root).get("gmc_dir")
        if custom_dir:
            custom_path = normalize_path(mpf_root / custom_dir)
            if custom_path.is_dir() and is_valid_root(custom_path):
                return custom_path

    # 2. Check current directory and ancestors up to mpf_root (handles running from nested subfolders)
    ancestors = [base]
    if mpf_root and mpf_root in base.parents:
        for parent in base.parents:
            ancestors.append(parent)
            if parent == mpf_root:
                break

    for candidate in ancestors:
        if has_gmc_files(candidate):
            return candidate

    # 3. Walk downward breadth-first style (root first, then sorted subfolders)
    search_root = mpf_root if (mpf_root and mpf_root in base.parents) else base
    for root, dirs, _ in os.walk(search_root):
        dirs[:] = sorted(d for d in dirs if d not in IGNORE_DIRS and not d.startswith("."))
        current = Path(root)
        if has_gmc_files(current):
            return normalize_path(current)

    # 4. Fallback to project.godot (ancestors first, then root and 1 level down)
    if allow_project_godot_fallback:
        for candidate in ancestors:
            if (candidate / "project.godot").is_file():
                return candidate
        for child in sorted(search_root.iterdir()):
            if child.is_dir() and child.name not in IGNORE_DIRS and not child.name.startswith("."):
                if (child / "project.godot").is_file():
                    return normalize_path(child)

    return None


def get_package_install_info(package_name, fallback_version=None, module_name=None) -> dict:
    """Inspects a package's version and installation source (PyPI vs. Git vs. editable)."""
    def result(version, source, details=None, installed=True):
        return {"installed": installed, "version": version, "source": source, "details": details}

    try:
        dist = importlib.metadata.distribution(package_name)
    except importlib.metadata.PackageNotFoundError:
        if fallback_version:
            return result(fallback_version, "editable")
        return result(None, "not_installed", installed=False)

    # 1. Check PEP 610 direct_url.json (git+, editable, or direct URL installs)
    if direct_url_text := dist.read_text("direct_url.json"):
        try:
            data = json.loads(direct_url_text)
        except json.JSONDecodeError:
            data = {}
        url = data.get("url", "")
        if "vcs_info" in data:
            commit = data["vcs_info"].get("commit_id", "unknown")[:7]
            return result(dist.version, "git", f"{url} @ {commit}")
        if data.get("dir_info", {}).get("editable"):
            return result(dist.version, "editable", url)
        if url:
            return result(dist.version, "direct_url", url)

    # 2. Fallback: check if legacy editable install lives inside a git repo
    try:
        mod = module_name or package_name.replace("-", "_")
        pkg_root = Path(dist.locate_file(mod)).resolve()
        if pkg_root.exists():
            for parent in (pkg_root, *pkg_root.parents):
                if (parent / ".git").exists():
                    return result(dist.version, "local_git", str(parent))
    except OSError:
        pass

    # 3. Standard PyPI / wheel installation
    return result(dist.version, "pypi")


def format_package_status(info: dict) -> str:
    """Formats package install metadata into a concise status string."""
    ver, source, details = info["version"], info["source"], info["details"]
    if source == "pypi":
        return f"{ver} (PyPI)"
    return f"{ver} [{source}: {details}]" if details else f"{ver} [{source}]"


def check_godot_project_setup(gmc_root: Path):
    """Inspects project.godot live to check if the mpf-gmc plugin and MPF autoload are enabled."""
    project_file = gmc_root / "project.godot"
    if not project_file.is_file():
        print("Godot Project File: Missing (project.godot not created yet)")
        return

    try:
        raw_content = project_file.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        print(f"Godot Project File: Error reading project.godot ({exc})")
        return

    active_lines = "\n".join(
        line for line in raw_content.splitlines() if not line.lstrip().startswith(";")
    )

    checks = {
        "Godot MC plugin": "res://addons/mpf-gmc/plugin.cfg" in active_lines,
        "MPF autoload": 'MPF="*res://addons/mpf-gmc/mpf_gmc.gd"' in active_lines,
    }
    missing = [label for label, ok in checks.items() if not ok]

    if not missing:
        print("Godot Plugin & Autoload: Enabled")
    else:
        print(f"Godot Plugin & Autoload: Incomplete (missing {', '.join(missing)} in project.godot)")


def remove_existing_addon(target_path: Path):
    """Safely removes an existing addon directory, symlink, or Windows directory junction."""
    is_junction = hasattr(target_path, "is_junction") and target_path.is_junction()
    if target_path.is_symlink() or is_junction or target_path.is_file():
        target_path.unlink()
    elif target_path.is_dir():
        shutil.rmtree(target_path)


def initialize_gmc(source_addon_path, target_project_path, force_copy=False, force=False):
    """Deploys or links the embedded wheel core assets directly into the game workspace."""
    target_addon_dir = normalize_path(target_project_path) / "addons" / "mpf-gmc"
    is_junction = hasattr(target_addon_dir, "is_junction") and target_addon_dir.is_junction()

    if target_addon_dir.exists() or target_addon_dir.is_symlink() or is_junction:
        if not force:
            print(f"Error: Destination already exists at {target_addon_dir}. Use --force to overwrite.", file=sys.stderr)
            sys.exit(1)
        print("Cleaning old deployment assets at destination...")
        remove_existing_addon(target_addon_dir)

    target_addon_dir.parent.mkdir(parents=True, exist_ok=True)

    if not force_copy:
        try:
            print(f"Linking folder: {target_addon_dir} -> {source_addon_path}")
            os.symlink(source_addon_path, target_addon_dir, target_is_directory=True)
            print("\nInitialization complete via automated Symlink! Future updates will apply instantly.")
            return
        except (PermissionError, OSError):
            if sys.platform == "win32":
                # Windows directory junctions work without Developer Mode or Admin rights
                res = subprocess.run(
                    ["cmd", "/c", "mklink", "/J", str(target_addon_dir), str(source_addon_path)],
                    capture_output=True,
                    text=True,
                )
                if res.returncode == 0:
                    print(f"Linking folder (Junction): {target_addon_dir} -> {source_addon_path}")
                    print("\nInitialization complete via Windows Junction! Future updates will apply instantly.")
                    return

            print("\n[Notice] Operating system rejected link creation due to profile privileges.")
            if sys.platform == "win32":
                print("Tip: Enable Windows Developer Mode or run as Administrator for symlink support.")
            print("Falling back to full directory copy...")

    print("Deploying framework via hard copy mode...")
    shutil.copytree(source_addon_path, target_addon_dir)
    print("Deployment complete.")


def verify_link_integrity(source_addon_path, gmc_root=None) -> bool:
    """Verifies that physical directory link paths line up with current live system locations."""
    project_root = normalize_path(gmc_root) if gmc_root else find_gmc_project_root()
    if not project_root:
        return True

    target_addon_dir = project_root / "addons" / "mpf-gmc"
    is_junction = hasattr(target_addon_dir, "is_junction") and target_addon_dir.is_junction()
    if not (target_addon_dir.is_symlink() or is_junction):
        return True

    current_pointer = normalize_path(target_addon_dir)
    resolved_source = normalize_path(source_addon_path)

    if current_pointer != resolved_source:
        status = "Broken (target missing)" if not current_pointer.exists() else "Mismatched environment"
        print(f"\n[GMC Link Source Mismatch Detected - {status}]")
        print(f" -> Current link target : {current_pointer}")
        print(f" -> Active CLI source   : {resolved_source}")

        if not sys.stdin.isatty():
            print("\nWarning: Non-interactive terminal detected; skipping automatic link repair.")
            return False

        response = input("\nYour python environment path has changed. Update the project link? [Y/n]: ").strip().lower()
        if response in ("", "y", "yes"):
            initialize_gmc(str(resolved_source), str(project_root), force_copy=False, force=True)
            print("Project linkages healed successfully.")
            return True

        print("\nWarning: Continuing with a mismatched or broken asset path.")
        return False

    return True


def run_diagnostics():
    """Executes structural health checks against active directories."""
    print("=== MPF-GMC CLI Environment Status ===")

    cli_info = get_package_install_info("mpf-gmc", fallback_version="editable", module_name="mpf_gmc")
    print(f"CLI Tool Version: {format_package_status(cli_info)}")

    mpf_info = get_package_install_info("mpf")
    if mpf_info["installed"]:
        print(f"Paired Core MPF Version: {format_package_status(mpf_info)}")
    else:
        print("Warning: Sibling core package 'mpf' not detected in active environment path.", file=sys.stderr)
    print()

    cwd = normalize_path(os.getcwd())
    mpf_root = find_mpf_root(cwd)
    if mpf_root:
        print(f"MPF Machine Root: {mpf_root}")

    gmc_root = find_gmc_project_root(cwd, allow_project_godot_fallback=True)
    if not gmc_root:
        print("Error: Could not find 'gmc.cfg' or a Godot project in the current directory or subfolders.", file=sys.stderr)
        print("Run 'mpf-gmc init' from your MPF machine root or GMC project directory.", file=sys.stderr)
        return None

    rel_display = "." if gmc_root == cwd else os.path.relpath(gmc_root, cwd)
    print(f"GMC Project Root: {gmc_root} ({rel_display})")

    target_addon_dir = gmc_root / "addons" / "mpf-gmc"
    is_junction = hasattr(target_addon_dir, "is_junction") and target_addon_dir.is_junction()
    if target_addon_dir.is_symlink() or is_junction:
        link_type = "Junction" if is_junction else "Linked"
        print(f"GMC Library Addon: {link_type} -> {normalize_path(target_addon_dir)}")
    elif target_addon_dir.exists():
        print("GMC Library Addon: Installed (Hard Copy Mode)")
    else:
        print("GMC Library Addon: Missing (run 'mpf-gmc init')")

    check_godot_project_setup(gmc_root)

    config = load_config(mpf_root) if mpf_root else {}
    godot_bin = config.get("godot_path") or shutil.which("godot")
    if godot_bin:
        try:
            version_str = subprocess.check_output(
                [godot_bin, "--version"], stderr=subprocess.STDOUT, text=True, timeout=5
            ).strip()
            print(f"Godot Binary Found: {godot_bin} (v{version_str})")
        except (OSError, subprocess.SubprocessError):
            print(f"Godot Binary Found: {godot_bin} (Execution failed/unresponsive)")
    else:
        print("Godot Binary: Not configured and not found in system PATH")

    return gmc_root
