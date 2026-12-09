"""Synthetic seeds for native lexical JSON and edit-plan parsing."""
import argparse
from pathlib import Path
import json

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("corpus",type=Path);a=p.parse_args()
    a.corpus.mkdir(parents=True,exist_ok=True)
    notes=[b'[0,0,0]',b'[-0.000,3,1E-20,"normal",{"a":[true,null]}]',
           b'[1e9999,3,0]',br'[1,0,0,"\uD83D\uDE00"]',
           br'[1,0,0,"\uD800"]',b'[1,0,0,{"x":1,"x":2}]',
           b'[0,0,0,'+b'['*128+b'0'+b']'*128+b']',
           b'[0,0,0]\0',b'[0,0.0,0]',b'[0,0,0,1e+]']
    plans=[b'{"operations":[]}',
           b'{"operations":[{"op":"insert","index":18446744073709551615,"section":4294967295,"note":[1,0,0]}]}',
           b'{"operations":[{"op":"delete","index":0}]}',
           b'{"operations":[{"op":"replace","index":1,"section":0,"note":[-0,0,0]}]}',
           b'{"operations":[{"op":"delete","index":18446744073709551616}]}',
           b'{"operations":[{"op":"insert","index":0,"section":4294967296,"note":[1,0,0]}]}',
           b'{"operations":[{"op":"delete","index":0,"index":1}]}',
           b'{"operations":[{"op":"delete","index":0},]}']
    for mode,cases in enumerate((notes,plans)):
        for i,data in enumerate(cases):(a.corpus/f"{mode}-{i}").write_bytes(bytes([mode])+data)
    print(json.dumps({"json_parser_seeds":len(notes)+len(plans)}),flush=True)
if __name__=="__main__":main()
