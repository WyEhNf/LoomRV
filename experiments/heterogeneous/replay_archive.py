"""Independently compile and run a batch from an extracted source release."""
import argparse,datetime,json,os,subprocess,sys,tempfile,zipfile
from pathlib import Path
from build_model import DEFAULT_BUILD,EVIDENCE,save,setup,sha
from build_slot import slot

def check(path,base=DEFAULT_BUILD):
    folder=base/"portable-replay";folder.mkdir(parents=True,exist_ok=True)
    run=Path(tempfile.mkdtemp(prefix="verify-",dir=folder));arc=sha(path)
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None
        assert all((run/n).resolve().is_relative_to(run.resolve()) for n in z.namelist())
        z.extractall(run)
    spec=json.loads((run/"example.json").read_text());identity=json.loads((run/"verification.json").read_text())
    cmd=[sys.executable,str(run/"replay.py"),"--jobs","1"];env,vl=setup();cmd+=["--verilator",str(vl)]
    if os.name=="nt":cmd+=["--make-shell","C:/Git/usr/bin/sh.exe"]
    with slot(base):
        start=datetime.datetime.now(datetime.timezone.utc).isoformat()
        with (run/"build-and-test.log").open("w") as log:
            res=subprocess.run(cmd,cwd=run,env=env,stdout=log,stderr=subprocess.STDOUT)
    if res.returncode:raise RuntimeError(f"Archive replay exited {res.returncode}, see {run/'build-and-test.log'}")
    proof=json.loads((run/"replay-result.json").read_text())
    assert proof["pass"] and proof["source_measurement_sha256"]==spec["source_measurement_sha256"] and proof["cycles"]==spec["expected_measurement"]["cycles"]
    out={"archive":path.name,"archive_sha256":arc,"started_utc":start,"ended_utc":datetime.datetime.now(datetime.timezone.utc).isoformat(),
         "model":identity["tag"],"complete_physical_netlist_sha256":identity["netlist_sha256"],"source_measurement":spec["source_name"],
         "fresh_extracted_directory":str(run),"standalone_replay":proof,"compiler_log_sha256":sha(run/"build-and-test.log"),
         "fresh_simulator_sha256":sha(run/"obj"/("sim_cluster.exe" if os.name=="nt" else "sim_cluster"))}
    save(EVIDENCE/"packaging"/(path.stem+".json"),out);print("Validated extracted archive",out["archive"],proof["cycles"],flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("archive",type=Path);check(p.parse_args().archive.resolve())
