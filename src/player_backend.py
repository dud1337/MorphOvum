######################################################################
#
#   AudioPlayers Functions
#
#   1. Defines config.yaml loader & validation functions
#   2. Define functions for VLC library classes
#   3. Define nofication websockets server class
#   4. Define AudioPlayers class
#       4 VLC Instances
#           1 Streams the pulse audio virtual sink
#           3 Audio players that play to the virtual sink
#               1. Music
#               2. Ambience
#               3. Clips
#       1 ClipsThread
#   5. Define ClipsThread Thread
#       Manages clip playing times
#
######################################################################
from __future__ import print_function
import os
import re
import sys
import json
import datetime
import socket
import asyncio
from threading import Thread
from time import sleep, time
from random import choice, normalvariate, randint, shuffle
from collections import Counter
from urllib.parse import parse_qs, unquote, urlsplit
import yaml

import websockets
from websockets.protocol import State
import vlc
from client_address import client_address, is_public
#   "media list player is a layer of inconvenience that you're better off not using"
#               - anon, #VideoLAN:matrix.org #videolan at freenode or irc.videolan.org

os.environ['PULSE_SINK'] = 'virtual'
Debug = True

def eprint(*args, **kwargs):
    print(*args, file=sys.stderr, **kwargs)


######################################################################
#
#   1. Defines config.yaml loader & validation functions
#
######################################################################
def check_missing(key, validator_conf, test_conf):
    '''Checks for missing config keys'''
    if key not in test_conf:
        tmp_type = type(dict()) if 'default' not in validator_conf[key] else type(validator_conf[key]['default'])
        eprint('Error: Missing key ' + key + '. Requires ' + str(tmp_type))
        if 'validator' not in validator_conf[key]:
            for subkey in validator_conf[key]:
                eprint('\tMissing subkey ' + subkey + ' => ' + key + '. Requires ' + str(type(validator_conf[key][subkey]['default'])))
        return True
    return False

def check_type(key, validator_conf, test_conf):
    '''Checks for correct types'''
    if 'validator' in validator_conf[key]:
        tmp_type = type(validator_conf[key]['default'])
    else:
        tmp_type = type(validator_conf[key])

    if not tmp_type == type(test_conf[key]):
        eprint('Error: Bad type ' + key + '. Requires ' + str(type(validator_conf[key]['default'])) + ' not ' + str(type(test_conf[key])))
        if 'validator' not in validator_conf[key]:
            for subkey in validator_conf[key]:
                eprint('Error: Missing subkey ' + subkey + ' => ' + key + '. Requires ' + str(type(validator_conf[key][subkey]['default'])))
        return True
    return False

def check_password(password):
    '''Check password is long enough and has been changed'''
    if password == 'changeme':
        # stdout, so that it shows up in the output of docker logs
        print('Error: admin_password is still the default "changeme". Morph Ovum will not start until you set your own.')
        print('       Set MORPH_OVUM_PASSWORD, or admin_password if you use your own config.yaml')
        return True
    if len(password) < 8:
        eprint('Error: admin_password is required to be 8 more characters. Got ' + str(len(password)))
        return True
    return False

def check_interface(interface):
    '''Check if interface is viable'''
    try:
        socket.inet_aton(interface)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as test_socket:
            test_socket.bind((interface, 0))
            return False
    except:
        eprint(f'Error: interface {interface} not useable')
        return True

def check_port(port):
    '''Check port is in correct range and can be opened'''
    if port not in range(1, 2**16):
        eprint('Error: port ' + str(port) + ' not in range 1-65535')
        return True
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        # Listeners' old connections hold the port for a minute after a crash
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(('127.0.0.1', port))
        s.listen(1)
        s.close()
    except socket.error as serr:
        eprint('Error: could not open TCP port ' + str(port) + ' because ' + str(serr))
        return True
    return False

def check_directory(directory):
    if not os.path.isdir(directory):
        eprint('Error: \'' + directory + '\' is not a directory')
        return True
    return False

def check_mrl(mrl, max_time_to_wait=10):
    # This will check if the MRL is playable
    # It checks every quarter second if it plays, and if so, returns
    # No audio output, as listeners would hear the test otherwise
    test_instance = vlc.Instance('--quiet --no-video --aout=dummy')
    player = test_instance.media_player_new()

    if os.path.isdir(mrl):
        media = test_instance.media_new(audio_file_dir_walk(mrl, just_one=True))
    else:
        media = test_instance.media_new(mrl)

    player.set_media(media)


    player.play()

    start_time = time()
    played = False
    while time() - start_time < max_time_to_wait:
        if player.get_state() == vlc.State.Playing:
            sleep(0.25)
            played = player.get_state() == vlc.State.Playing
            break

    player.stop()
    player.release()
    test_instance.release()

    return not played

def check_clip_mean(mean_minutes):
    if mean_minutes < 1:
        eprint('Error: clip_mean must be > 0. Got ' + str(mean_minutes))
        return True
    return False

def check_clip_std_deviation(std_deviation_minutes):
    if std_deviation_minutes < 0:
        eprint('Error: clip_std_deviation must be >= 0. Got ' + str(std_deviation_minutes))
        return True
    return False

DEFAULT_CONFIG = 'default-config.yaml'

def load_config(config_file=DEFAULT_CONFIG):
    '''loads config.yaml file
    checks and reports potential errors'''

    validator_conf = {
        'admin_password':{
            'default'   :'hunter2',
            'validator' :check_password
        },
        'interface':{
            'default'   :'0.0.0.0',
            'validator' :check_interface
        },
        'stream_port':{
            'default'   :8138,
            'validator' :check_port
        },
        'io_port':{
            'default'   :8139,
            'validator' :check_port
        },
        'startup_players':
        {
            'music':{
                'default'   :True,
                'validator' :None
            },
            'ambience':{
                'default'   :True,
                'validator' :None
            },
            'clips':{
                'default'   :True,
                'validator' :None
            }
        },
        'audio_dirs':
        {
            'music':{
                'default'   :'/srv/music',
                'validator' :check_directory
            },
            'ambience':{
                'default'   :'/srv/ambience',
                'validator' :check_directory
            },
            'clips':{
                'default'   :'/srv/clips',
                'validator' :check_directory
            }
        },
        'playlist_dir':{
            'default'   :'samples/srv/playlists',
            'validator' :check_directory
        },
        'default_files':
        {
            'music':{
                'default'   :'/srv/music',
                'validator' :check_mrl
            },
            'ambience':{
                'default'   :'/srv/ambiece',
                'validator' :check_mrl
            }
        },
        'clip_timing':
        {
            'clip_mean':{
                'default'   :90,
                'validator' :check_clip_mean
            },
            'clip_std_deviation':{
                'default'   :15,
                'validator' :check_clip_std_deviation
            }
        }
    }

    with open(config_file) as conf:
        try:
            instance_conf = yaml.safe_load(conf)
        except yaml.YAMLError as exc:
            print('Bad Config: ' + str(exc))
            sys.exit(1)

    # The bundled config takes its password from the environment (e.g. docker-compose.yaml)
    if config_file == DEFAULT_CONFIG and os.environ.get('MORPH_OVUM_PASSWORD'):
        instance_conf['admin_password'] = os.environ['MORPH_OVUM_PASSWORD']

    def validate(key, validator_conf, test_conf):
        '''Validate a specific key'''
        if check_missing(key, validator_conf, test_conf):
            return True
        if check_type(key, validator_conf, test_conf):
            return True

        if 'validator' in validator_conf[key] and validator_conf[key]['validator']:
            return validator_conf[key]['validator'](test_conf[key])
        return False

    def validate_conf(validator_conf, instance_conf, parent_keys=[]):
        '''Validate enire config'''
        error = False
        for key in validator_conf:
            tmp_error = validate(key, validator_conf, instance_conf)
            error |= tmp_error
            if tmp_error:
                eprint('\tFor key: ' +  ' => '.join(parent_keys + [key]))
            if 'validator' not in validator_conf[key] and not tmp_error:
                parent_keys.append(key)
                error |= validate_conf(validator_conf[key], instance_conf[key], parent_keys=parent_keys)
                parent_keys.pop()
        return error

    error = validate_conf(validator_conf, instance_conf)

    # Optional, so that configs from before this setting existed keep working
    trusted_proxies = instance_conf.get('trusted_proxies', os.environ.get('MORPH_OVUM_TRUSTED_PROXIES') or 0)
    if not re.fullmatch('[0-9]+', str(trusted_proxies)):
        eprint('Error: trusted_proxies must be a whole number >= 0. Got ' + str(trusted_proxies))
        error = True
    else:
        instance_conf['trusted_proxies'] = int(trusted_proxies)

    # Optional as well. Without this directory the song history is lost on a restart
    instance_conf['data_dir'] = str(instance_conf.get('data_dir') or '/fm/data')

    # hacky port checkin'
    if 'stream_port' in instance_conf and 'io_port' in instance_conf:
        if instance_conf['stream_port'] == instance_conf['io_port']:
            eprint('Error: stream_port and io_port are both ' + str(instance_conf['stream_port']))
            error |= error

    if error:
        eprint('Bad Config: See above errors')
        sys.exit(1)
    else:
        return instance_conf


######################################################################
#
#   2. Define functions for VLC library classes
#
######################################################################
def fade_volume_players(players, new_vs, time=2):
    '''fades volume of a list of vlc.MediaPlayer instances
    sample input: [vlc.MediaPlayer(), vlc.MediaPlayer()], [50, 25], time = 3]
    Changes player one to 50% volume and player two to 25% over 3 seconds'''
    old_vs = [mp.audio_get_volume() for mp in players]

    for j in range(int(20 * time)):
        for i in range(len(players)):
            if new_vs[i] == old_vs[i]:
                pass
            elif new_vs[i] > old_vs[i]:
                players[i].audio_set_volume(int(
                    old_vs[i] + (new_vs[i] - old_vs[i])*(j/float(time*20 - 1))
                ))
            else:
                players[i].audio_set_volume(int(
                    old_vs[i] - (old_vs[i] - new_vs[i])*(j/float(time*20 - 1))
                ))
        sleep(0.05)

def public_url(url):
    '''Site and file name only. Everyone can see track names, and the rest
    of a stream's URL can hold a username, password or token'''
    if '://' not in url:
        return url
    try:
        parts = urlsplit(url)
        site = parts.hostname or ''
    except ValueError:
        return 'web stream'
    name = unquote(parts.path.rstrip('/').split('/')[-1])
    if re.search(r'(^|\.)youtube\.com$', site) and 'v' in parse_qs(parts.query):
        name += '?v=' + parse_qs(parts.query)['v'][0]
    return site + '/' + name if name else site or 'web stream'

def media_get_song(media):
    '''returns as nice a string as possible for the current media'''
    def short_mrl(mrl_string):
        if re.search('^file://', mrl_string):
            return unquote('/'.join(mrl_string.split('/')[-2::]))
        else:
            return public_url(mrl_string)

    meta_data = {
        'artist':   media.get_meta(vlc.Meta.Artist),
        'title':    media.get_meta(vlc.Meta.Title),
        'url':      media.get_meta(vlc.Meta.URL),
        'mrl':      short_mrl(media.get_mrl())
    }

    # Without a title tag, VLC uses the end of the URL as title, including any password in it
    title = meta_data['title']
    if not title or (not media.get_mrl().startswith('file://') and unquote(media.get_mrl()).endswith(unquote(title))):
        title = meta_data['mrl']

    if meta_data['artist']:
        return meta_data['artist'] + ' - ' + title
    elif meta_data['url']:
        return public_url(meta_data['url'])
    else:
        return meta_data['mrl']

def media_list_player_get_song(media_list_player):
    '''Return a nice string of current track information'''
    return media_get_song(media_list_player.get_media_player().get_media())

def media_list_clear(media_list):
    '''Removes all vlc.Media from a vlc.MediaList'''
    while media_list.count() > 0:
        media_list.remove_index(0)

def media_file_path(media):
    '''Path of a local file, or None if the media is a web resource'''
    mrl = media.get_mrl()
    if not mrl.startswith('file://'):
        return None
    return os.path.normpath(unquote(mrl[7::]))

def is_missing(media):
    '''Whether the media is a local file that no longer exists'''
    path = media_file_path(media)
    return path is not None and not os.path.exists(path)

def mix_in(new_items, items):
    '''Puts each new item at a random place, without reordering the others'''
    for item in new_items:
        items.insert(randint(0, len(items)), item)

def media_list_flatten(media_list):
    '''Opening a directoy with Media can lead to:
    MediaList -> Media -> MediaList
    This breaks total MediaList.count() and makes shuffling hard
    Flattening ensurces a MediaList is full of single-file Media'''
    list_of_media = []
    for media in media_list:
        if not media.is_parsed():
            media.parse()
        if media.subitems().count() > 0:
            for sub_media in media.subitems():
                list_of_media.append(sub_media)
        else:
            list_of_media.append(media)

    media_list_clear(media_list)
    for media in list_of_media:
        media_list.add_media(media)

def media_list_shuffle(media_list):
    '''Shuffles a vlc.MediaList'''
    media_list_flatten(media_list)
    shuffled_list = []

    shuffled_indexes = list(range(media_list.count()))
    shuffle(shuffled_indexes)
    for i in range(media_list.count()):
        shuffled_list.append(media_list[shuffled_indexes[i]])

    media_list_clear(media_list)
    for media in shuffled_list:
        media_list.add_media(media)

def modify_media_list(mrl, media_list, media_player, shuffle=True, append=False, switch_current=False):
    '''For setting a new playlist to a vlc.MediaList, or appending to it.
    Shuffle is enabled by default.'''
    if not append:
        media_list_clear(media_list)

    if os.path.isdir(mrl):
        if switch_current:
            # this is placed here as if the dir walk takes time, the time to change can feel long
            first_file = audio_file_dir_walk(mrl, just_one=True)
            first_track = vlc.Media(first_file)
            media_list.add_media(first_track)
            media_list_flatten(media_list)
            media_player.play_item(first_track)

        list_of_media = [vlc.Media(audio_file) for audio_file in audio_file_dir_walk(mrl) if not (switch_current and audio_file == first_file)]
    else:
        list_of_media = [vlc.Media(mrl)]

    for media in list_of_media:
        media_list.add_media(media)
    media_list_flatten(media_list)

    if shuffle:
        media_list_shuffle(media_list)

    if switch_current and not os.path.isdir(mrl):
        media_player.play_item(choice(list_of_media))
        if '.m3u' in mrl:
            # playlists need to be told to play the next track
            media_player.next()

def audio_file_dir_walk(directory, allowed_file_extensions={'mp3', 'wav', 'flac', 'm4a', 'ogg', 'opus'}, just_one=False):
    '''VLC 3  does not auto-expand directories in media isntances.
    This function walks recursively through directories to obtain all allowed
    audio files and creates a list of file locations'''
    # VLC doesn't auto-expand directories with Media instances.
    # Outputs list of files
    re_exp = r'(?:\.'
    for ext in allowed_file_extensions:
        re_exp += ext + '|'
    re_exp = re_exp[:-1:]
    re_exp += ')$'

    music_file_list = []
    dir_list = os.listdir(directory)
    if just_one:
        shuffle(dir_list)

    for file_or_directory in dir_list:
        i_path = os.path.join(directory, file_or_directory)
        if os.path.isfile(i_path):
            if re.search(re_exp, file_or_directory, re.IGNORECASE):
                music_file_list.append(i_path)
        elif os.path.isdir(i_path):
            music_file_list += audio_file_dir_walk(i_path)
        if just_one and music_file_list:
            return choice(music_file_list)

    return music_file_list


#   The current track and the 100 before it
HISTORY_LENGTH = 101

def load_history(path):
    '''Track names saved by save_history, oldest first. Empty if there are none'''
    try:
        with open(path) as history_file:
            history = json.load(history_file)
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as exc:
        print(f'Could not read the song history, starting a new one: {exc}')
        return []
    if not isinstance(history, list) or not all(isinstance(track, str) for track in history):
        print(f'Could not read the song history, starting a new one: unexpected content in {path}')
        return []
    return history[-HISTORY_LENGTH::]

def save_history(path, history):
    '''Saves track names. Replaces the file in one step, so that stopping halfway can't break it'''
    try:
        with open(path + '.tmp', 'w') as history_file:
            json.dump(history, history_file)
        os.replace(path + '.tmp', path)
    except OSError as exc:
        eprint(f'Could not save the song history: {exc}')


######################################################################
#
#   3. Define nofication websockets server class
#
######################################################################
class NotificationWebsocketsServer:
    '''Creates a websocket server for clients to connect to and receive
    updates about media list changes. Allows not to have to poll for updates'''
    users = set()
    music_change = False
    music_paused = False
    ambience_change = False
    ambience_paused = False
    #   Per visitor. Not applied to private addresses, see is_public()
    max_sockets_per_address = 50

    def __init__(self, trusted_proxies=0):
        self.trusted_proxies = trusted_proxies
        self.sockets_per_address = Counter()
        t = Thread(target=self.start_loop)
        t.daemon = True
        t.start()

    async def register(self, websocket):
        self.users.add(websocket)

    async def unregister(self, websocket):
        self.users.discard(websocket)

    async def handler(self, websocket):
        address = client_address(
            websocket.remote_address[0],
            websocket.request.headers.get_all('X-Forwarded-For'),
            self.trusted_proxies
        )
        if is_public(address) and self.sockets_per_address[address] >= self.max_sockets_per_address:
            await websocket.close(1013, 'too many connections')
            return

        self.sockets_per_address[address] += 1
        await self.register(websocket)
        try:
            await websocket.send('welcome')
            while websocket.state == State.OPEN:
                await asyncio.sleep(1)
                if self.music_change:
                    self.music_change = False
                    await self.change_notify('music', 'changed')
                if self.ambience_change:
                    self.ambience_change = False
                    await self.change_notify('ambience', 'changed')
                if self.music_paused:
                    self.music_paused = False
                    await self.change_notify('music', 'paused')
                if self.ambience_paused:
                    self.ambience_paused = False
                    await self.change_notify('ambience', 'paused')
        except websockets.exceptions.ConnectionClosed:
            pass
        finally:
            await self.unregister(websocket)
            self.sockets_per_address[address] -= 1
            if not self.sockets_per_address[address]:
                del self.sockets_per_address[address]
            await websocket.close()

    def start_loop(self):
        async def run_server():
            # Clients never need to send anything, so keep what they can make us store small
            async with websockets.serve(self.handler, '0.0.0.0', 8140, max_size=1024, max_queue=1):
                await asyncio.Future()  # run forever
        
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(run_server())
        finally:
            loop.close()

    async def change_notify(self, music_or_ambience, change_type):
        # broadcast skips connections that are closing, where send() would raise and leave the rest without the update
        websockets.broadcast(self.users, f'{music_or_ambience}_{change_type}')


######################################################################
#
#   4. Define AudioPlayers Class
#
######################################################################
class AudioPlayers:
    '''A class of 4 audio players, their playlists
    1: Stream of virtual audio to 127.0.0.1:[streamport]
    2. Music stream to virtual audio
    3. Ambience stream to virtual audio
    4. Clips stream to virtual audio
    Clips are handled by a Clips thread instance.'''
    def __init__(self, config_data):
        # 0. Parameters
        self.config_data = config_data

        # 1. VLC instance and its players
        self.i = vlc.Instance('--quiet --no-video --sout-http-mime=audio/mpeg --no-http-forward-cookies')
        self.mp_vaudio = self.i.media_player_new()
        self.mp_music = self.i.media_list_player_new()
        self.mp_ambience = self.i.media_list_player_new()
        self.mp_clips = self.i.media_player_new()

        ## 1.1 VLC player metadata (limitation to pythonb-vlc makes this required)
        self.music_repeat = False
        self.ambience_repeat = False

        ## 1.2 Directories that the current playlists were made from. rescan() looks for new files in these
        self.sources = {'music': [], 'ambience': []}

        # 2. Playlists (MediaLists)
        self.ml_music = self.i.media_list_new()
        self.ml_ambience = self.i.media_list_new()
        self.mp_music.set_media_list(self.ml_music)
        self.mp_ambience.set_media_list(self.ml_ambience)

        # 3. Event managers (Song history & websocket notifications)
        self.notification_server = NotificationWebsocketsServer(config_data['trusted_proxies'])
        self.em_music = self.mp_music.get_media_player().event_manager()
        self.history_music = load_history(self.history_path('music'))
        self.em_ambience = self.mp_ambience.get_media_player().event_manager()
        self.history_ambience = load_history(self.history_path('ambience'))
        if not os.access(config_data['data_dir'], os.W_OK):
            # stdout, so that it shows up in the output of docker logs
            print(f"Can't write to {config_data['data_dir']}, so the song history will be lost on a restart")

        def media_changed_event(event, self, music_or_ambience):
            '''callback function for event managers to store track history and notify websockets clients of track changes'''
            # update history
            mp = getattr(self, 'mp_' + music_or_ambience)
            history = getattr(self, 'history_' + music_or_ambience)
            history = history[-(HISTORY_LENGTH - 1)::] + [media_list_player_get_song(mp)]
            setattr(self, 'history_' + music_or_ambience, history)

            # set notification server thread to notify
            if self.notification_server.users:
                setattr(self.notification_server, music_or_ambience + '_change', True)

            save_history(self.history_path(music_or_ambience), history)

        self.em_music.event_attach(vlc.EventType.MediaPlayerMediaChanged, media_changed_event, self, 'music')
        self.em_ambience.event_attach(vlc.EventType.MediaPlayerMediaChanged, media_changed_event, self, 'ambience')

        def cleanup_broken_files(self, music_or_ambience):
            '''Remove broken/missing files from playlist and restart playback.
            Called when a player gets stuck on a deleted or corrupted file.'''
            mp = getattr(self, 'mp_' + music_or_ambience)
            ml = getattr(self, 'ml_' + music_or_ambience)
            
            try:
                if Debug:
                    eprint(f'Cleaning up broken files from {music_or_ambience} playlist (count: {ml.count()})')
                
                # Find all valid files in the current playlist
                valid_media = []
                broken_count = 0
                for i in range(ml.count()):
                    item = ml.item_at_index(i)
                    # Web resources stay, as a station that drops out often comes back
                    if not is_missing(item):
                        valid_media.append(item)
                    else:
                        broken_count += 1
                        if Debug:
                            eprint(f'  Removing broken file: {os.path.basename(media_file_path(item))}')
                
                if broken_count == 0:
                    if not any(media_file_path(media) for media in valid_media):
                        # Only web resources, which fail within milliseconds while they are down
                        sleep(5)
                        state = mp.get_media_player().get_state()
                        if Debug:
                            eprint(f'  Retrying {music_or_ambience} web resource (state: {state})')
                        if state in [vlc.State.Opening, vlc.State.Buffering, vlc.State.Playing]:
                            # Someone put on something else in the meantime
                            return
                    if Debug:
                        eprint(f'  No broken files found, attempting next() anyway')
                    mp.next()
                    return
                
                if len(valid_media) == 0:
                    if Debug:
                        eprint(f'  All files in {music_or_ambience} playlist are broken!')
                    return
                
                # Rebuild playlist with only valid files
                new_list = self.i.media_list_new()
                for media in valid_media:
                    new_list.add_media(media)
                
                if Debug:
                    eprint(f'  Rebuilt playlist with {new_list.count()} valid files (removed {broken_count})')
                
                # Stop, swap playlist, restart
                try:
                    mp.stop()
                    sleep(0.2)
                except:
                    pass
                
                mp.set_media_list(new_list)
                
                # Restore volume
                volume = mp.get_media_player().audio_get_volume()
                mp.get_media_player().audio_set_volume(volume if volume > 0 else 100)
                
                # Update our reference
                if music_or_ambience == 'music':
                    self.ml_music = new_list
                else:
                    self.ml_ambience = new_list
                
                # Restart playback
                mp.play()
                sleep(0.3)
                
                if Debug:
                    eprint(f'  Playback restarted for {music_or_ambience}')
                    
            except Exception as e:
                if Debug:
                    eprint(f'  Error during cleanup: {e}')

        def media_paused_event(event, self, music_or_ambience):
            '''Callback function for event managers to notify websockets clients of track pauses'''
            # set notification server thread to notify
            if self.notification_server.users:
                setattr(self.notification_server, music_or_ambience + '_paused', True)

        self.em_music.event_attach(vlc.EventType.MediaPlayerStopped, media_paused_event, self, 'music')
        self.em_ambience.event_attach(vlc.EventType.MediaPlayerStopped, media_paused_event, self, 'ambience')

        def media_error_event(event, self, music_or_ambience):
            '''Callback function for media errors - spawn recovery thread.
            Don't block the callback by doing recovery directly here.'''
            mp = getattr(self, 'mp_' + music_or_ambience)
            state = mp.get_media_player().get_state()
            
            if state in [vlc.State.Error, vlc.State.Stopped, vlc.State.NothingSpecial]:
                if Debug:
                    eprint(f'Media error in {music_or_ambience} (state: {state}), spawning recovery thread')
                # Spawn a thread to handle recovery without blocking callback
                recovery_thread = Thread(target=cleanup_broken_files, args=(self, music_or_ambience))
                recovery_thread.daemon = True
                recovery_thread.start()
            elif Debug:
                eprint(f'Media error in {music_or_ambience} but player already playing (state: {state})')

        def media_end_reached_event(event, self, music_or_ambience):
            '''Callback function when media ends - spawn recovery thread if stuck.'''
            mp = getattr(self, 'mp_' + music_or_ambience)
            state = mp.get_media_player().get_state()
            
            if state in [vlc.State.Stopped, vlc.State.Error, vlc.State.NothingSpecial]:
                if Debug:
                    eprint(f'Media ended but {music_or_ambience} stuck (state: {state}), spawning recovery thread')
                # Spawn a thread to handle recovery without blocking callback
                recovery_thread = Thread(target=cleanup_broken_files, args=(self, music_or_ambience))
                recovery_thread.daemon = True
                recovery_thread.start()

        self.em_music.event_attach(vlc.EventType.MediaPlayerEncounteredError, media_error_event, self, 'music')
        self.em_ambience.event_attach(vlc.EventType.MediaPlayerEncounteredError, media_error_event, self, 'ambience')
        self.em_music.event_attach(vlc.EventType.MediaPlayerEndReached, media_end_reached_event, self, 'music')
        self.em_ambience.event_attach(vlc.EventType.MediaPlayerEndReached, media_end_reached_event, self, 'ambience')

        # 4. Clips need a special Thread
        self.clips_thread = Clips(self)
        self.clips_thread.start()

        # 5. Initialise and start the players
        self.initialise_players()
        self.start_players()

    def history_path(self, music_or_ambience):
        return os.path.join(self.config_data['data_dir'], f'history_{music_or_ambience}.json')

    def initialise_players(self):
        # vaudio
        transcode_cmd = 'sout=#transcode{vcodec=none,acodec=mp3,ab=320,channels=2,samplerate=44100}:'
        transcode_cmd += 'http{mux=mp3,dst=' + str(self.config_data['interface']) + ':' + str(self.config_data['stream_port']) + '}'

        full_cmd = [
            transcode_cmd,
            'sout-keep',
            'file-caching=1000'
        ]

        m_vaudio = self.i.media_new('pulse://virtual.monitor', *full_cmd)
        self.mp_vaudio.set_media(m_vaudio)
        self.mp_vaudio.audio_set_volume(100)

        # music
        if self.config_data['default_files']['music']:
            self.change_media('music', self.config_data['default_files']['music'])
        else:
            self.change_media('music', self.config_data['audio_dirs']['music'])
        #there is no get_playback_mode or equiv for later
        self.mp_music.set_playback_mode(vlc.PlaybackMode.loop) 
        self.mp_music.playback_mode_meta = vlc.PlaybackMode.loop
        self.mp_music.get_media_player().audio_set_volume(100)

        # ambience
        if self.config_data['default_files']['ambience']:
            self.change_media('ambience', self.config_data['default_files']['ambience'])
        else:
            self.change_media('ambience', self.config_data['audio_dirs']['ambience'])
        self.mp_ambience.set_playback_mode(vlc.PlaybackMode.loop)
        self.mp_ambience.get_media_player().audio_set_volume(75)

    def change_media(self, music_or_ambience, mrl, append=False, **kwargs):
        '''Set or append to a player's playlist, and remember which directories it came from'''
        if not append:
            self.sources[music_or_ambience] = []
        if os.path.isdir(mrl):
            self.sources[music_or_ambience].append(mrl)

        modify_media_list(
            mrl,
            getattr(self, 'ml_' + music_or_ambience),
            getattr(self, 'mp_' + music_or_ambience),
            append=append,
            **kwargs
        )

    def rescan(self, music_or_ambience):
        '''Bring a playlist in line with its directories, without interrupting the current track.
        Returns how many files were added and removed, or None if no audio files were found'''
        mp = getattr(self, 'mp_' + music_or_ambience)
        ml = getattr(self, 'ml_' + music_or_ambience)

        found = []
        for directory in self.sources[music_or_ambience]:
            if os.path.isdir(directory):
                found += [os.path.normpath(path) for path in audio_file_dir_walk(directory)]
        # More likely an unmounted disk than an emptied collection, so leave the playlist alone
        if not found:
            return None

        old_media = [ml.item_at_index(i) for i in range(ml.count())]
        known = {media_file_path(media) for media in old_media}
        new_media = [self.i.media_new(path) for path in dict.fromkeys(found) if path not in known]
        for media in new_media:
            media.parse()

        # The parsing can take a while, so only look at what is playing now
        current = mp.get_media_player().get_media()
        position = ml.index_of_item(current) if current else -1
        keep = lambda media: not is_missing(media)
        if position < 0:
            playlist = [media for media in old_media if keep(media)]
            removed = len(old_media) - len(playlist)
            mix_in(new_media, playlist)
        else:
            # Everything else, in the order it will play
            upcoming = old_media[position + 1::] + old_media[:position:]
            others = [media for media in upcoming if keep(media)]
            # In repeat mode VLC needs the current track to stay at its position
            if getattr(self, music_or_ambience + '_repeat') and len(others) + len(new_media) < position:
                others = upcoming
            removed = len(upcoming) - len(others)
            mix_in(new_media, others)
            # VLC continues from the current track's position, so keep it there.
            # With fewer tracks than that it continues from the start, so the current one goes last
            split = max(len(others) - position, 0)
            before, after = others[split::], others[:split:]
            playlist = before + [old_media[position]] + after

        if new_media or removed:
            # Changing the list in use can stop the player, so swap in a new one
            new_list = self.i.media_list_new()
            for media in playlist:
                new_list.add_media(media)
            mp.set_media_list(new_list)
            setattr(self, 'ml_' + music_or_ambience, new_list)

        return len(new_media), removed

    def start_players(self):
        self.mp_vaudio.play()
        if self.config_data['startup_players']['music']:
            self.mp_music.play()
        if self.config_data['startup_players']['ambience']:
            self.mp_ambience.play()
        if self.config_data['startup_players']['clips']:
            self.toggle_clips()

    def toggle_clips(self, force_on=False, force_off=False):
        if force_on:
            self.clips_thread.clips_on = True
        elif force_off:
            self.clips_thread.clips_on = False
        else:
            self.clips_thread.clips_on = not self.clips_thread.clips_on

    def nice_quit(self):
        '''Exits threads safely. Fades out volume. Waits if a clip is currently playing.'''
        print('Quitting... Please wait')
        self.clips_thread.exit_program = True

        if self.clips_thread.clip_playing:
            print('waiting for clip to finish')
            while self.clips_thread.clip_playing:
                sleep(1)

        fade_volume_players(
            [self.mp_music.get_media_player(), self.mp_ambience.get_media_player()],
            [0, 0]
        )
        self.mp_vaudio.stop()
        self.mp_music.get_media_player().audio_set_volume(100)


######################################################################
#
#   5. Define ClipsThread Thread
#       Manages clip playing times
#
######################################################################
class Clips(Thread):
    '''Handles the intermittment playing of sound clips
    Fades down other players for 2 seconds, plays a randomly-selected clip, then fades
    the other plays back to their initial volume. If there is more than one clip
    available, then no clip will be repeated twice in a row'''
    # Handles the intermittent playing of sound clips
    def __init__(self, parent):
        super(Clips, self).__init__()
        self.mp_clips = parent.mp_clips
        self.mp_music = parent.mp_music
        self.mp_ambience = parent.mp_ambience
        self.clip_timing = parent.config_data['clip_timing']
        self.clips_dir = parent.config_data['audio_dirs']['clips']

        self.clips_on = False
        self.clip_schedule = None       # or Datetime object
        self.last_played_clip = None    # prevent same clip twice in a row, if > 1
        self.exit_program = False
        self.clip_playing = False

    def schedule_clip(self):
        offset = datetime.timedelta(minutes=int(normalvariate(
            self.clip_timing['clip_mean'],
            self.clip_timing['clip_std_deviation']
        )))
        self.clip_schedule = datetime.datetime.today() + offset
        if Debug:
            print('Clip scheduled: ' + str(self.clip_schedule))

    def play_clip(self):
        # 0. Select random clip
        # Make sure it is not last played clip if there is more than one
        self.clip_playing = True
        clips = os.listdir(self.clips_dir)
        if len(clips) > 1 and self.last_played_clip:
            clips.remove(self.last_played_clip)

        random_clip = choice(clips)
        self.last_played_clip = random_clip

        # 1. Lower main players volume
        fade_volume_players(
            [self.mp_music.get_media_player(), self.mp_ambience.get_media_player()],
            [65, 45]
        )

        # 2. Play voiceclip
        # Wait for it to finish
        clip = self.mp_clips.get_instance().media_new(os.path.join(self.clips_dir, random_clip))
        self.mp_clips.set_media(clip)
        self.mp_clips.audio_set_volume(100)
        self.mp_clips.play()

        sleep(0.5)
        while self.mp_clips.is_playing():
            sleep(0.5)

        # 3. Return main players volume
        fade_volume_players(
            [self.mp_music.get_media_player(), self.mp_ambience.get_media_player()],
            [100, 75]
        )
        self.clip_schedule = None
        self.clip_playing = False

    def run(self):
        while True:
            if self.exit_program:
                return
            elif self.clips_on:
                if not self.clip_schedule:
                    self.schedule_clip()
                elif datetime.datetime.today() > self.clip_schedule:
                    self.play_clip()
            elif self.clip_schedule:
                self.clip_schedule = None
            sleep(1)
