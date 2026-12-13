import subprocess
import sys
import unittest


class Greeting(unittest.TestCase):
    def test_greeting(self):
        output = subprocess.check_output([sys.executable, "hello.py"], text=True)
        self.assertEqual(output, "Hello\n")
