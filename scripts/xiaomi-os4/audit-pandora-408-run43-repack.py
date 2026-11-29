#!/usr/bin/env python3
"""Host-only exact run43 semantic equivalence and pinned magiskboot repack check.

No block devices are opened; no installer or persistent authorization is emitted.
"""
import hashlib, json, os, struct, subprocess, sys, zipfile
from pathlib import Path

def h(x): return hashlib.sha256(x).hexdigest()
def need(ok,why):
    if not ok: raise SystemExit("ERROR: "+why)
def align(n): return (n+4095)//4096*4096

def logical(b):
    need(b[:8]==b"ANDROID!" and len(b)>=4096,"boot magic")
    n,rd,ver,hs=struct.unpack_from("<IIII",b,8)
    need(n>0 and rd==0 and hs==1584 and struct.unpack_from("<I",b,40)[0]==4 and struct.unpack_from("<I",b,1580)[0]==0,"boot v4 layout")
    end=4096+align(n)
    need(end<=len(b),"kernel bounds")
    need(not b[4096+n:end].strip(b"\0"),"kernel padding")
    return b[:end],b[4096:4096+n],b[44:1580].split(b"\0",1)[0]

def avb(b,end):
    need(b[-64:-60]==b"AVBf","missing AVB footer")
    _,ma,mi,original,off,size=struct.unpack_from(">4sIIQQQ",b,len(b)-64)
    need(ma==1 and end<=original<=off and size>=256 and off+size<=len(b)-64,"AVB footer ranges")
    need(b[off:off+4]==b"AVB0","AVB header magic")
    auth,aux=struct.unpack_from(">QQ",b,off+12)
    need(auth%64==0 and aux%64==0 and 256+auth+aux==size,"AVB metadata length")
    need(not b[original:off].strip(b"\0") and not b[off+size:-64].strip(b"\0"),"AVB padding")
    return {"version":f"{ma}.{mi}","original_image_size":original,"vbmeta_offset":off,"vbmeta_size":size}

def main():
    root,src,stock_zip,ak,output=map(Path,sys.argv[1:])
    root,src,stock_zip,ak,output=[x.resolve() for x in (root,src,stock_zip,ak,output)]
    report=json.loads((output/"runtime-selected-oem-gate.json").read_text())
    need(report["formal_oem_gate"]=="PASS_RUNTIME_SELECTED_EXACT_OS408" and report["eligible_for_persistent_kernel_payload"] is False,"exact runtime gate required")
    need(h(stock_zip.read_bytes())=="957ea67209374ce18465859bd5088bcb382b7518fd809cb30cfdfb3b636541a9","stock archive hash")
    with zipfile.ZipFile(stock_zip) as z:
        names=[n for n in z.namelist() if n.rsplit("/",1)[-1] in ("boot.img","boot_a.img")]
        need(len(names)==1,"stock boot count")
        stock=z.read(names[0])
    need(len(stock)==100663296 and h(stock)=="1b73c648be2797548e9dcda88046be70bd8b023590c54f3dd15c1d6ec28ee82f","stock boot identity")
    image=(src/"Image").read_bytes()
    tested=(src/"pandora-OS4.0.8.0.XBLCNXM-CUSTOM-run-46160899301-UNVERIFIED-FASTBOOT-BOOT-ONLY.img").read_bytes()
    need(h(image)=="8d0cf369e202255b36955b00762ed9dc286089eca40acf1116b821f7279115a5" and h(tested)=="05d143ebf7808ba24accdbc2a16e52756dedc1c13673d0b5d610260326e901b5","tested artifact hash")
    stock_payload,_,original_cmd=logical(stock)
    tested_payload,tested_kernel,cmd=logical(tested)
    need(tested_payload==tested and tested_kernel==image and cmd==b"pandora_rust_binder_eexist=1 module_blacklist=kernelsu","tested boot identity")
    need(original_cmd==b"","unexpected stock cmdline")
    original_avb=avb(stock,len(stock_payload))
    header=bytearray(stock[:4096])
    struct.pack_into("<I",header,8,len(image))
    header[44:1580]=cmd+b"\0"*(1536-len(cmd))
    rebuilt=bytes(header)+image+b"\0"*(align(len(image))-len(image))
    need(rebuilt==tested,"stock-derived logical payload differs from tested boot")
    work=output/"magiskboot-work"
    work.mkdir()
    stockfile=work/"stock.img"
    stockfile.write_bytes(stock)
    magisk=ak/"tools/magiskboot"
    env={**os.environ,"PATCHVBMETAFLAG":"false"}
    subprocess.run(["qemu-arm",str(magisk),"unpack","-h",str(stockfile)],cwd=work,env=env,check=True)
    need((work/"kernel").is_file() and not (work/"ramdisk.cpio").exists(),"unexpected unpacked boot layout")
    headerfile=work/"header"
    need(headerfile.is_file(),"magiskboot header missing")
    lines=headerfile.read_text().splitlines()
    need(sum(x.startswith("cmdline=") for x in lines)==1,"magiskboot cmdline field missing or duplicate")
    need(next(x for x in lines if x.startswith("cmdline="))=="cmdline=","magiskboot stock cmdline drift")
    headerfile.write_text("\n".join("cmdline="+cmd.decode() if x.startswith("cmdline=") else x for x in lines)+"\n")
    (work/"kernel").write_bytes(image)
    repacked=work/"repacked.img"
    subprocess.run(["qemu-arm",str(magisk),"repack",str(stockfile),str(repacked)],cwd=work,env=env,check=True)
    b=repacked.read_bytes()
    payload,kernel,actual_cmd=logical(b)
    need(len(b)==len(stock),"repacked partition size")
    need(kernel==image and actual_cmd==cmd and payload==tested,"repacked logical payload differs from tested boot")
    rebuilt_avb=avb(b,len(payload))
    out={"schema":1,"status":"PASS_HOST_REPACK_EQUIVALENCE_EXACT_OS408_RUN43","stock_build":"OS4.0.8.0.XBLCNXM","stock_input_sha256":"957ea67209374ce18465859bd5088bcb382b7518fd809cb30cfdfb3b636541a9","stock_boot_sha256":h(stock),"feature_workflow_run_id":46160899301,"feature_image_sha256":h(image),"tested_fastboot_boot_sha256":h(tested),"logical_payload_bytes":len(payload),"partition_bytes":len(b),"partition_margin_bytes":len(b)-len(payload),"stock_avb":original_avb,"repacked_avb":rebuilt_avb,"repacked_sha256":h(b),"anykernel3_commit":"dca9dc370838d919d56c1f59ec78b27a14a72c68","cmdline":cmd.decode(),"actual_persistent_install_verified":False,"safe_to_flash":False,"lkg_promotion":False}
    (output/"persistent-equivalence-precheck.json").write_text(json.dumps(out,indent=2)+"\n")
    print(json.dumps(out,indent=2))
if __name__=="__main__": main()
