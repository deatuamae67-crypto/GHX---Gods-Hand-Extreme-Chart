"""Experimental adaptive mixer codec using the existing GHX range encoder."""
from ghx_arithmetic import Encoder, MAX, MASK, TOP
from ghx_split_adaptive_predictor import Predictor

def probability_zero(model):
    return max(1,min(4095,(65536-model.predict())>>4))

def encode(data):
    if not 0<len(data)<=MAX:
        raise ValueError("invalid input size")
    model,coder=Predictor(),Encoder()
    for b in data:
        for shift in range(7,-1,-1):
            bit=(b>>shift)&1
            coder.bit(bit,probability_zero(model))
            model.update(bit)
    return coder.finish()

def decode(data,size):
    if not 0<size<=MAX or len(data)<5 or data[0]!=0:
        raise ValueError("invalid framing")
    code=int.from_bytes(data[1:5],"big")
    interval=MASK
    if code>=interval:
        raise ValueError("invalid initial state")
    pos=5
    model=Predictor()
    out=bytearray()
    for _ in range(size):
        b=0
        for _ in range(8):
            bound=(interval>>12)*probability_zero(model)
            bit=int(code>=bound)
            if bit:
                code-=bound
                interval-=bound
            else:
                interval=bound
            while interval<TOP:
                if pos>=len(data):
                    raise ValueError("truncated stream")
                interval<<=8
                code=(code<<8)|data[pos]
                pos+=1
            if code>=interval:
                raise ValueError("state outside interval")
            model.update(bit)
            b=(b<<1)|bit
        out.append(b)
    if pos!=len(data) or code!=0:
        raise ValueError("invalid terminal state")
    return bytes(out)
