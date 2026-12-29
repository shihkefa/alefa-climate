"""Host tests for the v0.7.12 source bundle. No serial port is opened."""
from pathlib import Path
import argparse, subprocess, os, sys
q=Path(__file__).resolve().parent
ap=argparse.ArgumentParser(description=__doc__)
ap.add_argument("--compiler",default="g++")
ap.add_argument("--out",type=Path,default=q.parents[1]/"validation")
ap.add_argument("--only",nargs="*")
args=ap.parse_args()
out=args.out.resolve()
out.mkdir(exist_ok=True,parents=True)
py=[sys.executable,"-B","-X","utf8"]
failed=[]
checks={"uart":"uart_workflow_0623_check","fan":"fan_portal_regression_0623_check",
        "mijia":"mijia_079_check","gree_check":None,"midea_check":None,
        "protocol":"protocol_0618_check","services":"service_semantics_0618_check",
        "identity":"identity_0624_check","wifi":"wifi_policy_check","led":"led_policy_0623_check",
        "mhi_check":None,"fujitsu_check":None,"test_ap_dns":None,"boot":"test_boot74",
        "mqtt_settings_check":None, "mqtt_state_check":None, "mqtt_runtime":"loopback"}
checks.update({name:"node" for name in ("check_dh_portal","check_mqtt_portal","check_wifi_portal","check_mhi_portal","check_fujitsu_portal","check_gree_midea_portal")})
for name,script in checks.items():
    if args.only and name not in args.only:continue
    log=out/(name+".log")
    if script=="loopback":
        tasks=[py+[q/"mqtt_runtime_check.py","--compiler",args.compiler]]
    elif script=="node":
        tasks=[["node",q/(name+".cjs")]]
    else:
        exe=out/(name+(".exe" if os.name=="nt" else ""))
        cpp=(out if script else q)/(name+".cpp")
        tasks=[]
        if script:
            if name=="mijia":
                tasks.append(py+["-c","import mijia_079_check as m,sys; m.Path(sys.argv[1]).write_text(m.make_harness(),encoding='utf8')",cpp])
            else: tasks.append(py+[q/(script+".py"),"--emit-cpp",cpp])
        tasks.append([args.compiler,"-std=c++17","-O1","-UNDEBUG"]+(["-static"] if os.name=="nt" else [])+[cpp,"-o",exe])
        tasks.append([exe])
    with log.open("w",encoding="utf8") as f:
        for task in tasks:
            result=subprocess.run(task,stdout=f,stderr=subprocess.STDOUT,cwd=q)
            if result.returncode!=0:
                failed.append(name)
                break
    print("FAIL" if name in failed else "PASS",name,flush=True)
    if name in failed:print(log.read_text(encoding="utf8",errors="replace")[-1400:],flush=True)
if failed:sys.exit("Failed: "+", ".join(failed))
