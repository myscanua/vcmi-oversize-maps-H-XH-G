#!/usr/bin/env python3
"""Regression tests for the optional audit tool; leaves no files after running."""
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from check_vmap import AuditFailure, MINES, check


def fixture(path, blocked_mine=False, secondary_owned=True):
    """Synthetic 24x16 map: two starters, up to three owned towns, six mine pairs."""
    width, height = 24, 16
    terrain = [['gr0_' for _ in range(width)] for _ in range(height)]
    players = {}
    objects = []

    def visit(typ, subtype, x, y, owner=None, blocked=False):
        obj = {'type': typ, 'subtype': subtype, 'x': x, 'y': y,
               'template': {'mask': ['A'], 'visitableFrom': (
                   ['---', '---', '---'] if blocked else ['+++', '+-+', '+++'])}}
        if owner is not None:
            obj['options'] = {'owner': owner}
        objects.append(obj)

    for color, x in (('red', 2), ('blue', 20)):
        players[color] = {'mainTown': {'x': x, 'y': 2, 'generateHero': True}}
        visit('town', 'castle', x, 2, color)
    if secondary_owned:
        visit('town', 'castle', 11, 2, 'red')
    for y, sub in enumerate(MINES, start=6):
        visit('mine', sub, 5, y, blocked=blocked_mine and sub == 'crystalCavern')
        visit('mine', sub, 17, y)
    members = {'header.json': {'mapLevels': {'surface': {'width': width, 'height': height}},
                               'players': players},
               'surface_terrain.json': terrain, 'objects.json': objects}
    with zipfile.ZipFile(path, 'w') as archive:
        for name, value in members.items():
            archive.writestr(name, json.dumps(value))


class CheckVmapTest(unittest.TestCase):
    def test_rectangle_and_secondary_owned_town(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'test.vmap'
            fixture(p)
            result = check(p, rare=True)
            self.assertEqual(result['starts'], 2)
            self.assertFalse(result['unreachableMines'])
            self.assertTrue(all(result['reachableMines'][m] == 2 for m in MINES))

    def test_mine_exists_but_has_no_entry(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'test.vmap'
            fixture(p, blocked_mine=True)
            with self.assertRaisesRegex(AuditFailure, 'not enough reachable mines'):
                check(p, rare=True)
            self.assertEqual(check(p, rare=False)['unreachableMines'],
                             [('crystalCavern', [5, 9])])


if __name__ == '__main__':
    unittest.main()
