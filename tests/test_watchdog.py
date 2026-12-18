"""Fake clocks and Chrome actions, real server state and log handlers."""
import datetime
import json
from pathlib import Path
import plistlib
import runpy
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
from test_content import Request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'watchdog'))
import guard
import setup_guard
import menu
sys.path.pop(0)


class Watchdog(unittest.TestCase):
    def setUp(self):
        self.history = {}
        self.cfg = setup_guard.settings("2", "09:30", "20:30", "12345")
        self.time = 1700000000
        self.epoch = [self.time*1000, "christmas"]

    def step(self, seconds, age=None, blocked=None):
        t = self.time+seconds
        sample = (t*1000, self.epoch, (t-age)*1000 if age is not None else 0)
        return guard.decide(self.history, sample, t, blocked)[0]

    def stale(self):
        for i in range(0, 180, 30):
            self.assertEqual(self.step(i), "grace")
        self.assertEqual(self.step(180), "reload")

    def reserve(self, action, seconds):
        t = self.time+seconds
        guard.reserve(self.history, action, t*1000, t)

    def test_heartbeat_recovers_after_reload(self):
        self.stale()
        self.reserve("reload", 180)
        self.assertEqual(self.step(210), "grace")
        self.assertEqual(self.step(240, 9), "recovered")
        self.assertEqual(self.step(270, 8), "watching")

    def test_three_restart_attempts_persist_over_maintenance(self):
        for i in range(3):
            t = i*240
            for s in range(t, t+180, 30):
                self.assertEqual(self.step(s), "grace")
            self.assertEqual(self.step(t+180), "reload")
            self.reserve("reload", t+180)
            self.assertEqual(self.step(t+240), "restart")
            self.reserve("restart", t+240)
            self.history = json.loads(json.dumps(self.history))
        self.assertEqual(self.step(750, blocked="disabled"), "disabled")
        for s in range(780, 960, 30):
            self.assertEqual(self.step(s), "grace")
        self.assertEqual(self.step(960), "limited")
        for s in range(3700, 3910, 30):
            self.step(s)
        self.assertEqual(self.step(3910), "reload")

    def test_timing_switch_and_network(self):
        for s in range(0, 180, 30):
            self.step(s, s)
        self.assertEqual(self.step(180, 179), "watching")
        self.assertEqual(self.step(181, 180), "reload")
        self.reserve("reload", 181)
        self.epoch = [(self.time+182)*1000, "aquarium"]
        self.assertEqual(self.step(245), "grace")
        self.epoch = [(self.time+246)*1000, "aquarium"]
        for s in range(260, 440, 30):
            self.assertEqual(self.step(s), "grace")
        self.assertEqual(self.step(440), "reload")
        self.assertEqual(guard.decide(self.history, None, self.time+460, None)[0], "offline")
        self.assertEqual(self.step(490), "grace")
        self.assertEqual(self.step(800), "grace")

    def test_disabled_weekend_and_shutdown(self):
        with patch.object(guard, 'PAUSE', '/nonexistent-watchdog-test'):
            for day, h, m, expected in [(1,9,29,'outside'),(1,9,30,None),
                                       (1,20,28,'outside'),(1,20,30,'outside'),(6,12,0,'outside')]:
                self.assertEqual(guard.permitted(self.cfg, datetime.datetime(2024,1,day,h,m)), expected)
        with patch.object(guard, 'PAUSE', __file__):
            self.assertEqual(guard.permitted(self.cfg, datetime.datetime(2024,1,1,12)), 'disabled')

    def test_old_server_or_invalid_data_fails_closed(self):
        for data in [{}, dict(now=10,clients={},content="christmas"),
                     dict(now=10,clients={"2":{"heartbeatAt":12}},content="christmas",watchdogEpoch=1)]:
            with self.assertRaises((KeyError, ValueError)):
                guard.observation(data,2)

    def test_action_cancelled_before_chrome(self):
        self.stale()
        t = (self.time+181)*1000
        data = dict(now=t,clients={},content="christmas",watchdogEpoch=self.epoch[0])
        fresh = dict(data, clients={"2":dict(heartbeatAt=t)})
        with patch.object(guard, 'request', side_effect=[data,fresh,{}]), \
             patch.object(guard, 'invoke') as invoke, patch.object(guard,'log'), \
             patch.object(guard, 'write_json'), patch.object(guard,'permitted',return_value=None), \
             patch('time.sleep'), patch('time.time', return_value=t//1000):
            guard.tick(self.cfg, self.history)
            invoke.assert_not_called()

    def test_tick_restart_and_recovery_log(self):
        self.stale()
        actions, reports = [], []
        second = [180]
        def fake_request(config, report=None):
            if report:
                reports.append(report)
                return {}
            now = (self.time+second[0])*1000
            beat = now-5000 if second[0] == 285 else self.time*1000
            return dict(now=now, clients={"2":{"heartbeatAt":beat}},
                        content="christmas",watchdogEpoch=self.epoch[0])
        with tempfile.TemporaryDirectory() as d, patch.object(guard,"STATE",d+"/history"), \
             patch.object(guard,"LOG",d+"/events"), patch.object(guard,"request",fake_request), \
             patch.object(guard,"permitted",return_value=None), patch("time.sleep"), \
             patch.object(guard,"invoke",side_effect=lambda a,c:actions.append(a) or a=="restart"):
            for second[0] in (180, 210, 250, 285):
                with patch("time.time",return_value=self.time+second[0]):
                    guard.tick(self.cfg,self.history)
                    self.history = guard.read_json(guard.STATE)
            self.assertEqual(actions,["reload","restart"])
            self.assertEqual([r['event'] for r in reports],["reload-failed","grace","restart","recovered"])
            self.assertEqual(reports[-1]["staleSeconds"],280)
            self.assertIn("request=restart",Path(guard.LOG).read_text())

    def test_check_before_install_diagnoses_server_without_action(self):
        with tempfile.TemporaryDirectory() as d, patch.object(setup_guard, 'DEST', d+'/missing'), \
             patch.object(guard,'request') as request, patch('subprocess.check_call') as call:
            request.return_value = dict(now=100,content='christmas',clients={})
            with self.assertRaisesRegex(ValueError, 'watchdogEpoch'):
                setup_guard.main(['check','2'])
            request.return_value['watchdogEpoch'] = 1
            with self.assertRaisesRegex(ValueError, 'install'):
                setup_guard.main(['check'])
            self.assertFalse(Path(setup_guard.DEST).exists())
            call.assert_not_called()

    def test_check_panel_one_requires_local_boot_page(self):
        with tempfile.TemporaryDirectory() as d, patch.object(setup_guard,'HOME',d), \
             patch.object(setup_guard,'DEST',d+'/missing'):
            with self.assertRaisesRegex(ValueError,'boot.html'):
                setup_guard.main(['check','1'])

    def test_install_is_separate_from_server(self):
        with tempfile.TemporaryDirectory() as d, patch.object(setup_guard, 'DEST',d+'/app'), \
             patch.object(setup_guard,'PLIST',d+'/agent.plist'),patch.object(guard,'LOG',d+'/guard.log'), \
             patch.object(guard,'request',return_value=dict(now=100,watchdogEpoch=1,
                          content='aquarium', clients={})), patch('subprocess.check_call') as cmd:
            setup_guard.install(self.cfg)
            plist = plistlib.loads(Path(setup_guard.PLIST).read_bytes())
            self.assertEqual(plist['StartInterval'],30)
            self.assertEqual(plist['ProgramArguments'][-1],'tick')
            self.assertNotEqual(plist['Label'],'com.kobashi.syncexhibition')
            self.assertIn(self.cfg['url'],Path(d+'/app/kiosk.zsh').read_text())
            cmd.assert_called_once_with(['/bin/launchctl','load',setup_guard.PLIST])
            with patch('subprocess.call', return_value=0):
                setup_guard.main(['check'])
                with self.assertRaisesRegex(ValueError, '登録済みの台番号'):
                    setup_guard.main(['check', '1'])
                Path(d+'/app/guard.py').unlink()
                with self.assertRaisesRegex(ValueError, 'install'):
                    setup_guard.main(['check','2'])
            setup_guard.main(['pause'])
            self.assertTrue(Path(d+'/app/disabled').exists())
            setup_guard.main(['resume'])
            self.assertFalse(Path(d+'/app/disabled').exists())

    def test_deployment_and_kiosk_targets(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(setup_guard, 'HOME', tmp):
            kit = Path(tmp)/'sync-exhibition'
            kit.mkdir()
            shutil.copy(ROOT/'lan-kit/boot.html', kit)
            for p in range(1,7):
                c = setup_guard.settings(str(p),'11:30','20:30','12345')
                script = setup_guard.kiosk(c)
                self.assertNotIn(b'launchctl',script)
                self.assertNotIn(b'sync-server.py',script)
                if p == 1:
                    self.assertIn(b'boot.html',script)
                else:
                    self.assertIn(c['url'].encode(),script)
                self.assertIn(('panel=%d&bezel=80'%p),c['url'])
            self.assertEqual(setup_guard.agent()['StartInterval'],30)
            for args in [('0','11:00','20:30','7'), ('2','11:00','09:00','7'),
                         ('3','11:00','20:30','8'), ('2','25:00','20:30','1')]:
                with self.assertRaises(ValueError):
                    setup_guard.settings(*args)


class WatchdogMenu(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.plist = self.root/'watchdog.plist'
        for obj, key, value in [(setup_guard,'PLIST',str(self.plist)),
                                (setup_guard,'DEST',str(self.root/'app')),
                                (guard,'LOG',str(self.root/'watchdog.log'))]:
            p = patch.object(obj,key,value)
            p.start()
            self.addCleanup(p.stop)

    def test_presets_and_custom_input(self):
        for panel in range(1,7):
            with patch.object(menu,'dialog',side_effect=[str(panel),'1']):
                config = menu.choose_config(setup_guard,None)
                self.assertEqual(config['panel'],panel)
                self.assertEqual(config['start'],685 if panel==1 else 690)
                self.assertEqual(config['days'],[1,2,3,4,5])
        with patch.object(menu,'dialog',side_effect=['2','3','bad','ok','10:00 21:00 67']):
            config = menu.choose_config(setup_guard,None)
            self.assertEqual(config['days'],[6,7])
            self.assertEqual(config['end'],1260)

    def test_permission_through_agent(self):
        self.plist.touch()
        app = self.root/'app'
        app.mkdir()
        shutil.copy(ROOT/'watchdog/guard.py', app)
        (app/'disabled').touch()
        (app/'settings.json').write_text('{}')
        (app/'permission-result.json').write_text('{"token":"old","result":"allowed"}')
        def launch(args, **kw):
            if args[1]=='start':
                self.assertEqual(args[2],setup_guard.LABEL)
                guard.main()
            return 0
        with patch.object(guard,'ROOT',str(app)), patch.object(guard,'CONFIG',str(app/'settings.json')), \
             patch.object(sys,'argv',['guard.py','tick']), patch('subprocess.call',side_effect=launch), \
             patch.object(guard,'tick') as tick, patch.object(guard,'probe_chrome') as probe:
            for result in ['denied','closed','failed','timeout','allowed']:
                probe.return_value=result
                with patch.object(menu,'dialog',side_effect=['5','yes','ok']) as dlg:
                    setup_guard.main(['menu'])
                    self.assertEqual(dlg.call_args.args[1],setup_guard.PERMISSION_HELP[result])
            tick.assert_not_called()
            self.assertTrue((app/'disabled').exists())
            self.assertFalse((app/'permission-request.json').exists())
            self.assertEqual(probe.call_count,5)

    def test_expired_request_and_old_install(self):
        self.plist.touch()
        app = self.root/'app'
        app.mkdir()
        (app/'guard.py').write_text('# old')
        self.assertEqual(setup_guard.permission(),'update')
        (app/'permission-request.json').write_text('{"at":0,"token":"expired"}')
        with patch.object(guard,'ROOT',str(app)), patch.object(guard,'probe_chrome') as probe:
            self.assertFalse(guard.permission_tick())
            probe.assert_not_called()

    def test_probe_is_read_only_and_bounded(self):
        with patch('subprocess.Popen') as launch, patch('time.sleep'):
            proc=launch.return_value
            proc.returncode=0
            proc.poll.return_value=0
            proc.communicate.return_value=(b'allowed\n',None)
            self.assertEqual(guard.probe_chrome(),'allowed')
            cmd=launch.call_args.args[0]
            self.assertEqual(cmd[:2],['/usr/bin/osascript','-e'])
            self.assertIn('count windows',cmd[2])
            for word in ['reload','activate','quit','open ','URL of']:
                self.assertNotIn(word,cmd[2])
            proc.poll.return_value=None
            self.assertEqual(guard.probe_chrome(),'timeout')
            proc.kill.assert_called_once()

    @patch.object(setup_guard,'permission',return_value='allowed')
    def test_menu_install_pause_resume_remove(self, permission):
        def choose(*answers):
            with patch.object(menu,'dialog',side_effect=answers):
                setup_guard.main(['menu'])
        server = dict(now=1000,watchdogEpoch=1,content='christmas',clients={})
        with patch.object(guard,'request',return_value=server) as req, \
             patch('subprocess.call',return_value=0), patch('subprocess.check_call') as cmd:
            choose('1','2','2','yes','ok')
            permission.assert_called_once()
            self.assertTrue(self.plist.exists())
            settings = self.root/'app'/'settings.json'
            original=settings.read_bytes()
            choose('2','ok')
            choose('3','yes','ok')
            self.assertTrue((self.root/'app'/'disabled').exists())
            choose('3','yes','ok')
            self.assertFalse((self.root/'app'/'disabled').exists())
            choose('4','yes','ok')
            self.assertFalse(self.plist.exists())
            self.assertEqual(req.call_args.args[1]['event'],'uninstalled')
            self.assertEqual(cmd.call_args.args[0],['/bin/launchctl','unload',str(self.plist)])
            req.reset_mock()
            setup_guard.main(['uninstall'])
            req.assert_not_called()
            choose('1','1','1','yes','ok')
            self.assertEqual(settings.read_bytes(),original)
            req.side_effect=OSError('offline')
            choose('4','yes','ok')
            self.assertFalse(self.plist.exists())

    def test_cancel_does_nothing(self):
        with patch.object(menu,'dialog',side_effect=['1','2','1',menu.Cancelled()]), \
             patch.object(setup_guard,'install') as install:
            setup_guard.main(['menu'])
            install.assert_not_called()


class ServerReports(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.kit = Path(tmp.name)/'kit'
        self.kit.mkdir()
        for file in ('sync-server.py','aquarium.html','index.html'):
            shutil.copy(ROOT/'lan-kit'/file,self.kit)
        self.s = runpy.run_path(str(self.kit/'sync-server.py'))

    def post(self, status=200, **values):
        r = Request('/clientlog',dict(panel=2,**values))
        self.s['handle_post'](r)
        self.assertEqual(r.code,status)

    def test_external_events_never_mask_browser_failure(self):
        with patch('time.time',return_value=1000):
            self.post(type='heartbeat',mode='exhibit-B-scene3')
        with patch('time.time',return_value=1010):
            self.post(type='error',message='unrelated')
        with patch('time.time',return_value=1200):
            self.post(type='external-watchdog',event='restart',staleSeconds=200,restarts=1)
            self.post(type='external-watchdog',event='watching',staleSeconds=0,restarts=1)
            self.post(400,type='external-watchdog',event='invalid',staleSeconds=0,restarts=0)
        d = self.s['ctl_snapshot']()
        self.assertEqual(d['clients']['2']['at'],1010000)
        self.assertEqual(guard.observation(d,2)[2],1000000)
        self.assertEqual(d['watchdogs']['2']['lastEvent']['event'],'restart')
        self.assertEqual(d['clientLogs'][0]['type'],'external-watchdog')
        self.assertEqual(len((self.kit/'client.log').read_text().splitlines()),2)

    def test_removal_does_not_update_heartbeat(self):
        self.post(type='external-watchdog',event='uninstalled',staleSeconds=0,restarts=0)
        snapshot=self.s['ctl_snapshot']()
        self.assertNotIn('2',snapshot['clients'])
        self.assertEqual(snapshot['watchdogs']['2']['event'],'uninstalled')

    def test_switch_epoch(self):
        with patch('time.time',return_value=2000):
            self.s['_select_content']('aquarium')
        with patch('time.time',return_value=2010):
            self.s['_select_content']('aquarium')
            self.assertEqual(self.s['ctl_snapshot']()['watchdogEpoch'],2000000)
            self.s['_select_content']('christmas')
            self.assertEqual(self.s['ctl_snapshot']()['watchdogEpoch'],2010000)
