"""Read-only update check for the private GitHub repository."""

import os
import re
import subprocess
from pathlib import Path


def check_update(revision_file=Path(__file__).with_name("build-revision")):
    try:
        revision = revision_file.read_text().strip()
    except (OSError, UnicodeError):
        revision = ""
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        return "This build has no Git revision. Install using the README to enable update checks."
    command = [
        "gh", "api", "--hostname", "github.com",
        f"repos/Eandab0t/FusionStudio/compare/{revision}...main?per_page=1",
        "--jq", ".status",
    ]
    try:
        response = subprocess.run(
            command, capture_output=True, text=True, check=True, timeout=12,
            env={**os.environ, "GH_PROMPT_DISABLED": "1"},
        )
    except FileNotFoundError:
        return "Install GitHub CLI (gh) and sign in to check for updates."
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return "Update check unavailable. Check your connection and GitHub CLI repository access."
    status = response.stdout.strip()
    if status in {"ahead", "diverged"}:
        return "available"
    if status in {"identical", "behind"}:
        return "You’re up to date with Fusion Studio on GitHub."
    return "GitHub returned an unknown update status."
