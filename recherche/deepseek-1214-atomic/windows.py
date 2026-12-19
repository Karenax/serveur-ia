"""Low-frequency Windows performance counters for system-wide contention."""
import ctypes as C
from ctypes import wintypes as W
import json
import sys
import time
from pathlib import Path
import psutil

dll=C.WinDLL("pdh")
query=W.HANDLE()
def success(status):
    return status==0
if not success(dll.PdhOpenQueryW(None,0,C.byref(query))):raise OSError("PdhOpenQueryW")
paths={
    "cpu_MHz":r"\Processor Information(_Total)\Processor Frequency",
    "cpu_perf_pct":r"\Processor Information(_Total)\% Processor Performance",
    "context_switches_s":r"\System\Context Switches/sec",
    "system_cache_bytes":r"\Memory\Cache Bytes",
    "standby_normal_bytes":r"\Memory\Standby Cache Normal Priority Bytes",
    "available_bytes":r"\Memory\Available Bytes",
    "page_reads_s":r"\Memory\Page Reads/sec",
    "page_writes_s":r"\Memory\Page Writes/sec",
    "physical_disk2_read_s":r"\PhysicalDisk(2 H:)\Avg. Disk sec/Read",
    "physical_disk3_read_s":r"\PhysicalDisk(3 D:)\Avg. Disk sec/Read",
    "physical_disk2_queue":r"\PhysicalDisk(2 H:)\Current Disk Queue Length",
    "physical_disk3_queue":r"\PhysicalDisk(3 D:)\Current Disk Queue Length",
}
handles={}
for key,path in paths.items():
    handle=W.HANDLE()
    if success(dll.PdhAddEnglishCounterW(query,path,0,C.byref(handle))):handles[key]=handle
class Value(C.Structure):
    _fields_=[("status",W.DWORD),("value",C.c_double)]
out=Path(__file__).with_name("windows.jsonl")
parent=psutil.Process(int(sys.argv[1])) if len(sys.argv)>1 else None
try:
    dll.PdhCollectQueryData(query)
    while parent is None or parent.is_running():
        time.sleep(2)
        dll.PdhCollectQueryData(query)
        row={"ts":time.time()}
        for name,handle in handles.items():
            value=Value()
            if success(dll.PdhGetFormattedCounterValue(handle,0x00000200,None,C.byref(value))) and value.status in (0,1):
                row[name]=round(value.value,6)
        if parent is None:
            print(row)
            break
        with out.open("a",encoding="utf-8") as f:f.write(json.dumps(row)+"\n")
finally:dll.PdhCloseQuery(query)
