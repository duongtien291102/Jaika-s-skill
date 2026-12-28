import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ns_harness.test_gen import build_ast_test_code_dotnet, extract_target_signatures  # noqa: E402


class TestGenDotnet(unittest.TestCase):
    def test_extract_dotnet_public_methods(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "A.cs").write_text("namespace Demo;\npublic class Calc {\n    public int Add(int a, int b) => a + b;\n}\n", encoding="utf-8")
            (root / "B.cs").write_text("namespace Demo;\npublic static class StrUtil {\n    public static string Trim(string s) { return s; }\n}\n", encoding="utf-8")
            (root / "C.cs").write_text("namespace Demo;\npublic class Flag {\n    public bool IsOk(int n) { return n > 0; }\n}\n", encoding="utf-8")
            sigs = extract_target_signatures(root, ("*.cs",), language="dotnet")
            self.assertEqual({s["function"] for s in sigs}, {"Add", "Trim", "IsOk"})

    def test_build_ast_test_code_dotnet_xunit(self) -> None:
        code = build_ast_test_code_dotnet(
            [{"class": "Calculator", "is_static": True, "function": "Add", "params": [{"name": "a", "type": "int"}, {"name": "b", "type": "int"}], "returns": "int"}],
            namespace="DemoTestProject",
            framework="xunit",
        )
        self.assertIn("using Xunit;", code)
        self.assertIn("[Fact]", code)
        self.assertIn("Assert.True(true);", code)

    def test_build_ast_test_code_dotnet_nunit(self) -> None:
        code = build_ast_test_code_dotnet(
            [{"class": "Calculator", "is_static": False, "function": "Add", "params": [{"name": "a", "type": "int"}], "returns": "int"}],
            namespace="DemoTestProject",
            framework="nunit",
        )
        self.assertIn("using NUnit.Framework;", code)
        self.assertIn("[Test]", code)
        self.assertIn("Assert.Pass();", code)


if __name__ == "__main__":
    unittest.main()
