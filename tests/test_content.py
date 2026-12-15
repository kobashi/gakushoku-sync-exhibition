"""Exercise the real request handlers with an isolated LAN kit and no sockets."""
import html
import io
import json
from pathlib import Path
import runpy
import shutil
import tempfile
import unittest
from unittest.mock import patch


class Request:
    def __init__(self, path, payload=None):
        self.path = path
        raw = json.dumps(payload).encode()
        self.headers = {'Content-Length': len(raw)}
        self.rfile, self.wfile = io.BytesIO(raw), io.BytesIO()
        self.response = {}

    def send_response(self, code):
        self.code = code

    def send_header(self, key, val):
        self.response[key] = val

    def end_headers(self):
        pass


class Selection(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.kit = Path(tmp.name) / 'kit'
        src = Path(__file__).resolve().parents[1] / 'lan-kit'
        self.kit.mkdir()
        for name in ('sync-server.py', 'index.html', 'aquarium.html'):
            shutil.copy(src/name, self.kit)
        shutil.copytree(src/'head', self.kit/'head')
        self.start()

    def start(self):
        self.server = runpy.run_path(str(self.kit/'sync-server.py'))
        self.server['_content_load']()

    def select(self, name, code=200):
        req = Request('/control', {'cmd': 'content.select', 'content': name})
        self.server['handle_post'](req)
        self.assertEqual(req.code, code)
        if code == 200:
            self.assertEqual(json.loads(req.wfile.getvalue())['content'], name)

    def check_pages(self, name):
        self.assertEqual(self.server['ctl_snapshot']()['content'], name)
        for panel in range(1, 7):
            req = Request('/?panel=%s&bezel=80' % panel)
            self.server['handle_get'](req)
            self.assertEqual(req.response['Cache-Control'], 'no-store')
            page = req.wfile.getvalue()
            if name == 'christmas':
                self.assertEqual(page, (self.kit/'index.html').read_bytes())
            else:
                raw = page.split(b'data-water="', 1)[1].split(b'"', 1)[0]
                self.assertEqual(json.loads(html.unescape(raw.decode())),
                                 self.server['ctl_snapshot']()['aquarium'])
                self.assertIn(('data-content="%s"' % name).encode(), page)

    def test_restart(self):
        self.check_pages('christmas')
        for name in ('aquarium', 'aquarium-camera', 'christmas'):
            self.select(name)
            self.check_pages(name)
            self.start()
            self.check_pages(name)

    def test_invalid_and_save_error(self):
        self.select('aquarium')
        for bad in ('../other', '', None, []):
            self.select(bad, 400)
        with patch('os.rename', side_effect=OSError('disk full')):
            self.select('christmas', 500)
        self.check_pages('aquarium')
        self.start()
        self.check_pages('aquarium')

    def test_damaged_or_incomplete(self):
        (self.kit/'content.json').write_text('{')
        self.start()
        self.check_pages('christmas')
        self.select('aquarium-camera')
        (self.kit/'head/facefinder').unlink()
        self.start()
        self.check_pages('christmas')
        self.select('aquarium-camera', 400)
        self.select('aquarium')

    def test_water_settings(self):
        command = self.server['ctl_command']
        with self.assertRaises(ValueError):
            command({'cmd': 'aquarium.wave'})
        self.select('aquarium')
        with patch('time.time', return_value=1234):
            state = command({'cmd':'aquarium.set', 'key':'speed', 'value':.6})
        water = state['aquarium']
        self.assertAlmostEqual(1234000*water['speed']+water['offset'], 1234000)
        for key, value in [('fish', False), ('scene','bad'), ('other',1), ([], 1)]:
            with self.assertRaises(ValueError):
                command({'cmd':'aquarium.set','key':key,'value':value})
        self.assertGreater(command({'cmd':'aquarium.wave'})['aquarium']['waveAt'], 0)
        self.select('christmas')
        self.start()
        self.select('aquarium-camera')
        settings = self.server['ctl_snapshot']()['aquarium']
        self.assertEqual(settings['speed'], .6)
        self.assertEqual(settings['waveAt'], 0)
        with patch('os.rename', side_effect=OSError('disk full')):
            with self.assertRaises(IOError):
                self.server['ctl_command']({'cmd':'aquarium.reset'})
        self.assertEqual(self.server['ctl_snapshot']()['aquarium']['speed'], .6)
        state = self.server['ctl_command']({'cmd':'aquarium.reset'})
        self.assertEqual(state['content'], 'aquarium-camera')
        self.assertEqual(state['aquarium']['speed'], 1)
