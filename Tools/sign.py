#!/usr/bin/env python3
"""sign.py <folder>            signs the lists of the folder's last commit as the next release: shows all that changes, asks, and writes SIGNED.json and SIGNED.json.sig
sign.py --trial <folder>    the same with 1Password's question, but for another purpose: no app takes it, and nothing is written
sign.py --check <folder>    are the lists there signed, and just as they are now? Ends with 0 if so. Asks nobody for a key
sign.py --signature <folder>    is the signature of SIGNED.json right, whatever became of the lists since?
A person starts it in a Terminal and reads what it says. The key is in 1Password and stays there; its public half is in release-key.pub beside this program, and pitayaOS Installer knows it as well.
For signing it is started from a COPY of sign.py, check.py and release-key.pub that is not in the folder: whoever could change the lists on GitHub could change these three there as well."""
import datetime, hashlib, json, os, pathlib, re, subprocess, sys, tempfile

GITHUB = "https://github.com/pitayaOS/distribution-pitayaOS.git"
AGENT = pathlib.Path.home() / "Library/Group Containers/2BUA8C4S2C.com.1password/t/agent.sock"
RELEASE = r"[0-9]+(\.[0-9]+)*"
args = sys.argv[1:]
checking, trying, only_signature = "--check" in args or "--signature" in args, "--trial" in args, "--signature" in args
PURPOSE = "pitayaos-trial" if trying else "pitayaos-release"
# To try this program itself: a private key in a file, made for it. No app takes what it signs
own_key = args[args.index("--key-for-tests") + 1] if "--key-for-tests" in args else None
places = [a for a in args if not a.startswith("--") and a != own_key]
tools = pathlib.Path(__file__).resolve().parent
root = pathlib.Path(places[0] if places else tools.parent).resolve()


def end(text):
    sys.exit(f"sign.py: {text}")


def run(*words, given=None, **more):
    return subprocess.run([str(w) for w in words], input=given, capture_output=True, **more)


def public_keys():
    """each key's kind and itself, without a comment. The first one signs; the others have signed before it"""
    text = run("/usr/bin/ssh-keygen", "-y", "-P", "", "-f", own_key).stdout.decode() if own_key else (tools / "release-key.pub").read_text()
    keys = [" ".join(line.split()[:2]) for line in text.splitlines() if line.strip()]
    if not keys or not all(re.fullmatch(r"ssh-ed25519 [A-Za-z0-9+/=]+", k) for k in keys):
        end("the public key can't be read")
    return keys


def is_right(signature, data, keys=None, purpose="pitayaos-release"):
    with tempfile.TemporaryDirectory() as folder:
        folder = pathlib.Path(folder)
        (folder / "keys").write_text("".join(f'release namespaces="{purpose}" {k}\n' for k in keys or public_keys()))
        (folder / "sig").write_bytes(signature)
        return run("/usr/bin/ssh-keygen", "-Y", "verify", "-f", folder / "keys", "-I", "release", "-n", purpose, "-s", folder / "sig", given=data).returncode == 0


def used(read):
    """the lists that release.json leads to, with their bytes"""
    files = {"release.json": read("release.json")}
    release = json.loads(files["release.json"])
    for entry in release["macOS"] + [b for b in release["boards"] if "file" in b]:
        files[entry["file"]] = read(entry["file"])
    for board in [b["file"] for b in release["boards"] if "file" in b]:
        for name in json.loads(files[board])["on"]:
            files[name] = read(name)
    return release, files


def right_place(name):
    if not re.fullmatch(r"release\.json|common\.json|(macOS|chips)/[A-Za-z0-9]+\.json|boards/[a-z0-9]+/[a-z0-9]+\.json", name):
        end(f"{name!r} is no place for a list")
    return name


def git(*words):
    return run("/usr/bin/git", "-C", root, *words)


def at(version):
    """reads files as they are in this version: with their names in just the spelling that GitHub has, too"""
    def read(name):
        answer = git("show", f"{version}:{name}")
        if answer.returncode:
            end(f"{name} isn't in {version}")
        return answer.stdout
    return read


def sums(files):
    return {name: hashlib.sha256(files[name]).hexdigest() for name in sorted(files)}


def write(files, folder):
    for name, data in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(data)


def key_of(name):
    return [int(n) for n in name.split(".")]


def tags():
    answer = git("tag")
    if answer.returncode:
        end(f"{root} is no git repository")
    own = {t for t in answer.stdout.decode().split() if re.fullmatch(RELEASE, t)}
    answer = run("/usr/bin/git", "ls-remote", "--tags", "--refs", GITHUB)
    if answer.returncode:
        end("GitHub can't be asked for its releases. Nothing was signed")
    theirs = {t for t in re.findall(r"refs/tags/(\S+)", answer.stdout.decode()) if re.fullmatch(RELEASE, t)}
    if theirs - own:
        end(f"GitHub has releases that aren't here: {', '.join(sorted(theirs - own))}. Fetch them first (git fetch --tags)")
    return own


def signed_before():
    """all that was ever signed, by number, with the version of git where it is: from the tags, from every commit that is here, and from the folder. Each number once"""
    found = {}
    def add(data, signature, where):
        if not is_right(signature, data):
            return False
        signed = json.loads(data)
        had = found.setdefault(signed["number"], (signed, data, where))
        if had[1] != data:
            end(f"number {signed['number']} was signed twice, in {had[2]} and in {where}. Find out why before you sign anything")
        return True
    for tag in sorted(tags(), key=key_of):
        read = at(f"refs/tags/{tag}")
        data = read("SIGNED.json")
        if not add(data, read("SIGNED.json.sig"), f"refs/tags/{tag}"):
            end(f"the signature of the tag {tag} is wrong. Find out why before you sign anything")
        if json.loads(data)["release"] != tag:
            end(f"the tag {tag} is on release {json.loads(data)['release']}. Find out why before you sign anything")
        if json.loads(data)["files"] != sums(used(lambda name: read(right_place(name)))[1]):
            end(f"the lists in the tag {tag} aren't those that were signed. Find out why before you sign anything")
    for commit in git("log", "--all", "--format=%H", "--", "SIGNED.json").stdout.decode().split():
        both = [git("show", f"{commit}:{name}") for name in ("SIGNED.json", "SIGNED.json.sig")]
        if not any(b.returncode for b in both):
            add(both[0].stdout, both[1].stdout, commit[:12])
    if (root / "SIGNED.json").exists() and (root / "SIGNED.json.sig").exists():
        add((root / "SIGNED.json").read_bytes(), (root / "SIGNED.json.sig").read_bytes(), "the folder")
    return found


if checking:
    try:
        data = (root / "SIGNED.json").read_bytes()
        right = is_right((root / "SIGNED.json.sig").read_bytes(), data) and (only_signature or json.loads(data)["files"] == sums(used(lambda name: (root / right_place(name)).read_bytes())[1]))
    except FileNotFoundError:
        right = False
    print(("the signature is right" if only_signature else "signed, and just as they were signed") if right else "not signed" if only_signature else "not signed as they are now")
    sys.exit(0 if right else 1)

if not (sys.stdin.isatty() and sys.stdout.isatty()):
    end("a person starts this in a Terminal")
if tools.is_relative_to(root) and not own_key:
    end("this is started from a copy of its own, not from the folder that it signs: see the first lines of the program")
for name in ("sign.py", "check.py", "release-key.pub"):
    if (root / "Tools" / name).exists() and (root / "Tools" / name).read_bytes() != (tools / name).read_bytes():
        print(f"NOTE: Tools/{name} in the folder is another than the one beside this program, which is used. If that surprises you, stop here.\n")
commit = git("rev-parse", "HEAD").stdout.decode().strip()
if git("status", "--porcelain", "--untracked-files=all", "--", "*.json", ":!SIGNED.json", ":!local.json").stdout:
    end("lists in the folder were changed since its last commit. Commit them first: that commit is signed")
release, files = used(lambda name: at(commit)(right_place(name)))
name, before = release["release"], signed_before()
number = max(before, default=0) + 1
last = before[number - 1][0] if before else None
if not re.fullmatch(RELEASE, name):
    end(f"{name!r} is no name for a release")
if release["status"] == "draft" and not trying:
    end("release.json says that this is a draft")
for old, _, where in before.values():
    if key_of(name) <= key_of(old["release"]):
        end(f"release {old['release']} was signed already ({where}): this one needs a higher name")

with tempfile.TemporaryDirectory() as folder:
    folder = pathlib.Path(folder)
    write(files, folder / "new")
    against = "nothing"
    if last:
        # A signature lies one commit behind its lists, and they may have been changed since: the commit whose lists fit
        old_files = None
        for version in [before[number - 1][2]] * (before[number - 1][2] != "the folder") + git("log", "--all", "--format=%H", "-300").stdout.decode().split():
            try:
                found = used(lambda name: at(version)(right_place(name)))[1]
            except (SystemExit, KeyError, ValueError):
                continue
            if sums(found) == last["files"]:
                old_files = found
                break
        if not old_files:
            end(f"the lists of release {last['release']} aren't in any commit here, so nothing can be compared. If that signature was never pushed, delete SIGNED.json and SIGNED.json.sig, commit that, and give this release a higher name")
        write(old_files, folder / "old")
        against = folder / "old"
    print(f"{'A TRIAL. ' if trying else ''}Release {name}, " + (f"after release {last['release']} of {last['date']}. All that changes:" if last else "the first one. All that is in it:"), "\n", flush=True)
    if subprocess.run([str(w) for w in (sys.executable, "-B", tools / "check.py", "--online", "--against", against, folder / "new")]).returncode:
        end("not everything is right, or not everything could be asked. Nothing was signed")

signed = json.dumps({"number": number, "release": name, "date": datetime.date.today().isoformat(), "files": sums(files)}, indent=2).encode() + b"\n"
print("\n" + signed.decode())
if input(f"If somebody else has read these changes too, and you want them on other people's Macs, type {name} to sign: ").strip() != name:
    end("nothing was signed")

with tempfile.TemporaryDirectory() as folder:
    key = pathlib.Path(folder) / "key"
    key.write_text(public_keys()[0] + "\n")
    # Only the public half is here: ssh-keygen asks 1Password, and 1Password asks you
    answer = run("/usr/bin/ssh-keygen", "-Y", "sign", "-n", PURPOSE, "-f", own_key or key, given=signed, env=os.environ | {"SSH_AUTH_SOCK": str(AGENT)})
if answer.returncode or not is_right(answer.stdout, signed, public_keys()[:1], PURPOSE):
    end("it wasn't signed. " + answer.stderr.decode().strip())
if trying:
    print("The trial is right: your key signed, and the signature fits. Nothing was written, and no app would take it.")
    sys.exit()
(root / "SIGNED.json.sig").write_bytes(answer.stdout)
(root / "SIGNED.json").write_bytes(signed)
print(f"Signed: release {name}, number {number}. Now SIGNED.json and SIGNED.json.sig go into a commit right behind {commit[:12]}, with nothing else in it, and that commit gets the tag {name}.")
