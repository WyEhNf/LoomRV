"""Read effective values after real Yosys elaboration, including inherited RTL
defaults. Stream its generated JSON so a full-chip design need not fit in Python.
"""
import argparse,json,re
from pathlib import Path
from build_model import DEFAULT_BUILD,EVIDENCE,profile,save,sha
def parse(file):
    module=None;parameters={};owners={};cell=None;in_cells=False;buf=None
    with file.open(encoding="utf8") as stream:
        for line in stream:
            if buf is not None:
                if line.startswith("      }"):
                    parameters[module]=json.loads("{\n"+"".join(buf).rstrip().rstrip(",")+"\n}");buf=None
                else:buf.append(line)
                continue
            if line.startswith('    "') and line.rstrip().endswith(" {"):
                module=json.loads(line.strip()[:-3]);in_cells=False;cell=None
            # Yosys may put a single override after the original module name,
            # or place a specialization hash before it for larger overrides.
            if module and "hetero_cpu_tile" in module.split("\\") and line.startswith('      "parameter_default_values": {'):
                buf=[]
            if module!="student_top":continue
            if line.startswith('      "cells": {'):in_cells=True
            elif in_cells and line.startswith("      }"):in_cells=False
            if in_cells:
                if line.startswith('        "') and line.rstrip().endswith(" {"):cell=json.loads(line.strip()[:-3])
                elif cell and re.fullmatch(r"tile\d*",cell) and line.startswith('          "type":'):
                    owners[cell]=json.loads(line.split(":",1)[1].strip().rstrip(","));cell=None
    if not owners or not parameters:raise ValueError((file,owners,list(parameters)))
    return {instance:{k:(int(v,2) if re.fullmatch("[01]+",v) else v) for k,v in parameters[kind].items()} for instance,kind in owners.items()}
def tile(name,base=DEFAULT_BUILD):
    file=base/"physical"/("shared-tile-"+name)/"synth/opt/elaborated.json"
    resolved=parse(file)["tile"]
    for k,v in profile(name).items():assert resolved[k]==v,(k,resolved[k],v)
    save(EVIDENCE/"parameters"/(name+".json"),{"profile":name,"elaboration_sha256":sha(file),"resolved":resolved,"explicit_overrides":profile(name)})
    return resolved
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("models",nargs="+");x=a.parse_args()
    for m in x.models:
        r=tile(m);print(m,len(r),{k:r[k] for k in ["FE_WIDTH","BE_WIDTH","ROB_ENTRIES","ICACHE_LOOP_LINES","DCACHE_LINES","FETCH_QUEUE_DEPTH"]})
