#!/usr/bin/env python3
"""check.py [--online] [folder]               do these lists fit together? Ends with 0 if all is right, 1 if not, 2 if something could not be asked
check.py --sum [folder]                    what each board gets with each macOS, all files added up, as JSON
check.py --against <old folder> [folder]   every single thing that differs in these sums: to be read before each push. With "nothing" as old folder: all of it
Every rule looks at the sum of a board and a macOS, never at a file alone, and says what has to be there, not only what must not. pitayaOS Installer has the same rules (ListsCheck.swift): whoever changes one here changes it there.
--online also asks GitHub whether each commit is ours. It only reads."""
import json, pathlib, re, subprocess, sys, unicodedata, urllib.error, urllib.request

args = sys.argv[1:]
online, summing = "--online" in args, "--sum" in args
older = args[args.index("--against") + 1] if "--against" in args else None
places = [a for a in args if not a.startswith("--") and a != older]
root = pathlib.Path(places[0]) if places else pathlib.Path(__file__).resolve().parent.parent
SCHEMA = 2
STATUS = {"tested", "untested", "experimental"}
STAGES = {"recovery", "update", "firstStart", "macOS"}
# Whoever changes one of these changes pitayaOS Installer as well: it refuses everything else
PAGES = ("https://apps.apple.com/", "https://developer.apple.com/", "https://support.apple.com/", "https://brew.sh/")
PACKAGES = {"uv", "meson", "ninja", "cmake", "pkgconf"}
FIRMWARE = r"https://raw\.githubusercontent\.com/raspberrypi/firmware/([0-9a-f]{40})/boot/"
RADIO = "https://archive.raspberrypi.com/debian/"
LICENSES = "https://gitlab.com/kernel-firmware/linux-firmware/"
NAME = r"[A-Za-z0-9][A-Za-z0-9 ._-]*"
# What no board can do without: for which kernel collection, and the parts. None: any part will do, as each chip has its own
NEEDED = {
    "kernel": (None, {"kernel"}), "storage": (None, None), "watchdog": (None, None), "display": (None, None), "io": (None, None),
    "memoryDisk": ("recovery", {"PitayaMemoryDisk"}), "keys": (None, {"PitayaSecrets"}), "setup": ("everyday", {"PitayaSetup", "PitayaSetupScript", "PitayaSetupFormat"}),
    "graphics": (None, None), "bootLoader": (None, {"planckBoot"}), "deviceTree": (None, None), "utilities": (None, {"Pi Settings", "Commands", "CommandSums"}),
}
# Of this chip, as it was tried
NEEDED_OF = {"BCM2712": {
    "storage": {"BroadcomBCM2712PCIe", "BroadcomBCM2712NVMe", "NVMeStubs"}, "watchdog": {"BroadcomBCM2712Watchdog"}, "display": {"BroadcomBCM2712Display", "BroadcomBCM2712Mailbox", "BroadcomBCM2712Clocks", "BroadcomBCM2712GPIO"},
    "io": {"RP1", "RP1XHCI", "RP1Ethernet", "RP1Fan"}, "graphics": {"BroadcomV3D71", "BroadcomV3D71MTLDriver"},
}}
# What Raspberry Pi's own firmware wants beside our loader
FILES_OF = {"BCM2712": {"bcm2712-rpi-5-b.dtb", "overlays/overlay_map.dtb", "overlays/bcm2712d0.dtbo", "overlays/vc4-kms-v3d-pi5.dtbo", "overlays/nospi10.dtbo"}}
# These are there only for people who want them, and hang on just this choice
CHOICES = {"settings": "nvram=partition", "video": "video=on", "wireless": "wireless=on", "card": "card=on", "header": "header=on"}
# Apple's own guards. Without one of them macOS would let through what a Mac stops
GUARDS = {"com.apple.driver.AppleMobileFileIntegrity", "com.apple.kext.CoreTrust", "com.apple.security.sandbox", "com.apple.security.quarantine", "com.apple.AppleSystemPolicy", "com.apple.iokit.EndpointSecurity"}
# What these starts can't do without
AMFI = {"amfi_get_out_of_my_way=1", "amfi_allow_any_signature=1"}
WORDS = {"recovery": AMFI | {"-wdt-no-iokit", "wdt=-1"}, "update": AMFI | {"-wdt-no-iokit", "wdt=-1", "-restore", "rd=md0"}, "firstStart": AMFI}
TREES = ("-macos-recovery.adt", "-macos-update.adt", "-macos.adt")
# Whoever builds one of these has to be warned, whatever the component is called
WARNED = {"PitayaSecrets"}
# The keys of each kind of file and thing, and what stands behind them: a text, a number, yes or no, a list of texts, texts by name, or a thing of another kind (one, a list of them, or some by name).
# An unknown key is a mistake: "macos" for "macOS" would count for nothing
T, N, B, TT, BY = "text", "number", "yes or no", "texts", "texts by name"
KEYS = {
    "release": {"schema": N, "name": T, "release": T, "status": T, "macOS": ["system"], "boards": ["entry"]},
    "system": {"version": T, "build": T, "file": T}, "entry": {"manufacturer": T, "id": T, "name": T, "identifier": T, "macOS": BY, "file": T, "picture": T},
    "common": {"components": ["component"]}, "chip": {"chip": T, "components": ["component"], "options": ["option"], "boardFirmware": "boardFirmware"},
    "board": {"manufacturer": T, "id": T, "on": TT, "tested": T, "components": ["component"], "options": ["option"], "missing": ["missing"]},
    "component": {"id": T, "title": T, "detail": T, "needed": T, "option": T, "builds": TT, "oneOf": BY, "chosenBy": T, "only": T, "firmware": "firmware", "lowersProtection": T, "macOS": "range", "note": T},
    "option": {"id": T, "title": T, "detail": T, "type": T, "default": T, "maxDigits": N, "values": ["value"], "conflicts": ["conflict"], "status": T, "note": T},
    "value": {"value": T, "title": T, "detail": T, "status": T, "partition": "partition"}, "conflict": {"option": T, "value": T, "reason": T}, "missing": {"id": T, "what": T, "blocks": B}, "range": {"from": T, "before": T},
    "partition": {"bytes": N, "type": T, "after": T, "alignment": N, "minimumAlignment": N, "fill": T, "note": T},
    "boardFirmware": {"from": T, "files": ["file"], "note": T}, "file": {"path": T, "sha256": T}, "firmware": {"from": T, "path": T, "files": TT, "note": T, "packages": ["package"], "license": T}, "package": {"url": T, "bytes": N, "sha256": T, "files": {"file"}},
    "macOS": {"version": T, "build": T, "note": T, "minimumDriveBytes": N, "requirements": ["requirement"], "projects": ["project"], "appleKexts": {"group"}, "bootArguments": "bootArguments"},
    "requirement": {"id": T, "minimum": T, "build": T, "needed": (T, TT), "from": T, "note": T, "packages": TT, "for": TT, "address": T, "bytes": N, "status": T},
    "project": {"name": T, "url": T, "commit": T, "tag": T, "builds": TT, "uses": TT, "steps": TT, "products": BY, "maker": T, "note": T},
    "group": {"identifiers": TT, "with": T, "only": T, "status": T, "note": T, "leaveOut": ["leaveOut"]}, "leaveOut": {"identifier": T, "with": T, "why": T},
    "bootArguments": {"note": T, "arguments": ["argument"]}, "argument": {"value": T, "needed": B, "lowersProtection": B, "stages": TT, "with": T, "option": T, "why": T},
}


# What a thing of its kind can't do without
MUST = {"requirement": {"id", "needed", "for", "bytes"}, "project": {"name", "builds"}, "component": {"id", "title", "detail", "needed", "builds"}, "option": {"id", "title", "detail", "type", "default"}, "value": {"value", "title"},
        "conflict": {"option", "value", "reason"}, "missing": {"id", "what", "blocks"}, "file": {"path", "sha256"}, "package": {"url", "bytes", "sha256", "files"}, "firmware": {"path", "files"}, "boardFirmware": {"from", "files"},
        "group": {"identifiers"}, "leaveOut": {"identifier", "with", "why"}, "argument": {"value", "needed", "why"}, "system": {"version", "build", "file"}, "entry": {"manufacturer", "id", "name", "identifier", "picture"},
        "macOS": {"version", "build", "minimumDriveBytes", "requirements", "projects", "appleKexts", "bootArguments"}, "common": {"components"}, "chip": {"chip", "components", "options", "boardFirmware"}, "board": {"manufacturer", "id", "on", "tested", "components", "options", "missing"}}


def shape(thing, want, where):
    """what in a file is of another kind than it should be"""
    if isinstance(want, tuple):
        if all(list(shape(thing, w, where)) for w in want):
            yield f"{where}: it is neither {' nor '.join(map(str, want))}"
    elif isinstance(want, list):
        if not isinstance(thing, list):
            yield f"{where}: it is no list"
        else:
            for n, t in enumerate(thing):
                yield from shape(t, want[0], f"{where} / {(t.get('id') or t.get('name') or t.get('value') or n) if isinstance(t, dict) else n}")
    elif isinstance(want, set):
        if not isinstance(thing, dict):
            yield f"{where}: it has no names"
        else:
            for name, t in thing.items():
                yield from shape(t, next(iter(want)), f"{where} / {name}")
    elif want in KEYS:
        if not isinstance(thing, dict):
            yield f"{where}: it is no {want}"
            return
        for key in sorted(MUST.get(want, set()) - thing.keys()):
            yield f"{where}: {key} is missing"
        for key, t in thing.items():
            yield from shape(t, KEYS[want][key], f"{where} / {key}") if key in KEYS[want] else [f"{where}: nobody knows the key “{key}”"]
    else:
        right = {T: isinstance(thing, str), N: type(thing) is int, B: type(thing) is bool, TT: isinstance(thing, list) and all(isinstance(t, str) for t in thing), BY: isinstance(thing, dict) and all(isinstance(t, str) for t in thing.values())}[want]
        if not right:
            yield f"{where}: it is no {want}" if want == T or want == N else f"{where}: not {want}"


def seen(text):
    """as a person can read it: what would move the cursor, turn the text around or hide in it stands there by its number"""
    return "".join(c if c.isprintable() and unicodedata.category(c) not in ("Cc", "Cf", "Co", "Cs", "Zl", "Zp") else f"\\u{{{ord(c):x}}}" for c in text)


def texts(thing):
    """all keys and all texts in it"""
    if isinstance(thing, str):
        yield thing
    elif isinstance(thing, dict):
        yield from thing
    for t in thing.values() if isinstance(thing, dict) else thing if isinstance(thing, list) else []:
        yield from texts(t)


class Lists:
    """one folder with lists, its mistakes and its sums"""

    def __init__(self, folder):
        self.root, self.wrong, self.files, self.sums, self.misshapen = pathlib.Path(folder), [], {}, {}, False
        self.release = self.load("release.json", "release")
        if self.release.get("schema") != SCHEMA:
            self.wrong.append(f"release.json: schema is not {SCHEMA}")
        self.macOS = {}
        if self.misshapen:
            return
        for entry in self.release.get("macOS", []):
            self.macOS[entry.get("build")] = self.load(entry.get("file", ""), "macOS", r"macOS/[A-Za-z0-9]+\.json")
        for board in self.release.get("boards", []):
            if "file" in board:
                self.add_up(board)

    def load(self, name, kind, pattern=None):
        """a file, once. Its place says what kind it is"""
        if name in self.files:
            return self.files[name]
        self.files[name] = {}
        if pattern and not re.fullmatch(pattern, name):
            self.wrong.append(f"“{name}” is no place for a list")
            return {}

        def once(pairs):   # JSON allows a key twice, and one program then takes the first and another the last
            if len({k for k, _ in pairs}) != len(pairs):
                raise ValueError(f"a key is there twice among {[k for k, _ in pairs][:6]}")
            return dict(pairs)
        try:
            data = json.loads((self.root / name).read_text(), object_pairs_hook=once)
            if not isinstance(data, dict):
                raise ValueError("no object")
        except (OSError, ValueError) as why:
            self.wrong.append(f"{name}: {why}")
            return {}
        mistakes = list(shape(data, kind, name)) + [f"{name}: a sign that nobody can see in “{seen(t)[:80]}”" for t in texts(data) if seen(t) != t]
        self.wrong += mistakes
        self.misshapen |= bool(mistakes)
        self.files[name] = data
        return data

    def fits(self, thing, version, where):
        """whether a component is for this macOS. Numbers part by part: 26.10 is behind 26.9, and 27 is 27.0"""
        if "macOS" not in thing:
            return True
        span = thing["macOS"]
        if not span or not all(re.fullmatch(r"[0-9]+(\.[0-9]+)*", v) for v in span.values()):
            self.wrong.append(f"{where}: the range of macOS is none")
            return False
        if "from" in span and "before" in span and numbers(span["from"]) >= numbers(span["before"]):
            self.wrong.append(f"{where}: the range of macOS is empty")
        return numbers(span.get("from", "0")) <= numbers(version) and ("before" not in span or numbers(version) < numbers(span["before"]))

    def add_up(self, entry):
        """what this board has with each of its macOS. Nothing replaces anything: what comes twice is a mistake"""
        name = entry.get("file", "")
        board = self.load(name, "board", r"boards/[a-z0-9]+/[a-z0-9]+\.json")
        on = board.get("on", [])
        if not on or len(set(on)) != len(on):
            self.wrong.append(f"{name}: “on” names nothing, or one file twice")
        if (board.get("manufacturer"), board.get("id")) != (entry.get("manufacturer"), entry.get("id")):
            self.wrong.append(f"{name}: another board than release.json says")
        layers = [(n, self.load(n, "common" if n == "common.json" else "chip", r"common\.json|chips/[a-z0-9]+\.json")) for n in on] + [(name, board)]
        if self.misshapen:
            return
        chips = [d for _, d in layers if "chip" in d]
        if len(chips) != 1 or "common.json" not in on:
            self.wrong.append(f"{name}: it does not stand on common.json and one chip")
        states = entry.get("macOS")
        if not states:
            self.wrong.append(f"{entry.get('id')}: no macOS goes with it")
            return
        for build, status in states.items():
            system = self.macOS.get(build)
            if system is None:
                self.wrong.append(f"{entry.get('id')}: there is no list for macOS {build}")
                continue
            total = {"chip": chips[0]["chip"] if chips else "", "status": status, "tested": board.get("tested", ""), "missing": board.get("missing", []), "components": [], "options": [], "boardFirmware": None}
            version, gone = str(system.get("version", "0")), set()
            for where, data in layers:
                for part in data.get("components", []):
                    if self.fits(part, version, f"{where}: {part.get('id')}"):
                        total["components"].append({k: v for k, v in part.items() if k != "macOS"})
                    elif "option" in part:
                        gone.add(part["option"].partition("=")[0])
                total["options"] += data.get("options", [])
                if "boardFirmware" in data:
                    if total["boardFirmware"] is not None:
                        self.wrong.append(f"{name}: two files for the board's own firmware")
                    total["boardFirmware"] = data["boardFirmware"]
            # An option goes with its component, unless something else still asks for it
            asked = {c.get("option", "").partition("=")[0] for c in total["components"]} | {c.get("chosenBy") for c in total["components"]} | {a.get("option", "").partition("=")[0] for a in system.get("bootArguments", {}).get("arguments", [])}
            total["options"] = [o for o in total["options"] if o.get("id") not in gone - asked]
            self.sums[(entry.get("id"), build)] = total


def numbers(version):
    n = [int(x) for x in version.split(".")] if re.fullmatch(r"[0-9]+(\.[0-9]+)*", version) else [0]
    while n and n[-1] == 0:
        n.pop()
    return n


def values(option, planned=True):
    """what an option can be set to"""
    if option.get("type") == "toggle":
        return ["on", "off"]
    return [v.get("value") for v in option.get("values", []) if planned or v.get("status") != "planned"]


def chosen(text, options, planned=True):
    """whether “video=on” is an option that is there and a value that it can have"""
    key, _, value = text.partition("=")
    return key in options and value in values(options[key], planned)


def check(lists):
    wrong, release = lists.wrong, lists.release
    if lists.misshapen:   # the rules below want each thing to be of its kind
        return

    def twice(what, names):
        for n in {n for n in names if names.count(n) > 1}:
            wrong.append(f"{what}: {n} is there twice")

    def named(what, names):
        for n in names:
            if not isinstance(n, str) or not re.fullmatch(NAME, n):
                wrong.append(f"{what}: “{n}” is no name")

    boards = release.get("boards", [])
    twice("release.json", [b.get("identifier") for b in boards])
    twice("release.json", [b.get("id") for b in boards])
    twice("release.json", [m.get("build") for m in release.get("macOS", [])])
    twice("release.json", [m.get("version") for m in release.get("macOS", [])])
    if not re.fullmatch(r"[0-9]+(\.[0-9]+)*", release.get("release", "")):
        wrong.append("release.json: the release is no number")
    if not any(total["status"] in ("tested", "experimental") for total in lists.sums.values()):
        wrong.append("release.json: no board can be built with any macOS")
    for text in (release.get("name"), release.get("release"), release.get("status")):
        if not text:
            wrong.append("release.json: its name, its release or its status is missing")
    for board in boards:
        named("release.json", [board.get("id"), board.get("manufacturer")])
        if not board.get("name") or not board.get("picture") or not board.get("identifier"):
            wrong.append(f"{board.get('id')}: no name, no picture or no identifier")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 .+-]*", board.get("name", "")):
            wrong.append(f"{board.get('id')}: a name that cannot be a file's: it goes into the name of the image")
        if "file" not in board and "macOS" in board:
            wrong.append(f"{board.get('id')}: it goes with a macOS, but has no file")
    for system in release.get("macOS", []):
        name, build = system.get("file", ""), system.get("build")
        if not any(b == build for _, b in lists.sums):
            wrong.append(f"{name}: no board goes with it")
        check_macos(lists, name, lists.macOS.get(build, {}), system, twice, named)
    for (board, build), total in lists.sums.items():
        check_sum(f"{board} with {build}", total, lists.macOS[build], release, wrong, twice, named)
    # A part that no board uses has been lost on the way: by a range, or by a letter
    for build, system in lists.macOS.items():
        used = {p for (_, b), total in lists.sums.items() if b == build for c in total["components"] for p in c.get("builds", []) + list(c.get("oneOf", {}).values())}
        for part in {b for p in system.get("projects", []) for b in p.get("builds", [])} - used:
            wrong.append(f"macOS {build}: {part} is built, and no board has a use for it")
    check_folder(lists)


def check_macos(lists, name, data, entry, twice, named):
    wrong = lists.wrong
    if (data.get("version"), data.get("build")) != (entry.get("version"), entry.get("build")) or not re.fullmatch(r"[0-9]+(\.[0-9]+)*", str(data.get("version"))):
        wrong.append(f"{name}: another version or build than release.json says")
    projects = data.get("projects", [])
    parts = [b for p in projects for b in p.get("builds", [])]
    twice(name, [p.get("name") for p in projects])
    twice(name, parts)
    named(name, parts + [p.get("name") for p in projects])
    needs = data.get("requirements", [])
    twice(name, [n.get("id") for n in needs])
    if not {"xcode", "kernelDebugKit", "macOS"} <= {n.get("id") for n in needs}:
        wrong.append(f"{name}: it does not say that Xcode, the debug kit and macOS are needed")
    for need in needs:
        if need.get("id") in ("xcode", "kernelDebugKit", "macOS") and (need.get("needed") != "always" or "status" in need):
            wrong.append(f"{name}: {need['id']} is always needed")
        for who in need["needed"] if isinstance(need.get("needed"), list) else []:
            if need.get("status") != "planned" and who not in {p.get("name") for p in projects}:
                wrong.append(f"{name}: {need.get('id')} is needed by {who}, which is no project here")
        if not need.get("for") or not set(need["for"]) <= {"install", "update"} or need.get("bytes", 0) <= 0 or not need.get("address", PAGES[0]).startswith(PAGES):
            wrong.append(f"{name}: {need.get('id')} does not say for what it is, or its room, or has no address of those that are allowed")
        if not set(need.get("packages", [])) <= PACKAGES:
            wrong.append(f"{name}: {need.get('id')}: packages that are not known: {sorted(set(need['packages']) - PACKAGES)}")
    groups = data.get("appleKexts", {})
    if not any("with" not in g and "only" not in g and g.get("identifiers") for g in groups.values()):
        wrong.append(f"{name}: no kexts of Apple's for every start")
    general = {i for g in groups.values() if not {"with", "only"} & g.keys() and g.get("status", "tested") == "tested" for i in g.get("identifiers", [])}
    if not GUARDS <= general - {o.get("identifier") for g in groups.values() for o in g.get("leaveOut", [])}:
        wrong.append(f"{name}: one of Apple's own guards is missing among the kexts: {sorted(GUARDS)}")
    if any(g.get("status") == "planned" for g in groups.values()):
        wrong.append(f"{name}: a group of Apple's kexts is only planned")
    if not 100_000_000_000 <= data.get("minimumDriveBytes", 0) <= 1_000_000_000_000:
        wrong.append(f"{name}: the smallest drive has no sensible size")
    # Each part lies under its own name among the built ones, so two of one name would be one
    twice(name, [path.split("/")[-1] for p in projects for path in p.get("products", {}).values()])
    for p in projects:
        for part, path in p.get("products", {}).items():
            if path.endswith(".kext") and not path.endswith(f"/{part}.kext"):
                wrong.append(f"{name}: {part} is taken from {path}")
    for which, kexts in groups.items():
        twice(f"{name}: {which}", kexts.get("identifiers", []))
        if "with" in kexts and kexts["with"] not in {p.get("name") for p in projects}:
            wrong.append(f"{name}: {which}: with {kexts['with']}, which is no project here")
        if kexts.get("only", "everyday") not in ("recovery", "everyday"):
            wrong.append(f"{name}: {which}: only {kexts['only']}")
        for out in kexts.get("leaveOut", []):
            if out.get("with") not in parts or not out.get("why"):
                wrong.append(f"{name}: {which}: {out.get('identifier')} is left out with {out.get('with')}, which nothing builds, or without a reason")
            if out.get("identifier") in kexts.get("identifiers", []):
                wrong.append(f"{name}: {which}: {out['identifier']} is listed and left out")
        for i in kexts.get("identifiers", []):
            if not re.fullmatch(r"com\.apple\.[A-Za-z0-9._-]+", i) or i == "com.apple.kernel":
                wrong.append(f"{name}: {which}: {i} is no identifier of Apple's")
    boot = data.get("bootArguments", {})
    twice(f"{name}: start arguments", [a.get("value") for a in boot.get("arguments", [])])
    for stage, words in WORDS.items():
        there = {a.get("value") for a in boot.get("arguments", []) if a.get("needed") and not {"option", "with"} & a.keys() and stage in a.get("stages", [stage])}
        if not words <= there:
            wrong.append(f"{name}: the start {stage} misses {sorted(words - there)}")
    for argument in boot.get("arguments", []):
        if not argument.get("needed") and "option" not in argument:
            wrong.append(f"{name}: the start argument {argument.get('value')} is neither needed nor hangs on an option")
        value = argument.get("value", "")
        if not argument.get("why") or "needed" not in argument or not set(argument.get("stages", [])) <= STAGES or argument.get("stages") == [] or not re.fullmatch(r"[-A-Za-z0-9_.=]+", value):
            wrong.append(f"{name}: the start argument {value} has no reason, or a stage that is not there")
        if "with" in argument and argument["with"] not in parts:
            wrong.append(f"{name}: the start argument {value} is with {argument['with']}, which nothing builds")
        if re.match(r"v3d|hevc|iommu|bcm2712|bcm2835|rp1|pitaya|planck", value.lstrip("-")):
            wrong.append(f"{name}: the start argument {value} is for trials: our drivers decide by themselves")
        if re.match(r"amfi|cs_", value.lstrip("-")) and (argument.get("lowersProtection") is not True or "macOS" in argument.get("stages", ["macOS"])):
            wrong.append(f"{name}: the start argument {value} takes macOS's check of programs away: only with lowersProtection, and never for the stage macOS")
    for p in projects:
        who = f"{name}: {p.get('name')}"
        if not (lists.release.get("status") == "draft" and "url" not in p and "commit" not in p):
            if not re.fullmatch(r"[0-9a-f]{40}", p.get("commit", "")) or p.get("url") != f"https://github.com/pitayaOS/{p.get('name')}.git":
                wrong.append(f"{who}: no whole commit, or another address than its own")
        if p.get("builds") and "steps" not in p and p.get("maker") != "loader":
            wrong.append(f"{who}: nothing says how it is built")
        if "steps" in p and (not p["steps"] or set(p.get("products", {})) != set(p.get("builds", []))):
            wrong.append(f"{who}: products and builds do not name the same parts, or there are no steps")
        if any(path.startswith(("/", "~")) or ".." in path for path in p.get("products", {}).values()):
            wrong.append(f"{who}: a product outside of the project's folder")
        if p.get("maker") not in (None, "loader") or p.get("maker") and p.get("name") != "planckBoot":
            wrong.append(f"{who}: maker {p['maker']}")
        for used in p.get("uses", []):
            if used not in parts:
                wrong.append(f"{who} uses {used}, which nothing here builds")


def check_sum(name, total, system, release, wrong, twice, named):
    components, options = total["components"], {o.get("id"): o for o in total["options"]}
    built = {b for p in system.get("projects", []) for b in p.get("builds", [])}
    if total["status"] not in STATUS:
        wrong.append(f"{name}: status {total['status']}")
    twice(name, [c.get("id") for c in components])
    twice(name, [o.get("id") for o in total["options"]])
    named(name, [c.get("id") for c in components] + list(options))
    for thing in components + total["options"]:
        if not thing.get("title") or not thing.get("detail"):
            wrong.append(f"{name}: {thing.get('id')} has no title or no detail")

    # What has to be there, by what it is and not only by its name
    for which, (only, parts) in NEEDED.items():
        them = [c for c in components if c.get("id") == which]
        parts = parts or NEEDED_OF.get(total["chip"], {}).get(which) or set()
        if len(them) != 1 or them[0].get("needed") != "always" or them[0].get("only") != only or not them[0].get("builds") or not parts <= set(them[0]["builds"]):
            wrong.append(f"{name}: {which} is not there for everybody, with all of its parts: {sorted(parts)}")
    if total["chip"] not in NEEDED_OF:
        wrong.append(f"{name}: nobody knows what the chip {total['chip']} cannot do without")
    for c in components:
        if c.get("id") in CHOICES and c.get("option") != CHOICES[c["id"]]:
            wrong.append(f"{name}: {c['id']} does not hang on {CHOICES[c['id']]}")
        if "BroadcomBCM2712SDHCI" in c.get("builds", []) + list(c.get("oneOf", {}).values()) and c.get("option") != "card=on":
            wrong.append(f"{name}: the card's driver is there for people who did not ask for it: macOS can erase the card that starts the board")
        if c.get("id") in ("settings", "wireless") and "only" in c or c.get("id") == "wireless" and len(c.get("firmware", {}).get("files", [])) != 4:
            wrong.append(f"{name}: {c['id']} is not there for every start, or without its files")
    trees = [p for c in components if c.get("id") == "deviceTree" for p in c.get("builds", []) if p.endswith(".adt")]
    if [sum(p.endswith(end) and (end != TREES[2] or not p.endswith(TREES[:2])) for p in trees) for end in TREES] != [1, 1, 1]:
        wrong.append(f"{name}: not one device tree for each start")
    nvram = options.get("nvram", {})
    if not chosen("nvram=partition", options, planned=False) or not any(c.get("id") == "settings" and c.get("option") == "nvram=partition" and "PitayaNOR" in c.get("builds", []) for c in components) or nvram.get("default") != "partition":
        wrong.append(f"{name}: macOS's settings have no place on the drive")
    firmware = total["boardFirmware"]
    if not isinstance(firmware, dict) or not re.fullmatch(FIRMWARE, str(firmware.get("from"))) or not firmware.get("files"):
        wrong.append(f"{name}: the board's own firmware has no files, or they are not from one commit of Raspberry Pi's own repository")
    else:
        if any(not re.fullmatch(r"[A-Za-z0-9._/-]+", f.get("path", "")) or ".." in f["path"] or f["path"].startswith("/") or not re.fullmatch(r"[0-9a-f]{64}", f.get("sha256", "")) for f in firmware["files"]):
            wrong.append(f"{name}: a file of the board's firmware has no proper path or checksum")
        twice(name, [f.get("path") for f in firmware["files"]])
        if not FILES_OF.get(total["chip"], set()) <= {f.get("path") for f in firmware["files"]}:
            wrong.append(f"{name}: the board's firmware misses files")

    for c in components:
        who = f"{name}: {c.get('id')}"
        parts = c.get("builds", []) + list(c.get("oneOf", {}).values())
        for part in parts:
            if part not in built:
                wrong.append(f"{who} needs {part}, which nothing builds for macOS {system.get('version')}")
        if c.get("only", "everyday") not in ("recovery", "everyday"):
            wrong.append(f"{who}: only {c['only']}")
        if c.get("needed") not in ("always", "option") or (c.get("needed") == "option") != ("option" in c):
            wrong.append(f"{who}: whether it is needed is not said")
        if "option" in c and not chosen(c["option"], options):
            wrong.append(f"{who}: no option {c['option']}")
        if "chosenBy" in c and c["chosenBy"] not in options or set(c.get("oneOf", {})) - set(values(options.get(c.get("chosenBy"), {}))):
            wrong.append(f"{who}: no option {c.get('chosenBy')}, or not with these values")
        if WARNED & set(parts) and len(c.get("lowersProtection", "").strip()) < 40:
            wrong.append(f"{who} builds {sorted(WARNED & set(parts))} and warns of nothing")
        radio = c.get("firmware")
        if radio is not None:
            if not radio.get("license", LICENSES).startswith(LICENSES):
                wrong.append(f"{who}: the license is at an address that is not allowed")
            for package in radio.get("packages", []):
                if not package.get("url", "").startswith(RADIO) or not re.fullmatch(r"[0-9a-f]{64}", package.get("sha256", "")) or "bytes" not in package:
                    wrong.append(f"{who}: a package that is not from Raspberry Pi's own server, or without a checksum")
            if not set(radio.get("files", [])) <= {f for p in radio.get("packages", []) for f in p.get("files", {})}:
                wrong.append(f"{who}: a file that no package has")
    if sum(p.startswith("kernel") for c in components for p in c.get("builds", [])) != 1:
        wrong.append(f"{name}: not one kernel")
    if not any(c.get("id") == "deviceTree" and len(c.get("lowersProtection", "").strip()) >= 40 for c in components):
        wrong.append(f"{name}: nobody is warned that kernel and drivers are not signed by Apple")

    before = set()
    for o in total["options"]:
        who = f"{name}: {o.get('id')}"
        for shown in [o] + o.get("values", []):
            if len(shown.get("detail", "")) > 64:
                wrong.append(f"{who}: a detail of {len(shown['detail'])} characters; the app shows 64")
        if o.get("status", "tested") != "tested":
            wrong.append(f"{who}: an option that cannot be chosen yet: it would be shown with one value and used with another")
        named(name, [v for v in values(o)])
        twice(who, values(o))
        if o.get("type") not in ("toggle", "choice", "hex"):
            wrong.append(f"{who}: type {o.get('type')}")
        elif o["type"] == "hex":
            if not re.fullmatch(r"[0-9a-fA-F]{0,%d}" % o.get("maxDigits", 0), o.get("default", "-")):
                wrong.append(f"{who}: the default is no such number")
        elif o.get("default") not in values(o, planned=False):
            wrong.append(f"{who}: the default {o.get('default')} cannot be chosen")
        for c in o.get("conflicts", []):
            # The app looks only at options before this one
            if c.get("option") not in before or not chosen(f"{c.get('option')}={c.get('value')}", options) or not c.get("reason"):
                wrong.append(f"{who}: a conflict with {c.get('option')}={c.get('value')}, which is not there, comes later or has no reason")
        before.add(o.get("id"))
    if options.get("card", {}).get("default", "off") != "off":
        wrong.append(f"{name}: whoever did not ask for the card slot must not have it: macOS can erase the card that starts the board")
    for argument in system.get("bootArguments", {}).get("arguments", []):
        if "option" in argument and not chosen(argument["option"], options):
            wrong.append(f"{name}: the start argument {argument.get('value')} waits for {argument['option']}, which cannot be chosen")

    twice(name, [m.get("id") for m in total["missing"]])
    if any("blocks" not in m or not m.get("what") for m in total["missing"]):
        wrong.append(f"{name}: something is missing, and nothing says what, or whether it blocks a build")
    if not {"passwordPage", "update"} <= {m.get("id") for m in total["missing"]}:
        wrong.append(f"{name}: nobody is told of FileVault's page or of macOS's updates. When one of them works, change this rule and the app")
    if not total["tested"]:
        wrong.append(f"{name}: nothing says on which kind of it this was tried")


def check_folder(lists):
    """what others would get from GitHub: the names in just this spelling, nothing beside them, and no link"""
    wrong, root = lists.wrong, lists.root
    there = {str(f.relative_to(root)) for f in root.rglob("*.json") if ".git" not in f.parts and str(f.relative_to(root)) not in ("local.json", "local.example.json", "SIGNED.json")}
    for name in there ^ set(lists.files):
        wrong.append(f"{name}: " + ("no list names it" if name in there else "it is not there, or in another spelling"))
    names = [pathlib.PurePath(n).name for n in there]
    for n in {n for n in names if names.count(n) > 1}:
        wrong.append(f"two files are called {n}: in the app they lie in one folder")
    if any((root / n).is_symlink() for n in there):
        wrong.append("a list is a link")
    if (root / ".git").exists():
        out = subprocess.run(["git", "-C", str(root), "ls-files"], capture_output=True, text=True)
        for name in there - set(out.stdout.split("\n")):
            wrong.append(f"{name}: git does not know it yet")
    for f in root.rglob("*"):
        if f.is_file() and ".git" not in f.parts and f.name not in ("local.json", ".DS_Store", "check.py") and re.search(rb"/(Users|home)/[a-z]", f.read_bytes()):
            wrong.append(f"{f.relative_to(root)}: a user's folder is in it")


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


def check_online(lists):
    unasked = []
    asked = {}
    for (board, _), total in lists.sums.items():
        found = re.fullmatch(FIRMWARE, str((total["boardFirmware"] or {}).get("from")))
        if found and found[1] not in asked:
            asked[found[1]] = its = ours("raspberrypi/firmware", found[1], "master")
            if its is None:
                unasked.append("GitHub does not say whether the commit of the board's firmware is Raspberry Pi's")
            elif not its:
                lists.wrong.append(f"{board}: the board's firmware is from a commit that is not on Raspberry Pi's master")
    for p in [p for system in lists.macOS.values() for p in system.get("projects", []) if "url" in p and "commit" in p]:
        if (p["name"], p["commit"]) in asked:
            continue
        asked[(p["name"], p["commit"])] = True
        out = subprocess.run(["git", "ls-remote", p["url"]], capture_output=True, text=True, timeout=30)
        if out.returncode:
            unasked.append(f"{p['name']}: {p['url']} does not answer")
            continue
        heads = {l.split("\t")[1]: l.split("\t")[0] for l in out.stdout.split("\n") if "\t" in l}
        # refs/pull/ holds strangers' commits
        its = p["commit"] in [c for ref, c in heads.items() if ref == "refs/heads/main" or ref.startswith("refs/tags/")] or ours("pitayaOS/" + p["name"], p["commit"])
        if its is None:
            unasked.append(f"{p['name']}: GitHub does not say whether {p['commit'][:12]} is ours")
        elif not its:
            lists.wrong.append(f"{p['name']}: {p['commit'][:12]} is not on our main, and no tag of ours")
        if "tag" in p and p["commit"] not in (heads.get(f"refs/tags/{p['tag']}"), heads.get(f"refs/tags/{p['tag']}^{{}}")):
            lists.wrong.append(f"{p['name']}: the tag {p['tag']} is not {p['commit'][:12]}")
    return unasked


# No list may have this sign, so nothing in a list can be mistaken for what is added here
OWN = "\0"
ORDER = OWN + "the order"


def leaves(thing, at=()):
    """every single value with its way to it. In a list of things each goes by its name, so that one more at the beginning doesn't change all others"""
    if isinstance(thing, dict) and thing:
        for key, t in thing.items():
            yield from leaves(t, at + (str(key),))
    elif isinstance(thing, list) and thing:
        names = []
        for t in thing:
            name = str(next((t[k] for k in ("id", "name", "value", "identifier", "path", "url", "build") if k in t), "")) if isinstance(t, dict) else str(t)
            names.append(name)
            name += f"{OWN} (number {names.count(name)} of this name)" if names.count(name) > 1 else ""
            yield from leaves(t, at + (name,)) if isinstance(t, (dict, list)) else [(at + (name,), True)]
        yield at + (ORDER,), names
    else:
        yield at, thing


def is_order_shown(a, b):
    """not if things only came or went: each of them is said by itself. Where the same ones stand in another order, it is"""
    return [n for n in a or [] if n in (b or [])] != [n for n in b or [] if n in (a or [])]


def everything(lists):
    """the sums with all that a macOS file adds, as single values"""
    whole = {("release.json",): dict(leaves(lists.release))}
    for (board, build), total in lists.sums.items():
        whole[(board, build)] = dict(leaves(total | {"macOS": lists.macOS[build]}))
    return whole


def compare(before, after):
    """in lines, each thing that is new, gone or another. Nothing is cut off: whoever signs has to see all of it"""
    old, new = everything(before), everything(after)
    if not before.sums:   # In a form that these rules don't know: file against file then
        old, new = ({(name,): dict(leaves(data)) for name, data in l.files.items()} for l in (before, after))
    for which in sorted(old.keys() | new.keys()):
        a, b, title = old.get(which), new.get(which), " with macOS ".join(which)
        if a is None:   # A new macOS is compared with the one before it, else a changed commit would be one line among hundreds
            same = sorted((w for w in old if w[0] == which[0] and len(w) == len(which) == 2), key=lambda w: numbers(before.macOS[w[1]]["version"]))
            a, title = (old[same[-1]], f"{title}: NEW, compared with {same[-1][1]}") if same else ({}, f"{title}: NEW, all of it")
        elif b is None:
            yield f"{title}: GONE"
            continue
        lines = []
        for key in sorted(a.keys() | b.keys()):
            if a.get(key) == b.get(key) and (key in a) == (key in b):
                continue
            if key[-1] == ORDER and "steps" not in key and not is_order_shown(a.get(key), b.get(key)):
                continue
            lines.append("  " + way(key) + ": " + (f"NEW {value(b[key])}" if key not in a else f"GONE {value(a[key])}" if key not in b else change(a[key], b[key])))
        yield from [title, *lines] if lines or which not in old else []


def way(key):
    return " / ".join(key).replace(OWN, "")


def value(x):
    return "" if x is True else json.dumps(x, ensure_ascii=False)


def change(a, b):
    if isinstance(a, str) and isinstance(b, str) and max(len(a), len(b)) > 100:   # In a long text, the place itself
        start = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
        end = next((i for i, (x, y) in enumerate(zip(a[start:][::-1], b[start:][::-1])) if x != y), min(len(a), len(b)) - start)
        first = max(0, start - 30)
        a, b = (("..." if first else "") + t[first:len(t) - end + 30 if end > 30 else None] + ("..." if end > 30 else "") for t in (a, b))
    return f"{json.dumps(a, ensure_ascii=False)} -> {json.dumps(b, ensure_ascii=False)}"


lists = Lists(root)
check(lists)
if summing:
    print(json.dumps({f"{board} with {build}": total for (board, build), total in lists.sums.items()}, indent=1, sort_keys=True, ensure_ascii=False))
    sys.exit(1 if lists.wrong else 0)
if older:
    before = Lists(older) if older != "nothing" else None
    for line in before.wrong if before else []:
        print(seen(f"the older lists: {line}"))
    if before:
        lines = list(compare(before, lists))
    else:
        lines = [l for which, all_of_it in everything(lists).items() for l in [" with macOS ".join(which), *("  " + way(k) + f": {value(v)}" for k, v in all_of_it.items() if k[-1] != ORDER or "steps" in k)]]
    print("\n".join(map(seen, lines)) or "nothing differs for any board")
unasked = check_online(lists) if online and not lists.wrong else []
for line in unasked:
    print(seen(f"not sure: {line}"))
for line in lists.wrong:
    print(seen(f"WRONG: {line}"))
print("WRONG" if lists.wrong else "not everything could be asked" if unasked else "all right", f"({len(lists.sums)} of {len(lists.release.get('boards', []))} boards, {len(lists.macOS)} macOS)")
sys.exit(1 if lists.wrong else 2 if unasked else 0)
