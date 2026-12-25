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
        for name in ('sync-server.py', 'index.html', 'aquarium.html', 'control.html',
                     'selector.html', 'aquarium-control.html'):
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

    def test_sound(self):
        cmd = self.server['ctl_command']
        def sound(n, status='ready', code=200):
            req = Request('/aquarium-sound', dict(panel=n,status=status,hit=True))
            self.server['handle_post'](req)
            self.assertEqual(req.code,code)
            return json.loads(req.wfile.getvalue())
        self.select('aquarium')
        self.assertFalse(sound(1)['active'])
        sound(0,code=400)
        sound(1,'unknown',400)
        cmd(dict(cmd='aquarium.set',key='sound',value='normal'))
        with patch('time.time',return_value=100):
            self.assertEqual(sound(1,'blocked')['alarmAt'],0)
            for n in range(1,7):
                self.assertEqual(sound(n)['alarmAt'],100320)
            self.assertEqual(len(self.server['ctl_snapshot']()['aquarium']['mics']),6)
        with patch('time.time',return_value=109):
            self.assertEqual(sound(3)['runs'],0)
        with patch('time.time',return_value=110):
            self.assertEqual(sound(3)['runs'],1)
        self.select('christmas')
        self.assertFalse(sound(1)['active'])
        self.start()
        self.select('aquarium')
        water=self.server['ctl_snapshot']()['aquarium']
        self.assertEqual((water['sound'],water['alarmAt']),('normal',0))
        cmd=self.server['ctl_command']
        cmd(dict(cmd='aquarium.reset'))
        self.assertGreater(cmd(dict(cmd='aquarium.alarm'))['aquarium']['alarmAt'],0)
        self.assertFalse(sound(2)['active'])

    def test_window_and_shoal(self):
        self.select('aquarium-camera')
        def put(k,v):
            return self.server['ctl_command'](dict(cmd='aquarium.set',key=k,value=v))['aquarium']
        for key,value in [('tiltAll',10),('tilt5',-4.5),('surface',140),('eyeOffset',-155),('bottom',160),
                          ('tank',3800),('tropical',50),('fish',50)]:
            put(key,value)
        for key,value in [('tiltAll',26),('tilt1',True),('surface',134),('eyeOffset',-601),('tropical',51),('tank',0)]:
            with self.assertRaises(ValueError):
                put(key,value)
        self.start()
        w=self.server['ctl_snapshot']()['aquarium']
        self.assertEqual([w[k] for k in ('fish','tropical','tilt2','tilt5','pitch5','surface','bottom','tank')],
                         [50,50,10,-4.5,0,140,160,3800])
        self.assertEqual(w['eyeOffset'], -155)
        path = self.kit/'content.json'
        old = json.loads(path.read_text())
        old['aquarium']['surface'] = 134
        path.write_text(json.dumps(old))
        self.start()
        self.assertEqual(self.server['ctl_snapshot']()['aquarium']['surface'], 140)
        v=self.server['Viewpoint']()
        for t in range(10000,20000,100):
            s=v.update(t,4,[3.5,0,.1])
        self.assertEqual(len(s['waypoints']),12)
        self.assertGreater(s['waypoints'][3],.95)
        self.assertEqual(sum(s['waypoints'][:6]),s['waypoints'][3])
        for t in range(20000,28000,100):
            v.update(t,4,[3.5,0,.1])
            s=v.update(t,5,[3.5,0,.1])
        self.assertGreater(min(s['waypoints'][3:5]),.95)
        for t in range(28000,40000,100):
            s=v.update(t,5,[3.5,0,.1])
        self.assertLess(s['waypoints'][3],.02)
        self.assertGreater(s['waypoints'][4],.95)
        put('lure',0)
        for t in range(40000,52000,100):
            s=v.update(t,5,[3.5,0,.1])
        self.assertLess(max(s['waypoints'][:6]),.02)

    def test_school_size(self):
        self.select('aquarium')
        def set_count(n):
            return self.server['ctl_command'](dict(cmd='aquarium.set',key='fish',value=n))['aquarium']['fish']
        for n in (0,2,5,10,15,25,35,50):
            self.assertEqual(set_count(n),n)
        for n in (-1,16,51,True,'15'):
            with self.assertRaises(ValueError):
                set_count(n)
        self.start()
        self.assertEqual(self.server['ctl_snapshot']()['aquarium']['fish'],50)
        self.assertEqual(self.server['ctl_command'](dict(cmd='aquarium.reset'))['aquarium']['fish'],5)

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

    def test_remote_pages(self):
        for route, marker in [('', 'id="choices"'), ('/aquarium', 'id="waterControls"'),
                              ('/christmas', 'id="christmasControls"')]:
            req = Request('/control'+route+'?test=1')
            self.server['handle_get'](req)
            self.assertEqual(req.code, 200)
            self.assertEqual(req.response['Cache-Control'], 'no-store')
            self.assertIn(marker.encode(), req.wfile.getvalue())
            self.assertEqual(self.server['ctl_snapshot']()['content'], 'christmas')

    def test_camera_independent_of_selector(self):
        def send(**data):
            return self.server['ctl_command'](data)['content']
        with self.assertRaises(ValueError):
            send(cmd='aquarium.camera', enabled=True)
        with self.assertRaises(ValueError):
            send(cmd='exhibition.select', content='aquarium-camera')
        self.assertEqual(send(cmd='exhibition.select', content='aquarium'), 'aquarium')
        self.assertEqual(send(cmd='aquarium.camera', enabled=True), 'aquarium-camera')
        self.assertEqual(send(cmd='exhibition.select', content='christmas'), 'christmas')
        self.start()
        self.assertEqual(send(cmd='exhibition.select', content='aquarium'), 'aquarium-camera')
        self.assertEqual(send(cmd='aquarium.camera', enabled=False), 'aquarium')
        self.start()
        self.assertFalse(self.server['ctl_snapshot']()['camera'])

    def test_legacy_camera_and_diagnostics(self):
        (self.kit/'content.json').write_text('{"content":"aquarium-camera","aquarium":{"fish":2}}')
        self.start()
        self.assertTrue(self.server['ctl_snapshot']()['camera'])
        self.assertEqual(self.server['ctl_snapshot']()['aquarium']['fish'], 2)
        self.server['client_log_store'](dict(type='heartbeat', panel=2,
            clapOnlyCount=3, thumpCount=7, clapCount=10))
        info = self.server['ctl_snapshot']()['clients']['2']
        self.assertEqual((info['clapOnlyCount'], info['thumpCount']), (3,7))

    def test_display_calibration_persists(self):
        self.select('aquarium')
        change = self.server['ctl_command']
        for key, value in [('bezel', 110), ('height6', 810)]:
            change(dict(cmd='aquarium.set', key=key, value=value))
        for key, value in [('bezel', 161), ('bezel', True), ('height6', 720)]:
            with self.assertRaises(ValueError):
                change(dict(cmd='aquarium.set', key=key, value=value))
        self.start()
        water = self.server['ctl_snapshot']()['aquarium']
        self.assertEqual((water['bezel'], water['height6']), (110, 810))

    def test_live_debug_expiry_and_camera_stop(self):
        self.select('aquarium-camera')
        debug = self.server['aquarium_debug']
        with patch('time.time', return_value=1000):
            self.assertFalse(self.server['ctl_snapshot']()['aquariumDebug'])
            self.assertIsNone(debug()['owner'])
            self.assertTrue(self.server['ctl_snapshot']()['aquariumDebug'])
            for p in range(1, 7):
                req = Request('/aquarium-view', dict(panel=p, face=[.1, -.1, .2] if p==6 else None))
                self.server['handle_post'](req)
                self.assertEqual(req.code, 200)
            info = debug()
            self.assertEqual(info['owner'], 6)
            self.assertEqual(info['faces']['6'], [5.6, -.1, .2])
            self.assertEqual(info['eye'][:3], [5.6, -.1, .2])
        with patch('time.time', return_value=1005):
            self.assertFalse(self.server['ctl_snapshot']()['aquariumDebug'])
            self.assertFalse(debug()['faces'])
            self.assertIsNone(debug()['owner'])
            self.server['handle_post'](Request('/aquarium-view', dict(panel=3, face=[0, 0, .3])))
            self.assertEqual(debug()['owner'], 3)
            self.select('aquarium')
            self.assertIsNone(debug()['owner'])
            self.assertFalse(debug()['faces'])
            self.select('aquarium-camera')
            self.assertIsNone(debug()['owner'])

    def test_debug_metrics_are_ephemeral(self):
        self.select('aquarium')
        debug = self.server['aquarium_debug']
        metrics = dict(panel=6, fps=18.5, worst=124, width=1920, height=1080,
                       renderer=0, camera='off', detect=0, link=0, bezel=105, rtt=8)
        def post(m):
            req = Request('/aquarium-debug', m)
            self.server['handle_post'](req)
            return req.code
        with patch('time.time', return_value=1000):
            self.assertEqual(post(metrics), 200)
            self.assertFalse(debug()['stats'])
            for bad in [dict(image='no'), dict(panel=7), dict(fps=float('nan')), dict(camera='unknown')]:
                self.assertEqual(post(dict(metrics, **bad)), 400)
            self.assertEqual(post(metrics), 200)
            self.assertEqual(debug()['stats']['6'], metrics)
            self.assertNotIn('fps', (self.kit/'content.json').read_text())
        with patch('time.time', return_value=1005):
            self.assertFalse(debug()['stats'])

    def test_face_engine_and_recent_detections(self):
        self.select('aquarium-camera')
        self.assertEqual(self.server['ctl_snapshot']()['aquarium']['detector'], 'yunet')
        command = self.server['ctl_command']
        with self.assertRaises(ValueError):
            command(dict(cmd='aquarium.set', key='detector', value='invalid'))
        command(dict(cmd='aquarium.set', key='detector', value='pico'))
        self.start()
        self.assertEqual(self.server['ctl_snapshot']()['aquarium']['detector'], 'pico')
        debug = self.server['aquarium_debug']
        debug()
        for hits, checks, code in [(19, 20, 200), (25, 20, 400), (-1, 0, 400)]:
            req = Request('/aquarium-debug', dict(panel=1, fps=30, worst=50,
                width=1920, height=1080, renderer=640, camera='yunet', detect=25,
                link=1, bezel=105, rtt=4, hits=hits, checks=checks))
            self.server['handle_post'](req)
            self.assertEqual(req.code, code)
        self.assertEqual(debug()['stats']['1']['hits'], 19)

    def test_camera_mount_angles(self):
        self.select('aquarium-camera')
        keys = ['pitch%d' % i for i in range(1, 7)]
        def angles():
            water = self.server['ctl_snapshot']()['aquarium']
            return [water[k] for k in keys]
        def put(key, value):
            self.server['ctl_command'](dict(cmd='aquarium.set', key=key, value=value))
        self.assertEqual(angles(), [0]*6)
        put('pitchAll', 10)
        put('pitch6', -2)
        for key, value in [('pitch7', 5), ('pitch3', True), ('pitchAll', 31), ('pitch2', -31)]:
            with self.assertRaises(ValueError):
                put(key, value)
        self.start()
        self.assertEqual(angles(), [10]*5+[-2])
        put('pitchAll', 0)
        self.assertEqual(angles(), [0]*6)

    def test_debug_box_separate_from_world_position(self):
        self.select('aquarium-camera')
        debug = self.server['aquarium_debug']
        with patch('time.time', return_value=1000):
            debug()
            for box, status in [([.5, .1, .08, .12], 200), ([1, -1, 0, 0], 400), ([.5], 400)]:
                req = Request('/aquarium-view', dict(panel=4, face=[0, -.7, .08], box=box))
                self.server['handle_post'](req)
                self.assertEqual(req.code, status)
            self.assertEqual(debug()['boxes']['4'], [.5, .1, .08, .12])
            self.assertEqual(debug()['faces']['4'], [3.5, -.7, .08])
        with patch('time.time', return_value=1001):
            self.assertFalse(debug()['boxes'])

    def test_multiview_geometry_and_lost_panel(self):
        self.select('aquarium-camera')
        command = self.server['ctl_command']
        for k, v in [('spacing', 530), ('lens3', [62.5, 5, 30]), ('pitch3', 9)]:
            command(dict(cmd='aquarium.set', key=k, value=v))
        self.start()
        settings = self.server['ctl_snapshot']()['aquarium']
        self.assertEqual(settings['lens3'], [62.5, 5, 30])
        cams = self.server['MultiView'](settings).cams
        point = [.12, .23, 2.1]
        def send(i, stamp=None):
            data = dict(panel=i, face=None)
            if stamp:
                u, v, width = cams[i].project(point)
                data.update(face=[0, 0, width], aspect=1.77778, stamp=stamp,
                            box=[u, .5+v*1.77778, width, width*2])
            req = Request('/aquarium-view', data)
            self.server['handle_post'](req)
            self.assertEqual(req.code, 200)
            return json.loads(req.wfile.getvalue())
        with patch('time.time', return_value=1000):
            self.assertIsNone(send(3, 999950)['hint'])
            send(4, 999950)
            send(5, 999950)
            info = self.server['aquarium_debug']()['multi']
            self.assertEqual(info['members'], [3, 4, 5])
            for a, b in zip(info['point'], point):
                self.assertAlmostEqual(a, b)
            for a, b in zip(send(2)['hint'], cams[2].project(point)):
                self.assertAlmostEqual(a, b)
        with patch('time.time', return_value=1000.6):
            self.assertIsNone(send(2)['hint'])
        self.server['ctl_command'](dict(cmd='aquarium.set', key='fusion', value='single'))
        with patch('time.time', return_value=1001):
            send(3, 1001000)
            self.assertIsNone(send(4, 1001000)['hint'])

    def test_multiview_outliers_time_and_prediction(self):
        model = self.server['MultiView'](self.server['_water_defaults']())
        def add(i, t, x, y=0, age=0):
            u, v, width = model.cams[i].project([x, y, 2.])
            model.observe(t, i, t-age, [u, .5+v, width, .15], 1.)
        add(3, 1000, 0, age=200)
        add(4, 1000, 0)
        self.assertIsNone(model.hint(1000, 2))
        add(2, 1000, 0, .6)
        self.assertIsNone(model.hint(1000, 2))
        for n in range(10):
            t = 1200+n*125
            for i in (3, 4, 5):
                add(i, t, n*.04)
        self.assertEqual(model.members, [3, 4, 5])
        self.assertGreater(model.predict(t+160)[0], model.predict(t)[0])
        self.assertAlmostEqual(model.predict(t)[2], 2., delta=.15)
        self.assertIsNone(model.target(t+350, 3, {}))
        self.assertIsNone(model.hint(t+501, 5))

    def test_six_views_and_fallback(self):
        model = self.server['MultiView'](self.server['_water_defaults']())
        for i in range(1, 7):
            u, v, width = model.cams[i].project([0., .15, 3.])
            model.observe(1000, i, 990, [u, .5+v, width, .08], 1.)
        self.assertEqual(model.members, list(range(1, 7)))
        eye = model.target(1000, 3, {})
        self.assertAlmostEqual(eye[0], 3.)
        self.assertAlmostEqual(eye[1], -.15/.528)
        self.assertAlmostEqual(eye[2], .138564/3.)
        model.observe(1900, 1, None, None, None)
        self.assertIsNone(model.target(1900, 3, {}))
        self.assertFalse(model.trail)

    def test_room_calibration_selection_undo_timeout(self):
        cmd=self.server['ctl_command']
        def room(action,**kw):
            return cmd(dict(cmd='aquarium.room',action=action,**kw))
        with self.assertRaises(ValueError):
            room('start',panel=0)
        self.select('aquarium-camera')
        with patch('time.time',return_value=1000):
            sid=room('start',panel=0)['calibration']['id']
            with self.assertRaises(ValueError):
                room('apply',id=sid)
            with self.assertRaises(ValueError):
                cmd(dict(cmd='aquarium.calibrate',action='start',panel=3,distance=1000))
        def send(p,row):
            req=Request('/aquarium-view',dict(panel=p,face=None,session=sid,room=row))
            self.server['handle_view'](req)
            return req.code
        for n in range(30):
            with patch('time.time',return_value=1000+.5*n):
                for i in [1,2,3,4,5]:
                    a=8 if i==4 else (-4 if i==5 and n%2 else -2.3)
                    self.assertEqual(send(i,[True,a,.4,12]),200)
                self.assertEqual(send(6,[True,0,0,2]),400)
        with patch('time.time',return_value=1016):
            r=self.server['ctl_snapshot']()['calibration']['results']
            self.assertTrue(r['4']['outlier'])
            self.assertFalse(r['5']['ready'])
            self.assertFalse(r['6']['ready'])
            with self.assertRaises(ValueError):
                room('apply',id=sid+1)
            w=room('apply',id=sid)['aquarium']
            self.assertEqual([w['pitch%d'%i] for i in range(1,7)],[-2.3]*3+[0]*3)
            self.assertEqual(w['roll1'],.4)
            self.assertEqual(w['tilt1'],0)
            self.assertEqual(w['lens1'],[60,0,0])
            self.assertEqual(room('undo',id=sid)['aquarium']['pitch1'],0)
            self.assertIsNone(room('stop',id=sid)['calibration'])
            sid=room('start',panel=2)['calibration']['id']
            self.assertEqual(send(1,[True,-1,2,10]),200)
            self.assertEqual(list(self.server['CAL']['room']),[2])
        with patch('time.time',return_value=1317):
            self.assertIsNone(self.server['ctl_snapshot']()['calibration'])
            with self.assertRaises(ValueError):
                room('apply',id=sid)

    def test_roll_ray_project_roundtrip(self):
        w=self.server['_water_defaults']()
        w.update(roll2=-4.3,pitch2=8.1,lens2=[60,3,19])
        cam=self.server['Optics'](w,2)
        for xyz in [(0,.45,3.),(-.9,-.5,2.)]:
            u,v,s=cam.project(xyz)
            x,y,_=cam.ray([u,.5+v*16/9,s,.12],16/9)
            self.assertAlmostEqual(x*xyz[2]+cam.x,xyz[0])
            self.assertAlmostEqual(y*xyz[2]+cam.y,xyz[1])

    def test_independent_axis_calibration(self):
        import math
        self.select('aquarium-camera')
        cmd=self.server['ctl_command']
        for key,value in [('tiltAll',8),('lens2',[60,2,4]),('eyeOffset',-80)]:
            cmd(dict(cmd='aquarium.set',key=key,value=value))
        for pitch in (-3.4,0,7.9):
            with patch('time.time',return_value=1000):
                session=cmd(dict(cmd='aquarium.calibrate',action='start',panel=2,distance=1000))['calibration']
            f=.5/math.tan(math.radians(30))
            b=math.radians(pitch)
            box=[0,-f*math.tan(b),.18*f/math.cos(b),.18*f/math.cos(b)**2]
            self.server['CAL']['samples']=[(1000000+i*125,box) for i in range(9)]
            with patch('time.time',return_value=1001):
                state=self.server['calibration_state'](1001000)
                self.assertEqual(state['axisPitch'],pitch)
                self.assertEqual(state['fit'][2],pitch)
                result=cmd(dict(cmd='aquarium.calibrate',action='apply',part='axis',id=session['id']))['aquarium']
            self.assertEqual(result['pitch2'],pitch)
            self.assertEqual(result['pitch3'],0)
            self.assertEqual(result['lens2'],[60,2,4])
            self.assertEqual((result['tilt2'],result['eyeOffset']),(8,-80))
        self.start()
        self.assertEqual(self.server['ctl_snapshot']()['aquarium']['pitch2'],7.9)

    def test_distance_assist(self):
        self.select('aquarium-camera')
        cmd=self.server['ctl_command']
        cmd(dict(cmd='aquarium.set',key='fusion',value='assist'))
        v=self.server['Viewpoint']()
        v.owner=2
        target=[2.,.3,.138564/3]
        m=v.multi
        m.members=[1,2,5]
        m.error=.02
        m.measurement=[1.,.9,3.3]
        for i in range(12):
            at=1000+i*125
            v.samples[2]=(i,at)
            m.at=at
            p=v.assisted(target,at)
            self.assertEqual(p,v.assisted(target,at))
            self.assertAlmostEqual((p[0]-1.5)*p[2],.5*target[2])
            self.assertAlmostEqual(p[1]*p[2],.3*target[2])
        self.assertGreater(v.range_scale,1.02)
        self.assertLess(v.range_scale,1.05)
        m.members=[2,3]
        for i in range(12,55):
            at=1000+i*125
            v.samples[2]=(i,at)
            m.at=at
            v.assisted(target,at)
        self.assertAlmostEqual(v.range_scale,1.,delta=.002)
        v.owner=3
        v.samples[3]=(56,8000)
        self.assertEqual(v.assisted(target,8000),target)

    def test_marker_session(self):
        command=self.server['ctl_command']
        def change(action,**kw):
            return command(dict(cmd='aquarium.calibrate',action=action,**kw))['calibration']
        with self.assertRaises(ValueError):
            change('start',panel=3,distance=1500)
        self.select('aquarium-camera')
        for i,d in [(0,1500),(7,1500),(3,0),(1,True)]:
            with self.assertRaises(ValueError):
                change('start',panel=i,distance=d)
        with patch('time.time',return_value=1000):
            session=change('start',panel=3,distance=1500)['id']
        def observe(i,person,marker):
            with patch('time.time',return_value=1000+i*.125):
                req=Request('/aquarium-view',dict(panel=person,face=None,session=session,marker=marker))
                self.server['handle_post'](req)
                self.assertEqual(req.code,200)
                return json.loads(req.wfile.getvalue())['calibration']
        marker=[0,0,.12,.12]
        self.assertNotIn('point',observe(0,4,marker))
        for i in range(1,9):
            state=observe(i,3,marker)
        self.assertEqual(state['fit'],[53.13,0,0])
        with patch('time.time',return_value=1001.05):
            with self.assertRaises(ValueError):
                change('apply',id=session+1)
            self.assertTrue(change('apply',id=session)['saved'])
        for j in range(9,12):
            shifted=observe(j,3,[.1,-.2,.09,.09])
        for a,b in zip(shifted['point'],[.2,-.4,2.]):
            self.assertAlmostEqual(a,b,places=3)
        with patch('time.time',return_value=1301):
            self.assertIsNone(self.server['ctl_snapshot']()['calibration'])
        self.start()
        snap=self.server['ctl_snapshot']()
        self.assertEqual(snap['aquarium']['lens3'],[53.13,0,0])
        self.assertEqual(snap['aquarium']['lens4'],[60,0,0])
        self.assertIsNone(snap['calibration'])

    def test_marker_optics_and_loss(self):
        import math
        f=.5/math.tan(math.radians(32))
        a,b=math.radians(-11),math.radians(9)
        box=[-f*math.tan(a)/math.cos(b),-f*math.tan(b),
             .12*f/math.cos(a)**2/math.cos(b),.12*f/math.cos(a)/math.cos(b)**2]
        self.assertEqual(self.server['marker_fit'](box,1.5),[64,-11,9])
        self.select('aquarium-camera')
        cmd=self.server['ctl_command']
        cmd(dict(cmd='aquarium.calibrate',action='start',panel=2,distance=1500))
        cal=self.server['CAL']
        at=cal['id']
        cal['samples']=[(at+100*i,[i*.01,0,.1,.1]) for i in range(9)]
        self.assertNotIn('fit',self.server['calibration_state'](at+850))
        self.assertNotIn('point',self.server['calibration_state'](at+1300))
        self.select('christmas')
        self.assertFalse(cal)

    def test_fixed_view_persists_independently_of_grid(self):
        self.select('aquarium')
        command = self.server['ctl_command']
        save = dict(cmd='aquarium.set', key='fixedView', value=[0, 15, 290])
        self.assertEqual(self.server['ctl_snapshot']()['aquarium']['fixedView'], [0, 0, 200])
        command(dict(cmd='aquarium.grid', mode='fixed', distance=100, height=10, x=0))
        for bad in [[0, True, 290], [0, 101, 290], [0, 10], [0, 0, 0]]:
            with self.assertRaises(ValueError):
                command(dict(save, value=bad))
        self.assertIsNone(command(save)['grid'])
        command(dict(cmd='aquarium.grid', mode='fixed', distance=100, height=-10, x=0))
        self.start()
        self.assertEqual(self.server['ctl_snapshot']()['aquarium']['fixedView'], save['value'])
        self.server['ctl_command'](dict(cmd='aquarium.camera', enabled=True))
        with self.assertRaises(ValueError):
            self.server['ctl_command'](save)

    def test_tracking_graph_fades_to_saved_view(self):
        self.select('aquarium')
        self.server['ctl_command'](dict(cmd='aquarium.set', key='fixedView', value=[40, 15, 290]))
        self.server['ctl_command'](dict(cmd='aquarium.camera', enabled=True))
        view = self.server['VIEW']
        view.eye = [3., 0., .069282, .5]
        view.record(1000, 1, None)
        x, y, z = view.history[1][-1][2]
        self.assertAlmostEqual(x, 20.)
        self.assertAlmostEqual(y, -15.25)
        self.assertAlmostEqual(z, 245.)

    def test_grid_temporary_shared_position_and_timeout(self):
        command=self.server['ctl_command']
        fixed=dict(cmd='aquarium.grid',mode='fixed',distance=290,x=0,height=0)
        with self.assertRaises(ValueError):
            command(fixed)
        self.select('aquarium')
        before=(self.kit/'content.json').read_bytes()
        with patch('time.time',return_value=1000):
            self.assertEqual(command(fixed)['grid']['xyz'], [0,0,290])
            self.assertEqual((self.kit/'content.json').read_bytes(),before)
            for bad in [dict(height=True),dict(distance=0),dict(x=-201),dict(mode='bad')]:
                with self.assertRaises(ValueError):
                    command(dict(fixed,**bad))
            self.assertEqual(self.server['ctl_snapshot']()['grid']['xyz'],[0,0,290])
        with patch('time.time',return_value=1300):
            self.assertIsNone(self.server['ctl_snapshot']()['grid'])
        command(fixed)
        self.start()
        self.assertIsNone(self.server['ctl_snapshot']()['grid'])

    def test_grid_live_and_calibration_exclusion(self):
        self.select('aquarium-camera')
        command=self.server['ctl_command']
        live=dict(cmd='aquarium.grid',mode='current')
        self.assertEqual(command(live)['grid']['mode'],'current')
        self.assertEqual(command(live)['grid']['pattern'],'grid')
        self.assertEqual(command(dict(live,pattern='tank'))['grid']['pattern'],'tank')
        for depth in (1800,3800,2800):
            snap=command(dict(cmd='aquarium.set',key='tank',value=depth))
            self.assertEqual(snap['aquarium']['tank'],depth)
            self.assertEqual(snap['grid']['pattern'],'tank')
        with self.assertRaises(ValueError):
            command(dict(live,pattern='unknown'))
        self.assertIsNone(command(dict(live,mode='off'))['grid'])
        command(live)
        marker=dict(cmd='aquarium.calibrate',action='start',panel=1,distance=1500)
        self.assertIsNone(command(marker)['grid'])
        with self.assertRaises(ValueError):
            command(live)
        command(dict(marker,action='stop'))
        command(live)
        self.select('christmas')
        self.assertIsNone(self.server['ctl_snapshot']()['grid'])

    def test_jitter_log_opt_in_six_panels_and_expiry(self):
        self.select('aquarium-camera')
        def send(path, data, code=200):
            req = Request(path, data)
            self.server['handle_post'](req)
            self.assertEqual(req.code, code)
            return json.loads(req.wfile.getvalue())
        def pull(after):
            return send('/aquarium-jitter', dict(after=after, trace=0))['jitter']
        detail = dict(frames=[[100.1, 1, 0, 201, .9, 0, 200]],
                      checks=[[90, 999990, 4, 3, 0, .1, .2, .5, .5, 1, 1, 0, .4, .45, .08, .13]],
                      clock=[[104, 1000004, 5.3, -1]])
        def pose(i):
            return send('/aquarium-view', dict(panel=i, seq=12, face=[.1, 0, .07], detail=detail))
        with patch('time.time', return_value=1000):
            self.server['aquarium_debug']()
            self.assertNotIn('jitter',pose(1))
            first = pull(None)
            self.assertEqual(first['rows'], [])
            for i in range(1,7):
                self.assertTrue(pose(i)['jitter'])
            batch = pull(first['cursor'])
            self.assertFalse(batch['gap'])
            self.assertEqual([r['panel'] for r in batch['rows']], list(range(1,7)))
            self.assertEqual(batch['rows'][2]['detail'], detail)
            self.assertEqual(batch['rows'][2]['source'], 1)
            self.assertEqual(pull(batch['cursor'])['rows'], [])
            self.assertNotIn('jitter',self.server['aquarium_debug']())
            self.assertNotIn('jitter',self.server['ctl_snapshot']())
            self.assertNotIn('frames',(self.kit/'content.json').read_text())
        with patch('time.time',return_value=1003):
            self.assertNotIn('jitter',pose(3))
            self.assertEqual(pull(None)['rows'],[])
            pose(1)
            self.select('christmas')
            self.assertFalse(self.server['JITTER'].rows)

    def test_jitter_log_validation_and_overflow(self):
        self.select('aquarium-camera')
        for path, body in [('/aquarium-view',dict(panel=1,face=None,detail={'image':'no'})),
                           ('/aquarium-view',dict(panel=1,face=None,detail=dict(frames=[[0]*7]*13,checks=[],clock=[]))),
                           ('/aquarium-jitter',dict(after=-1,trace=1)),
                           ('/aquarium-jitter',dict(after=None,trace=7))]:
            req = Request(path,body)
            self.server['handle_post'](req)
            self.assertEqual(req.code,400)
        relay=self.server['JITTER']
        relay.pull(1000,None)
        for i in range(190):
            self.server['VIEW'].update(1000+i,1,None)
            relay.observe(1000+i,1,None,None,None,None,None)
        batch=relay.pull(1200,0)
        self.assertTrue(batch['gap'])
        self.assertEqual(len(batch['rows']),180)

    def test_euro_controls_and_trace(self):
        self.select('aquarium-camera')
        cmd = self.server['ctl_command']
        tune = self.server['ctl_snapshot']()['aquarium']['euroTune'][:]
        for bad in (tune[:-1], [False]+tune[1:], tune[:-1]+[0], tune[:4]+[float('nan')]+tune[5:]):
            with self.assertRaises(ValueError):
                cmd(dict(cmd='aquarium.set',key='euroTune',value=bad))
        tune[1] = .045
        cmd(dict(cmd='aquarium.set',key='euroTune',value=tune))
        cmd(dict(cmd='aquarium.set',key='motion',value='euro'))
        self.start()
        state = self.server['ctl_snapshot']()['aquarium']
        self.assertEqual((state['motion'],state['euroTune']),('euro',tune))
        self.check_pages('aquarium-camera')
        with patch('time.time', return_value=1000):
            debug = self.server['aquarium_debug']
            debug()
            for i in (2,3):
                req = Request('/aquarium-view',dict(panel=i,face=[.1,.2,.07],seq=43,drawn=[2,3,210]))
                self.server['handle_post'](req)
                self.assertEqual(req.code,200)
            self.assertFalse(debug()['traces'])
            self.assertEqual(list(debug(2)['traces']),['2'])
            self.assertEqual(debug(2)['traces']['2'][0][3],[2,3,210])
            self.server["ctl_command"](dict(cmd='aquarium.set',key='motion',value='film'))
            self.assertFalse(debug(2)['traces'])
        self.start()
        self.assertEqual(self.server['ctl_snapshot']()['aquarium']['motion'],'film')

    def test_euro_new_measurements_only(self):
        self.select('aquarium-camera')
        self.server['ctl_command'](dict(cmd='aquarium.set',key='motion',value='euro'))
        view = self.server['Viewpoint']()
        for i in range(30):
            view.update(10000+i*100,3,[3+.002*(-1)**i,0,.069282],seq=i)
        self.assertAlmostEqual(view.eye[0],3.002)
        eye = view.update(13000,3,[3.09,0,.069282],seq=30)['eye']
        self.assertGreater(eye[0],3.002)
        for i in range(1,10):
            view.update(13000+i*100,3,[3.09,0,.069282],seq=30)
            view.update(13000+i*100,5,None)
            self.assertEqual(view.eye[:3],eye[:3])
            self.assertGreater(view.eye[3],.99)
        self.assertFalse(view.seen)
        self.assertEqual(view.euro_at,13000)
        for i in range(10,55):
            view.update(13000+i*100,3,None)
        self.assertEqual(view.eye,[3.,0.,0.,0.])
        view.update(19000,4,[4.,0,.07],seq=40)
        self.assertEqual(view.owner,4)
        self.assertEqual(view.euro[0].dx,0.)

    def test_euro_fused_input(self):
        self.select('aquarium-camera')
        self.server['ctl_command'](dict(cmd='aquarium.set',key='motion',value='euro'))
        v = self.server['Viewpoint']()
        for tick in range(10):
            stamp = 10000+tick*125
            for i in (3,4,5):
                x,y,w = v.multi.cams[i].project([tick*.01,.12,2.1])
                v.update(stamp+40,i,[3,0,w],[x,.5+y*1.78,w,w*2],stamp,1.78,seq=tick)
        self.assertEqual(v.source,'multi')
        self.assertEqual(v.euro_count,3)
        self.assertAlmostEqual(v.raw[0],9.)
        self.assertAlmostEqual(v.raw[2],210.)
        self.assertLess(v.euro[0].out,9.)
        self.assertGreater(v.euro[0].out,4.)
        previous=v.euro_at
        for i in range(1,7):
            v.update(stamp+100,i,None)
        self.assertEqual(v.euro_at,previous)

    def test_filming_response(self):
        import math
        self.select('aquarium-camera')
        cmd = self.server['ctl_command']
        def sample(mode):
            cmd(dict(cmd='aquarium.set', key='motion', value=mode))
            view = self.server['Viewpoint']()
            walk, steps = [], []
            for ms in range(0, 5000, 20):
                # 2 Hz footsteps, 4 cm either side of mean, sampled at 10 Hz.
                phase = int(ms/100)*.1
                y = .04/.528*math.sin(4*math.pi*phase)
                if ms < 3000:
                    point = [3., y, .07]
                    panel = 3
                else:
                    point = [3.28, 0., .09]
                    panel = 4
                x, height, _, _ = view.update(10000+ms, panel, point)['eye']
                if 1000 <= ms < 3000:
                    walk.append(height)
                steps.append(x)
            self.assertAlmostEqual(steps[-1], 3.28, delta=.025)
            return max(walk)-min(walk), max(b-a for a,b in zip(steps,steps[1:]))
        classic = sample('classic')
        film = sample('film')
        self.assertLess(film[0], classic[0]*.5)
        self.assertLess(film[1], classic[1]*.8)
        self.start()
        self.assertEqual(self.server['ctl_snapshot']()['aquarium']['motion'], 'film')
        with self.assertRaises(ValueError):
            self.server['ctl_command'](dict(cmd='aquarium.set',key='motion',value='unknown'))

    def test_filming_triangulation_survives_owner_loss(self):
        self.select('aquarium-camera')
        view = self.server['Viewpoint']()
        self.assertEqual(self.server['ctl_snapshot']()['aquarium']['motion'], 'film')
        for ms in range(0, 2100, 50):
            x = -.35+ms*.00035
            for i in ([3,4,5] if ms<1000 else [4,5]):
                u,v,w = view.multi.cams[i].project([x,0.,2.])
                eye = view.update(10000+ms,i,[3+x/.528,0.,.07],
                                  [u,.5+v,w,w*2],10000+ms,1.)['eye']
            if ms==900:
                self.assertEqual(view.owner,3)
            if ms>=1000:
                self.assertEqual(view.source,'multi')
                self.assertGreater(eye[0], previous)
            previous = eye[0]
        self.assertEqual(view.owner,4)
        self.assertAlmostEqual(eye[0],3+x/.528,delta=.08)

    def test_eight_metre_tracking(self):
        self.select('aquarium-camera')
        model = self.server['MultiView'](self.server['_water_defaults']())
        for i in (1, 3, 4, 6):
            u, v, width = model.cams[i].project([.1, .12, 8.])
            model.observe(10000, i, 10000, [u, .5+v, width, .04], 1.)
        self.assertEqual(model.members, [1, 3, 4, 6])
        x, y, size = model.target(10000, 3, {})
        self.assertAlmostEqual(.138564/size, 8.)
        self.assertAlmostEqual(x, 3+.1/.528)
        self.assertAlmostEqual(y, -.12/.528)
        req = Request('/aquarium-view', dict(panel=1, face=[2.5, 0, .0173]))
        self.server['handle_post'](req)
        self.assertEqual(req.code, 200)

    def test_multiview_limits(self):
        self.select('aquarium-camera')
        for key, value in [('lens3',[34,0,0]), ('lens1',[60,True,0]),
                           ('lens8',[60,0,0]), ('spacing',0), ('fusion','bad')]:
            with self.assertRaises(ValueError):
                self.server['ctl_command'](dict(cmd='aquarium.set', key=key, value=value))
        for v in [dict(stamp=True, aspect=1), dict(stamp=1, aspect=0), dict(aspect=1)]:
            req = Request('/aquarium-view', dict(v, panel=3, face=[0,0,.1], box=[.5,.5,.1,.1]))
            self.server['handle_post'](req)
            self.assertEqual(req.code, 400)

    def test_scan_mode_persistence(self):
        self.select('aquarium-camera')
        def mode():
            return self.server['ctl_snapshot']()['aquarium']['scan']
        self.assertEqual(mode(), 'fixed')
        for choice in ('auto', 'hd', 'fixed'):
            self.server['ctl_command'](dict(cmd='aquarium.set', key='scan', value=choice))
            self.start()
            self.assertEqual(mode(), choice)
        with self.assertRaises(ValueError):
            self.server['ctl_command'](dict(cmd='aquarium.set', key='scan', value='bad'))

    def test_roi_persistence_and_input_limits(self):
        self.select('aquarium-camera')
        command = self.server['ctl_command']
        self.assertEqual(self.server['ctl_snapshot']()['aquarium']['roi1'], [0,100,384])
        command(dict(cmd='aquarium.set',key='roiAll',value=[0,50,512]))
        command(dict(cmd='aquarium.set',key='roi3',value=[25,75,640]))
        for invalid in [[0,15,512], [90,20,640], [-1,50,384], [0,105,640],
                        [True,75,384], [0,50,700], [], None, 'bad']:
            with self.assertRaises(ValueError):
                command(dict(cmd='aquarium.set',key='roi1',value=invalid))
        self.start()
        saved = self.server['ctl_snapshot']()['aquarium']
        self.assertEqual(saved['roi3'], [25,75,640])
        self.assertEqual(saved['roi6'], [0,50,512])

    def test_input_preview_requires_active_debug_and_expires(self):
        def preview(n):
            return self.server['ctl_command'](dict(cmd='aquarium.preview',panel=n))['previewPanel']
        debug = self.server['aquarium_debug']
        snapshot = self.server['ctl_snapshot']
        self.select('aquarium')
        with patch('time.time',return_value=1000):
            debug()
            with self.assertRaises(ValueError):
                preview(2)
            self.select('aquarium-camera')
            for bad in [7, -1, True, '2']:
                with self.assertRaises(ValueError):
                    preview(bad)
            self.assertEqual(preview(2),2)
            self.assertEqual(preview(3),3)
            self.assertNotIn('preview', (self.kit/'content.json').read_text())
        with patch('time.time',return_value=1004):
            self.assertEqual(snapshot()['previewPanel'],0)
            debug()
            self.assertEqual(snapshot()['previewPanel'],0)
            self.assertEqual(preview(6),6)
        for now in range(1005,1065):
            with patch('time.time',return_value=now):
                debug()
                self.assertEqual(snapshot()['previewPanel'],6 if now<1064 else 0)
        with patch('time.time',return_value=1065):
            self.assertEqual(preview(1),1)
            self.select('christmas')
            self.assertEqual(snapshot()['previewPanel'],0)
