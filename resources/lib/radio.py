# -*- coding: utf-8 -*-
# GNU General Public License v3.0 (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
"""VRT live radio: stations and streams come from VRT itself, nothing is hardcoded and no login is needed"""

from helperobjects import TitleItem
from kodiutils import (addon_path, end_of_directory, exists, get_url_json, has_inputstream_adaptive, kodi_version_major, localize,
                       log, log_error, ok_dialog, show_listing, url_for)

GRAPHQL_URL = 'https://www.vrt.be/vrtnu-api/graphql/public/v1'
TOKEN_URL = 'https://media-services-public.vrt.be/vualto-video-aggregator-web/rest/external/v2/tokens'
MEDIA_URL = 'https://media-services-public.vrt.be/media-aggregator/v2/media-items/{stream_id}?vrtPlayerToken={token}&client=vrtnu-web@PROD'
AUDIO_PAGE = '/vrtmax/livestream/audio/'  # Without a station this returns VRT's default station, including the station menu


def _post_json(url, payload, headers=None):
    """Post JSON and return the JSON response"""
    from json import dumps
    all_headers = {'Accept': 'application/json', 'Content-Type': 'application/json'}
    all_headers.update(headers or {})
    return get_url_json(url=url, headers=all_headers, data=dumps(payload).encode('utf-8')) or {}


def _graphql(query, variables=None):
    """Query VRT's public GraphQL API"""
    headers = {'x-vrt-client-name': 'WEB', 'x-vrt-client-version': '1.5.15'}  # Required, HTTP 400 without these
    response = _post_json(GRAPHQL_URL, {'query': query, 'variables': variables or {}}, headers=headers)
    if response.get('errors'):
        log_error('Radio GraphQL error: {errors}', errors=response.get('errors'))
    return response.get('data') or {}


def _get_logo(tile):
    """Return our logo on the station's VRT brand color, or for an unknown station VRT's own logo without background"""
    logo = '{path}/resources/media/radio/{brand}.png'.format(path=addon_path().rstrip('/'), brand=tile.get('brand'))
    if tile.get('brand') and exists(logo):
        return logo
    logos = [logo for brand in tile.get('brandsLogos') or [] for logo in brand.get('logos') or []]
    return next((logo.get('colorOnColor') for logo in logos if logo.get('type') == 'png' and logo.get('colorOnColor')), 'DefaultMusicSongs.png')


def get_stations():
    """Return all live radio stations, in VRT's own order"""
    data = _graphql("""
        query RadioStations($id: ID!) {
          page(id: $id) {
            ... on AudioLivestreamPage {
              menu {
                items {
                  components {
                    ... on PaginatedTileList {
                      paginatedItems(first: 100) {
                        edges {
                          node {
                            ... on AudioLivestreamTile {
                              title
                              brand
                              brandsLogos { logos { type colorOnColor } }
                              action { ... on LinkAction { link } }
                            }
                          }
                        }
                      }
                    }
                  }
                }
              }
            }
          }
        }""", {'id': AUDIO_PAGE})
    stations = []
    for item in ((data.get('page') or {}).get('menu') or {}).get('items') or []:
        for component in item.get('components') or []:
            for edge in (component.get('paginatedItems') or {}).get('edges') or []:
                node = edge.get('node') or {}
                link = (node.get('action') or {}).get('link') or ''
                if not link.startswith(AUDIO_PAGE):
                    continue
                stations.append({
                    'name': link[len(AUDIO_PAGE):].split('?')[0].strip('/'),
                    'program': node.get('title') or '',
                    'logo': _get_logo(node),
                })
    if not stations:
        return []

    # A tile only has the current program, the station name is on the station page: get them all in one request
    pages = ' '.join('s{index}: page(id: "{page}{name}/") {{ ... on IPage {{ title }} }}'.format(index=index, page=AUDIO_PAGE, name=station['name'])
                     for index, station in enumerate(stations))
    titles = _graphql('query RadioNames { %s }' % pages)
    for index, station in enumerate(stations):
        station['label'] = (titles.get('s%d' % index) or {}).get('title') or station['name']
    return stations


def get_stream_url(station):
    """Return the MPEG-DASH stream url of a radio station (Kodi hangs on the HLS variant)"""
    data = _graphql("""
        query RadioStream($id: ID!) {
          page(id: $id) {
            ... on AudioLivestreamPage {
              player { modes { ... on AudioPlayerMode { streamId } } }
            }
          }
        }""", {'id': AUDIO_PAGE + station + '/'})
    modes = ((data.get('page') or {}).get('player') or {}).get('modes') or []
    stream_id = next((mode.get('streamId') for mode in modes if mode.get('streamId')), None)
    if not stream_id:
        return None
    token = _post_json(TOKEN_URL, {}).get('vrtPlayerToken')
    if not token:
        return None
    media = get_url_json(url=MEDIA_URL.format(stream_id=stream_id, token=token)) or {}
    stream_url = next((target.get('url') for target in media.get('targetUrls') or [] if target.get('type') == 'mpeg_dash'), None)
    if stream_url:
        # NOTE: VRT publishes some stations with a broken manifest name, e.g. live.isml/mpd (HTTP error) instead of live.isml/.mpd
        stream_url = stream_url.replace('.isml/mpd', '.isml/.mpd')
    return stream_url


def get_iptv_channels():
    """Return the radio stations as IPTV Manager channels, or nothing on errors so the TV channels keep working"""
    try:
        stations = get_stations()
    except Exception as exc:  # pylint: disable=broad-except
        log_error('Failed to get radio stations for IPTV Manager: {exc}', exc=exc)
        return []
    return [{
        'id': 'radio.{name}.vrt.be'.format(name=station['name']),  # The TV channels already use radio1.be, stubru.be, ...
        'name': station['label'],
        'logo': station['logo'],
        'preset': index,
        'radio': True,
        'stream': url_for('play_radio', station=station['name']),
    } for index, station in enumerate(stations, start=1)]


def show_radio_menu():
    """The 'Radio' listing menu"""
    items = []
    for station in get_stations():
        plot = '[B]%s[/B]' % station['label']
        if station['program'] and station['program'] != station['label']:
            plot += '\n' + station['program']
        art_dict = {'thumb': station['logo'], 'icon': station['logo']}
        items.append(TitleItem(
            label=station['label'],
            path=url_for('play_radio', station=station['name']),
            art_dict=art_dict,
            # NOTE: Playcount and resumetime are required to not have live streams as "Watched" and resumed
            info_dict={'title': station['label'], 'plot': plot, 'mediatype': 'video', 'playcount': 0, 'duration': 0},
            prop_dict={'resumetime': 0},
            is_playable=True,
        ))
    show_listing(items, category=30034, cache=False)


def play_radio(station):
    """Play the audio stream of a radio station"""
    import xbmcplugin
    from xbmcgui import ListItem
    from addon import plugin

    stream_url = get_stream_url(station)
    if not stream_url:
        log_error('No radio stream found for {station}', station=station)
        ok_dialog(message=localize(30954))
        end_of_directory()
        return
    log(1, 'Play radio: {url}', url=stream_url)
    play_item = ListItem(path=stream_url)
    play_item.setMimeType('application/dash+xml')
    if has_inputstream_adaptive():
        play_item.setProperty('inputstream', 'inputstream.adaptive')
        if kodi_version_major() < 21:  # Detected automatically and deprecated since Kodi 21
            play_item.setProperty('inputstream.adaptive.manifest_type', 'mpd')
    play_item.setContentLookup(False)
    xbmcplugin.setResolvedUrl(plugin.handle, True, listitem=play_item)
