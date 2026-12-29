"""Experimental block integrity; hashes require a trusted directory for authenticity."""
import hashlib
import hmac
import struct

def block_digest(ordinal, data):
    if not 0 <= ordinal < 1<<64:
        raise ValueError("invalid block ordinal")
    return hashlib.sha256(b"GHX-trial-block\x00"+struct.pack("<QQ",ordinal,len(data))+data).digest()

def verify_block(ordinal,data,expected):
    if len(expected)!=32 or not hmac.compare_digest(block_digest(ordinal,data),expected):
        raise ValueError("block integrity mismatch")
    return data
