"""Offline regressions for WebUI translation hot reload."""

import unittest
from unittest.mock import patch

from module.webui import lang


class WebuiLangReloadTest(unittest.TestCase):
    def test_reload_does_not_mark_a_concurrent_rewrite_as_loaded(self):
        languages = ('zh-CN', 'en-US', 'ja-JP')
        mtimes = {language: 1.0 for language in languages}
        loads = {'zh-CN': 0}

        def fake_load(language):
            if language != 'zh-CN':
                return {}
            loads[language] += 1
            if loads[language] == 1:
                mtimes[language] = 2.0
                return {}
            return {'new_key': 'new value'}

        with patch.object(lang, 'LANGUAGES', languages), \
                patch.object(lang, '_i18n_files', lambda language: [language + '.json']), \
                patch.object(lang, '_mtime', lambda path: mtimes[path[:-5]]), \
                patch.object(lang, '_load', fake_load), \
                patch.object(lang, 'dic_lang', {}), \
                patch.object(lang, '_loaded_at', {}):
            lang.reload()
            self.assertEqual(lang._loaded_at['zh-CN'], 1.0)
            self.assertEqual(lang._t('new_key', 'zh-CN'), 'new value')
            self.assertEqual(lang._loaded_at['zh-CN'], 2.0)


if __name__ == '__main__':
    unittest.main()
