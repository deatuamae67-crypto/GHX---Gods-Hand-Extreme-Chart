import os
from pathlib import Path
import tempfile
import unittest
from ordinal_file_identity import signature_fd, signature_path


class OrdinalFileIdentity(unittest.TestCase):
    def test_path_handle_and_hardlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/"source";alias=root/"alias";other=root/"other"
            source.write_bytes(b"same contents");other.write_bytes(b"same contents")
            os.link(source,alias)
            with source.open("rb") as a,alias.open("rb") as b,other.open("rb") as c:
                sa=signature_fd(a.fileno());sb=signature_fd(b.fileno())
                self.assertEqual(sa,signature_path(source))
                self.assertEqual(sa,sb)
                self.assertEqual(sa,signature_path(alias))
                self.assertNotEqual(sa[:2],signature_fd(c.fileno())[:2])
                self.assertEqual(sa[2],len(b"same contents"))

    def test_same_size_mutation_and_truncation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"source";path.write_bytes(b"before")
            original=signature_path(path)
            st=path.stat()
            path.write_bytes(b"after!")
            os.utime(path,ns=(st.st_atime_ns,st.st_mtime_ns+2_000_000_000))
            modified=signature_path(path)
            self.assertEqual(original[:3],modified[:3])
            self.assertNotEqual(original,modified)
            with path.open("rb") as f:
                self.assertEqual(modified,signature_fd(f.fileno()))
            path.write_bytes(b"x")
            self.assertEqual(signature_path(path)[2],1)
            self.assertNotEqual(signature_path(path),modified)

if __name__=="__main__":unittest.main()
