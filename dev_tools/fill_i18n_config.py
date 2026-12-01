"""Apply game-owned label and help translations to generated locale files."""

import json
from pathlib import Path

from deploy.atomic import atomic_write

LANGUAGES = ('zh-TW', 'en-US', 'ja-JP')
LOCALE_DIR = Path(__file__).resolve().parents[1] / 'module/config/i18n'


def apply_config_text(data, language, strings):
    if language not in LANGUAGES:
        return
    index = LANGUAGES.index(language)
    for key, translations in strings.items():
        group, entry, field = key.split('.')
        data[group][entry][field] = translations[index]


def write_config_text(strings):
    for language in LANGUAGES:
        path = LOCALE_DIR / (language + '.json')
        data = json.loads(path.read_text(encoding='utf-8'))
        apply_config_text(data, language, strings)
        atomic_write(str(path), json.dumps(data, ensure_ascii=False, indent=2))
