"""Shared resource policy, not a wire-format restriction."""
import os
import sys

DEFAULT_MANIFEST_BYTES=64<<20
COMPRESSED_MANIFEST_MAX=(1<<32)-1

def manifest_budget():
    text=os.environ.get("GHX_MAX_MANIFEST_BYTES")
    if text is None:return DEFAULT_MANIFEST_BYTES
    if not text or len(text)>20 or any(ch not in "0123456789" for ch in text):
        raise ValueError("GHX_MAX_MANIFEST_BYTES must be a positive decimal byte count")
    n=int(text)
    if not 1<=n<=sys.maxsize-1:
        raise ValueError("GHX_MAX_MANIFEST_BYTES exceeds process addressable range")
    return n
