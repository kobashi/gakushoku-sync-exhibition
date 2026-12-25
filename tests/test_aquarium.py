"""Run with python3 -m unittest discover -s tests. No device or server needed."""
import io
import json
import runpy
import unittest
from pathlib import Path

server = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'lan-kit/sync-server.py'))


class Tracking(unittest.TestCase):
    def setUp(self):
        self.view = server['Viewpoint']()
        self.now = 100000

    def frame(self, sizes):
        for panel in range(1, 7):
            size = sizes.get(panel)
            face = [panel-.5, 0, size] if size else None
            result = self.view.update(self.now, panel, face)
            self.now += 17
        return result['eye']

    def test_six_cameras(self):
        for _ in range(25):
            eye = self.frame({i: .08+i*.03 for i in range(1, 7)})
        self.assertEqual(self.view.owner, 6)
        self.assertAlmostEqual(eye[0], 5.5, delta=.05)
        for _ in range(10):
            self.frame({5: .28, 6: .26})
        self.assertEqual(self.view.owner, 6)

    def test_one_spike_cannot_steal_focus(self):
        for _ in range(10):
            self.frame({1: .25})
        self.frame({1: .25, 4: .52})
        for _ in range(5):
            self.frame({1: .25})
            self.assertEqual(self.view.owner, 1)

    def test_dropout_and_recovery(self):
        for _ in range(20):
            self.frame({2: .25})
        for _ in range(5):
            self.assertGreater(self.frame({})[3], .95)
        for _ in range(35):
            eye = self.frame({})
        self.assertEqual(eye, [3., 0., 0., 0.])
        self.assertFalse(self.view.seen)

    def test_smooth_handover(self):
        for _ in range(15):
            previous = self.frame({2: .2})
        for _ in range(24):
            eye = self.frame({2: .2, 5: .32})
            self.assertLess(abs(eye[0]-previous[0]), .32)
            previous = eye
        self.assertEqual(self.view.owner, 5)
        self.assertAlmostEqual(eye[0], 4.5, delta=.05)

    def test_cached_jump_and_reacquisition(self):
        for _ in range(25):
            eye = self.frame({2: .07})
        self.view.update(self.now, 2, [4., .9, .14])
        for t in range(20, 860, 20):
            held = self.view.update(self.now+t, 5, None)['eye']
            self.assertEqual(held[:3], eye[:3])
            self.assertGreater(held[3], .99)
        for t in range(860, 4500, 20):
            pose = self.view.update(self.now+t, 4, [3.5, .25, .1])['eye']
            self.assertLessEqual(abs(pose[0]-held[0]), .061)
            held = pose
        self.assertAlmostEqual(pose[0], 3.5, delta=.01)

    def test_reject_bad_observations(self):
        class Stub:
            def send_response(self, code): self.code = code
            def send_header(self, *args): pass
            def end_headers(self): pass
        for data in [dict(panel=0, face=None), dict(panel=1, face=[0,0,2]),
                     dict(panel=3, face=[0, float('nan'), .1]),
                     dict(panel=4, face=None, extra='unexpected')]:
            req = Stub()
            raw = json.dumps(data).encode()
            req.headers = {'Content-Length': len(raw)}
            req.rfile, req.wfile = io.BytesIO(raw), io.BytesIO()
            server['handle_view'](req)
            self.assertEqual(req.code, 400)


class WalkTests(unittest.TestCase):
    def test_camera_bias_direction_and_timeout(self):
        walk = server['WalkMotion']()
        target = [30, -10, 300]
        for panel in (1, 2, 3):
            for t in (0, 125, 250):
                walk.observe(panel, t, [t*.12, -t*.05, 250+panel*40-t*.1])
            self.assertEqual(walk.direction(300, target),
                             [0, 0, 0] if panel == 1 else [1, -1, -1 if panel == 3 else 0])
        self.assertEqual(walk.direction(300, None), [0]*3)
        self.assertEqual(walk.direction(300, [130, -10, 300]), [0]*3)
        self.assertEqual(walk.direction(700, target), [0]*3)

    def test_disagreement_and_duplicates(self):
        walk = server['WalkMotion']()
        for panel in (1, 2, 3):
            for t in (0, 125, 250):
                walk.observe(panel, t, [t*(.1 if panel < 3 else -.1), 0, 160+panel*60])
                walk.observe(panel, t, [0, 20, 400])
        self.assertEqual(walk.direction(300, [0, 0, 260]), [0]*3)

    def test_walk_response(self):
        water = server['WATER']
        saved = water.copy()
        try:
            water.update(motion='euro', fusion='assist')
            view = server['Viewpoint']()
            for t in (100000, 100125, 100250):
                for panel in (1, 2):
                    snap = view.update(t, panel, [3.+(t-100000)*.002, 0., .06], stamp=t)
            self.assertEqual(snap['walk'], [1, 0, 0])
            self.assertEqual(view.update(t+600, 2, None)['walk'], [0]*3)
        finally:
            water.update(saved)

    def test_kalman_lead_is_per_camera_and_expires(self):
        walk = server['WalkMotion']()
        for t in range(0, 1001, 100):
            for panel in range(1, 4):
                walk.observe(panel, t, [t*.10, -t*.06, 240+panel*30-t*.08])
        target = [100, -60, 220]
        lead = [0.]*3
        self.assertEqual(walk.direction(1100, target, lead), [1,-1,-1])
        self.assertAlmostEqual(lead[0], 12., delta=1.)
        self.assertEqual(lead[1:], [-6., -6.])
        older = [0.]*3
        self.assertEqual(walk.direction(1300, target, older), [1,-1,-1])
        self.assertEqual(older, [0.]*3)
        for panel in range(1, 4):
            walk.observe(panel, 1600, target)
        self.assertEqual(walk.direction(1600, target, older), [0]*3)
        self.assertTrue(all(a.v == 0. for a in walk.filters[1]))

    def test_prediction_requires_velocity_agreement(self):
        walk = server['WalkMotion']()
        for t in range(0, 501, 100):
            walk.observe(1, t, [t*.1, 0, 260])
            walk.observe(2, t, [t*.1, 0, 300])
        lead = [0.]*3
        walk.filters[2][0].v = -.8
        self.assertEqual(walk.direction(500, [50,0,280], lead), [1,0,0])
        self.assertEqual(lead, [0.]*3)


class RelativeDepthTests(unittest.TestCase):
    def setUp(self):
        self.walk = server['WalkMotion']()
        self.depth = server['RelativeDepth']()

    def frame(self, t, metres, bias):
        for k, scale in bias.items():
            self.walk.observe(k, t, [0, 0, metres*100*scale])
        return self.depth.update(t, self.walk, [0, 0, metres*100])

    def test_handoff_and_reacquisition(self):
        for i in range(65):
            cameras = {1: 1., 2: 1.3} if i < 25 else {2: 1.3, 3: 1.4}
            if i > 40:
                cameras = {3: 1.4}
            self.assertAlmostEqual(self.frame(i*100, 3., cameras), 3.)
        self.assertAlmostEqual(self.frame(8000, 1.8, {4: 1.}), 1.8)

    def test_approach_and_retreat(self):
        for speed in (.25, 1., 1.4):
            self.setUp()
            for i in range(101):
                t = i*.1
                z = 3.-speed*max(0., min(t-3., 1., 8.-t))
                out = self.frame(i*100, z, {1: 1., 2: 1.25, 3: 1.32})
                if i in (45, 65, 85, 100):
                    self.assertAlmostEqual(out, z, delta=.04)

    def test_single_spike_and_duplicate(self):
        for i in range(31):
            self.frame(i*100, 3., {1: 1., 2: 1.1, 3: 1.25})
        self.assertAlmostEqual(self.frame(3100, 3., {1: 1.5, 2: 1.1, 3: 1.25}), 3.)
        state = vars(self.depth.axis).copy()
        self.frame(3100, 3., {1: 1.3, 2: 1.4, 3: 1.5})
        self.assertEqual(state, vars(self.depth.axis))

    def test_mode_and_xy_compatibility(self):
        self.assertEqual(server['_water_defaults']()['depthMode'], 'standard')
        self.assertFalse(server['_valid_option']('depthMode', 'bad'))
        water = server['Viewpoint'].update.__globals__['WATER']
        saved = water.copy()
        try:
            for fusion in ('assist','single'):
                views = [server['Viewpoint'](), server['Viewpoint']()]
                for i in range(40):
                    for k in (1, 2, 3):
                        results = []
                        for view, mode in zip(views, ('standard','relative')):
                            water.update(fusion=fusion, motion='euro', depthMode=mode)
                            now = 100000+i*100+k
                            results.append(view.update(now, k, [3.+i*.01, .3, .05], stamp=now)['eye'])
                        self.assertEqual(results[0][:2], results[1][:2])
                        if fusion == 'single':
                            self.assertEqual(*results)
                self.assertEqual(views[1].depth.axis is None, fusion == 'single')
        finally:
            water.update(saved)
