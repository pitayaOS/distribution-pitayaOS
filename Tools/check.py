#!/usr/bin/env python3
"""check.py [--online] [folder]: does this distribution fit together? Every file that is named exists, every component's parts are built by a project of every macOS that is listed, commits are whole,
nothing is said twice, and no user's folder is in it. --online: asks GitHub for each commit and each tag as well (only reads). A draft may have projects that are not published yet. Ends with 0 if all is right, 1 if not, 2 if something could not be asked."""
import json, pathlib, re, subprocess, sys, urllib.error, urllib.request

args = [a for a in sys.argv[1:] if a != "--online"]
online = "--online" in sys.argv
root = pathlib.Path(args[0]) if args else pathlib.Path(__file__).resolve().parent.parent
wrong, unasked, unpublished = [], [], []
STATUS = {"tested", "untested", "experimental"}
STAGES = {"recovery", "update", "firstStart", "macOS"}
PARTS = {"recovery", "everyday"}
# Whoever changes one of these changes pitayaOS Installer as well: it refuses everything else
PAGES = ("https://apps.apple.com/", "https://developer.apple.com/", "https://support.apple.com/", "https://brew.sh/")
PACKAGES = {"uv", "meson", "ninja", "cmake", "pkgconf"}
FIRMWARE = r"https://raw\.githubusercontent\.com/raspberrypi/firmware/[0-9a-f]{40}/boot/"
RADIO = "https://archive.raspberrypi.com/debian/"
LICENSES = "https://gitlab.com/kernel-firmware/linux-firmware/"


def once(pairs):
    """JSON allows a key twice, and one program then takes the first and another the last"""
    if len({k for k, _ in pairs}) != len(pairs):
        raise ValueError(f"a key is there twice among {[k for k, _ in pairs][:6]}")
    return dict(pairs)


def load(name):
    try:
        return json.loads((root / name).read_text(), object_pairs_hook=once)
    except (OSError, ValueError) as why:
        wrong.append(f"{name}: {why}")
        return {}


def twice(what, names):
    for n in {n for n in names if names.count(n) > 1}:
        wrong.append(f"{what}: {n} is there twice")


def values(option, planned=True):
    """what an option can be set to; None for one that takes any number"""
    if option.get("type") == "toggle":
        return ["on", "off"]
    return [v["value"] for v in option.get("values", []) if planned or v.get("status") != "planned"]


def ours(name, commit, branch="main"):
    """whether a commit is on the main branch of a repository or is a tag of it. GitHub also gives out the commits of strangers' forks under its address, so that it can be fetched proves nothing. None: it does not answer"""
    def ask(what):
        with urllib.request.urlopen(urllib.request.Request(f"https://api.github.com/repos/{name}/{what}", headers={"User-Agent": "check.py"}), timeout=30) as answer:
            return json.load(answer)
    try:
        if ask(f"compare/{branch}...{commit}")["status"] in ("identical", "behind"):
            return True
        return commit in [t["commit"]["sha"] for t in ask("tags?per_page=100")]
    except urllib.error.HTTPError as why:
        return False if why.code == 404 else None
    except (OSError, ValueError, KeyError):
        return None


def git(url):
    out = subprocess.run(["git", "ls-remote", url], capture_output=True, text=True, timeout=30)
    return out.stdout.split("\n") if out.returncode == 0 else None


release = load("release.json")
if release.get("schema") != 1:
    wrong.append("release.json: schema is not 1")
built = {}
for system in release.get("macOS", []):
    name = system.get("file", "")
    data = load(name)
    if (data.get("version"), data.get("build")) != (system.get("version"), system.get("build")):
        wrong.append(f"{name}: another version or build than release.json says")
    if system.get("status") not in STATUS:
        wrong.append(f"{name}: status {system.get('status')}")
    projects = data.get("projects", [])
    twice(name, [p["name"] for p in projects])
    parts = [b for p in projects for b in p.get("builds", [])]
    twice(name, parts)
    built[name] = set(parts)
    for need in data.get("requirements", []):
        for who in need["needed"] if isinstance(need["needed"], list) else []:
            if need.get("status") != "planned" and who not in {p["name"] for p in projects}:
                wrong.append(f"{name}: {need['id']} is needed by {who}, which is no project here")
        if not need.get("for") or not set(need["for"]) <= {"install", "update"} or type(need.get("bytes")) is not int or need["bytes"] <= 0 or not need.get("address", PAGES[0]).startswith(PAGES):
            wrong.append(f"{name}: {need['id']} does not say for what it is, or its room, or has no address of those that are allowed")
        if not set(need.get("packages", [])) <= PACKAGES:
            wrong.append(f"{name}: {need['id']}: packages that are not known: {sorted(set(need['packages']) - PACKAGES)}")
    if "boardFirmware" in data and not re.fullmatch(FIRMWARE, data["boardFirmware"].get("from", "")):
        wrong.append(f"{name}: boardFirmware is not from one commit of Raspberry Pi's own repository")
    elif online and "boardFirmware" in data:
        its = ours("raspberrypi/firmware", data["boardFirmware"]["from"].split("/")[5], "master")
        if its is None:
            unasked.append(f"{name}: GitHub does not say whether the commit of the board's firmware is Raspberry Pi's")
        elif not its:
            wrong.append(f"{name}: the board's firmware is from a commit that is not on Raspberry Pi's master")
    for which, kexts in data.get("appleKexts", {}).items():
        twice(f"{name}: {which}", kexts.get("identifiers", []))
        for out in kexts.get("leaveOut", []):
            if out.get("with") not in parts or not out.get("why"):
                wrong.append(f"{name}: {which}: {out.get('identifier')} is left out with {out.get('with')}, which nothing builds, or without a reason")
            if out.get("identifier") in kexts.get("identifiers", []):
                wrong.append(f"{name}: {which}: {out['identifier']} is listed and left out")
        for i in kexts.get("identifiers", []):
            if not re.fullmatch(r"com\.apple\.[A-Za-z0-9._-]+", i) or i == "com.apple.kernel":
                wrong.append(f"{name}: {which}: {i} is no identifier of Apple's")
    for which, kexts in data.get("appleKexts", {}).items():
        if kexts.get("only", "everyday") not in PARTS:
            wrong.append(f"{name}: {which}: only {kexts['only']}")
    for argument in data.get("bootArguments", {}).get("arguments", []):
        if not argument.get("why") or not set(argument.get("stages", [])) <= STAGES or not re.fullmatch(r"[-A-Za-z0-9_.=]+", argument.get("value", "")):
            wrong.append(f"{name}: the start argument {argument.get('value')} has no reason, or a stage that is not there")
        if re.match(r"v3d|hevc|iommu|bcm2712|bcm2835|rp1|pitaya|planck", argument.get("value", "").lstrip("-")):
            wrong.append(f"{name}: the start argument {argument['value']} is for trials: our drivers decide by themselves")
        if re.match(r"amfi|cs_", argument.get("value", "").lstrip("-")) and (argument.get("lowersProtection") is not True or "macOS" in argument.get("stages", ["macOS"])):
            wrong.append(f"{name}: the start argument {argument['value']} takes macOS's check of programs away: only with lowersProtection, and never for the stage macOS")
    for p in projects:
        if release.get("status") == "draft" and "url" not in p and "commit" not in p:
            unpublished.append(p["name"])
        elif not re.fullmatch(r"[0-9a-f]{40}", p.get("commit", "")) or not re.fullmatch(r"https://github\.com/pitayaOS/[A-Za-z0-9_-]+\.git", p.get("url", "")):
            wrong.append(f"{name}: {p['name']}: no whole commit, or no address of ours")
        elif p["url"] != f"https://github.com/pitayaOS/{p['name']}.git":
            wrong.append(f"{name}: {p['name']}: the address of another project")
        if p.get("builds") and "steps" not in p and p.get("maker") != "loader":
            wrong.append(f"{name}: {p['name']}: nothing says how it is built")
        if p.get("patches"):
            wrong.append(f"{name}: {p['name']}: a change that its sources do not have")
        if "steps" in p and set(p.get("products", {})) != set(p.get("builds", [])):
            wrong.append(f"{name}: {p['name']}: products and builds do not name the same parts")
        if any(path.startswith("/") or ".." in path for path in p.get("products", {}).values()):
            wrong.append(f"{name}: {p['name']}: a product outside of the project's folder")
        if p.get("installs"):
            wrong.append(f"{name}: {p['name']} installs something by itself: what goes onto the drive comes with PitayaSetup's package")
        if p.get("maker") not in (None, "loader") or p.get("maker") and p["name"] != "planckBoot":
            wrong.append(f"{name}: {p['name']}: maker {p['maker']}")
        for used in p.get("uses", []):
            if used not in parts:
                wrong.append(f"{name}: {p['name']} uses {used}, which nothing here builds")
        if not online or p["name"] in unpublished:
            continue
        lines = git(p["url"])
        if lines is None:
            unasked.append(f"{p['name']}: {p['url']} does not answer")
            continue
        heads = {l.split("\t")[1]: l.split("\t")[0] for l in lines if "\t" in l}
        its = ours("pitayaOS/" + p["name"], p["commit"]) if p["commit"] not in [c for ref, c in heads.items() if ref == "refs/heads/main" or ref.startswith("refs/tags/")] else True   # refs/pull/ holds strangers' commits
        if its is None:
            unasked.append(f"{p['name']}: GitHub does not say whether {p['commit'][:12]} is ours")
        elif not its:
            wrong.append(f"{p['name']}: {p['commit'][:12]} is not on our main, and no tag of ours")
        if "tag" in p and p["commit"] not in (heads.get(f"refs/tags/{p['tag']}"), heads.get(f"refs/tags/{p['tag']}^{{}}")):
            wrong.append(f"{p['name']}: the tag {p['tag']} is not {p['commit'][:12]}")
twice("release.json", [b["identifier"] for b in release.get("boards", [])])
models = None
try:
    models = (root / json.loads((root / "local.json").read_text())["projects"]["BoardModels"]).resolve()
except (OSError, ValueError, KeyError):
    pass
for board in release.get("boards", []):
    if not board.get("picture") or models and models.is_dir() and not (models / board["picture"]).is_file():
        wrong.append(f"{board.get('id')}: no picture {board.get('picture')}")
    if board.get("status") not in STATUS:
        wrong.append(f"{board.get('id')}: status {board.get('status')}")
    if "file" not in board:
        if board.get("status") == "tested":
            wrong.append(f"{board['id']}: tested, but without a file")
        continue
    data = load(board["file"])
    if (data.get("manufacturer"), data.get("id")) != (board["manufacturer"], board["id"]):
        wrong.append(f"{board['file']}: another board than release.json says")
    options = {o["id"]: o for o in data.get("options", [])}
    twice(board["file"], [c["id"] for c in data.get("components", [])])
    twice(board["file"], [o["id"] for o in data.get("options", [])])
    for o in list(options.values()) + data.get("components", []):
        for word in ("title", "detail"):
            if not o.get(word):
                wrong.append(f"{board['file']}: {o['id']} has no {word}")
    for o in options.values():
        for shown in [o] + o.get("values", []):
            if len(shown.get("detail", "")) > 64:
                wrong.append(f"{board['file']}: {o['id']}: a detail of {len(shown['detail'])} characters; the app shows 64")
        if o.get("type") not in ("toggle", "choice", "hex"):
            wrong.append(f"{board['file']}: {o['id']}: type {o.get('type')}")
        elif o["type"] == "hex":
            if not re.fullmatch(r"[0-9a-fA-F]{0,%d}" % o.get("maxDigits", 0), o.get("default", "-")):
                wrong.append(f"{board['file']}: {o['id']}: the default is no such number")
        elif o.get("default") not in values(o, planned=False):
            wrong.append(f"{board['file']}: {o['id']}: the default {o.get('default')} cannot be chosen")
        for c in o.get("conflicts", []):
            if c["value"] not in values(options.get(c["option"], {})) or not c.get("reason"):
                wrong.append(f"{board['file']}: {o['id']}: a conflict with {c['option']}={c['value']}, which is not there or has no reason")
    for m in data.get("missing", []):
        if not isinstance(m.get("blocks"), bool):
            wrong.append(f"{board['file']}: missing {m['id']} does not say whether it blocks a build")
    if release.get("status") != "draft" and board.get("status") == "tested" and not data.get("tested"):
        wrong.append(f"{board['file']}: tested, but not on which kind of it")
    for c in data.get("components", []):
        if c.get("only", "everyday") not in PARTS:
            wrong.append(f"{board['file']}: {c['id']}: only {c['only']}")
        for name, parts in built.items():
            for part in c.get("builds", []) + list(c.get("oneOf", {}).values()):
                if part not in parts:
                    wrong.append(f"{board['file']}: {c['id']} needs {part}, which nothing in {name} builds")
        if c["needed"] == "option":
            key, _, value = c.get("option", "").partition("=")
            if value not in values(options.get(key, {})):
                wrong.append(f"{board['file']}: {c['id']}: no option {c.get('option')}")
        for value in c.get("oneOf", {}):
            if value not in values(options.get(c.get("chosenBy"), {})):
                wrong.append(f"{board['file']}: {c['id']}: {c.get('chosenBy')} cannot be {value}")
        if "chosenBy" in c and c["chosenBy"] not in options:
            wrong.append(f"{board['file']}: {c['id']}: no option {c['chosenBy']}")
    for c in data.get("components", []):
        if "bootArguments" in c or "advisedBootArguments" in c:
            wrong.append(f"{board['file']}: {c['id']} has start arguments of its own")
        if not c.get("firmware", {}).get("license", LICENSES).startswith(LICENSES):
            wrong.append(f"{board['file']}: {c['id']}: the license is at an address that is not allowed")
        for package in c.get("firmware", {}).get("packages", []):
            if not package.get("url", "").startswith(RADIO) or not re.fullmatch(r"[0-9a-f]{64}", package.get("sha256", "")):
                wrong.append(f"{board['file']}: {c['id']}: a package that is not from Raspberry Pi's own server, or without a checksum")
for f in root.rglob("*"):
    if f.is_file() and ".git" not in f.parts and f.name not in ("local.json", ".DS_Store") and re.search(rb"/(Users|home)/[a-z]", f.read_bytes()) and f.name != "check.py":
        wrong.append(f"{f.relative_to(root)}: a user's folder is in it")
for name in unpublished:
    print("not published yet:", name)
for line in unasked:
    print("not sure:", line)
for line in wrong:
    print("WRONG:", line)
print("WRONG" if wrong else "not everything could be asked" if unasked else "all right", f"({sum(map(len, built.values()))} parts, {len(release.get('boards', []))} boards)")
sys.exit(1 if wrong else 2 if unasked else 0)
