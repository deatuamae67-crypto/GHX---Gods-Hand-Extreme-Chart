"""Experimental word container, deliberately not a GHX production version."""
import struct
from ghx_split_writer_trial import write_payload
from ghx_split_file_trial import FileWords
from ghx_split_offset_trial import MAX_BLOCKS

HEADER=struct.Struct("<4sIQQI")
from ghx_split_index_selector import encode_directory
from ghx_split_offset_trial import OffsetDirectory

MAGIC=b"GXT2"
LEGACY=b"GXT1"

def write_container(stream,words,*,block_words=1024,workers=1,window=4):
    stream.seek(0)
    stream.write(bytes(HEADER.size))
    meta=write_payload(stream,words,block_words=block_words,workers=workers,window=window)
    old=OffsetDirectory(meta["directory"],meta["payload_bytes"])
    directory=encode_directory(old.span(i)[1] for i in range(old.count))
    tail=directory+meta["digests"]
    if stream.write(tail)!=len(tail):
        raise OSError("short directory write")
    end=stream.tell()
    stream.seek(0)
    header=HEADER.pack(MAGIC,block_words,meta["count"],meta["payload_bytes"],len(directory))
    if stream.write(header)!=len(header):
        raise OSError("short header write")
    stream.truncate(end)
    stream.seek(end)

def open_container(stream,*,cache_words=4096):
    stream.seek(0)
    raw=stream.read(HEADER.size)
    if len(raw)!=HEADER.size:
        raise ValueError("truncated header")
    magic,block_words,count,payload_bytes,directory_bytes=HEADER.unpack(raw)
    if magic not in (MAGIC,LEGACY) or not 1<=block_words<=65536:
        raise ValueError("invalid container header")
    blocks=(count+block_words-1)//block_words
    if blocks>MAX_BLOCKS or (magic==LEGACY and directory_bytes!=4+8*(blocks+1)) or (magic==MAGIC and not 1<=directory_bytes<=5+8*(blocks+1)):
        raise ValueError("invalid directory dimensions")
    stream.seek(0,2)
    if stream.tell()!=HEADER.size+payload_bytes+directory_bytes+32*blocks:
        raise ValueError("container size mismatch")
    stream.seek(HEADER.size+payload_bytes)
    directory=stream.read(directory_bytes)
    digests=stream.read(32*blocks)
    return FileWords(stream,directory,payload_start=HEADER.size,
                     payload_bytes=payload_bytes,count=count,block_words=block_words,
                     cache_words=cache_words,digests=digests,adaptive_directory=(magic==MAGIC))
