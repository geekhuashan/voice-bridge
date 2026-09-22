"""Standard-library tests: clipboard and model calls are always mocked."""
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import shutil
import subprocess
import threading
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

spec = importlib.util.spec_from_file_location("voice_bridge", Path(__file__).resolve().parents[1] / "server.py")
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)


class CoreTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node.js is needed only for frontend behavior tests')
    def test_shipped_frontend_behavior(self):
        with patch.object(server, 'POLISH_TIMEOUT', 30), patch.object(server, 'FALLBACK_ORIGIN', 'https://relay.example'):
            script = server.render_html().split('<script>')[1].split('</script>')[0]
        subprocess.run(['node', str(Path(__file__).with_name('frontend_behavior.cjs'))],
                       input=json.dumps(script), text=True, check=True, timeout=10)

    def test_env_reader(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / '.env'
            path.write_text("OTHER_SECRET=hidden\nexport DEEPSEEK_API_KEY='wanted'\n")
            self.assertEqual(server.load_env_value(path, 'DEEPSEEK_API_KEY'), 'wanted')
            self.assertEqual(server.load_env_value(path, 'MISSING'), '')

    def test_config_defaults_and_precedence(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {}, clear=True):
            token = Path(folder) / 'token'
            token.write_text('t' * 32)
            env = Path(folder) / '.env'
            env.write_text('DEEPSEEK_API_KEY=file-test-key\n')
            args = server.parse_args(['--token-file', str(token), '--polish-env-file', str(env)])
            self.assertEqual(args.bind, '127.0.0.1')
            server.configure(args)
            self.assertEqual(server.FALLBACK_ORIGIN, '')
            self.assertEqual(server.ALLOWED_CORS_ORIGINS, set())
            self.assertEqual(server.POLISH_API_KEY, 'file-test-key')
            os.environ['DEEPSEEK_API_KEY'] = 'direct-test-key'
            server.configure(args)
            self.assertEqual(server.POLISH_API_KEY, 'direct-test-key')
            os.environ['VOICE_POLISH_API_KEY'] = 'preferred-test-key'
            server.configure(args)
            self.assertEqual(server.POLISH_API_KEY, 'preferred-test-key')
            os.environ['VOICE_ALLOWED_ORIGINS'] = 'https://phone.example,http://localhost:9876'
            os.environ['VOICE_FALLBACK_ORIGIN'] = 'https://relay.example'
            os.environ['VOICE_POLISH_ENV_FILE'] = str(env)
            args = server.parse_args(['--token-file', str(token)])
            self.assertEqual(args.polish_env_file, str(env))
            server.configure(args)
            self.assertEqual(server.FALLBACK_ORIGIN, 'https://relay.example')
            self.assertEqual(server.ALLOWED_CORS_ORIGINS, {'https://phone.example', 'http://localhost:9876'})

    def test_invalid_config_and_short_token(self):
        with patch.dict(os.environ, {'VOICE_INJECTOR_TOKEN': 't' * 32, 'VOICE_POLISH_ENV_FILE': '/synthetic/missing-test-env'}, clear=True):
            for timeout in ('nan', 'inf', '0', '-1', '31', 'oops'):
                os.environ['VOICE_POLISH_TIMEOUT'] = timeout
                with self.subTest(timeout=timeout), self.assertRaises(RuntimeError):
                    server.configure(server.parse_args([]))
            os.environ['VOICE_INJECTOR_TOKEN'] = 'short'
            with self.assertRaises(RuntimeError):
                server.load_token('not-read')

    def test_origins_and_html_injection(self):
        for value in ('*', 'null', 'https://a.example/path', 'https://a.example/?x',
                      'https://user:pass@a.example', 'https://a.example;script-src',
                      'https://a.example\r\nX:1', 'javascript:alert(1)', 'https://a.example:99999',
                      'https://a.example/', 'https://a.example\\evil'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                server.validate_origin(value)
        self.assertEqual(server.validate_origin('http://[::1]:9876'), 'http://[::1]:9876')
        with patch.object(server, 'FALLBACK_ORIGIN', '</script><script>alert(1)</script>'):
            html = server.render_html()
            self.assertNotIn('</script><script>', html)
            self.assertIn('\\u003c/script', html)
        with patch.object(server, 'FALLBACK_ORIGIN', ''):
            html = server.render_html()
            self.assertIn('const FALLBACK_ORIGIN = "";', html)
            self.assertIn('if (FALLBACK_ORIGIN && !isFallbackPage)', html)
            self.assertIn("localStorage.getItem(POLISH_SEND_KEY) === 'true'", html)
            self.assertIn('const VERSION = "1.5.1";', html)

    def test_text_and_message_validation(self):
        for text in ('', 'a\nb', 'a\rb', 'a\tb', 'a\x00b', 'a\x7fb', 'a\u2028b', 'a\u2029b', 'x' * 2001, None):
            with self.subTest(text=repr(text)[:40]), self.assertRaises(ValueError):
                server.validate_text(text)
        self.assertEqual(server.validate_text('  hello  '), 'hello')
        for mid in ('short', 'a/bbbbbbb', None):
            with self.assertRaises(ValueError):
                server.validate_message_id(mid)
        self.assertEqual(server.validate_polish_level(None), 'standard')
        for level in ('custom', [], False):
            with self.assertRaises(ValueError):
                server.validate_polish_level(level)

    def test_polish_request_and_normalization(self):
        captured = {}
        def fake_open(request, timeout):
            captured.update(json.loads(request.data))
            return io.BytesIO(json.dumps({'choices': [{'finish_reason': 'stop', 'message': {'content': '文字\n改好了'}}]}).encode())
        result, changed = server.polish_text('原文', 'deep', api_key='test-key', opener=fake_open)
        self.assertEqual(result, '文字 改好了')
        self.assertTrue(changed)
        self.assertEqual(captured['thinking'], {'type': 'disabled'})
        self.assertEqual(captured['temperature'], 0.4)
        self.assertFalse(captured['stream'])
        self.assertIn('主动重组表达结构', captured['messages'][0]['content'])

    def test_polish_disabled_and_failed(self):
        with patch.object(server, 'polish_text', side_effect=RuntimeError('provider unavailable')) as polish:
            result, info = server.prepare_text_for_injection('原文', False)
            self.assertEqual(info['status'], 'disabled')
            polish.assert_not_called()
            result, info = server.prepare_text_for_injection('原文', True, 'deep')
            self.assertEqual(result, '原文')
            self.assertEqual(info['status'], 'fallback')
            self.assertEqual(info['level'], 'deep')

    def test_deduplication_expiry_and_capacity(self):
        deduper = server.Deduper(ttl_seconds=10, max_entries=2)
        with patch.object(server.time, 'monotonic', return_value=0):
            self.assertTrue(deduper.reserve('first'))
            self.assertFalse(deduper.reserve('first'))
        with patch.object(server.time, 'monotonic', return_value=11):
            self.assertTrue(deduper.reserve('first'))
            self.assertTrue(deduper.reserve('second'))
            self.assertTrue(deduper.reserve('third'))
            self.assertTrue(deduper.reserve('first'))
            deduper.forget('first')
            self.assertTrue(deduper.reserve('first'))


class HTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http = server.VoiceInjectorServer(('127.0.0.1', 0), server.VoiceInjectorHandler)
        cls.thread = threading.Thread(target=cls.http.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f'http://127.0.0.1:{cls.http.server_port}'

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()
        cls.thread.join()

    def setUp(self):
        server.AUTH_TOKEN = 't' * 32
        server.DEDUPER = server.Deduper()
        server.LIMITER = server.RequestLimiter()
        server.FALLBACK_ORIGIN = ''
        server.ALLOWED_CORS_ORIGINS = {'https://phone.example'}
        self.paste = patch.object(server, 'inject_text_to_mac').start()
        self.polish = patch.object(server, 'polish_text', return_value=('改写文字', True)).start()
        self.addCleanup(patch.stopall)

    def request(self, path='/inject', payload=None, token=None, headers=None, method='POST'):
        request_headers = {'X-Voice-Token': server.AUTH_TOKEN if token is None else token}
        request_headers.update(headers or {})
        body = json.dumps(payload if payload is not None else {'text': '原文', 'message_id': 'test-message-001'}).encode() if method == 'POST' else None
        req = urllib.request.Request(self.base + path, data=body, headers=request_headers, method=method)
        try:
            response = urllib.request.urlopen(req, timeout=3)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            return response.status, response.headers, response.read()

    def test_auth_and_json_errors_never_paste(self):
        self.assertEqual(self.request(token='wrong')[0], 401)
        for payload in ([], 42, {'text': 'a\nb', 'message_id': 'test-message-001'},
                        {'text': 'ok', 'message_id': 'test-message-001', 'polish': 'true'}):
            self.assertEqual(self.request(payload=payload)[0], 400)
        self.paste.assert_not_called()
        self.polish.assert_not_called()

    def test_injection_polish_and_deduplication(self):
        payload = {'text': '原文', 'message_id': 'test-message-001', 'polish': True, 'polish_level': 'deep'}
        code, _, body = self.request(payload=payload)
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)['polish']['status'], 'applied')
        self.polish.assert_called_once_with('原文', 'deep')
        self.paste.assert_called_once_with('改写文字')
        self.assertTrue(json.loads(self.request(payload=payload)[2])['duplicate'])
        self.paste.assert_called_once()
        self.polish.assert_called_once()

    def test_paste_failure_can_retry(self):
        self.paste.side_effect = OSError('mock unavailable')
        self.assertEqual(self.request()[0], 500)
        self.paste.side_effect = None
        self.assertEqual(self.request()[0], 200)
        self.assertEqual(self.paste.call_count, 2)
        self.polish.assert_not_called()

    def test_pending_failure_and_concurrent_busy(self):
        entered = threading.Event()
        release = threading.Event()
        original_result = []
        def fail_after_wait(text):
            entered.set()
            if not release.wait(3):
                raise AssertionError('test release timeout')
            raise OSError('mock failed')
        self.paste.side_effect = fail_after_wait
        worker = threading.Thread(target=lambda: original_result.append(self.request()))
        worker.start()
        try:
            self.assertTrue(entered.wait(2))
            code, _, body = self.request()
            self.assertEqual(code, 409)
            self.assertEqual(json.loads(body)['status'], 'pending')
            code, _, body = self.request(payload={'text': 'other', 'message_id': 'other-message-001'})
            self.assertEqual(code, 409)
            self.assertEqual(json.loads(body)['status'], 'busy')
            self.assertEqual(self.paste.call_count, 1)
        finally:
            release.set()
            worker.join(3)
        self.assertEqual(original_result[0][0], 500)
        self.paste.side_effect = None
        self.assertEqual(self.request()[0], 200)
        self.assertTrue(json.loads(self.request()[2])['duplicate'])
        self.assertEqual(self.paste.call_count, 2)

    def test_cors_and_csp(self):
        code, headers, _ = self.request(method='OPTIONS', headers={'Origin': 'https://phone.example'})
        self.assertEqual(code, 204)
        self.assertEqual(headers['Access-Control-Allow-Origin'], 'https://phone.example')
        self.assertEqual(self.request(method='OPTIONS', headers={'Origin': 'https://other.example'})[0], 403)
        code, headers, body = self.request(path='/', method='GET')
        self.assertEqual(code, 200)
        self.assertIn("connect-src 'self';", headers['Content-Security-Policy'])
        self.assertNotIn('https://', headers['Content-Security-Policy'])
        server.FALLBACK_ORIGIN = 'https://relay.example'
        _, headers, body = self.request(path='/', method='GET')
        self.assertIn("connect-src 'self' https://relay.example;", headers['Content-Security-Policy'])
        self.assertIn(b'const FALLBACK_ORIGIN = "https://relay.example";', body)

    def test_rate_limit_and_oversized_body(self):
        server.LIMITER = server.RequestLimiter(max_requests=1)
        self.assertEqual(self.request()[0], 200)
        self.assertEqual(self.request()[0], 429)
        server.LIMITER = server.RequestLimiter()
        self.assertEqual(self.request(payload={'text': 'x' * 17000})[0], 413)


if __name__ == '__main__':
    unittest.main()
