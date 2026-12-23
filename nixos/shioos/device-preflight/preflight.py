#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Purely offline assessment. Input is deliberately *not* accepted as attestation."""
import argparse
import datetime
import json
import os
import re
import stat
import sys
from pathlib import Path

TARGET, BOARD, RELEASE = "YLP-W00", "VB", "7.4.0-ylp-preview"
B_SHA = "da5af3f623cf99374c01d24cdef0aa87e308a66926c23b425ef6f934a76f6127"
A_SHA = "3061b762dbc4f571dfb3c762569385e1dbf0f6741f5e1ed971031c08d7958ca7"
PORT = "32b89a3705814aaebb60d6f061794daf8e3a3e02"
FORK = "c6bf51e1ded9ea01f52603c53eafcf8168aa91c7"
CAP, NOTES, REF = "shioos.android-public.v1", "shioos.observations.v1", "shioos.reference-register.v1"
MAX = 16384
ENUM = {
    "model": (TARGET, "other"), "manufacturer": ("HONOR", "other"),
    "android_mode_hint": ("normal", "recovery", "charger"),
    "usb_adb_function": ("listed", "not-listed"),
}
REGEX = {
    "android_release": r"[1-9][0-9]?(?:[.][0-9]{1,2}){0,2}",
    "api_level": r"[1-9][0-9]{0,2}",
    "display_build": r"[0-9]{1,2}(?:[.][0-9]{1,4}){3}(?:\(SP[0-9]{1,3}C[0-9]{1,4}E[0-9]{1,4}R[0-9]{1,4}P[0-9]{1,4}H[0-9]{1,4}\))?",
    "magic_os": r"[0-9]{1,2}(?:[.][0-9]{1,2}){0,2}",
    "kernel_short": r"[0-9]{1,3}[.][0-9]{1,3}[.][0-9]{1,4}(?:-android[0-9]{1,2}-[0-9]{1,3})?",
    "security_patch": r"(?:19|20)[0-9]{2}-[0-9]{2}-[0-9]{2}",
}
CAP_FIELDS = set(ENUM) | (set(REGEX) - {"magic_os"})
SCR_FIELDS = {"model", "manufacturer", "android_release", "display_build", "magic_os", "kernel_short", "security_patch"}
SCREEN = ("owner-reports", "shown-in-photo")
PEER = ("owner-reports-visible", "owner-reports-not-visible")
EVENTS = {
    "android_adb_peer": PEER, "recovery_screen": SCREEN, "safe_mode_screen": SCREEN,
    "fastbootd_screen": SCREEN, "fastbootd_peer": PEER, "bootloader_screen": SCREEN,
    "upgrade_screen": SCREEN, "startup_notice": SCREEN,
    "temporary_linux_start": ("owner-reports-success", "owner-reports-failure"),
    "full_factory_recovery": ("owner-reports-success", "owner-reports-failure"),
}
ROLES = {
    "board_revision": ("板次匹配记录", "用厂商或获授权集成方的板型映射，把这一台/同一硬件配置与 VB 对上。型号、容量、SoC 或基础 DTB 名称本身不足。"),
    "composed_linux_dt": ("配套 Linux 组合设备树", "须是交给 Linux 的最终组合说明，匹配 YLP-W00 VB、硬件组合与板级 Linux 7.4；公开 base DTB 和引导器自身的 DT 不是替代品。"),
    "board_firmware": ("匹配的板级固件与校准配套", "只核对厂商或授权方说明中对应板次/系统分支的配套范围与使用许可；不导出、上传或提交校准、设备私有数据。"),
    "stage1": ("早期启动环境与 stage 2 的交接", "应明确匹配的板级内核、存储/根卷标 YLP-ROOTFS、系统代次与硬件交接；普通 ext4 和通用 VM 的启动夹具不等于 stage 1。"),
    "official_temporary_boot": ("厂商支持的临时 Linux 启动", "须有面向该型号、板次及原厂版本的厂商支持说明；确认支持什么入口/格式，以及不会改写内部系统的边界。页面名称、ADB 或警告文案不能替代。"),
    "official_factory_recovery": ("厂商支持的完整原厂恢复", "须有适用该型号、板次与原厂版本的完整恢复说明及合法配套，区分菜单可达、系统升级、恢复出厂设置与重装完整原厂系统；仅进过 Recovery 不算验证。"),
}
OEM_ONLY = {"official_temporary_boot", "official_factory_recovery"}
BOARD_ROLES = {"composed_linux_dt", "stage1"}
OBS_ZH = {
    "android_adb_peer":"Android 中对端识别 ADB", "recovery_screen":"Recovery 界面",
    "safe_mode_screen":"安全模式", "fastbootd_screen":"用户空间 fastbootd 界面",
    "fastbootd_peer":"fastbootd 中对端识别情况", "bootloader_screen":"引导加载器自身界面",
    "upgrade_screen":"升级模式界面", "startup_notice":"非标准开机提示（仅记存在）",
    "temporary_linux_start":"临时 Linux 启动（人工记录）", "full_factory_recovery":"完整原厂恢复（人工记录）"}
VOCAB_ZH = {
    "none":"没有资料索引", "unknown":"未知", "not-tested":"未验证", "owner-reports":"用户报告",
    "shown-in-photo":"照片辨识（手工记录）", "owner-reports-visible":"用户报告能识别",
    "owner-reports-not-visible":"用户报告未识别", "owner-reports-success":"用户报告成功，未经本工具验证",
    "owner-reports-failure":"用户报告未成功", "listed":"系统 USB 功能列出 ADB", "not-listed":"系统 USB 功能未列出 ADB",
    "exact-in-settings-only":"设置页记为 YLP-W00，暂无采集记录", "exact-in-capture-only":"Android 自报为 YLP-W00",
    "exact-in-both":"设置页与采集记录的型号均为 YLP-W00", "not-exact-in-record":"记录并非精确 YLP-W00",
    "model-or-manufacturer-conflict":"型号或厂商记录冲突", "not-observed":"无型号记录", "not-comparable":"资料不足，不能比对",
    "agree":"两份字段相符（不是认证）", "partial-match-only":"仅版本前缀相符", "different-or-updated":"两份记录不同（也可能先后更新）",
    "declared-not-authenticated":"有资料索引，尚未经认证/验证", "field-mismatch":"资料范围不符或与记录冲突",
    "scope-incomplete":"有索引，但适用范围不完整", "unaccepted-source":"来源类别不符合该项要求"}
class InputError(ValueError): pass
def req(ok, public_message):
    if not ok:
        raise InputError(public_message)

def keys(obj, allowed, required=()):
    req(type(obj) is dict and set(obj) <= set(allowed) and set(required) <= set(obj),
        "unexpected, missing, or unsupported field; values suppressed")

def pairs(items):
    result = {}
    for k,v in items:
        req(k not in result, "duplicate JSON key")
        result[k] = v
    return result

def load_json(raw):
    def not_text_number(_):
        raise InputError("numbers must be supplied as bounded public strings")
    try:
        return json.loads(raw, object_pairs_hook=pairs, parse_int=not_text_number,
                          parse_float=not_text_number, parse_constant=not_text_number)
    except (json.JSONDecodeError, RecursionError):
        raise InputError("invalid or too deeply nested JSON") from None

def safe_read(p):
    """Local bounded data files only. Reject named pipes/devices, links and pseudo-files with size zero."""
    try:
        before = os.lstat(p)
        req(stat.S_ISREG(before.st_mode) and 0 < before.st_size <= MAX, "input must be a small ordinary local data file")
        flags = os.O_RDONLY
        for flag in ("O_NOFOLLOW","O_NONBLOCK","O_BINARY","O_CLOEXEC"): flags |= getattr(os,flag,0)
        fd = os.open(p, flags)
        with os.fdopen(fd, "rb") as f:
            after = os.fstat(f.fileno())
            req(stat.S_ISREG(after.st_mode) and (before.st_dev,before.st_ino,before.st_size) == (after.st_dev,after.st_ino,after.st_size),
                "input file changed before reading")
            data = f.read(MAX+1)
            req(len(data) == after.st_size, "input file changed during reading")
        return data.decode("utf-8-sig")
    except (OSError, UnicodeError):
        raise InputError("could not read local UTF-8 input") from None

def public_value(k,v):
    req(type(v) is str and len(v)<=80, "invalid public value")
    if v == "unknown": return v
    if k in ENUM:
        req(v in ENUM[k], "invalid public category")
    else:
        req(bool(re.fullmatch(REGEX[k], v, flags=re.ASCII)), "unsafe or malformed public value")
        if k == "security_patch":
            try: datetime.date.fromisoformat(v)
            except ValueError: raise InputError("invalid calendar date") from None
    return v

def capture(raw):
    if raw.lstrip().startswith("{"):
        row=load_json(raw)
    else:
        row={}
        lines=raw.splitlines()
        req(0<len(lines)<=16 and all(s and s.count("=")==1 for s in lines),"malformed capture; use only the bounded capture block")
        for line in lines:
            k,v=line.split("=",1)
            req(k not in row,"duplicate capture field"); row[k]=v
        req(lines[0]=="schema="+CAP and lines[-1]=="end=ok", "capture boundaries missing")
    fields=CAP_FIELDS|{"schema","end"}
    keys(row,fields,fields)
    req(row["schema"]==CAP and row["end"]=="ok" and row["api_level"]!="unknown","wrong / incomplete capture")
    return {k:public_value(k,row[k]) for k in sorted(CAP_FIELDS)}

def notes(raw):
    o=load_json(raw); allowed={"schema","settings_screen","observations"}
    keys(o,allowed,{"schema"}); req(o["schema"]==NOTES,"wrong notes schema")
    sc,ev=o.get("settings_screen",{}),o.get("observations",{})
    keys(sc,SCR_FIELDS); keys(ev,EVENTS)
    for k,v in ev.items():
        req(type(v) is str and v in (*EVENTS[k],"not-tested"),"unsupported observation or provenance")
    return ({k:public_value(k,v) for k,v in sc.items()},dict(ev))

def references(raw):
    o=load_json(raw); keys(o,("schema","items"),("schema","items"))
    req(o["schema"]==REF,"wrong reference-register schema")
    entries=o["items"]; keys(entries, ROLES)
    for role,item in entries.items():
        allowed={"authority","model","revision","stock_build","public_document_sha256"}
        if role in BOARD_ROLES: allowed.add("board_kernel")
        if role=="stage1": allowed.add("stage2_target")
        keys(item,allowed,{"authority","model","revision","stock_build"})
        for k,choices in (
            ("authority",("manufacturer","authorized-integrator","other","unknown")),
            ("model",(TARGET,"other","unknown")),("revision",(BOARD,"other","unknown")),
            ("board_kernel",(RELEASE,"other","unknown")),("stage2_target",("ShioOS-B","other","unknown"))):
            if k in item:
                req(type(item[k]) is str and item[k] in choices,"invalid reference category")
        if role not in {"board_revision","composed_linux_dt"} or item["stock_build"]!="explicitly-independent":
            public_value("display_build",item["stock_build"])
        if "public_document_sha256" in item:
            req(type(item["public_document_sha256"]) is str and re.fullmatch("[a-f0-9]{64}",item["public_document_sha256"]),"invalid public document digest")
    return entries

def compare(k,left,right):
    if not left or left=="unknown" or not right or right=="unknown": return "not-comparable"
    if left==right: return "agree"
    if k in ("display_build","kernel_short"):
        sep="(" if k=="display_build" else "-"
        if left.startswith(right+sep) or right.startswith(left+sep): return "partial-match-only"
    return "different-or-updated"

def contract():
    u="https://github.com/ydog0654/honor-ylp-linux/blob/"+PORT+"/docs/"
    return {
        "schema":"shioos.entry-contract.v1","base":{"fork":FORK,"board_port":PORT,"model":TARGET,"public_dtb_revision":BOARD,
        "board_linux":RELEASE,"board_linux_commit":"87b69755cfd30f028f8f8822a7f1ea88036f7d88",
        "board_image_sha256":"cef07482522e3ca2ffa71d3b59b8840d0776fbd2a782a298db9a359890a32475",
        "base_dtb_sha256":"2a83629b064d91b282bcf8fc582b8143200bc7a28969ab255146a4a94a2ff138",
        "stage2_A_sha256":A_SHA,"stage2_B_sha256":B_SHA,"stage2_B_inactive_modules":36,"stage2_B_bytes":2677014528,
        "stage2_B_label":"YLP-ROOTFS","stage2_B_generation":"65xb89hkvbxhyf2mcqjf4ka7cdf4m6v0-nixos-system-ylp-w00-27.05pre-git",
        "M11":"Generic QEMU 6.18.68, dynamic Denial and 69 verified virtual KMS presentations; no board kernel or real hardware boot."},
        "requirements":{k:{"name":v[0],"acceptance":v[1],"allowed_reference_authority":["manufacturer"] if k in OEM_ONLY else ["manufacturer","authorized-integrator"]} for k,v in ROLES.items()},
        "after_static_evidence":"另行由合格人员核实来源、适配性与真机试验，包括受支持的启动/恢复、根卷与物理桌面/输入/休眠。此工具永远不签发可部署结论。",
        "sources":{"board_integration":u+"integration.md","hardware_history":u+"hardware.md","board_build":u+"build.md",
        "android_api_levels":"https://developer.android.com/guide/topics/manifest/uses-sdk-element",
        "android_build_properties":"https://android.googlesource.com/platform/frameworks/base/+/main/core/java/android/os/Build.java",
        "android_fastbootd_scope":"https://source.android.com/docs/core/architecture/bootloader/fastbootd"}}

def report(c,sc,ev,refs):
    cm,sm=c.get("model","unknown"),sc.get("model","unknown")
    models={m for m in (cm,sm) if m!="unknown"}
    makers={m for m in (c.get("manufacturer"),sc.get("manufacturer")) if m and m!="unknown"}
    if len(models)>1 or ("other" in makers and TARGET in models): identity="model-or-manufacturer-conflict"
    elif not models: identity="not-observed"
    elif TARGET not in models: identity="not-exact-in-record"
    elif cm==sm==TARGET: identity="exact-in-both"
    elif cm==TARGET: identity="exact-in-capture-only"
    else: identity="exact-in-settings-only"
    common=("android_release","kernel_short","display_build","security_patch")
    comparisons={k:compare(k,sc.get(k),c.get(k)) for k in common}
    known_api={"14":"34","15":"35","16":"36","17":"37"}.get(c.get("android_release","").split(".")[0])
    observed_api=c.get("api_level")
    comparisons["android_api_pair"]=("not-comparable" if not known_api or not observed_api else "agree" if known_api==observed_api else "different-or-updated")
    reg={}
    for role in ROLES:
        item=refs.get(role)
        if not item: reg[role]="none"; continue
        authority=item["authority"]
        observations=[b for b in (c.get("display_build"),sc.get("display_build")) if b and b!="unknown"]
        independent=(role in {"board_revision","composed_linux_dt"} and item["stock_build"]=="explicitly-independent")
        builds=set() if independent else {compare("display_build",item["stock_build"],obs) for obs in observations}
        if (authority not in {"manufacturer","authorized-integrator"} or (role in OEM_ONLY and authority!="manufacturer")):
            status="unaccepted-source"
        elif ("other" in (item["model"],item["revision"],item.get("board_kernel"),item.get("stage2_target")) or
              identity in ("not-exact-in-record","model-or-manufacturer-conflict") or "different-or-updated" in builds):
            status="field-mismatch"
        elif (item["model"]=="unknown" or item["revision"]=="unknown" or (not independent and ("agree" not in builds or "(" not in item["stock_build"])) or
              identity=="not-observed" or (role in BOARD_ROLES and item.get("board_kernel")!=RELEASE) or
              (role=="stage1" and item.get("stage2_target")!="ShioOS-B")):
            status="scope-incomplete"
        else: status="declared-not-authenticated"
        reg[role]=status
    return {
        "schema":"shioos.preflight-report.v1","decision":"HOLD","flashable":False,
        "identity":{"retail_model_evidence":identity,"physical_board_revision":"unverified","stock_os_authenticity":"unverified"},
        "sources":{"settings_screen_manual_transcription":sc,"locally_supplied_capture_not_attestation":c},
        "cross_checks":comparisons,"mode_evidence":{k:ev.get(k,"not-tested") for k in EVENTS},
        "usb":{"android_function_only":c.get("usb_adb_function","unknown"),"transport_verified_by_tool":False,"bootloader_transport_verified_by_tool":False},
        "external_input_register":reg,"unclosed_requirements":list(ROLES),
        "tool_verified":{"official_temporary_linux_start":False,"complete_factory_recovery":False,"real_board_boot":False,"physical_hardware":False},
        "limits":["A manually recorded photo or report describes only that observation.","Android properties are not an attestation or a board revision.",
        "Recovery, safe mode, userspace fastbootd, bootloader, and upgrade mode are separate.",
        "No security/lock state is tested. No local reference is authenticated, fetched or opened. No hardware is contacted."]}

def human(r):
    z=lambda v:VOCAB_ZH.get(v,v)
    print("HOLD｜不可据此刷机。报告已生成；没有连接设备，也没有验证启动或恢复。")
    print("型号："+z(r["identity"]["retail_model_evidence"])+"；实际板次 VB 与原厂系统真实性均未验证。")
    sc=r["sources"]["settings_screen_manual_transcription"]; cp=r["sources"]["locally_supplied_capture_not_attestation"]
    for name,d in (("设置页手工记录",sc),("本地采集字段（非认证）",cp)):
        if d:
            fields=(("android_release","Android"),("magic_os","MagicOS"),("display_build","显示构建号"),("kernel_short","内核短版本"),("security_patch","安全补丁"))
            parts=[label+" "+z(d[k]) for k,label in fields if k in d]
            if parts: print(name+"："+"；".join(parts))
    if cp:
        labels={"android_release":"Android","kernel_short":"内核","display_build":"构建号","security_patch":"安全补丁","android_api_pair":"Android / API 级别"}
        print("字段核对："+"；".join(labels[k]+"："+z(v) for k,v in r["cross_checks"].items()))
    print("系统 USB 属性："+z(r["usb"]["android_function_only"])+"；不是对端连接或 bootloader 能力测试。")
    for k,v in r["mode_evidence"].items(): print("  "+OBS_ZH[k]+"："+z(v))
    print("仍需独立确认的输入/能力：")
    for k,status in r["external_input_register"].items(): print("  "+ROLES[k][0]+"："+z(status))
    print("已公开的基础 DTB、36 个非加载模块和虚拟机桌面，不能代替实机配套。")

def main(argv=None):
    p=argparse.ArgumentParser(description="Read-only local evidence assessment; exit 3 = hold, 2 = invalid, 0 = contract only.")
    p.add_argument("--capture",type=Path); p.add_argument("--notes",type=Path)
    p.add_argument("--references",type=Path); p.add_argument("--json",action="store_true"); p.add_argument("--contract",action="store_true")
    a=p.parse_args(argv)
    try:
        if a.contract:
            req(not any((a.capture,a.notes,a.references)),"contract listing cannot be combined with input")
            print(json.dumps(contract(),ensure_ascii=False,indent=2)); return 0
        c=capture(safe_read(a.capture)) if a.capture else {}
        sc,ev=notes(safe_read(a.notes)) if a.notes else ({},{})
        refs=references(safe_read(a.references)) if a.references else {}
        r=report(c,sc,ev,refs)
        if a.json: print(json.dumps(r,ensure_ascii=False,indent=2))
        else: human(r)
        return 3
    except InputError as e:
        print("INVALID / 输入未被接受："+str(e),file=sys.stderr); return 2

if __name__=="__main__": raise SystemExit(main())
