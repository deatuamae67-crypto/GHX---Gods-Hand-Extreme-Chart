"""Read-only bounded ordinal index slice, independent of chart codecs."""
import os


def require(ok,message):
    if not ok:raise ValueError(message)


class Slice:
    """Read-only, bounded relative-offset view over an independent descriptor."""
    def __init__(self,path,start,size):
        self.file=open(path,"rb");self.start=start;self.size=size;self.pos=0
        try:
            require(0<=start and 0<=size and start+size<=os.fstat(self.file.fileno()).st_size,"slice bounds")
        except BaseException:
            self.file.close();raise
    def fileno(self):return self.file.fileno()
    def tell(self):return self.pos
    def close(self):self.file.close()
    def seek(self,pos):
        require(type(pos) is int and 0<=pos<=self.size,"slice seek bounds")
        self.pos=pos;return pos
    def read(self,n):
        require(type(n) is int and n>=0,"slice read bounds")
        self.file.seek(self.start+self.pos)
        data=self.file.read(min(n,self.size-self.pos));self.pos+=len(data)
        return data
