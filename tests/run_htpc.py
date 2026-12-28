# -*- coding: utf-8 -*-
# GNU General Public License v3.0 (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

import sys
import unittest

SKIPPED = (
    'test_proxy.',
    'test_routing.TestRouting.test_play_airdateepisode_route',
    'test_vrtplayer.TestVRTPlayer.test_play_unknown_airdate',
)


def all_tests(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from all_tests(test)
        else:
            yield test


def selected_tests():
    suite = unittest.defaultTestLoader.discover('tests', top_level_dir='tests')
    return unittest.TestSuite(test for test in all_tests(suite) if not test.id().startswith(SKIPPED))


if __name__ == '__main__':
    result = unittest.TextTestRunner(verbosity=2).run(selected_tests())
    sys.exit(not result.wasSuccessful())
