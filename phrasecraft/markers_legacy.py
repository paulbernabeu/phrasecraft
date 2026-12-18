"""Serato Markers_ (legacy, MP3/WAV): 14 entries x 22 bytes after 6-byte header; Serato reads pads 1-5 from it.
Entry: set(1: 00/7f) start(4 serato32) endset(1) end(4) 00 7f*5, color(4 serato32 @16), type(1 @20), locked(1)."""
import struct


def s32dec(b):
    return ((b[0] & 0x7f) << 21) | ((b[1] & 0x7f) << 14) | ((b[2] & 0x7f) << 7) | (b[3] & 0x7f)

def s32enc(v):
    return bytes([(v >> 21) & 0x7f, (v >> 14) & 0x7f, (v >> 7) & 0x7f, v & 0x7f])

def entries(m_):
    n = struct.unpack('>I', m_[2:6])[0]
    return [bytes(m_[6 + i * 22: 6 + i * 22 + 22]) for i in range(n)]


def decode(e):
    if e[0] == 0x7f: return None
    return dict(ms=s32dec(e[1:5]), color=s32dec(e[16:20]).to_bytes(3, "big").hex(), type=e[20])

def make(template, ms, color_hex):
    """Filled cue entry built from an existing filled entry (keeps Serato's own bytes for the rest)."""
    e = bytearray(template)
    e[0] = 0x00; e[1:5] = s32enc(ms); e[16:20] = s32enc(int(color_hex, 16))
    return bytes(e)
