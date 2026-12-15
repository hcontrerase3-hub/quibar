import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import server


class SpeechVoiceConfigTests(unittest.TestCase):
    def test_default_voice_when_env_unset_or_blank(self):
        with patch.dict(os.environ, {}, clear=True):
            model, base = server.resolve_voice()
            self.assertEqual(model, 'es_ES-davefx-medium')
            self.assertEqual(
                base,
                'https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/es/es_ES/davefx/medium/',
            )

        with patch.dict(os.environ, {'QUIBAR_VOICE': '   '}, clear=True):
            model, _ = server.resolve_voice()
            self.assertEqual(model, 'es_ES-davefx-medium')

    def test_resolves_regional_piper_voices_from_env(self):
        cases = [
            (
                'es_AR-daniela-high',
                'https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/es/es_AR/daniela/high/',
            ),
            (
                'es_MX-claude-high',
                'https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/es/es_MX/claude/high/',
            ),
            (
                'es_ES-mls_10246-low',
                'https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/es/es_ES/mls_10246/low/',
            ),
            (
                'es_ES-carlfm-x_low',
                'https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/es/es_ES/carlfm/x_low/',
            ),
        ]
        for voice_name, expected_base in cases:
            with self.subTest(voice=voice_name):
                with patch.dict(os.environ, {'QUIBAR_VOICE': f' {voice_name} '}, clear=True):
                    model, base = server.resolve_voice()
                    self.assertEqual(model, voice_name)
                    self.assertEqual(base, expected_base)

    def test_rejects_invalid_or_unsafe_voice_names(self):
        invalid = [
            '../es_ES-davefx-medium',
            'es_ES/davefx/medium',
            'es_ES-davefx',
            'es_ES-davefx-ultra',
            'ES_es-davefx-medium',
            'https://evil.example/model',
            'es_ES-dave.fx-medium',
        ]
        for bad in invalid:
            with self.subTest(voice=bad):
                with self.assertRaises(ValueError):
                    server.resolve_voice(bad)

    def test_health_reports_configured_voice(self):
        with patch.dict(os.environ, {'QUIBAR_VOICE': 'es_AR-daniela-high'}, clear=True):
            self.assertEqual(server.health(), {'ready': False, 'voice': 'es_AR-daniela-high'})


if __name__ == '__main__':
    unittest.main()
