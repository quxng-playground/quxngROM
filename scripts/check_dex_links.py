#!/usr/bin/env python3
"""Find classes/methods/fields used by the ROM which our patches removed from the framework.

Every reference in the work_dir jars (and APKs) is resolved against the patched framework. Only the ones which
do resolve in the untouched source firmware are reported, as those are caused by us.
"""

import glob
import os
import re
import struct
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor


def uleb(b, o):
    r = s = 0
    while True:
        x = b[o]
        o += 1
        r |= (x & 0x7F) << s
        if x < 0x80:
            return r, o
        s += 7


def parse_dex(b, refs_only=False):
    """Return ({class: (super, interfaces, members)}, {refs}); a ref is (class, name) with name None for the class."""
    h = struct.unpack_from("<20I", b, 32)
    # string/type/proto/field/method/class (size, offset)
    ssz, soff, tsz, toff, psz, poff, fsz, foff, msz, moff, csz, coff = h[6:18]
    offs = struct.unpack_from(f"<{ssz}I", b, soff)

    def string(i):
        _, o = uleb(b, offs[i])
        return b[o:b.index(0, o)].decode("utf-8", "replace")

    types = [string(i) for i in struct.unpack_from(f"<{tsz}I", b, toff)]

    def tlist(o):
        return [types[i] for i in struct.unpack_from(f"<{struct.unpack_from('<I', b, o)[0]}H", b, o + 4)] if o else []

    protos = []
    for i in range(psz):
        _, r, p = struct.unpack_from("<3I", b, poff + 12 * i)
        protos.append("(" + "".join(tlist(p)) + ")" + types[r])
    cache = {}

    def cs(i):
        if i not in cache:
            cache[i] = string(i)
        return cache[i]

    fields, methods = [], []
    for i in range(fsz):
        c, t, n = struct.unpack_from("<HHI", b, foff + 8 * i)
        fields.append((types[c], cs(n) + ":" + types[t]))
    for i in range(msz):
        c, p, n = struct.unpack_from("<HHI", b, moff + 8 * i)
        methods.append((types[c], cs(n) + protos[p]))
    classes = {}
    for i in range(csz):
        c, _, sup, iff, _, _, data, _ = struct.unpack_from("<8I", b, coff + 32 * i)
        mem = set()
        if data and not refs_only:
            n = [0] * 4
            o = data
            for k in range(4):
                n[k], o = uleb(b, o)
            for k in range(4):
                idx = 0
                for _ in range(n[k]):
                    d, o = uleb(b, o)
                    idx += d
                    _, o = uleb(b, o)
                    if k > 1:
                        _, o = uleb(b, o)
                    mem.add((fields if k < 2 else methods)[idx][1])
        classes[types[c]] = (types[sup] if sup != 0xFFFFFFFF else None, tlist(iff), mem)
    refs = {(t.lstrip("["), None) for t in types if t.lstrip("[").startswith("L")}
    refs |= {r for r in fields + methods if r[0].startswith("L")}
    return classes, refs


def load(path):
    classes, refs = {}, set()
    try:
        with zipfile.ZipFile(path) as z:
            for n in z.namelist():
                if re.fullmatch(r"classes\d*\.dex", n):
                    c, r = parse_dex(z.read(n))
                    for k, v in c.items():
                        classes.setdefault(k, v)
                    refs |= r
    except zipfile.BadZipFile:
        pass
    return classes, refs


def resolve(world, own, cls, name):
    seen, todo = set(), [cls]
    while todo:
        c = todo.pop()
        if c in seen or c is None:
            continue
        seen.add(c)
        d = own.get(c) or world.get(c)
        if d is None:
            # Not part of the framework (APEX, optional library): can't tell
            if c == cls:
                return False
            return True
        if name is None or name in d[2]:
            return True
        todo += [d[0], *d[1]]
    return False


WORLD, STOCK = {}, {}


def scan(job):
    path, stock_path = job
    own, refs = load(path)
    s_own = None
    bad = []
    for cls, name in refs:
        if resolve(WORLD, own, cls, name):
            continue
        if s_own is None:
            s_own = load(stock_path)[0] if os.path.isfile(stock_path) else {}
        if resolve(STOCK, s_own, cls, name):
            bad.append((cls, name))
    return path, sorted(bad, key=str)


def jars(root):
    out = []
    for d in ("system/system/framework", "system/system/system_ext/framework", "system_ext/framework", "product/framework"):
        out += sorted(glob.glob(f"{root}/{d}/*.jar"))
    return out


def check(wd, src, apks=True):
    """Return {file: [(class, member)]} for references broken by our patches."""
    with ProcessPoolExecutor(os.cpu_count()) as ex:
        for root, world in ((wd, WORLD), (src, STOCK)):
            for c, _ in ex.map(load, jars(root)):
                for k, v in c.items():
                    world.setdefault(k, v)
    todo = jars(wd)
    if apks:
        for d in ("system/system/app", "system/system/priv-app", "system/system/system_ext", "product"):
            todo += glob.glob(f"{wd}/{d}/**/*.apk", recursive=True)
    jobs = [(p, p.replace(wd, src, 1).replace("/system/system/system_ext/", "/system_ext/")) for p in todo]
    # Fork after WORLD/STOCK are filled so that the workers share them
    with ProcessPoolExecutor(os.cpu_count()) as ex:
        return {os.path.relpath(p, wd): b for p, b in ex.map(scan, jobs) if b}


if __name__ == "__main__":
    res = check(sys.argv[1], sys.argv[2])
    for f, b in sorted(res.items()):
        print(f"{f}: {len(b)}")
        for c, n in b[:int(sys.argv[3]) if len(sys.argv) > 3 else 40]:
            print("   ", c, n or "(class)")
    sys.exit(1 if res else 0)
