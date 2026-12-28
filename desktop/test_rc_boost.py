import unittest
import os
import tempfile
import json
import time
import sys
from unittest.mock import patch
from pathlib import Path

import rattel_ai_assist as ai
from project_workflow import project_copy,execute_suite


class Booster(unittest.TestCase):
    def test_provider(self):
        with self.assertRaises(TimeoutError):
            ai.provider_call(lambda:time.sleep(.2),lambda:False,.01)
        with self.assertRaises(InterruptedError):
            ai.provider_call(lambda:"test",lambda:True)

    def test_malformed(self):
        with self.assertRaises(ValueError):
            ai.render_cases("not json", [])
        with self.assertRaises(ValueError):
            ai.render_cases('[{"module":"not_a_candidate","function":"f","args":[],"expected":1}]', [])
        with self.assertRaises(ValueError):
            ai.render_cases("[]", [])

    def test_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"source"
            root.mkdir()
            (root/"tests").mkdir()
            (root/"requirements.txt").touch()
            source=root/"calc.py"
            src="def double(x:int)->int:\n    return x*2\n"+"# double the input\n"*14
            source.write_text(src)
            (root/"tests/test_example.py").write_text("import unittest\nfrom calc import double\nclass T(unittest.TestCase):\n def test_positive(self):self.assertEqual(double(1),2)")
            with patch.dict(os.environ,{"RATTEL_TRUSTED_PROJECT":str(root)}):
                _,baseline,_,_=execute_suite(root,sys.executable)
                early=ai.boost_tests_with_ai(root,baseline,Path(tmp)/"cancelled",project_copy_fn=project_copy,
                                             execute_suite_fn=execute_suite,cancelled=lambda:True)
                self.assertEqual(early["reason"], "CANCELLED")
                for i,(value,status) in enumerate([(0,"ACCEPTED"),(1,"REJECTED"),("bad","REJECTED"),(TimeoutError(),"SKIPPED"),(RuntimeError(),"SKIPPED")]):
                    out=Path(tmp)/str(i)
                    response=json.dumps([dict(module="calc",function="double",args=[0],expected=value)]) if type(value)==int else value
                    with patch.object(ai,"_call_ai",return_value=response,side_effect=value if isinstance(value,Exception) else None):
                        result=ai.boost_tests_with_ai(root,baseline,out,project_copy_fn=project_copy,execute_suite_fn=execute_suite,python_executable=sys.executable)
                    self.assertEqual(result["status"],status,result)
                    self.assertFalse(list(out.glob("review-*")))
                    self.assertEqual(source.read_text(),src)
                    self.assertFalse((root/"tests/test_rattel_ai_boost.py").exists())
                    self.assertTrue((out/"decision.json").exists())

