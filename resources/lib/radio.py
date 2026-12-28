# -*- coding: utf-8 -*-
# GNU General Public License v3.0 (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

from datetime import datetime, timedelta, timezone

import dateutil.tz

from helperobjects import TitleItem
from kodiutils import (addon_path, end_of_directory, exists, get_url_json, has_inputstream_adaptive, kodi_version_major, localize,
                       log, log_error, ok_dialog, show_listing, url_for)

GRAPHQL_URL = 'https://www.vrt.be/vrtnu-api/graphql/public/v1'
TOKEN_URL = 'https://media-services-public.vrt.be/vualto-video-aggregator-web/rest/external/v2/tokens'
MEDIA_URL = 'https://media-services-public.vrt.be/media-aggregator/v2/media-items/{stream_id}?vrtPlayerToken={token}&client=vrtnu-web@PROD'
AUDIO_PAGE = '/vrtmax/livestream/audio/'
GUIDE_PAGE = '/vrtmax/tv-gids/{station}/{date}/'
GUIDE_DAYS = range(-1, 8)
TIMEZONE = dateutil.tz.gettz('Europe/Brussels')


def _post_json(url, payload, headers=None):
    from json import dumps
    all_headers = {'Accept': 'application/json', 'Content-Type': 'application/json'}
    all_headers.update(headers or {})
    return get_url_json(url=url, headers=all_headers, data=dumps(payload).encode('utf-8')) or {}


def _graphql(query, variables=None):
    headers = {'x-vrt-client-name': 'WEB', 'x-vrt-client-version': '1.5.15'}
    response = _post_json(GRAPHQL_URL, {'query': query, 'variables': variables or {}}, headers=headers)
    if response.get('errors'):
        log_error('Radio GraphQL error: {errors}', errors=response.get('errors'))
    return response.get('data') or {}


def _get_logo(tile):
    logo = '{path}/resources/media/radio/{brand}.png'.format(path=addon_path().rstrip('/'), brand=tile.get('brand'))
    if tile.get('brand') and exists(logo):
        return logo
    logos = [logo for brand in tile.get('brandsLogos') or [] for logo in brand.get('logos') or []]
    return next((logo.get('colorOnColor') for logo in logos if logo.get('type') == 'png' and logo.get('colorOnColor')), 'DefaultMusicSongs.png')


def get_stations():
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

    pages = ' '.join('s{index}: page(id: "{page}{name}/") {{ ... on IPage {{ title }} }}'.format(index=index, page=AUDIO_PAGE, name=station['name'])
                     for index, station in enumerate(stations))
    titles = _graphql('query RadioNames { %s }' % pages)
    for index, station in enumerate(stations):
        station['label'] = (titles.get('s%d' % index) or {}).get('title') or station['name']
    return stations


def get_stream_url(station):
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
        stream_url = stream_url.replace('.isml/mpd', '.isml/.mpd')
    return stream_url


def _get_epg_id(station):
    return 'radio.{name}.vrt.be'.format(name=station['name'])


def _parse_guide_item(node):
    from base64 import b64decode
    decoded = b64decode(node.get('componentId').lstrip('$#') + '==').decode('utf-8')
    start = datetime.fromtimestamp(int(decoded.split('#10d#13')[1].split('#')[0]) / 1000, tz=timezone.utc)
    durations = [meta.get('value') or '' for meta in node.get('statusMeta') or []]
    minutes = next((int(value.split()[0]) for value in durations if value.endswith(' min') and value.split()[0].isdigit()), 0)
    return _guide_entry(node, start, timedelta(minutes=minutes))


def _parse_current_item(tile, now):
    hours, minutes = map(int, tile['status']['text']['small'].split(' - ')[0].split(':'))
    start = now.replace(hour=hours, minute=minutes, second=0, microsecond=0)
    if start > now:
        start -= timedelta(days=1)
    return _guide_entry(tile, start, timedelta(seconds=(tile.get('progress') or {}).get('durationInSeconds') or 0))


def _guide_entry(node, start, duration):
    return {
        'start': start,
        'stop': start + duration,
        'title': node.get('title'),
        'description': node.get('description'),
        'image': (node.get('image') or {}).get('templateUrl'),
    }


def get_station_guide(station):
    now = datetime.now(TIMEZONE)
    days = ' '.join('d{index}: page(id: "{page}") {{ ...Day }}'.format(
        index=index, page=GUIDE_PAGE.format(station=station, date=(now + timedelta(days=day)).strftime('%Y-%m-%d'))
    ) for index, day in enumerate(GUIDE_DAYS))
    data = _graphql("""
        query RadioGuide { %s }
        fragment Day on ElectronicProgramGuidePage {
          previous { ...Items }
          current {
            tile {
              ... on AudioLivestreamTile {
                title
                description
                image { templateUrl }
                status { text { small } }
                progress { durationInSeconds }
              }
            }
          }
          next { ...Items }
        }
        fragment Items on PaginatedTileList {
          paginatedItems(first: 50) {
            edges {
              node {
                ... on RadioEpisodeTile {
                  componentId
                  title
                  description
                  image { templateUrl }
                  statusMeta { value }
                }
              }
            }
          }
        }""" % days)
    entries = {}
    for page in data.values():
        page = page or {}
        for part in ('previous', 'next'):
            for edge in ((page.get(part) or {}).get('paginatedItems') or {}).get('edges') or []:
                if (edge.get('node') or {}).get('componentId'):
                    entry = _parse_guide_item(edge.get('node'))
                    entries[entry['start']] = entry
        tile = (page.get('current') or {}).get('tile')
        if tile and tile.get('status'):
            entry = _parse_current_item(tile, now)
            entries[entry['start']] = entry

    guide = [entries[start] for start in sorted(entries)]
    for entry, following in zip(guide, guide[1:]):
        if entry['stop'] == entry['start'] or entry['stop'] > following['start']:
            entry['stop'] = following['start']
    return [dict(entry, start=entry['start'].astimezone(TIMEZONE).isoformat(), stop=entry['stop'].astimezone(TIMEZONE).isoformat())
            for entry in guide if entry['stop'] > entry['start']]


def get_iptv_epg():
    from concurrent.futures import ThreadPoolExecutor

    def station_epg(station):
        try:
            return _get_epg_id(station), get_station_guide(station['name'])
        except Exception as exc:
            log_error('Failed to get the guide of radio station {station}: {exc}', station=station['name'], exc=exc)
            return _get_epg_id(station), []

    try:
        with ThreadPoolExecutor(max_workers=4) as executor:
            guides = list(executor.map(station_epg, get_stations()))
    except Exception as exc:
        log_error('Failed to get the radio guide for IPTV Manager: {exc}', exc=exc)
        return {}
    return {epg_id: guide for epg_id, guide in guides if len(guide) > 1}


def get_iptv_channels():
    try:
        stations = get_stations()
    except Exception as exc:
        log_error('Failed to get radio stations for IPTV Manager: {exc}', exc=exc)
        return []
    return [{
        'id': _get_epg_id(station),
        'name': station['label'],
        'logo': station['logo'],
        'preset': index,
        'radio': True,
        'stream': url_for('play_radio', station=station['name']),
    } for index, station in enumerate(stations, start=1)]


def show_radio_menu():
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
            info_dict={'title': station['label'], 'plot': plot, 'mediatype': 'video', 'playcount': 0, 'duration': 0},
            prop_dict={'resumetime': 0},
            is_playable=True,
        ))
    show_listing(items, category=30034, cache=False)


def play_radio(station):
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
        play_item.setProperty('inputstream-player', 'videodefaultplayer')
        if kodi_version_major() < 21:
            play_item.setProperty('inputstream.adaptive.manifest_type', 'mpd')
    play_item.setContentLookup(False)
    xbmcplugin.setResolvedUrl(plugin.handle, True, listitem=play_item)
