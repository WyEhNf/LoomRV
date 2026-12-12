"""Keep mapped netlists and generated SRAM libraries beside original STA reports."""
from pathlib import Path
import gzip
import hashlib
import json
import shutil

raw=Path(__file__).resolve().parent/"raw"
runs=Path("F:/CPU2026CourseRuns/backend-ablation-2026-12-09/s")
for path in sorted(raw.glob("*/ppa/result.json")):
    state=json.loads(path.read_text(encoding="utf-8"))
    if state["exit_code"]!=0:
        continue
    key=path.parent.parent.name
    source=runs/key/"synth/opt/mapped.v"
    archive=path.parent/"mapped.v.gz"
    if not archive.exists():
        temp=archive.with_suffix(".tmp")
        with source.open("rb") as src, temp.open("wb") as dst:
            with gzip.GzipFile(filename="mapped.v", mode="wb", fileobj=dst, mtime=0, compresslevel=4) as compressed:
                shutil.copyfileobj(src,compressed)
        temp.replace(archive)
    with gzip.open(archive,"rb") as netlist:
        assert hashlib.file_digest(netlist,"sha256").hexdigest()==state["mapped_netlist_sha256"],key
    report=json.loads((path.parent/"report.json").read_text(encoding="utf-8"))
    for item in report["libraries"]:
        lib=Path(item["path"])
        if lib.is_relative_to(runs):
            dst=path.parent/"sram_libs"/lib.name
            dst.parent.mkdir(exist_ok=True)
            if not dst.exists():
                shutil.copyfile(lib,dst)
            with dst.open("rb") as data:
                assert hashlib.file_digest(data,"sha256").hexdigest()==item["sha256"],str(dst)
    print(key,archive.stat().st_size)

