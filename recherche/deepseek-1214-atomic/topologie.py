"""Read Windows processor masks, NUMA nodes and L3 groups; no affinity changes."""
import ctypes as C
import json
import struct
from pathlib import Path
k=C.WinDLL("kernel32",use_last_error=True)
size=C.c_ulong()
k.GetLogicalProcessorInformationEx(0xffff,None,C.byref(size))
buffer=C.create_string_buffer(size.value)
if not k.GetLogicalProcessorInformationEx(0xffff,buffer,C.byref(size)):
    raise C.WinError(C.get_last_error())
raw=buffer.raw
def cpus(offset):
    mask=struct.unpack_from("<Q",raw,offset)[0]
    return [i for i in range(64) if mask>>i & 1]
result={"cores":[],"nodes":[],"l3":[]}
p=0
while p<size.value:
    rel,n=struct.unpack_from("<II",raw,p)
    if rel==0:result["cores"].append(cpus(p+32))
    if rel==1:result["nodes"].append({"node":struct.unpack_from("<I",raw,p+8)[0],"cpus":cpus(p+32)})
    if rel==2 and raw[p+8]==3:
        result["l3"].append({"bytes":struct.unpack_from("<I",raw,p+12)[0],"cpus":cpus(p+40)})
    p+=n
path=Path(__file__).with_name("topologie.json")
path.write_text(json.dumps(result,indent=2),encoding="utf-8")
print(result)
