import hashlib
import unittest
import explicit_id_profile_research as e
import extended_explicit_id_research as x
import compact_explicit_directory_research as c
import compact_explicit_dictionary_research as d
from test_explicit_id_profile import fixture


class CompactExplicitDictionary(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try: x.zstd(); x.brotli()
        except RuntimeError as exc: raise unittest.SkipTest(str(exc))

    def test_transform(self):
        keys=[e.U32.pack(s)+n for s,n in ((0,b'[1,2,3]'),(127,b'[1,2,4]'),(128,b'[1,2,4]'),(0xffffffff,b'[1,2,4,5]'))]
        canonical=b''.join(e.U32.pack(len(k))+k for k in keys)
        for variant in (0,1):
            wire=d.transform(keys,variant)
            self.assertEqual(d.restore(wire,len(canonical),len(keys),variant),canonical)
            for bad in (wire[:-1],wire+b'x',b'\x80\0'+wire[1:]):
                with self.assertRaises(ValueError):d.restore(bad,len(canonical),len(keys),variant)
        for n in (0,127,128,16384,0xffffffff): self.assertEqual(d.read_var(d.varint(n),0),(n,len(d.varint(n))))
        for bad in (b'',b'\x80\0',b'\x80'*5,b'\xff'*4+b'\x10'):
            with self.assertRaises(ValueError):d.read_var(bad,0)

    def test_payload(self):
        for k,kind in ((1,'cycle'),(2,'cycle'),(17,'rare'),(256,'uniform'),(4096,'rare')):
            raw,ids,keys=fixture(5003,k,kind); digest=hashlib.sha256(raw).digest()
            for parent,_ in c.candidates(raw,(256,4096,65536)):
                wire=d.compact(parent,len(raw)); old=c.View(parent,len(raw)); v=d.View(wire,len(raw))
                self.assertLessEqual(len(wire),len(parent));self.assertEqual(v.data,old.data);self.assertEqual(v.directory,old.directory)
                self.assertEqual(v.verify(digest),digest);self.assertEqual(d.decode(wire,len(raw)),raw)
                for p in range(v.pages):
                    self.assertEqual([e.id_at(v.page(p),i,v.width) for i in range(v.page_count(p))],ids[p*v.stride:p*v.stride+v.page_count(p)])
                for i in (0,255,256,len(ids)-1):self.assertEqual(v.record_at(i),keys[ids[i]])
                for bad in (wire[:-1],wire+b'x',b'GHE4'+wire[4:]):
                    with self.assertRaises(ValueError):d.decode(bad,len(raw))
                with self.assertRaises(ValueError):v.verify(bytes(32))
                with self.assertRaises(ValueError):v.record_at(0)

    def test_forced_transforms(self):
        raw,_,_=fixture(6000,256,'cycle'); parent,_=c.candidates(raw,(65536,))[0]; old=c.View(parent,len(raw))
        fields=list(e.HEAD.unpack_from(parent));start=e.HEAD.size+fields[7];fields[0]=d.MAGIC
        for variant in (0,1):
            plain=d.transform(old.keys,variant)
            options=[(0,bytes((variant,))+plain)]
            for mode in x.CODECS:
                stored=x.encode_single(mode,plain)
                if len(stored)<len(plain):options.append((mode,bytes((variant,))+d.varint(len(plain))+stored))
            for mode,body in options:
                fields[2]=d.FLAG|mode;fields[7]=len(body)
                wire=e.HEAD.pack(*fields)+body+parent[start:]
                self.assertEqual(d.decode(wire,len(raw)),raw)
                bad=wire[:e.HEAD.size]+b'\xff'+wire[e.HEAD.size+1:]
                with self.assertRaises(ValueError):d.decode(bad,len(raw))


if __name__=='__main__':unittest.main()
