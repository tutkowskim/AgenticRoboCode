"""Readers must only observe complete archived JSON documents."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tank_llm.artifacts import MatchArtifacts


class ArtifactTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.archive = MatchArtifacts(Path(temporary.name) / "match")

    def test_json_is_published_after_writing_is_complete(self):
        self.archive.write_json("runtime.json", {"turns": 1})
        target = self.archive.directory / "runtime.json"
        replace = Path.replace

        def publish(temporary, destination):
            self.assertEqual(json.loads(target.read_text()), {"turns": 1})
            self.assertEqual(json.loads(temporary.read_text()), {"turns": 2})
            return replace(temporary, destination)

        with patch.object(
            Path, "replace", autospec=True, side_effect=publish
        ) as publish_mock:
            self.archive.write_json("runtime.json", {"turns": 2})
        publish_mock.assert_called_once()
        self.assertEqual(json.loads(target.read_text()), {"turns": 2})
        self.assertEqual(list(self.archive.directory.iterdir()), [target])

    def test_failed_publication_preserves_existing_json_and_removes_temporary(self):
        self.archive.write_json("runtime.json", {"turns": 1})
        with patch.object(Path, "replace", side_effect=OSError("write failed")):
            with self.assertRaises(OSError):
                self.archive.write_json("runtime.json", {"turns": 2})
        target = self.archive.directory / "runtime.json"
        self.assertEqual(json.loads(target.read_text()), {"turns": 1})
        self.assertEqual(list(self.archive.directory.iterdir()), [target])
