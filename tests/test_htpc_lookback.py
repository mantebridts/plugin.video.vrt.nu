# -*- coding: utf-8 -*-
# GNU General Public License v3.0 (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

import unittest
from datetime import datetime, timedelta
from urllib.parse import unquote
from urllib.request import urlopen

import dateutil.tz

import addon as plugin_addon
from api import get_episodes
from streamservice import StreamService
from tokenresolver import TokenResolver
from tvguide import TVGuide

xbmcaddon = __import__('xbmcaddon')
addon = xbmcaddon.Addon()

PROGRAM = 'vrt-nws-journaal'
DAYS_BACK = 20
MAX_PAGES = 5


def find_past_episode(date):
    menu = get_episodes(program_name=PROGRAM)[0]
    path = next(item.path for item in menu if 'Voorbije uitzendingen' in item.label)
    list_id = path.rstrip('/').split('/')[-1]
    end_cursor = ''
    for _ in range(MAX_PAGES):
        items = get_episodes(list_id=list_id, program_name=PROGRAM, end_cursor=end_cursor, destination='programs')[0]
        for item in items:
            if item.is_playable and item.path.rstrip('/').endswith(date.strftime('%Y%m%d')):
                return item
        more = next((item for item in items if not item.is_playable and '/programs/' in item.path), None)
        if not more:
            return None
        end_cursor = unquote(more.path.rstrip('/').split('/')[-1])
    return None


@unittest.skipUnless(addon.settings.get('username'), 'Skipping as VRT username is missing.')
@unittest.skipUnless(addon.settings.get('password'), 'Skipping as VRT password is missing.')
class TestLookback(unittest.TestCase):

    def test_past_news_is_playable(self):
        date = datetime.now() - timedelta(days=DAYS_BACK)
        episode = find_past_episode(date)
        self.assertIsNotNone(episode, f'No {PROGRAM} found for {date:%Y-%m-%d}')
        self.assert_playable(episode)

    def test_last_week_from_tvguide_is_playable(self):
        date = datetime.now(dateutil.tz.gettz('Europe/Brussels')) - timedelta(days=7)
        items = TVGuide().get_episode_items(date.strftime('%Y-%m-%d'), 'een')
        episode = next((item for item in items if f'journaal-19u-{date:%Y%m%d}' in (item.path or '')), None)
        self.assertIsNotNone(episode, f'No evening news in the TV guide of {date:%Y-%m-%d}')
        self.assert_playable(episode)

    def test_recent_channel_recording_is_playable(self):
        start = datetime.now(dateutil.tz.gettz('Europe/Brussels')) - timedelta(hours=2)
        stop = start + timedelta(minutes=10)
        plugin_addon.run([f'plugin://plugin.video.vrt.nu/play/airdate/een/{start:%Y-%m-%dT%H:%M:%S}/{stop:%Y-%m-%dT%H:%M:%S}', '0', ''])

    def assert_playable(self, episode):
        video_url = episode.path.split('/play/url/')[1]
        stream = StreamService(TokenResolver()).get_stream({'video_url': video_url})
        self.assertIsNotNone(stream)
        with urlopen(stream.stream_url.split('|')[0], timeout=15) as response:
            self.assertEqual(response.status, 200)


if __name__ == '__main__':
    unittest.main()
