import hashlib
import random
import unittest
import explicit_block_partition as p


def record(section,note):
    return p.REC.pack(section,len(note))+note


def inputs(records,span):
    for i in range(0,len(records),span):
        batch=records[i:i+span]
        yield b''.join(batch),len(batch)


def inspect(raw):
    pos=0;rows=[];keys=set()
    while pos<len(raw):
        section,n=p.REC.unpack_from(raw,pos);end=pos+8+n
        rows.append(raw[pos:end]);keys.add((section,raw[pos+8:end]));pos=end
    return rows,keys


class ExplicitBlockPartition(unittest.TestCase):
    def test_exact_stream(self):
        rng=random.Random(921)
        records=[record(i//500,('[%d,1,0]'%(rng.randrange(17))).encode()) for i in range(5003)]
        expected=hashlib.sha256(b''.join(records)).digest()
        for span in (1,127,1024,5003):
            for merge in (False,True):
                for target,keys in ((1024,17),(65536,3),(65536,4096)):
                    result=list(p.partition(inputs(records,span),target=target,key_limit=keys,merge=merge))
                    digest=hashlib.sha256();offset=0
                    for raw,n in result:
                        digest.update(raw);batch,vocab=inspect(raw)
                        self.assertEqual(len(batch),n);self.assertLessEqual(len(vocab),keys)
                        self.assertLessEqual(len(raw),target)
                        self.assertEqual(batch,records[offset:offset+n]);offset+=n
                    self.assertEqual(offset,len(records));self.assertEqual(digest.digest(),expected)

    def test_merge_and_boundaries(self):
        r=record(0,b'[0,1,0]');records=[r]*10000
        old=list(p.partition(inputs(records,100),target=65536))
        new=list(p.partition(inputs(records,100),target=65536,merge=True))
        self.assertEqual(len(old),100);self.assertEqual(len(new),3)
        self.assertEqual(b''.join(raw for raw,_ in new),b''.join(records))
        r2=record(1,b'[0,1,0]')
        self.assertEqual(list(p.partition([(r,1),(r2,1)],key_limit=1,merge=True)),[(r,1),(r2,1)])
        self.assertEqual(list(p.partition([],merge=True)),[])

    def test_large_record(self):
        r=record(0,b'x'*p.MAX_NOTE);s=record(0,b'[0,1,0]')
        self.assertEqual(list(p.partition([(s+r+s,3)],target=1024,merge=True)),[(s,1),(r,1),(s,1)])
        self.assertLessEqual(len(r),p.MAX_BLOCK)

    def test_default_parity(self):
        # Independent reproduction of the existing per-source chunks policy.
        def old(raw):
            start=pos=rows=0;keys=set()
            while pos<len(raw):
                section,n=p.REC.unpack_from(raw,pos);end=pos+8+n;key=(section,raw[pos+8:end])
                if rows and (end-start>p.DEFAULT_TARGET or (key not in keys and len(keys)==p.MAX_KEYS)):
                    yield raw[start:pos],rows
                    start=pos;rows=0;keys.clear()
                keys.add(key);rows+=1;pos=end
            if rows:yield raw[start:pos],rows
        records=[record(0,('[%d,1,0]'%i).encode()) for i in range(5003)]
        blocks=list(inputs(records,5003))+list(inputs([record(1,b'x'*900000)]*8,8))
        self.assertEqual(list(p.partition(blocks)),[pair for raw,_ in blocks for pair in old(raw)])

    def test_invalid(self):
        r=record(0,b'[0,1,0]')
        for kwargs in (dict(target=8),dict(target=p.MAX_BLOCK+1),dict(key_limit=0),dict(key_limit=4097),dict(merge=1)):
            with self.assertRaises(ValueError):list(p.partition([(r,1)],**kwargs))
        for blocks in ([(b'',0)],[(r,0)],[(r,2)],[(r+r,1)],[(r[:-1],1)],[(p.REC.pack(0,0),1)],[(r+b'x',1)],[(r,True)],[(bytearray(r),1)],[(record(0,b'x'*(p.MAX_NOTE+1)),1)]):
            with self.assertRaises(ValueError):list(p.partition(blocks,merge=True))

if __name__=='__main__':unittest.main()
