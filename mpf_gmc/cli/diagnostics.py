"""Default diagnostics and symlink integrity checks for MPF-GMC."""

import argparse
from dataclasses import dataclass
import importlib.metadata
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from .core import (
    find_gmc_project_root,
    find_mpf_root,
    initialize_gmc,
    normalize_path,
)


@dataclass
class PackageInfo:
    """Metadata describing an installed Python package."""

    name: str
    installed: bool
    version: str | None = None
    source: str = "not_installed"
    details: str | None = None

    @classmethod
    def inspect(cls, package_name: str, fallback_version: str | None = None, module_name: str | None = None) -> "PackageInfo":
        """Inspects a package's version and installation source (PyPI vs. Git vs. editable)."""
        try:
            dist = importlib.metadata.distribution(package_name)
        except importlib.metadata.PackageNotFoundError:
            if fallback_version:
                return cls(package_name, installed=True, version=fallback_version, source="editable")
            return cls(package_name, installed=False)

        # 1. Check PEP 610 direct_url.json (git+, editable, or direct URL installs)
        if direct_url_text := dist.read_text("direct_url.json"):
            try:
                data = json.loads(direct_url_text)
            except json.JSONDecodeError:
                data = {}
            url = data.get("url", "")
            if "vcs_info" in data:
                commit = data["vcs_info"].get("commit_id", "unknown")[:7]
                return cls(package_name, True, dist.version, "git", f"{url} @ {commit}")
            if data.get("dir_info", {}).get("editable"):
                return cls(package_name, True, dist.version, "editable", url)
            if url:
                return cls(package_name, True, dist.version, "direct_url", url)

        # 2. Fallback: check if legacy editable install lives inside a git repo
        try:
            mod = module_name or package_name.replace("-", "_")
            pkg_root = Path(dist.locate_file(mod)).resolve()
            if pkg_root.exists():
                for parent in (pkg_root, *pkg_root.parents):
                    if (parent / ".git").exists():
                        return cls(package_name, True, dist.version, "local_git", str(parent))
        except OSError:
            pass

        # 3. Standard PyPI / wheel installation
        return cls(package_name, True, dist.version, "pypi")

    def to_row(self, label: str, missing_note: str = "(not detected in active Python environment)") -> tuple[str, str, str]:
        """Formats package metadata into a (label, version, note) table row."""
        if not self.installed:
            return (label, "Not installed", missing_note)
        if self.source == "pypi":
            return (label, str(self.version), "(PyPI)")
        note = f"[{self.source}: {self.details}]" if self.details else f"[{self.source}]"
        return (label, str(self.version), note)


class DiagnosticsReport:
    """Collects, renders, and validates MPF-GMC environment and project health."""

    def __init__(self, start_dir: str | None = None):
        self.base_dir = normalize_path(start_dir or os.getcwd())
        self.mpf_root: Path | None = None
        self.gmc_root: Path | None = None
        self.rows: list[tuple[str, ...]] = []

    @property
    def addon_dir(self) -> Path | None:
        return (self.gmc_root / "addons" / "mpf-gmc") if self.gmc_root else None

    def collect(self) -> bool:
        """Gathers all environment and project checks. Returns False if no GMC project is found."""
        self.rows.clear()

        cli_info = PackageInfo.inspect("mpf-gmc", fallback_version="editable", module_name="mpf_gmc")
        self.rows.append(cli_info.to_row("MPF-GMC CLI Version"))

        mpf_info = PackageInfo.inspect("mpf")
        self.rows.append(mpf_info.to_row("MPF Version"))

        self.mpf_root = find_mpf_root(self.base_dir)
        self.gmc_root = find_gmc_project_root(self.base_dir, allow_project_godot_fallback=True)
        if not self.gmc_root:
            return False

        self.rows.append(())
        if self.mpf_root:
            self.rows.append(("MPF Machine Root", str(self.mpf_root)))

        rel_display = "." if self.gmc_root == self.base_dir else os.path.relpath(self.gmc_root, self.base_dir)
        self.rows.append(("GMC Project Root", str(self.gmc_root), f"({rel_display})"))
        self.rows.append(self._inspect_addon())
        self.rows.append(self._inspect_godot_project())
        self.rows.append(self._inspect_godot_binary())
        return True

    def render(self):
        """Prints the collected report rows with auto-computed column alignment."""
        print("=== MPF-GMC Environment Status ===")
        non_empty = [r for r in self.rows if r]
        if not non_empty:
            return

        label_w = max(len(r[0]) + 1 for r in non_empty) + 2
        noted = [r for r in non_empty if len(r) > 2 and r[2]]
        val_w = (max(len(r[1]) for r in noted) + 2) if noted else 0

        for row in self.rows:
            if not row:
                print()
                continue
            label, value = row[0] + ":", row[1]
            note = row[2] if len(row) > 2 else ""
            if note:
                print(f"{label:<{label_w}}{value:<{val_w}}{note}")
            else:
                print(f"{label:<{label_w}}{value}")

    def verify_link(self, source_addon_path: str) -> bool:
        """Verifies symlink integrity for the discovered GMC project and offers interactive repair."""
        target = self.addon_dir
        if not self.gmc_root or not target:
            return True

        is_link = target.is_symlink()
        is_corrupted_file = not is_link and target.is_file()
        if not (is_link or is_corrupted_file):
            return True

        resolved_source = normalize_path(source_addon_path)
        if is_corrupted_file:
            status = "Corrupted symlink file"
            current_pointer = target
        else:
            current_pointer = normalize_path(target)
            if current_pointer == resolved_source:
                return True
            status = "Broken (target missing)" if not current_pointer.exists() else "Mismatched environment"

        print(f"\n[GMC Link Issue Detected - {status}]")
        print(f" -> Current addon entry : {current_pointer}")
        print(f" -> Active CLI source   : {resolved_source}")

        if not sys.stdin.isatty():
            print("\nWarning: Non-interactive terminal detected; skipping automatic link repair.")
            return False

        response = input("\nRepair project addon link now? [Y/n]: ").strip().lower()
        if response in ("", "y", "yes"):
            initialize_gmc(str(resolved_source), str(self.gmc_root), force_copy=False, force=True)
            print("Project linkages healed successfully.")
            return True

        print("\nWarning: Continuing with a mismatched or broken asset path.")
        return False

    def _inspect_addon(self) -> tuple[str, str, str]:
        target = self.addon_dir
        if target.is_symlink():
            return ("GMC Library Addon", "Linked", f"-> {normalize_path(target)}")
        if target.is_dir():
            if (target / "plugin.cfg").is_file():
                return ("GMC Library Addon", "Installed", "(Hard Copy Mode)")
            return ("GMC Library Addon", "Corrupted directory", "(missing plugin.cfg; run 'mpf-gmc init --force')")
        if target.is_file():
            return ("GMC Library Addon", "Corrupted symlink file", "(run 'mpf-gmc init --force')")
        return ("GMC Library Addon", "Missing", "(run 'mpf-gmc init')")

    def _inspect_godot_project(self) -> tuple[str, str, str]:
        project_file = self.gmc_root / "project.godot"
        if not project_file.is_file():
            return ("Godot Project File", "Missing", "(project.godot not created yet)")

        try:
            raw_content = project_file.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            return ("Godot Project File", "Error reading project.godot", f"({exc})")

        active_lines = "\n".join(
            line for line in raw_content.splitlines() if not line.lstrip().startswith(";")
        )
        checks = {
            "Godot MC plugin": "res://addons/mpf-gmc/plugin.cfg" in active_lines,
            "MPF autoload": 'MPF="*res://addons/mpf-gmc/mpf_gmc.gd"' in active_lines,
        }
        missing = [label for label, ok in checks.items() if not ok]
        if not missing:
            return ("Godot Plugin & Autoload", "Enabled", "")
        return ("Godot Plugin & Autoload", "Incomplete", f"(missing {', '.join(missing)} in project.godot)")

    def _inspect_godot_binary(self) -> tuple[str, str, str]:
        godot_bin = shutil.which("godot")
        if not godot_bin:
            return ("Godot Binary", "Not found", "(not configured or in system PATH)")
        try:
            version_str = subprocess.check_output(
                [godot_bin, "--version"], stderr=subprocess.STDOUT, text=True, timeout=5
            ).strip()
            return ("Godot Binary", godot_bin, f"(v{version_str})")
        except (OSError, subprocess.SubprocessError):
            return ("Godot Binary", godot_bin, "(Execution failed/unresponsive)")


def execute(command, _args, source_addon_path):
    """Execute default health check and link verification."""
    report = DiagnosticsReport(start_dir=command.machine_path)
    found_project = report.collect()
    report.render()

    if not found_project:
        print("\nError: Could not find 'gmc.cfg' or a Godot project in the current directory or subfolders.", file=sys.stderr)
        print("Run 'mpf-gmc init' from your MPF machine root or GMC project directory.", file=sys.stderr)
        sys.exit(1)

    if not report.verify_link(source_addon_path):
        sys.exit(1)

def register(subparsers):
    """Register the 'diagnostics' subcommand on the CLI parser."""
    diag_parser = subparsers.add_parser(
        "diagnostics",
        help="Check environment versions, project paths, and symlink integrity (default when no subcommand is given).",
        description="Inspects active Python environment versions, MPF/GMC paths, Godot project setup, and symlink health.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    diag_parser.set_defaults(func=execute, needs_addon=True)
