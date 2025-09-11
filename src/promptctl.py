\
import argparse, json, hashlib, time
from pathlib import Path

MANIFEST = Path("prompts/manifest.json")

def load():
    if not MANIFEST.exists():
        raise SystemExit("manifest.json이 없습니다. prompts/ 아래를 확인하세요.")
    return json.loads(MANIFEST.read_text(encoding="utf-8"))

def save(m): MANIFEST.write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")

def sha_of(path: str) -> str:
    p = Path(path)
    h = hashlib.sha256(p.read_text(encoding="utf-8").encode("utf-8")).hexdigest()
    return h[:12]

def parse_ref(ref: str):
    if "@" in ref:
        i, v = ref.split("@", 1)
        return i, int(v)
    return ref, None

def find_item(m, pid, ver=None):
    items = [x for x in m["items"] if x["id"] == pid]
    if not items: return None
    if ver is None:
        ver = max(x["version"] for x in items)
    for x in items:
        if x["version"] == ver: return x
    return None

def publish(args):
    m = load()
    pid = args.id
    path = args.path
    p = Path(path)
    assert p.exists(), f"{path} not found"
    existing = [x for x in m["items"] if x["id"] == pid]
    next_ver = (max([x["version"] for x in existing]) + 1) if existing else 1
    entry = {
        "id": pid,
        "version": next_ver,
        "path": path,
        "sha": sha_of(path),
        "notes": args.notes or "",
        "created_at": int(time.time())
    }
    m["items"].append(entry)
    if args.activate:
        m["active"] = f"{pid}@{next_ver}"
    save(m)
    print(f"published {pid}@{next_ver} (sha={entry['sha']}){' and activated' if args.activate else ''}")

def activate(args):
    m = load()
    pid, ver = parse_ref(args.ref)
    item = find_item(m, pid, ver)
    if not item: raise SystemExit("해당 프롬프트/버전이 없습니다.")
    m["active"] = f"{item['id']}@{item['version']}"
    save(m)
    print(f"activated {m['active']}")

def rollback(args):
    m = load()
    cur = m.get("active")
    if not cur: raise SystemExit("활성 프롬프트가 없습니다.")
    pid, ver = parse_ref(cur)
    prev = find_item(m, pid, ver-1) if ver and ver > 1 else None
    if not prev: raise SystemExit("이전 버전이 없습니다.")
    m["active"] = f"{prev['id']}@{prev['version']}"
    save(m)
    print(f"rolled back to {m['active']}")

def show(args):
    m = load()
    print(f"active: {m.get('active')}")
    for x in sorted(m["items"], key=lambda z:(z["id"], z["version"])):
        mark = "*" if m.get("active")==f'{x["id"]}@{x["version"]}' else " "
        print(f"{mark} {x['id']}@{x['version']}  sha={x['sha']}  path={x['path']}  {x.get('notes','')}")

if __name__ == "__main__":
    ap = argparse.ArgumentParser("promptctl")
    sp = ap.add_subparsers(required=True)

    p1 = sp.add_parser("publish"); p1.add_argument("--id", required=True); p1.add_argument("--path", required=True)
    p1.add_argument("--notes", default=""); p1.add_argument("--activate", action="store_true"); p1.set_defaults(func=publish)

    p2 = sp.add_parser("activate"); p2.add_argument("ref"); p2.set_defaults(func=activate)
    p3 = sp.add_parser("rollback"); p3.set_defaults(func=rollback)
    p4 = sp.add_parser("list"); p4.set_defaults(func=show)

    args = ap.parse_args(); args.func(args)
