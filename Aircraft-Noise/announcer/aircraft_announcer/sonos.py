"""Plays a spoken clip on the Sonos speaker with SoCo.

The Pi serves the clip over HTTP and the speaker plays it. What was playing is saved first
and restored afterwards. Spotify Connect and AirPlay cannot be restarted this way.

"""

import functools
import http.server
import logging
import socket
import threading
import time
import wave
import soco
from soco.snapshot import Snapshot

log = logging.getLogger("announcer")


def local_ip_for(remote_ip):
    """The local network address of this machine that the speaker can reach."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect((remote_ip, 1400))
        return s.getsockname()[0]


def clip_seconds(path):
    try:
        with wave.open(str(path)) as w:
            return w.getnframes() / w.getframerate()
    except (wave.Error, EOFError, OSError):
        return 5.0


class ClipServer:
    """Serves the clips folder over HTTP for the speaker to fetch."""

    def __init__(self, directory, port):
        class Handler(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *args):
                pass

        class Server(http.server.ThreadingHTTPServer):
            def handle_error(self, request, client_address):
                pass    # the Sonos often drops a connection and fetches the file again

        handler = functools.partial(Handler, directory=str(directory))
        self.server = Server(("0.0.0.0", port), handler)
        self.port = port
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


class Speaker:
    def __init__(self, ip, clip_server):
        self.ip = ip      # None means find one on the network each time
        self.clips = clip_server

    def play(self, clip, volume, restore=True):
        """Plays a clip from the clip server's folder. Returns the time the speaker took it,
                or None if it did not.
                With restore it waits for the clip to finish and puts back what was playing.
                Without it the clip starts straight away and nothing is put back.
        """
        try:
            speaker = soco.SoCo(self.ip) if self.ip else soco.discovery.any_soco()
            if speaker is None:
                log.warning("no Sonos speaker found on the network")
                return None
            speaker = speaker.group.coordinator
            snap = Snapshot(speaker)
            if restore:
                snap.snapshot()
            speaker.volume = volume
            speaker.play_uri(f"http://{local_ip_for(speaker.ip_address)}:{self.clips.port}/"
                             f"{clip.name}", title="Aircraft announcer")
            started = time.time()
            if restore:
                time.sleep(clip_seconds(clip) + 1)
                snap.restore()
            return started
        except Exception as e:     # network or speaker errors, so skip this announcement
            log.warning("Sonos: %s", e)
            return None
