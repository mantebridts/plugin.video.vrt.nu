# -*- coding: utf-8 -*-
# GNU General Public License v3.0 (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

import unittest
from datetime import datetime, timedelta

import dateutil.tz

import addon as plugin_addon

xbmcaddon = __import__('xbmcaddon')
addon = xbmcaddon.Addon()


@unittest.skipUnless(addon.settings.get('username'), 'Skipping as VRT username is missing.')
@unittest.skipUnless(addon.settings.get('password'), 'Skipping as VRT password is missing.')
class TestLookback(unittest.TestCase):

    def test_recent_channel_recording_is_playable(self):
        start = datetime.now(dateutil.tz.gettz('Europe/Brussels')) - timedelta(hours=2)
        stop = start + timedelta(minutes=10)
        plugin_addon.run([f'plugin://plugin.video.vrt.nu/play/airdate/een/{start:%Y-%m-%dT%H:%M:%S}/{stop:%Y-%m-%dT%H:%M:%S}', '0', ''])


if __name__ == '__main__':
    unittest.main()
