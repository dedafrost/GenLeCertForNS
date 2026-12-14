import unittest
from unittest.mock import patch
from wizard import wizard, domains


class Menu(unittest.TestCase):
    def test_single(self):
        with patch('builtins.input', side_effect=['1','www.example.org']):
            self.assertEqual(domains(), ['www.example.org'])

    def test_san(self):
        with patch('builtins.input', side_effect=['2','Example.org, www.example.org example.org']):
            self.assertEqual(domains(), ['example.org','www.example.org'])

    def test_wildcard(self):
        with patch('builtins.input', side_effect=['3','example.org','','site','1','a@example.org','1','yes']):
            self.assertEqual(wizard(), ['--name','site','-d','example.org','-d','*.example.org',
                '--issue','--email','a@example.org','--staging','--','--manual','--preferred-challenges','dns'])

    def test_only_wildcard(self):
        with patch('builtins.input', side_effect=['3','*.example.org','2']):
            self.assertEqual(domains(), ['*.example.org'])

    def test_cancel(self):
        with patch('builtins.input', side_effect=['1','example.org','site','3','1','']):
            with self.assertRaises(SystemExit):
                wizard()
