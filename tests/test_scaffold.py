import pathlib
import unittest


class ScaffoldTest(unittest.TestCase):
    def test_contract_present(self):
        root = pathlib.Path(__file__).resolve().parent.parent
        self.assertTrue((root / "CONTRACT.md").is_file())
        self.assertTrue((root / "arena" / "__init__.py").is_file())


if __name__ == "__main__":
    unittest.main()
