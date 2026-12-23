"""Read original local QMP PPM + its host observations; no VM access."""
import argparse
import json
from pathlib import Path
import re
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"m6"))
from verify_guest import (clock_update_pair, extract, hash_of, log_text,
                          m11_board_probe, m11_native_display, need, ppm_metrics, shell_clock_frame)


def replay(host, serial, frames, rootfs, samples):
    need(host.is_file() and host.stat().st_size<=2*1024*1024,"invalid host proof")
    d=json.loads(host.read_text())
    text=log_text(serial)
    guest=extract(text,final=True)
    need("Power down" in text,"QEMU did not power off")
    need(d.get("guest_final_ok") and d.get("isolated_guest") and d.get("rootfs_unchanged")
         and d.get("shipped_accounts_locked") and d.get("mcp_tool_calls")==3,
         "session, policy, or MCP proof incomplete")
    need(d["rootfs_sha256"]==hash_of(rootfs),"rootfs digest mismatch")
    need(guest["mode_width"]==1280 and guest["mode_height"]==800
         and guest["software_renderer_route"] in {"software-m10","software-m11"},"wrong guest route")
    board=None
    kms=None
    if guest["software_renderer_route"]=="software-m11":
        board=m11_board_probe(text)
        kms=m11_native_display(text)
    natives=[]
    for row in re.findall(r'M9_STATS=(\{[^\r\n]{1,8192}\})',text):
        t=json.loads(row)
        if t.get("loss_free"):
            for p in (t.get("latest_damage") or {}).get("present_callback_pairs",()):
                if (p.get("return") or {}).get("value")==1:
                    natives.append(p)
    if kms is None:
        need({p["name"] for p in natives}>={"ffi.present_gl","ffi.present_view"},
             "both actual native present callbacks did not return true")
    # Same test session: a compositor did not leave the seat and rejoin in
    # the capture interval. The healthy phase and shutdown gates still hold.
    cap=text.index("SHIO_M6_CAPTURE=window")
    end=text.index("SHIO_M6_RETURN=0")
    active=text[cap:end]
    need("M6_SESSION_END" not in active and "Client disconnected" not in active,
         "compositor exited or changed seats during capture")
    obs=d["scanout_observations"]
    need(2<=len(obs)<=50 and len({x["sample"] for x in obs})==len(obs),"ambiguous scan timelines")
    valid=[]
    for item in obs:
        n=item["sample"]
        need(type(n) is int and 1<=n<=50,"invalid frame number")
        if samples and n not in samples:
            continue
        if item.get("relative_to_draw")!="after-first-indexed-draw-return-observed":
            continue
        if not item.get("nontrivial"):
            continue  # For this proof require the full, populated desktop.
        p=frames/f"frame{n}.ppm"
        need(p.is_file() and not p.is_symlink() and p.stat().st_size<=4_000_000,"unsafe frame input")
        pixels=p.read_bytes()
        m=ppm_metrics(pixels,(1280,800))
        need(m["capture_sha256"]==item["capture_sha256"],"captured frame digest mismatch")
        probe=shell_clock_frame(pixels,m)
        if probe and probe[2] and probe[0]["variant"]=="full-panel-clock":
            valid.append((n,item["at"],m,probe))
    refs={}
    for n,at,m,probe in valid:
        key=tuple(probe[0][k]["mask_sha256"] for k in ("workspaces","date"))  # visibly stable anchors
        u,ut,um,up=refs.setdefault(key,(n,at,m,probe))
        changed=clock_update_pair(up,probe)
        if changed is not None and at>ut and um["capture_sha256"]!=m["capture_sha256"]:
            return dict(actual_desktop_dynamic_verified=True, frame_pair=[
                dict(sample=u,seconds_from_capture=ut,metrics=um,clock_regions=up[0]),
                dict(sample=n,seconds_from_capture=at,metrics=m,clock_regions=probe[0]),
            ], changed_clock_pixels=changed, clean_guest_shutdown=True,
                original_harness_flag=d.get("m10_desktop_end_to_end_verified"),
                methodology="offline relabel on unchanged recorded QMP bytes: full desktop and natural panel clock",
                same_session_id_verified_by_guest=guest["same_compositor_peer"],
                ordinary_uid=guest["uid"], stable_seconds=guest["stable_seconds"], m11_board=board,
                arch=guest["arch"], native_present_callbacks_confirmed=sorted({p["name"] for p in natives}),
                first_native_present=sorted(natives,key=lambda x:x["enter"]["seq"])[0] if natives else None,
                m11_native_display=kms,
                mcp_tool_calls=guest["mcp_tool_calls"], rootfs_sha256=d["rootfs_sha256"],
                no_new_privs=guest["no_new_privs"],hardware_verified=False)
    raise ValueError("no confirmed same-panel clock update in the saved desktop scanouts")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for a in ("host","serial","frames","rootfs","output"):
        p.add_argument("--"+a,required=True,type=Path)
    p.add_argument("--samples",nargs=2,type=int)
    a=p.parse_args()
    try:
        out=replay(a.host,a.serial,a.frames,a.rootfs,a.samples)
        with a.output.open("x") as f:
            json.dump(out,f,indent=2,sort_keys=True)
            f.write("\n")
        print(json.dumps(out,sort_keys=True))
    except (OSError,ValueError,KeyError) as e:
        print(type(e).__name__+": "+str(e),file=sys.stderr)
        sys.exit(1)
