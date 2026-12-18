"""Raw LZMA2 with an implicit, bounded dictionary derived from decoded size."""
import lzma

MAX=8<<20


def dictionary(n):
    if not 0<n<=MAX:raise ValueError("invalid raw LZMA2 size")
    return max(4096,1<<(n-1).bit_length())


def encode(data,preset=6):
    return lzma.compress(data,format=lzma.FORMAT_RAW,
                         filters=[{"id":lzma.FILTER_LZMA2,"dict_size":dictionary(len(data)),
                                   "preset":preset}])


def candidates(data):
    return min((encode(data,p) for p in (3,6,6|lzma.PRESET_EXTREME)),key=len)


def short_columns(data):
    """Try small literal contexts on predictive columns using the standard dictionary."""
    if not 0 < len(data) <= 256 << 10:
        return
    for lc in (1, 0):
        yield lzma.compress(data, format=lzma.FORMAT_RAW, filters=[{
            "id": lzma.FILTER_LZMA2, "dict_size": dictionary(len(data)),
            "preset": 6 | lzma.PRESET_EXTREME, "lc": lc, "lp": 0, "pb": 0,
        }])


def decode(data,n):
    if not 0<len(data)<=MAX:raise ValueError("invalid raw LZMA2 payload size")
    try:
        stream=lzma.LZMADecompressor(format=lzma.FORMAT_RAW,
                      filters=[{"id":lzma.FILTER_LZMA2,"dict_size":dictionary(n)}])
        result=stream.decompress(data,max_length=n+1)
    except lzma.LZMAError as e:
        raise ValueError("invalid raw LZMA2 stream") from e
    if len(result)!=n or not stream.eof or stream.unused_data:
        raise ValueError("raw LZMA2 extent or termination mismatch")
    return result
