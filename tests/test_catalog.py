"""Tests of scripts/catalog.py. Run with: python3 -m unittest discover -s tests"""

import copy
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import catalog  # noqa: E402

SAMPLE = catalog.CARDS / "global" / "github" / "github-status.json"


class FieldPathTest(unittest.TestCase):
    # same cases as FieldPathTest of the app
    VALID = [
        "", "  ", "status", " status ", "incidents.open", "incidents.items[0].url", "incidents.items[-1].id",
        "incidents.items.length", "matrix[1][0]", "['a.b'].c", "['with space']", "['it\\'s']", "['back\\\\slash']",
        "['']", "incidents['items'][0]['id']", "incidents.items[*].id", "services[*].tags[*]", "[*]", "a.*",
        "a[-2147483648]",
    ]
    MALFORMED = [
        ".", ".a", "a.", "a..b", "a.[0]", "a[", "a[]", "a[x]", "a[1", "a[1.5]", "a[--1]", "a[+1]", "a[ 1 ]",
        "a[99999999999]", "a[2147483648]", "a[0]b", "a]", "a b", "a'b", "a\"b", "a['x]", "a['x'", "a['x", "a['",
        "a['x'].", "a['x\\n']", "a['x\\", "a[\"x\"]", "a['it's']", "a[*", "a[**]", "a[ *]", "a[*x]", "a[*]b",
    ]

    def test_valid(self):
        for path in self.VALID:
            with self.subTest(path=path):
                catalog.check_field_path(path)

    def test_malformed(self):
        for path in self.MALFORMED:
            with self.subTest(path=path):
                with self.assertRaises(catalog.PathError):
                    catalog.check_field_path(path)


class CatalogTest(unittest.TestCase):

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        self.original = (catalog.ROOT, catalog.CARDS, catalog.INDEX)
        catalog.ROOT = self.root
        catalog.CARDS = self.root / "cards"
        catalog.INDEX = self.root / "index.json"
        self.addCleanup(self.restore)
        self.sample = json.loads(SAMPLE.read_text(encoding="utf-8"))
        self.sample.pop("$schema")

    def restore(self):
        catalog.ROOT, catalog.CARDS, catalog.INDEX = self.original

    def write(self, template, relative="cards/global/github/github-status.json"):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(template), encoding="utf-8")
        return path

    def variant(self, change):
        template = copy.deepcopy(self.sample)
        change(template)
        return template

    def assert_errors(self, template, *expected, relative="cards/global/github/github-status.json"):
        self.write(template, relative)
        errors, _ = catalog.validate()
        self.assertTrue(errors, "errors expected")
        for text in expected:
            self.assertTrue(any(text in error for error in errors), f"'{text}' not in {errors}")

    def test_sample_of_the_repository_is_valid(self):
        self.restore()
        errors, index = catalog.validate()
        self.assertEqual([], errors)
        self.assertIn("github-status", [entry["id"] for entry in index["templates"]])

    def test_index_entry_has_meta_path_and_hash(self):
        path = self.write(self.sample)
        errors, index = catalog.validate()
        self.assertEqual([], errors)
        entry = index["templates"][0]
        self.assertEqual(self.sample["meta"]["title"], entry["title"])
        self.assertEqual("cards/global/github/github-status.json", entry["path"])
        self.assertEqual(catalog.hashlib.sha256(path.read_bytes()).hexdigest(), entry["sha256"])

    def test_http_url_is_rejected(self):
        self.assert_errors(self.variant(lambda t: t["card"].update(url="http://www.githubstatus.com/api")), "card/url")

    def test_header_value_is_rejected(self):
        self.assert_errors(
            self.variant(lambda t: t["card"].update(headers=[{"name": "Authorization", "value": "Bearer secret"}])),
            "card/headers/0/value: header values must be empty",
        )

    def test_header_name_without_value_is_valid(self):
        self.write(self.variant(lambda t: t["card"].update(headers=[{"name": "Authorization", "value": ""}, {"name": "X-Key"}])))
        self.assertEqual([], catalog.validate()[0])

    def test_unknown_members_are_rejected(self):
        self.assert_errors(self.variant(lambda t: t["card"].update(id="x")), "card")
        self.assert_errors(self.variant(lambda t: t["meta"].update(secret="x")), "meta")
        self.assert_errors(self.variant(lambda t: t.update(extra=1)), "(root)")

    def test_green_error_state_is_rejected(self):
        self.assert_errors(self.variant(lambda t: t["card"].update(errorState="GREEN")), "card/errorState")

    def test_unknown_enum_values_are_rejected(self):
        self.assert_errors(self.variant(lambda t: t["card"].update(icon="ROCKET")), "card/icon")
        self.assert_errors(self.variant(lambda t: t["card"]["rules"][0].update(operator="CONTAINS")), "card/rules/0/operator")
        self.assert_errors(self.variant(lambda t: t["meta"].update(category="Statuspage")), "meta/category")
        self.assert_errors(self.variant(lambda t: t["meta"].update(country="ch")), "meta/country")

    def test_malformed_paths_are_rejected(self):
        self.assert_errors(self.variant(lambda t: t["card"].update(valuePath="status.")), "card/valuePath")
        self.assert_errors(self.variant(lambda t: t["card"]["rules"][1].update(path="a b")), "card/rules/1/path")

    def test_rule_operands_are_checked(self):
        self.assert_errors(self.variant(lambda t: t["card"]["rules"][2].update(operand="(unclosed")), "card/rules/2/operand")
        self.assert_errors(self.variant(lambda t: t["card"]["rules"][2].update(operand="")), "card/rules/2/operand")
        self.assert_errors(
            self.variant(lambda t: t["card"]["rules"][0].update(operator="GE", operand="five")), "card/rules/0/operand"
        )
        self.write(self.variant(lambda t: t["card"]["rules"][0].update(operator="GE", operand=" -1.5e3 ")))
        self.assertEqual([], catalog.validate()[0])

    def test_file_layout_is_checked(self):
        self.assert_errors(self.sample, "file name must be meta.id", relative="cards/global/github/other.json")
        self.assert_errors(self.sample, "does not match meta.country", relative="cards/ch/github/github-status.json")

    def test_misplaced_file_is_rejected(self):
        self.assert_errors(self.sample, "cards/<country>/<company>/<id>.json", relative="cards/global/github-status.json")

    def test_duplicate_id_is_rejected(self):
        self.write(self.sample)
        self.assert_errors(self.sample, "already used", relative="cards/global/github-inc/github-status.json")

    def test_non_json_file_is_rejected(self):
        self.write(self.sample)
        (self.root / "cards" / "global" / "github" / "notes.txt").write_text("x", encoding="utf-8")
        self.assertTrue(any("only .json" in error for error in catalog.validate()[0]))

    def test_check_detects_a_stale_index(self):
        self.write(self.sample)
        self.assertEqual(1, catalog.main(["catalog.py", "check"]))
        self.assertEqual(0, catalog.main(["catalog.py", "index"]))
        self.assertEqual(0, catalog.main(["catalog.py", "check"]))
        self.write(self.variant(lambda t: t["meta"].update(title="Changed")))
        self.assertEqual(1, catalog.main(["catalog.py", "check"]))


if __name__ == "__main__":
    unittest.main()
