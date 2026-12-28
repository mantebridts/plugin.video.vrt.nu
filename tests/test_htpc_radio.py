# -*- coding: utf-8 -*-
# GNU General Public License v3.0 (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

import unittest

import addon
from radio import get_stations, get_stream_url


class TestRadio(unittest.TestCase):

    def test_station_is_playable(self):
        stations = get_stations()
        self.assertGreaterEqual(len(stations), 10)
        station = stations[0]['name']
        self.assertTrue(get_stream_url(station))
        addon.run([f'plugin://plugin.video.vrt.nu/play/radio/{station}', '0', ''])


if __name__ == '__main__':
    unittest.main()
