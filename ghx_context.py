"""Higher-order binary context interpolation, codec 20 local substream.

Six contexts (orders 0..5). Counts are bounded and deterministic; all
input bytes are encoded independently, with no repeat instructions.
"""
from ghx_arithmetic import Encoder,MAX,MASK,TOP

MASK64=(1<<64)-1
TABLE=65536
MAX_SEARCH=16384


class Model:
    def __init__(self):
        self.zeros=[bytearray(n) for n in (256,TABLE,TABLE,TABLE,TABLE,TABLE)]
        self.ones=[bytearray(n) for n in (256,TABLE,TABLE,TABLE,TABLE,TABLE)]
        self.history=0
        self.length=0

    def predict(self,prefix):
        h=self.history
        keys=[prefix]
        if self.length:
            keys.append(((h&255)<<8)|prefix)
        for order in range(2,min(5,self.length)+1):
            x=h&((1<<(8*order))-1)
            k=((x*0x9E3779B185EBCA87+prefix*0xC2B2AE3D27D4EB4F)&MASK64)>>48
            keys.append(k)
        p=2048
        for i,k in enumerate(keys):
            z,o=self.zeros[i][k],self.ones[i][k]
            p=(4*p+4096*z)//(4+z+o)
        return max(1,min(4095,p)),keys

    def update(self,keys,bit):
        for i,k in enumerate(keys):
            z,o=self.zeros[i][k],self.ones[i][k]
            if z+o>=64:z=(z+1)//2;o=(o+1)//2
            self.zeros[i][k]=z+(not bit)
            self.ones[i][k]=o+bit

    def finish_byte(self,byte):
        self.history=((self.history<<8)|byte)&((1<<40)-1)
        self.length=min(5,self.length+1)


def encode(data):
    if not 0<len(data)<=MAX:raise ValueError("invalid context input size")
    model=Model();coder=Encoder()
    for byte in data:
        prefix=1
        for shift in range(7,-1,-1):
            bit=(byte>>shift)&1;p,keys=model.predict(prefix)
            coder.bit(bit,p);model.update(keys,bit);prefix=2*prefix+bit
        model.finish_byte(byte)
    return coder.finish()


def decode(data,size):
    if not 0<size<=MAX or len(data)<5 or data[0]!=0:raise ValueError("invalid context framing")
    code=int.from_bytes(data[1:5],"big");width=MASK;pos=5
    if code>=width:raise ValueError("invalid context state")
    model=Model();out=bytearray()
    for _ in range(size):
        prefix=1
        while prefix<256:
            p,keys=model.predict(prefix);cut=(width>>12)*p
            bit=int(code>=cut)
            if bit:code-=cut;width-=cut
            else:width=cut
            while width<TOP:
                if pos>=len(data):raise ValueError("truncated context stream")
                width<<=8;code=(code<<8)|data[pos];pos+=1
            if code>=width:raise ValueError("invalid context interval")
            model.update(keys,bit);prefix=2*prefix+bit
        byte=prefix-256;out.append(byte);model.finish_byte(byte)
    if pos!=len(data) or code!=0:raise ValueError("invalid context termination")
    return bytes(out)
