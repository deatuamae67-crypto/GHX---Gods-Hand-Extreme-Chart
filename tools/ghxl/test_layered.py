from writer import Writer
from layered import Index
from tempfile import TemporaryDirectory
from pathlib import Path
import zstandard as z,struct
with TemporaryDirectory() as d:
    p=Path(d)/'test-layered.ghx'
    with p.open('wb') as f:
        w=Writer(f,dict(song=dict(notes=[dict(sectionNotes=[dict(__gh_stream=0)])]),types=['Alt']))
        w.taps(0,0,[(0,1),(0,1),(31,7)])
        w.extended(0,[(1000,3,200,1,1)])
    ix=Index(p)
    assert ix.total==4 and ix.peak()==3 and ix.at(2)[1][1]==31/1024
    assert ix.at(0)[1]==ix.at(1)[1] and ix.at(0)!=ix.at(1)
    assert ix.at(3)[1]==[0,1000,3,200,1,1]
    orig=p.read_bytes()
    C=z.ZstdCompressor().compress
    for last in [1,2]:
        x=C(C(bytes([1,1]))+C(bytes([last,last])))
        p.write_bytes(orig+struct.pack('<HBHId',0,1,2,len(x),1500)+x)
        if last==1:assert Index(p).total==8
        else:
            try: Index(p)
            except ValueError:pass
            else:raise AssertionError('unequal frames accepted')
print('OK')
