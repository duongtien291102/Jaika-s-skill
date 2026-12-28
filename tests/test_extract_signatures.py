import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ns_harness.test_gen import extract_target_signatures  # noqa: E402


class TestExtractSignatures(unittest.TestCase):
    def test_python_regression(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "src"
            src.mkdir()
            (src / "math_ops.py").write_text(
                'def add(a: int, b: int) -> int:\n    """Add two ints."""\n    return a + b\n'
                "def _hidden(x: int) -> int:\n    return x\n",
                encoding="utf-8",
            )
            sigs = extract_target_signatures(root, ("src/**",), language="python")
            self.assertEqual(len(sigs), 1)
            self.assertEqual(sigs[0]["function"], "add")
            self.assertEqual(sigs[0]["params"], [{"name": "a", "type": "int"}, {"name": "b", "type": "int"}])

    def test_ts_three_exported_functions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "src"
            src.mkdir()
            (src / "calc.ts").write_text(
                "/** Compute sum */\n"
                "export function sum(a: number, b: number): number { return a + b; }\n"
                "export const isPos = (n: number): boolean => n > 0;\n"
                "export const fetchVal = async (id: string): Promise<string> => id;\n",
                encoding="utf-8",
            )
            sigs = extract_target_signatures(root, ("src/**",), language="ts")
            names = [s["function"] for s in sigs]
            self.assertEqual(set(names), {"sum", "isPos", "fetchVal"})
            sum_sig = next(s for s in sigs if s["function"] == "sum")
            self.assertEqual(sum_sig["params"], [{"name": "a", "type": "number"}, {"name": "b", "type": "number"}])
            self.assertEqual(sum_sig["returns"], "number")
            self.assertEqual(sum_sig["doc"], "Compute sum")

    def test_js_arrow_and_declaration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "src"
            src.mkdir()
            (src / "util.js").write_text(
                "export function greet(name) { return 'hi ' + name; }\n"
                "export const double = (n) => n * 2;\n"
                "function helper(x) { return x; }\n"
                "export { helper };\n",
                encoding="utf-8",
            )
            sigs = extract_target_signatures(root, ("src/**",), language="js")
            self.assertEqual({s["function"] for s in sigs}, {"greet", "double", "helper"})

    def test_private_and_unexported_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "src"
            src.mkdir()
            (src / "priv.ts").write_text(
                "export function _internal(x: number): number { return x; }\n"
                "function localOnly(y: string): string { return y; }\n",
                encoding="utf-8",
            )
            sigs = extract_target_signatures(root, ("src/**",), language="ts")
            self.assertEqual(sigs, [])


if __name__ == "__main__":
    unittest.main()
