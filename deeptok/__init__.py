"""Deeptok turns a short script into a narrated vertical video with word-synced captions.

script    reads and checks script.json
markup    pronunciation, emphasis and pauses, translated for each speech service
providers speech: Piper (local), ElevenLabs, Inworld, Cartesia, Azure, and "silent" for layout work
voice     builds one voice track and the time of every word
compose   turns script and word times into a HyperFrames project (HTML)
listen    transcribes the voice track and compares it with the script
render    checks the layout and renders the MP4 with HyperFrames
"""

__version__ = "0.1.0"


class DeeptokError(Exception):
    """Something the user can fix. The command line prints the message without a traceback."""
