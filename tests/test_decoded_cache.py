"""Check exact decoded-cache keys and every physical record/checksum."""
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import ghx
import ghx_paged as paged
import ghx_grouped as grouped
import validate_ghx
import validate_paged
import redundancy_benchmark as fixture

class DecodedCacheTests(unittest.TestCase):
    def test_exact_cache_and_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"source.json";expected=fixture.fixture(src,400,"identical")
            paths={}
            for rev in (1,2):
                path=root/f"{rev}.ghx";ghx.pack(src,path,"fast",240,rev==2,False,400);paths[rev]=path
            for rev in (3,4,6):
                path=root/f"{rev}.ghx";paged.pack(src,path,"fast",240,4,True,400,False,rev>=4,1 if rev==6 else None);paths[rev]=path
            import train_models
            for rev in (5,7):
                path=root/f"{rev}.ghx";train_models.train(paths[rev-1],path,400,True);paths[rev]=path
            paths[8]=root/"8.ghx";grouped.reframe(paths[7],paths[8],(16,),400,True)
            for rev,path in paths.items():
                validator=validate_ghx if rev<3 else validate_paged
                a=validator.validate(path,400,reuse_decoded_blocks=False)
                b=validator.validate(path,400,reuse_decoded_blocks=True)
                self.assertEqual(a,b);self.assertEqual(a["record_sha256"],expected)
                reader=ghx.Reader if rev<3 else paged.PagedReader
                with reader(path) as r:
                    first=r.block_payload(0);second=r.block_payload(1)
                    self.assertEqual(first,second)
                    with patch.object(r,"decode_payload",wraps=r.decode_payload) as decode:
                        self.assertEqual(list(r.block_records(0)),list(r.block_records(1)))
                        self.assertEqual(decode.call_count,1)
                    offset=r.offsets[1]
                    # Alter the checksum of a repeated block only; cache must
                    # never substitute the previous block's checksum.
                    checksum_offset=offset+20 if rev<4 else offset+1+1+2
                bad=root/"bad.ghx";data=bytearray(path.read_bytes());data[checksum_offset]^=1;bad.write_bytes(data)
                with self.assertRaises(ValueError):validator.validate(bad,400)
                with reader(bad) as r:
                    list(r.block_records(0))
                    with self.assertRaises(ValueError):list(r.block_records(1))
                bad.unlink()
    def test_flat_empty_digest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"empty.json";dest=root/"empty.ghx"
            src.write_text('{"song":{"notes":[]}}');ghx.pack(src,dest,"fast")
            self.assertEqual(validate_ghx.validate(dest)["record_sha256"],hashlib.sha256(b"").hexdigest())
if __name__=="__main__":unittest.main()
