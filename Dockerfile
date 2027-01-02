FROM debian:trixie-slim

LABEL org.opencontainers.image.source="https://github.com/dud1337/morphovum"
LABEL org.opencontainers.image.url="https://hub.docker.com/r/dud1337/morphovum"
LABEL org.opencontainers.image.authors="dud1337"

#            █████            
#         ███     ███         
#       ███         ███       
#     ███             ███     
#   ███                 ███   
#  ██   ┌┬┐┌─┐┬─┐┌─┐┬ ┬   ██  
#██     ││││ │├┬┘├─┘├─┤     ██
#██     ┴ ┴└─┘┴└─┴  ┴ ┴     ██
#███      _      ._ _      ███
#  ███   (_)\/|_|| | |   ███  
#    ███               ███    
#       ███         ███       
#          █████████          
#

USER root
EXPOSE 8080

# Install VLC, Pulse Audio, nginx, and supervisor
RUN apt-get update \
    && apt-get install -y ca-certificates tzdata pulseaudio pulseaudio-utils vlc python3-pip nginx supervisor \
    && rm -rf /var/lib/apt/lists/*

# The user that PulseAudio and Morph Ovum run as. Keep uid 1000, so that
# playlist directories mounted from the host stay writable
ENV HOME=/home/pulseaudio
RUN useradd --uid 1000 --create-home --home-dir $HOME --shell /bin/sh pulseaudio
COPY src/confs/pulse.pa /etc/pulse/default.pa
COPY src/confs/pulse-client.conf /etc/pulse/client.conf.d/morphovum.conf
COPY src/confs/pulse-daemon.conf /etc/pulse/daemon.conf.d/morphovum.conf

# Prepare base directory
RUN mkdir /fm

# Python 3 depenendcies
COPY requirements.txt /fm/requirements.txt
RUN python3 -m pip install -r /fm/requirements.txt --break-system-packages

# Provide morphovum source code
ADD src /fm/src
COPY res/MorphOvum.gif /fm/src/www/MorphOvum.gif
COPY entrypoint.sh /fm/entrypoint.sh
RUN chmod +x /fm/entrypoint.sh

# Copy nginx and supervisor configurations from src/confs
COPY src/confs/nginx.conf /etc/nginx/nginx.conf
COPY src/confs/supervisord.conf /etc/supervisor/conf.d/supervisord.conf

# Prepare subdirectories
RUN mkdir /fm/ambience /fm/clips /fm/music /fm/playlists /fm/data /fm/conf
# Only playlists and data are written to. The program and its config stay read-only to the app
RUN chmod -R a+rX /fm \
    && chown pulseaudio:pulseaudio /fm/playlists /fm/data

# Sync time
RUN date

# Create log directories for supervisor
RUN mkdir -p /var/log/supervisor /var/log/nginx

# Set working directory
WORKDIR "/fm/src"

# Use supervisor to manage all services (nginx, pulseaudio, morphovum)
ENTRYPOINT ["/usr/bin/supervisord", "-c", "/etc/supervisor/conf.d/supervisord.conf"]
