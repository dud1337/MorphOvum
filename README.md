```
            █████            
         ███     ███         
       ███         ███       
     ███             ███     
   ███                 ███   
  ██   ┌┬┐┌─┐┬─┐┌─┐┬ ┬   ██  
██     ││││ │├┬┘├─┘├─┤     ██
██     ┴ ┴└─┘┴└─┴  ┴ ┴     ██
███      _      ._ _      ███
  ███   (_)\/|_|| | |   ███  
    ███               ███    
       ███         ███       
          █████████          
v1.3.0                  202612
```
https://github.com/dud1337/MorphOvum/assets/5631021/1dd0269d-1658-47c0-bee9-66c4977dfbdc

## Table of Contents
* [About](#about)
* [TL;DR: Quickstart Guide](#tldr-quickstart-guide)
* [Admin Functionality](#admin-functionality)
* [Media Directories](#media-directories)
* [Listening in Jellyfin](#listening-in-jellyfin)
* [API Documentation](#api-documentation)
* [Other](#other)
    * [Sample Media Sources](#sample-media-sources)
    * [Key Module Documentation](#key-module-documentation)
    * [Python Requirements](#python-requirements)
    * [File Purposes](#file-purposes)
    * [Miscellaneous](#miscellaneous)
* [License](#license)



## About
Morph Ovum is a free and open source community radio service.

* HTTP streams your radio's audio
* No sound card and no desktop environment required
* 3 audio sources, which can each be turned on and off:
  * Music (*e.g. smooth jazz*)
  * Ambience (*e.g. distant thunderstorms*)
  * Clips: Approximately every n minutes, play an audio clip (*e.g. "you're listening to morph ovum!"*)
* Provides a [Flash-RESTful](https://flask-restful.readthedocs.io/en/latest/index.html)-based API for real-time control
* Provides a websocket for frontends to avoid polling
* Plays anything [VLC Media Player](https://www.videolan.org/vlc/) can play:
  * Your personal library
  * An [airsonic](https://github.com/airsonic/airsonic) playlist
  * An internet radio station
  * ...


## TL;DR: Quickstart Guide
0. Create a `docker-compose.yaml` file similar to
```yaml
services:
  morphovum:
    image: dud1337/morphovum
    restart: unless-stopped
    ports:
      - '8080:8080'
    environment:
      - MORPH_OVUM_PASSWORD=changeme      # set your own (8+ characters), it won't start with this one
      # - MORPH_OVUM_TRUSTED_PROXIES=1    # if you run another proxy (e.g. for HTTPS) in front
      - TZ=Europe/Zurich
    volumes:
      - /path/to/your/music:/fm/music
      - /path/to/your/ambience:/fm/ambience
      - /path/to/your/clips:/fm/clips
      - /path/to/your/playlists:/fm/playlists
      - data:/fm/data                          # keeps the song history
      # - /path/to/your/config_dir:/fm/conf    # holds a config.yaml, whose password is used instead

volumes:
  data:
```
The music and ambience directories each need at least one mp3, wav or flac file, or Morph Ovum won't start. To try it
without your own, use the ones in [`samples`](samples). The playlists directory must be writable by user id 1000 if you
want to save playlists.

1. To start your Morph Ovum server run
```
docker compose up -d
```
2. To listen, open `http://127.0.0.1:8080` in your browser or media player
```
mpv http://127.0.0.1:8080
```
Players that show a web page instead of playing need the stream's own address, `http://127.0.0.1:8080/listen.mp3`

3. To check the current music track
```
curl http://127.0.0.1:8080/api/music/currenttrack
{"err": false, "msg": "Krangu - Scratchy Funk", "data": {"track": "Krangu - Scratchy Funk", "is_playing": 1}}
```
4. To check the current ambience playlist
```
curl http://127.0.0.1:8080/api/ambience/currentplaylist
{"err": false, "msg": "...", "data": {"playlist": ["ambience/icmusic__thunderstorm_short.mp3", "ambience/lurpsis__lit_fireplace.mp3"], "is_playing": 1}}
```
5. To log in as admin (here the password is `correct horse`)
```
printf 'correct horse' | sha256sum
4104d36f8da2c254349f85836793ebe029e0c957063a34c91c2e9203187b5631  -
curl http://127.0.0.1:8080/api/admin
{"msg": "you are not admin", "data": false}
curl -c /tmp/morphovum_cookie -d "password_hash=4104d36f8da2c254349f85836793ebe029e0c957063a34c91c2e9203187b5631" http://127.0.0.1:8080/api/admin
{"msg": "ok!"}
curl -b /tmp/morphovum_cookie http://127.0.0.1:8080/api/admin
{"msg": "ok! you are admin", "data": true}
```
6. To play a directory or file from your music directory (`.` is all of it)
```
curl -b /tmp/morphovum_cookie -d "directory_or_file=." http://127.0.0.1:8080/api/music/lsp
{"err": false, "msg": "music set to: .", "data": null}
```


## Admin Functionality
**Docker docker-compose.yaml**
```
    environment:
      - MORPH_OVUM_PASSWORD=your-own-password
```
**Python config.yaml**
```yaml
# 1. Administration.
# admin_password: Sets password for admin commands
# 
admin_password: your-own-password
```
Morph Ovum does not start while the password is `changeme`. It needs at least 8 characters.

**Running behind another proxy**

If a proxy of yours (*e.g. Caddy or Traefik for HTTPS*) sits in front of Morph Ovum, set `MORPH_OVUM_TRUSTED_PROXIES=1`, or
`trusted_proxies: 1` in your `config.yaml`. Without it, all visitors share one login limit, so a stranger's wrong guesses can
lock you out for a minute. Leave it at 0 if visitors can also reach Morph Ovum directly, as they could then fake their address.
Use HTTPS for any instance that is reachable from the internet, since the login is readable on the way otherwise.

To create an admin session the user sends a POST request to the `/api/admin` resource with the SHA256
hash of the set password. See the [API Documentation](#api-documentation) and [Quickstart Guide](#tldr-quickstart-guide) for usage details.


## Media Directories
**Docker docker-compose.yaml**
```
    volumes:
      - /path/to/your/music:/fm/music
      - /path/to/your/ambience:/fm/ambience
      - /path/to/your/clips:/fm/clips
      - /path/to/your/playlists:/fm/playlists
      - data:/fm/data

volumes:
  data:
```
**Python config.yaml**
```
audio_dirs:
  music     : /path/to/your/music
  ambience  : /path/to/your/ambience
  clips     : /path/to/your/clips
playlist_dir: /path/to/your/playlists
data_dir: /path/to/your/data
```

| Directory | Purpose |
| ------ | ------ |
| music | Stores your music collection |
| ambience | Stores your ambience collection (*e.g. rainfall, rivers, wind, etcetera*) |
| clips | Stores your clips |
| playlists | Stores your playlists usually consisting of files in `music` directory or network resources |
| data | Keeps the last 100 songs, so that the song history survives restarts and updates. Optional. Can also be a directory of your own, which is created if missing and then belongs to user id 1000 |

Directories are searched for `mp3`, `wav`, `flac`, `m4a`, `ogg` and `opus` files. After adding or deleting files, call
`music/rescan` or `ambience/rescan` to update what is playing without a restart. The current track keeps playing.


## Listening in Jellyfin
Morph Ovum can be a station in [Jellyfin](https://jellyfin.org/):
1. In the Jellyfin dashboard, open Live TV, add a tuner device and choose *M3U Tuner*
2. Enter your Morph Ovum address followed by `/listen.m3u`, *e.g.* `https://radio.example.com/listen.m3u`
3. Save. The station shows up under Live TV > Channels once the guide has refreshed

Use an address that the Jellyfin server itself can reach, so not `127.0.0.1` if they run in separate containers. Don't enter
`/listen.mp3` there: Jellyfin accepts it, but its guide refresh then never finishes.


## API Documentation
The API listens by default on http://127.0.0.1:8080/api if ran via the above docker commands.

**POST requests**

| Resource | Argument | Flags | Function |
| ------ | ------ | ------ | ------ |
| `admin` | `password_hash` | | Sent a SHA256 hash of the admin password to obtain an admin session |
| `ambience/ls` | `directory` | `admin` | List the contents of a subdirectory in the ambience directory |
| `ambience/lsa` | `directory_or_file` | `admin` `busy` `patience` | Add and shuffle a file or the contents of a subdirectory in the ambience directory |
| `ambience/lsc` | `directory_or_file` | `admin` `busy` `patience` | Enqueue a file or the contents of a subdirectory in the music directory |
| `ambience/lsp` | `directory_or_file` | `admin` `busy` `patience` | Play a file or the contents of a subdirectory in the ambience directory |
| `ambience/wc` | `url` | `admin` `busy` `patience` | Enqueue the web resource in the ambience player |
| `ambience/wp` | `url` | `admin` `busy` `patience` | Play the web resource in the ambience player |
| `music/ls` | `directory` | `admin` | List the contents of a subdirectory in the music directory |
| `music/lsa` | `directory_or_file` | `admin` `busy` `patience` | Add and shuffle a file or the contents of a subdirectory in the music directory |
| `music/lsc` | `directory_or_file` | `admin` `busy` `patience` | Enqueue a file or the contents of a subdirectory in the music directory |
| `music/lsp` | `directory_or_file` | `admin` `busy` `patience` | Play a file or the contents of a subdirectory in the music directory |
| `music/wc` | `url` | `admin` `busy` `patience` | Enqueue the web resource in the music player |
| `music/wp` | `url` | `admin` `busy` `patience` | Play the web resource in the music player |
| `playlist/delete` | `playlist` | `admin` `patience` | Deletes a playlist from available playlists. An int n input will play the nth playlist |
| `playlist/lsp` | `playlist` | `admin` `patience` | Plays a playlist from available playlists. An int n input will play the nth playlist |
| `playlist/save` | `playlist` | `admin` `patience` | Save the current music playlist to the playlist's dir as an m3u |

**GET requests**

| Resource | Flags | Function |
| ------ | ------ | ------ |
| `ambience/currentplaylist` | | Return the currently playing ambience playlist |
| `ambience/currenttrack` | | Return the currently playing ambience track |
| `ambience/history` | | Returns up to 100 of the last played tracks for a player |
| `ambience/repeat` | `admin` `patience` | Toggle the repeat_mode of the music player |
| `ambience/rescan` | `admin` `busy` `patience` | Pick up new and deleted files in the directories the ambience player is playing from |
| `ambience/skip` | `admin` `busy` `patience` | Skip the current ambience track |
| `ambience/toggle` | `admin` `patience` | Toggle the playing of the ambience player |
| `clips/now` | `admin` `patience` | Schedule a clip to be played now |
| `clips/toggle` | `admin` | Toggle the playing of clips |
| `help` | | Return the available commands and their arguments, if any |
| `music/currentplaylist` | | Return the currently playing music playlist |
| `music/currenttrack` | | Return the currently playing music track |
| `music/history` | | Returns the last music tracks played (max 100) |
| `music/repeat` | `admin` `patience` | Toggle the repeat_mode of the music player |
| `music/rescan` | `admin` `busy` `patience` | Pick up new and deleted files in the directories the music player is playing from |
| `music/skip` | `admin` `busy` `patience` | Skip the currently playing music track |
| `music/toggle` | `admin` `patience` | Toggle the playing of the music player |
| `playlist/ls` | | Lists available playlists |

**Flags**

| Flag | Description |
| ------ | ------ |
| `admin` | Requires an admin cookie to be set |
| `patience` | Command is disallowed from being used too frequently (3 second rate limit) |
| `busy` | Makes the API busy until the task is complete |


## Other
### Local Development / Testing
For local development or testing without Docker:
```bash
# Install dependencies
pip install -r requirements.txt

# Run with sample media (included in repo)
cd src
python main.py -c ../dev-config.yaml
```
Then navigate to http://127.0.0.1:8139

### Sample Media Sources
1. Ambience
    * [icmusic - Thunderstorm 1](https://freesound.org/people/icmusic/sounds/37564/)
    * [lurpsis - Life Fireplace](https://freesound.org/people/lurpsis/sounds/444127/)
2. Music
	* "Book of Blade", "It's Chilli Dog Time!", and "Scratchy Funk" by [Krangu](https://krangu.bandcamp.com/releases)
	* If you'd like some of your music to be considered for sample Morph Ovum tracks, please create an issue
3. Clips
    * Created by [Viewtiful Media](https://www.fiverr.com/viewtifulmedia)

### Key Module Documentation
* [VLC api](https://www.olivieraubert.net/vlc/python-ctypes/doc/)
* [decorator](https://github.com/micheles/decorator/blob/master/docs/documentation.md)
* [Flash-RESTful](https://flask-restful.readthedocs.io/en/latest/index.html)

### Python Requirements
Obtained by docker container automatically. See `requirements.txt`.
```
asyncio
decorator
flask_limiter
flask_restful
python-vlc
pyyaml
requests
websockets
```

### File Purposes
| File | Purpose |
| ------ | ------ |
| `Dockerfile` | Prepares morph ovum container with nginx and supervisor |
| `docker-compose.yaml` | Morph Ovum container instance configuration |
| `requirements.txt` | Required python modules to pip install |
| `/src/confs/nginx.conf` | Nginx reverse proxy configuration |
| `/src/confs/pulse.pa`, `pulse-client.conf`, `pulse-daemon.conf` | PulseAudio configuration |
| `/src/confs/supervisord.conf` | Supervisor configuration to manage nginx, pulseaudio, and morphovum |
| `src/default-config.yaml` | Default player instance configuration file |
| `src/main.py` | File to run to start Morph Ovum |
| `src/io_functions.py` | Handles user input |
| `src/player_backend.py` | Defines audio players classes, threads, and their functions |
| `src/client_address.py` | Works out visitors' addresses for the per-visitor limits |
| `src/flask_resources.py` | Generate Flask Resources from io functions |
| `src/www/index.html` | Web UI main file |
| `src/www/js/` | Web UI JavaScript modules |
| `src/www/style.css` | Web UI CSS |
| `src/www/control_panel.html` | Control panel UI |
| `src/www/control_panel.js` | Control panel JavaScript |
| `src/www/api_data.json` | API metadata |
| `scripts/doc_generation.py` | Print README.md documentation and create `api_data.json` |

### Miscellaneous
* The name was <del>pilfered from</del> inspired by [Heretic 2](https://heretic.fandom.com/wiki/Morph_Ovum_(Spell)).


## License
Morph Ovum's code is available under the [MIT License](LICENSE). The files in `samples` belong to their creators, listed under
[Sample Media Sources](#sample-media-sources), and are not covered by it.
