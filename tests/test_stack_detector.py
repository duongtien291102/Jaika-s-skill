import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rattel_verify.stack_detector import detect_stack, detect_test_file_patterns, pick_test_file_path, strip_comments  # noqa: E402


class TestStackDetector(unittest.TestCase):
    def test_react_native_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "package.json").write_text(
                json.dumps({
                    "dependencies": {"react-native": "0.75.0"},
                    "devDependencies": {"jest": "^29.0.0"},
                    "scripts": {"test": "jest"},
                }),
                encoding="utf-8",
            )
            (root / "app.json").write_text("{}", encoding="utf-8")
            (root / "metro.config.js").write_text("", encoding="utf-8")
            (root / "yarn.lock").write_text("", encoding="utf-8")
            info = detect_stack(root)
            self.assertEqual(info.framework, "react-native")
            self.assertEqual(info.test_runner, "jest")
            self.assertEqual(info.package_manager, "yarn")
            self.assertTrue(info.has_tests)

    def test_node_repo_vitest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "package.json").write_text(
                json.dumps({"devDependencies": {"vitest": "^2.0.0"}, "scripts": {"test": "vitest run"}}),
                encoding="utf-8",
            )
            (root / "index.js").write_text("export const x = 1;\n", encoding="utf-8")
            info = detect_stack(root)
            self.assertEqual(info.language, "js")
            self.assertEqual(info.test_runner, "vitest")

    def test_typescript_repo_jest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "tsconfig.json").write_text("{}", encoding="utf-8")
            (root / "package.json").write_text(
                json.dumps({"devDependencies": {"jest": "^29.0.0"}, "scripts": {"test": "jest"}}),
                encoding="utf-8",
            )
            info = detect_stack(root)
            self.assertEqual(info.language, "ts")
            self.assertEqual(info.test_runner, "jest")

    def test_go_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "go.mod").write_text("module example.com/app\n", encoding="utf-8")
            (root / "math_test.go").write_text("package app\n", encoding="utf-8")
            info = detect_stack(root)
            self.assertEqual(info.language, "go")
            self.assertEqual(info.test_runner, "go_test")
            self.assertTrue(info.has_tests)

    def test_rust_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Cargo.toml").write_text("[package]\nname = 'app'\n", encoding="utf-8")
            tests = root / "tests"
            tests.mkdir()
            (tests / "foo.rs").write_text("#[test]\nfn t() {}\n", encoding="utf-8")
            info = detect_stack(root)
            self.assertEqual(info.language, "rust")
            self.assertEqual(info.test_runner, "cargo_test")
            self.assertTrue(info.has_tests)

    def test_python_repo_pytest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "pyproject.toml").write_text("[project]\ndependencies = ['pytest']\n", encoding="utf-8")
            (root / "test_foo.py").write_text("def test_ok(): assert True\n", encoding="utf-8")
            info = detect_stack(root)
            self.assertEqual(info.language, "python")
            self.assertEqual(info.test_runner, "pytest")
            self.assertTrue(info.has_tests)

    def test_empty_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            info = detect_stack(Path(tmp))
            self.assertEqual(info.language, "unknown")
            self.assertIsNone(info.test_runner)
            self.assertFalse(info.has_tests)

    def test_detect_patterns_jest_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "jest.config.js").write_text(
                'module.exports = { testMatch: ["**/__tests__/**/*.ts"] };\n',
                encoding="utf-8",
            )
            pats = detect_test_file_patterns(root, "jest")
            self.assertEqual(pats["source"], "jest_config")
            self.assertEqual(pats["test_dir"], "__tests__")
            self.assertTrue(pick_test_file_path(root, pats, "sample").startswith("__tests__/sample"))

    def test_detect_patterns_package_json_jest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "package.json").write_text(
                json.dumps({"jest": {"testMatch": ["**/specs/**/*.test.ts"]}}),
                encoding="utf-8",
            )
            pats = detect_test_file_patterns(root, "jest")
            self.assertEqual(pats["source"], "package_json")
            self.assertEqual(pats["test_dir"], "specs")

    def test_detect_patterns_default_when_no_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pats = detect_test_file_patterns(Path(tmp), "jest")
            self.assertEqual(pats["source"], "default")
            self.assertEqual(pats["test_dir"], "__tests__")

    def test_detect_patterns_pytest_ini(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "pytest.ini").write_text("[pytest]\ntestpaths = tests\n", encoding="utf-8")
            pats = detect_test_file_patterns(root, "pytest")
            self.assertEqual(pats["source"], "pytest_ini")
            self.assertEqual(pats["test_dir"], "tests")

    def test_requirements_comment_not_detected_as_pytest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "requirements.txt").write_text("# no pytest\nrequests==2.0\n", encoding="utf-8")
            info = detect_stack(root)
            self.assertNotEqual(info.test_runner, "pytest")
            self.assertEqual(info.test_runner, "unittest")

    def test_requirements_real_pytest_detected_and_needs_install_when_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "requirements.txt").write_text("pytest==7.0\n", encoding="utf-8")
            info = detect_stack(root)
            self.assertEqual(info.test_runner, "pytest")
            # True if pytest is not installed in this Python env.
            import importlib.util
            self.assertEqual(info.needs_install, importlib.util.find_spec("pytest") is None)

    def test_js_comment_stripped_in_jest_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "jest.config.js").write_text(
                '// testMatch: ["**/fake/**/*.ts"]\nmodule.exports = { preset: "react-native" };\n',
                encoding="utf-8",
            )
            pats = detect_test_file_patterns(root, "jest")
            self.assertEqual(pats["source"], "default")
            self.assertIsNone(pats["test_match"])
            self.assertNotIn("fake", strip_comments('// fake\nreal\n', 'js'))

    def test_ts_repo_with_jest_without_node_modules_needs_install(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "package.json").write_text(
                json.dumps({"devDependencies": {"jest": "^29.0.0"}}),
                encoding="utf-8",
            )
            info = detect_stack(root)
            self.assertTrue(info.needs_install)

    def test_ts_repo_with_jest_and_bin_does_not_need_install(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "package.json").write_text(
                json.dumps({"devDependencies": {"jest": "^29.0.0"}}),
                encoding="utf-8",
            )
            bin_dir = root / "node_modules" / ".bin"
            bin_dir.mkdir(parents=True)
            import os
            (bin_dir / ("jest.cmd" if os.name == "nt" else "jest")).write_text("", encoding="utf-8")
            info = detect_stack(root)
            self.assertFalse(info.needs_install)

    def test_dotnet_unittest1_detected_as_has_tests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Demo.csproj").write_text("<Project></Project>", encoding="utf-8")
            (root / "UnitTest1.cs").write_text("public class UnitTest1 {}\n", encoding="utf-8")
            info = detect_stack(root)
            self.assertEqual(info.language, "dotnet")
            self.assertTrue(info.has_tests)

    def test_dotnet_demo_test_detected_as_has_tests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Demo.csproj").write_text("<Project></Project>", encoding="utf-8")
            (root / "DemoTest.cs").write_text("public class DemoTest {}\n", encoding="utf-8")
            info = detect_stack(root)
            self.assertTrue(info.has_tests)

    def test_dotnet_program_only_has_no_tests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Demo.csproj").write_text("<Project></Project>", encoding="utf-8")
            (root / "Program.cs").write_text("public class Program {}\n", encoding="utf-8")
            info = detect_stack(root)
            self.assertFalse(info.has_tests)


if __name__ == "__main__":
    unittest.main()
