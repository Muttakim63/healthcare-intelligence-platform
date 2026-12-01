"""Synthetic CSV fixtures used solely for unit tests."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from src.ingestion.inspect_csv import inspect_csv


class InspectCsvTests(TestCase):
    def inspect_fixture(self, contents: str) -> dict:
        with TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.csv"
            path.write_text(contents, encoding="utf-8")
            return inspect_csv(path)

    def test_counts_records_with_bom_and_quoted_newline(self):
        report = self.inspect_fixture('\ufeffFacility ID,Name\n012345,"Example\nHospital"\n')
        self.assertEqual(report, {"columns": ["Facility ID", "Name"], "records": 1})

    def test_accepts_header_only_as_zero_records(self):
        self.assertEqual(self.inspect_fixture("ID\n")["records"], 0)

    def test_rejects_empty_header(self):
        with self.assertRaisesRegex(ValueError, "header"):
            self.inspect_fixture("")

    def test_rejects_duplicate_columns(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.inspect_fixture("ID,ID\n")

    def test_rejects_ragged_rows(self):
        with self.assertRaisesRegex(ValueError, "line 2"):
            self.inspect_fixture("ID,Name\n012345\n")
