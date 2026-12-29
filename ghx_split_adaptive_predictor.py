"""Deterministic adaptive probability mixer; independent of entropy backend."""
from array import array

class Predictor:
    def __init__(self):
        self.base=array("H",[32768])*256
        self.position=array("H",[32768])*2048
        self.previous=array("H",[32768])*4096
        self.weights=[256,256,256]
        self.prefix=1
        self.prev=0
        self.index=0
        self.pending=None

    def predict(self):
        if self.pending is not None:
            raise ValueError("update required")
        keys=(self.prefix,(self.index&7)*256+self.prefix,
              (self.prev>>4)*256+self.prefix)
        tables=(self.base,self.position,self.previous)
        ps=[t[k] for t,k in zip(tables,keys)]
        p=sum(w*q for w,q in zip(self.weights,ps))//sum(self.weights)
        self.pending=(keys,ps)
        return max(1,min(65535,p))

    def update(self,bit):
        if bit not in (0,1) or self.pending is None:
            raise ValueError("invalid predictor update")
        keys,ps=self.pending
        target=65535 if bit else 0
        errors=[abs(target-p) for p in ps]
        mean=sum(errors)//3
        for i,(t,k,p) in enumerate(zip((self.base,self.position,self.previous),keys,ps)):
            delta=target-p
            step=(abs(delta)+31)//32
            t[k]=max(1,min(65535,p+(step if delta>0 else -step)))
            advantage=mean-errors[i]
            adjustment=abs(advantage)//1024
            if advantage<0:
                adjustment=-adjustment
            self.weights[i]=max(32,min(2048,self.weights[i]+adjustment))
        self.prefix=self.prefix*2+bit
        if self.prefix>=256:
            self.prev=self.prefix-256
            self.prefix=1
            self.index+=1
        self.pending=None
