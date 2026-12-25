#!/usr/bin/env python3
"""Pre-flash static sanity check for an assembled UN1CA work_dir."""

import argparse
import filecmp
import glob
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from concurrent.futures import ThreadPoolExecutor

sys.dont_write_bytecode = True
import check_dex_links  # noqa: E402

APEX_LIBS = {
    "libadbconnection_client.so",
    "libandroidicu.so",
    "libart.so",
    "libartbase.so",
    "libartpalette-system.so",
    "libclang_rt.ubsan_standalone-aarch64-android.so",
    "libdexfile.so",
    "libicu.so",
    "libnativehelper.so",
    "libnativeloader.so",
    "libnetd_resolv.so",
    "libnetd_updatable.so",
    "libneuralnetworks.so",
    "libprofile.so",
    "libsigchain.so",
    "libstatspull.so",
    "libstatssocket.so",
}


# Partition directories which make up the "system" linker namespaces.
SYS_ROOTS = ["system/system", "system/system/system_ext", "product"]


def fw_root(kind: str = "SOURCE") -> str:
    """Return the extracted source/target firmware dir the work_dir was built from."""
    cfg = os.path.join("out", "config.sh")
    src = ""
    if os.path.isfile(cfg):
        m = re.search(rf'^(?:export\s+)?{kind}_FIRMWARE="?([^"\n]+)', open(cfg).read(), re.M)
        if m:
            src = "_".join(m.group(1).split("/")[:2])
    return os.path.join("out", "fw", src) if src else ""


def parse_elf(fp: str):
    """Return (needed, undefined, exported) for an ELF file, or None."""
    try:
        with open(fp, "rb") as f:
            hdr = f.read(5)
    except OSError:
        return None
    if hdr[:4] != b"\x7fELF":
        return None
    r = subprocess.run(["readelf", "-dW", "--dyn-syms", fp], capture_output=True, text=True, errors="replace")
    needed, undef, exported = [], set(), set()
    for line in r.stdout.splitlines():
        if "(NEEDED)" in line:
            needed.append(line.split("[", 1)[1].split("]", 1)[0])
            continue
        c = line.split()
        if len(c) < 8 or not c[0].endswith(":") or c[4] not in ("GLOBAL", "WEAK", "UNIQUE"):
            continue
        name = c[7].split("@", 1)[0]
        if c[6] != "UND":
            exported.add(name)
        elif c[4] == "GLOBAL":
            undef.add(name)
    return needed, undef, exported


def load_tree(root: str, bits: str):
    """Parse every native system binary/library of the given bitness ("lib" or "lib64")."""
    want = 2 if bits == "lib64" else 1
    libs, files = {}, {}
    todo = []
    for r in SYS_ROOTS:
        # Source firmware may keep system_ext in its own partition
        base = os.path.join(root, r)
        if not os.path.isdir(base) and r.endswith("/system_ext"):
            base = os.path.join(root, "system_ext")
        for sub in ("bin", bits, f"{bits}/bootstrap", f"{bits}/hw"):
            d = os.path.join(base, sub)
            if not os.path.isdir(d):
                continue
            for fn in sorted(os.listdir(d)):
                fp = os.path.join(d, fn)
                if os.path.isfile(fp):
                    with open(fp, "rb") as f:
                        hdr = f.read(5)
                    if hdr[:4] == b"\x7fELF" and hdr[4] == want:
                        todo.append((f"{r}/{sub}/{fn}", fn, sub != "bin", fp))
    with ThreadPoolExecutor(os.cpu_count()) as ex:
        for (rel, fn, is_lib, _), info in zip(todo, ex.map(lambda t: parse_elf(t[3]), todo)):
            files[rel] = info
            if is_lib:
                libs.setdefault(fn, info)
    return files, libs


def link_problems(files, libs):
    """Return {(file, missing lib)} and {(file, unresolved symbol)}."""
    missing, unresolved = set(), set()
    for rel, (needed, undef, _) in files.items():
        for n in needed:
            if n not in libs:
                missing.add((rel, n))
        # Symbols are only meaningful if the whole closure is visible to us,
        # otherwise they may come from a library shipped in an APEX.
        exported, seen, todo = set(), set(), list(needed)
        while todo:
            n = todo.pop()
            if n in seen or n not in libs:
                continue
            seen.add(n)
            exported |= libs[n][2]
            todo += libs[n][0]
        for s in undef - exported - files[rel][2]:
            unresolved.add((rel, s))
    return missing, unresolved


def check_system_link(wd: str) -> int:
    print("=== 1. System native link check (all bin/lib/lib64) ===")
    issues = 0
    src = fw_root()
    if not os.path.isdir(src):
        print(f"  [FAIL] source firmware not found ({src or 'SOURCE_FIRMWARE unset'}), no baseline")
        return 1
    for bits in ("lib64", "lib"):
        files, libs = load_tree(wd, bits)
        s_files, s_libs = load_tree(src, bits)
        miss, unres = link_problems(files, libs)
        s_miss, s_unres = link_problems(s_files, s_libs)
        # Whatever the untouched source firmware can't resolve either is provided by an APEX.
        apex_libs = {n for _, n in s_miss} | APEX_LIBS
        apex_syms = {s for _, s in s_unres}
        # Blobs taken untouched from the target firmware already work there as they are.
        tgt = fw_root("TARGET")
        skip = {rel for rel in {r for r, _ in miss | unres}
                if os.path.isfile(f"{tgt}/{rel}") and filecmp.cmp(f"{tgt}/{rel}", f"{wd}/{rel}", False)}
        # eSE libraries are only reachable through sem_daemon
        if not os.path.isfile(f"{wd}/system/system/bin/sem_daemon"):
            skip.add(f"system/system/{bits}/libspictrl.so")
        miss = {m for m in miss if m[0] not in skip}
        unres = {u for u in unres if u[0] not in skip}
        bad = {}
        for rel, n in sorted(miss):
            if n not in apex_libs:
                bad.setdefault(("library", n), []).append(rel)
        for rel, n in sorted(unres):
            # Unresolved symbols are expected if one of the needed libraries is already reported
            if n not in apex_syms and not any(r == rel and l not in apex_libs for r, l in miss):
                bad.setdefault(("symbol", n), []).append(rel)
        for (kind, n), users in sorted(bad.items()):
            print(f"  [FAIL] {bits}: missing {kind} {n} (needed by {', '.join(users[:5])}"
                  f"{f' +{len(users) - 5}' if len(users) > 5 else ''})")
        issues += len(bad)
        if not bad:
            print(f"  [OK]   {bits}: {len(files)} files")
    return issues


def check_binder(wd: str) -> int:
    """Native daemons must implement the exact AIDL methods the framework was built with.

    Transaction codes are positional, so a single missing method silently remaps all the following ones.
    """
    print("\n=== 3. Binder interface check (daemons vs framework.jar) ===")
    issues = 0
    fw = os.path.join(os.path.dirname(wd), "apktool", "system", "framework", "framework.jar")
    for iface, daemon in (("IInstalld", "installd"), ("IVold", "vold")):
        stub = glob.glob(f"{fw}/smali*/android/os/{iface}$Stub.smali".replace("$", "[$]"))
        fp = f"{wd}/system/system/bin/{daemon}"
        if not stub or not os.path.isfile(fp):
            print(f"  [FAIL] {iface}: decoded framework.jar or {daemon} not found")
            issues += 1
            continue
        java = set(re.findall(r"TRANSACTION_(\w+):I", open(stub[0]).read()))
        native = {m.decode() for m in re.findall(
            rb"AIDL::cpp::%s::(\w+)::cppServer" % iface.encode(), open(fp, "rb").read())}
        # Same daemon as the source firmware: nothing to compare besides the framework patches
        stock = f"{fw_root()}/system/system/bin/{daemon}"
        known = set()
        if os.path.isfile(stock):
            known = {m.decode() for m in re.findall(
                rb"AIDL::cpp::%s::(\w+)::cppServer" % iface.encode(), open(stock, "rb").read())} - java
        lost, extra = java - native, native - java - known
        if lost or extra:
            print(f"  [FAIL] {daemon}: {iface} mismatch, only in framework: {sorted(lost)}, only in daemon: {sorted(extra)}")
            issues += 1
        else:
            print(f"  [OK]   {daemon}: {len(java)} {iface} methods")
    return issues


def check_vendor_deps(wd: str) -> int:
    print("\n=== 2. Vendor ELF DT_NEEDED check (64-bit) ===")
    sys_libs = set(APEX_LIBS)
    for d in [
        f"{wd}/system/system/lib64",
        f"{wd}/system/system/lib64/bootstrap",
        f"{wd}/system/system/system_ext/lib64",
        f"{wd}/product/lib64",
    ]:
        if os.path.isdir(d):
            sys_libs.update(os.listdir(d))

    ven_libs = set(sys_libs)
    for d in [f"{wd}/vendor/lib64", f"{wd}/vendor/lib64/hw", f"{wd}/odm/lib64"]:
        if os.path.isdir(d):
            ven_libs.update(os.listdir(d))
    for apex in glob.glob(f"{wd}/system/system/system_ext/apex/com.android.vndk*.apex"):
        try:
            with zipfile.ZipFile(apex) as zf, tempfile.NamedTemporaryFile(suffix=".img") as tf:
                if "apex_payload.img" in zf.namelist():
                    tf.write(zf.read("apex_payload.img"))
                    tf.flush()
                    r = subprocess.run(
                        ["/usr/sbin/debugfs", "-R", "ls lib64", tf.name],
                        capture_output=True, text=True,
                    )
                    for m in re.finditer(r"\s([^\s/]+\.so)\b", r.stdout):
                        ven_libs.add(m.group(1))
        except Exception as e:
            print(f"  [WARN] Could not inspect {apex}: {e}")

    issues = 0
    scan_targets = [
        ("vendor/bin", f"{wd}/vendor/bin", ven_libs, 2),
        ("vendor/bin/hw", f"{wd}/vendor/bin/hw", ven_libs, 2),
    ]
    for label, scan_dir, avail, ei_class in scan_targets:
        if not os.path.isdir(scan_dir):
            continue
        missing = {}
        for fn in sorted(os.listdir(scan_dir)):
            fp = os.path.join(scan_dir, fn)
            if os.path.islink(fp) or not os.path.isfile(fp):
                continue
            with open(fp, "rb") as f:
                hdr = f.read(5)
            if hdr[:4] != b"\x7fELF" or hdr[4] != ei_class:
                continue
            r = subprocess.run(["readelf", "-d", fp], capture_output=True, text=True)
            for line in r.stdout.splitlines():
                if "(NEEDED)" in line:
                    lib = line.split("[", 1)[1].split("]", 1)[0]
                    if lib not in avail:
                        missing.setdefault(lib, []).append(fn)
        if missing:
            for lib, bins in sorted(missing.items()):
                print(f"  [FAIL] {label}: missing {lib} (needed by {', '.join(bins[:5])})")
                issues += 1
        else:
            print(f"  [OK]   {label}")
    return issues


def check_selinux_cil(wd: str) -> int:
    print("\n=== 4. SELinux CIL undeclared attribute/type check ===")
    vers_file = f"{wd}/vendor/etc/selinux/plat_sepolicy_vers.txt"
    vers = open(vers_file).read().strip() if os.path.isfile(vers_file) else "30.0"
    cil_files = [
        f"{wd}/system/system/etc/selinux/plat_sepolicy.cil",
        f"{wd}/system/system/etc/selinux/mapping/{vers}.cil",
        f"{wd}/system/system/etc/selinux/mapping/{vers}.compat.cil",
        f"{wd}/system/system/system_ext/etc/selinux/system_ext_sepolicy.cil",
        f"{wd}/system/system/system_ext/etc/selinux/mapping/{vers}.cil",
        f"{wd}/system/system/system_ext/etc/selinux/mapping/{vers}.compat.cil",
        f"{wd}/product/etc/selinux/product_sepolicy.cil",
        f"{wd}/product/etc/selinux/mapping/{vers}.cil",
        f"{wd}/vendor/etc/selinux/plat_pub_versioned.cil",
        f"{wd}/vendor/etc/selinux/vendor_sepolicy.cil",
    ]
    declared_attrs = set()
    declared_types = set()
    for p in cil_files:
        if not os.path.isfile(p):
            continue
        txt = open(p).read()
        declared_attrs.update(re.findall(r"\(typeattribute\s+([^\s\)]+)\)", txt))
        declared_types.update(re.findall(r"\(type\s+([^\s\)]+)\)", txt))

    issues = 0
    for p in cil_files:
        if not os.path.isfile(p):
            continue
        rel = os.path.relpath(p, wd)
        for i, l in enumerate(open(p), 1):
            m = re.search(r"\(expandtypeattribute\s+\(([^\)]+)\)\s+", l)
            if m:
                for attr in m.group(1).split():
                    if attr not in declared_attrs:
                        print(f"  [FAIL] {rel}:{i}: undeclared expandtypeattribute {attr}")
                        issues += 1
            m2 = re.search(r"\(typeattributeset\s+([^\s\)]+)\s+\(([^\)\(]+)\)\)", l)
            if m2:
                lhs = m2.group(1)
                if lhs not in declared_attrs and lhs not in declared_types:
                    print(f"  [FAIL] {rel}:{i}: undeclared typeattributeset LHS {lhs}")
                    issues += 1
                for rhs in m2.group(2).split():
                    if rhs in ("and", "or", "not", "xor", "all"):
                        continue
                    if rhs not in declared_types and rhs not in declared_attrs:
                        print(f"  [FAIL] {rel}:{i}: undeclared typeattributeset RHS {lhs} -> {rhs}")
                        issues += 1
    if issues == 0:
        print(f"  [OK]   All CIL declarations consistent (vendor vers {vers})")
    return issues


# Apps replaced as a whole by a mod, which bundle libraries with unused optional dependencies
REPLACED_APPS = {"system/system/priv-app/SamsungSmartSuggestions/SamsungSmartSuggestions.apk"}


def check_dex(wd: str) -> int:
    print("\n=== 5. Java reference check (jars and apps vs patched framework) ===", flush=True)
    issues = 0
    for f, bad in sorted(check_dex_links.check(wd, fw_root()).items()):
        if f in REPLACED_APPS:
            continue
        issues += len(bad)
        for cls, name in bad[:20]:
            print(f"  [FAIL] {f}: {cls} {name or '(class)'}")
    if not issues:
        print("  [OK]   No reference broken by our patches")
    return issues


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("target", nargs="?", default="a52sxq")
    args = ap.parse_args()
    wd = os.path.join("out", "target", args.target, "work_dir")
    if not os.path.isdir(wd):
        print(f"work_dir not found: {wd}", file=sys.stderr)
        return 2
    issues = 0
    issues += check_system_link(wd)
    issues += check_vendor_deps(wd)
    issues += check_binder(wd)
    issues += check_selinux_cil(wd)
    issues += check_dex(wd)
    print(f"\nPreflight summary: {issues} issue(s) found.")
    return 1 if issues else 0


if __name__ == "__main__":
    raise SystemExit(main())
