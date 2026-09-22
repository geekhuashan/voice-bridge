"""Installer checks use synthetic temporary homes and never launch services."""
import contextlib
import importlib.util
import io
from pathlib import Path
import plistlib
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('voice_bridge_installer', Path(__file__).resolve().parents[1] / 'scripts/install_macos.py')
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


class InstallerTests(unittest.TestCase):
    def test_build_plist_uses_supplied_paths_and_configuration(self):
        home = Path('/synthetic/home')
        install = home / '.config/voice-bridge'
        data = installer.build_plist(home, install, '/synthetic/python3', '127.0.0.1', 9999,
                                     'https://phone.example', 'https://relay.example')
        self.assertEqual(data['ProgramArguments'], ['/synthetic/python3', str(install / 'server.py')])
        self.assertEqual(data['EnvironmentVariables']['VOICE_INJECTOR_TOKEN_FILE'], str(install / 'token'))
        self.assertEqual(data['EnvironmentVariables']['VOICE_POLISH_ENV_FILE'], str(install / '.env'))
        self.assertEqual(data['EnvironmentVariables']['VOICE_INJECTOR_PORT'], '9999')
        self.assertEqual(data['EnvironmentVariables']['VOICE_FALLBACK_ORIGIN'], 'https://relay.example')
        self.assertEqual(data['StandardOutPath'], str(home / 'Library/Logs/voice-bridge.log'))
        self.assertEqual(plistlib.loads(plistlib.dumps(data)), data)

    def test_dry_run_does_not_write_home(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            output = io.StringIO()
            with patch.object(installer.Path, 'home', return_value=home), patch.object(installer.sys, 'argv', ['install', '--dry-run']), contextlib.redirect_stdout(output):
                self.assertEqual(installer.main(), 0)
            self.assertEqual(list(home.iterdir()), [])
            data = plistlib.loads(output.getvalue().encode())
            self.assertEqual(data['EnvironmentVariables']['VOICE_INJECTOR_BIND'], '127.0.0.1')

    def test_repeat_install_preserves_token_env_and_previous_code(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            with patch.object(installer.Path, 'home', return_value=home), patch.object(installer.sys, 'platform', 'darwin'), patch.object(installer.sys, 'argv', ['install']), patch('subprocess.run', side_effect=AssertionError('must not start services')), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(installer.main(), 0)
                target = home / '.config/voice-bridge'
                token = (target / 'token').read_bytes()
                self.assertGreaterEqual(len(token.strip()), 32)
                (target / '.env').write_text('DEEPSEEK_API_KEY=synthetic-test-value\n')
                (target / 'server.py').write_text('# previous test version\n')
                plist = home / 'Library/LaunchAgents' / (installer.LABEL + '.plist')
                original_plist = plistlib.loads(plist.read_bytes())
                original_plist['EnvironmentVariables'].update({
                    'VOICE_INJECTOR_BIND': '0.0.0.0', 'VOICE_INJECTOR_PORT': '9898',
                    'VOICE_ALLOWED_ORIGINS': 'https://phone.example',
                    'VOICE_FALLBACK_ORIGIN': 'https://relay.example'})
                plist.write_bytes(plistlib.dumps(original_plist))
                self.assertEqual(installer.main(), 0)
                updated = plistlib.loads(plist.read_bytes())['EnvironmentVariables']
                for key in ('VOICE_INJECTOR_BIND', 'VOICE_INJECTOR_PORT', 'VOICE_ALLOWED_ORIGINS', 'VOICE_FALLBACK_ORIGIN'):
                    self.assertEqual(updated[key], original_plist['EnvironmentVariables'][key])
                self.assertEqual((target / 'token').read_bytes(), token)
                self.assertEqual((target / '.env').read_text(), 'DEEPSEEK_API_KEY=synthetic-test-value\n')
                self.assertEqual((target / 'server.py.previous').read_text(), '# previous test version\n')
                self.assertEqual((target / 'token').stat().st_mode & 0o777, 0o600)
                plist = home / 'Library/LaunchAgents' / (installer.LABEL + '.plist')
                self.assertTrue(plist.exists())
                self.assertTrue((target / 'launchagent.previous.plist').exists())


if __name__ == '__main__':
    unittest.main()
