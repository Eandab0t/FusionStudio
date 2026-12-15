import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from updates import check_update


class Updates(unittest.TestCase):
    def test_compare_uses_installed_revision_and_handles_offline(self):
        with tempfile.TemporaryDirectory() as temp, patch("updates.subprocess.run") as gh:
            revision = Path(temp) / "build-revision"
            self.assertIn("no Git revision", check_update(revision))
            gh.assert_not_called()
            sha = "a" * 40
            revision.write_text(sha + "\n")
            for status, expected in [
                ("ahead", "available"), ("diverged", "available"),
                ("identical", "up to date"), ("behind", "up to date"),
            ]:
                gh.return_value.stdout = status + "\n"
                self.assertIn(expected, check_update(revision))
            args, kwargs = gh.call_args
            self.assertIn(f"repos/Eandab0t/FusionStudio/compare/{sha}...main?per_page=1", args[0])
            self.assertEqual(kwargs["env"]["GH_PROMPT_DISABLED"], "1")
            gh.side_effect = subprocess.TimeoutExpired(args[0], 12)
            self.assertIn("unavailable", check_update(revision))
