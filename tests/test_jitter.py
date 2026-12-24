import unittest

from tools.compare_jitter import frames, metrics, sample


class JitterTests(unittest.TestCase):
    def test_panel_clock_and_rendered_coordinates(self):
        detail = dict(clock=[[150, 1050, 8, 1]], frames=[[125, 8, 9, 10, 1, 2, 3]])
        log = dict(format='aquarium-jitter/1', first=1000, rows=[
            dict(panel=2, detail=detail), dict(panel=1, detail=None),
            dict(panel=3, detail=dict(clock=[[20, None]]))])
        panels = frames(log)
        self.assertEqual(panels[2], {25: (1, 2, 3)})
        self.assertFalse(panels[3])

    def test_no_interpolation_over_dropout(self):
        points = {0: (0, 0, 0), 50: (2, 0, 0), 160: (9, 0, 0)}
        self.assertEqual(sample(sorted(points), points, 25), (1, 0, 0))
        self.assertIsNone(sample(sorted(points), points, 100))
        self.assertEqual(metrics({}), (0, None, None))

    def test_motion_separate_from_still(self):
        points = {t: (max(0, t-30000)/1000, 0, -t/250) for t in range(0, 60000, 40)}
        rate, delta, width = metrics(points)
        self.assertEqual(rate, 1)
        self.assertEqual(delta[:2], [0, 0])
        self.assertAlmostEqual(delta[2], 1)
        self.assertAlmostEqual(width, 25.2)
