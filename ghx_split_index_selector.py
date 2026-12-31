"""Experimental adaptive directory selection."""
from itertools import islice
from ghx_split_offset_trial import pack_offsets,OffsetDirectory,MAX_BLOCKS
from ghx_split_compact_offsets import encode_offsets as compact,CompactOffsets
from ghx_split_elias_trial import encode_offsets as elias,EliasOffsets

def encode_directory(lengths):
    lengths=list(islice(lengths,MAX_BLOCKS+1))
    if len(lengths)>MAX_BLOCKS:
        raise ValueError("directory budget exceeded")
    candidates=[bytes([tag])+encoder(lengths)
                for tag,encoder in enumerate((pack_offsets,compact,elias))]
    return min(candidates,key=len)

def open_directory(data,total):
    if not data or data[0]>2:
        raise ValueError("unknown directory encoding")
    return (OffsetDirectory,CompactOffsets,EliasOffsets)[data[0]](data[1:],total)
