# -*- coding: utf-8 -*-
# GNU General Public License v3.0 (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

import sys

import dateutil.parser

from checkvrtmax import google_play_info


def run(release, release_date):
    published = dateutil.parser.parse(google_play_info().get('published')).date()
    if published >= dateutil.parser.parse(release_date).date():
        print(f'WARNING: new VRT MAX app on {published}, after our last release {release} ({release_date}).')
        print('         The VRT API may have changed: check the add-on in Kodi before you publish.')
    else:
        print(f'No new VRT MAX app since {release} ({release_date}); latest app: {published}.')


if __name__ == '__main__':
    try:
        run(sys.argv[1], sys.argv[2])
    except Exception as exc:  # pylint: disable=broad-exception-caught
        print(f'WARNING: could not check for a new VRT MAX app ({type(exc).__name__}: {exc})')
