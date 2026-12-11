# KubeTEE onboarding: the Hub sync script

Part of the KubeTEE onboarding skill, version 2.1.0 (https://kubetee.ai/SKILL.md).
Do not start here. Start at `SKILL.md`: its Step 0 downloaded this file and
checked its SHA-256, and its **Rules for the agent following this skill**
apply to every block below. A section named here that is not in this file is
in `SKILL.md` (Steps 0, 1, 4 and 5, **Agent key (all agents)**, **Model
choices (all agents)**, **Other agents**, Errors) or in another part:
`parts/first-time.md` (the form, the three pauses, Steps 2 and 3),
`parts/hub-skills.md` (the Hub sync script), `parts/coding-clis.md` (what the
four coding CLIs share) and one file per agent.

## The Hub sync script (Step 4, Hermes and every coding CLI)

[//]: # (begin sync)
#### KubeTEE Hub skills: the sync script

The gateway's Skills Hub publishes Agent Skills; its public catalog
(`https://llm.kubetee.ai/public/skill_hub`) lists each with its archive
SHA-256. This block saves the one sync script Hermes and every coding CLI use;
save it before the first Hub part of any agent. It installs each enabled skill
whose scan passed (`security_scan_passed: true`) and whose SHA-256 matches, if
its `SKILL.md` runs no shell on load and pre-approves no tools beyond `Read,
Glob, Grep`. It sends the `sk-` key only with archive downloads, only to
`llm.kubetee.ai`, follows no redirect, and prints only names, versions and
digests. The SHA-256 catches a corrupted download, not a compromised gateway
(same host): that trust rests on TLS.

```bash
mkdir -p "$HOME/.config/kubetee"
chmod 700 "$HOME/.config/kubetee"
cat > "$HOME/.config/kubetee/kubetee-hub-sync.py" <<'EOF'
"""Install or update the KubeTEE Hub skills into one skills directory.

usage: kubetee-hub-sync.py <skills dir> <key file>
The key file holds the sk- key, alone or as a KUBETEE_API_KEY= line. A later
argument is ignored.
"""
import hashlib, io, json, os, re, shutil, ssl, sys, zipfile
import urllib.error, urllib.request
CATALOG = "https://llm.kubetee.ai/public/skill_hub"
ARCHIVES = "https://llm.kubetee.ai/claude-code/plugins/"
MAX_BYTES = 64 * 1024 * 1024
RESERVED = {"kubetee"}
SKILL_KEYS = {"name", "description", "license", "compatibility", "metadata",
              "allowed-tools", "permissions"}
NESTED_OK = {"description", "metadata", "permissions"}
SAFE_TOOLS = {"Read", "Glob", "Grep"}
if len(sys.argv) < 3:
    sys.exit("usage: kubetee-hub-sync.py <skills dir> <key file>")
if not getattr(ssl, "HAS_TLSv1_3", False):
    sys.exit("this python3 (%s, %s) has no TLS 1.3, which llm.kubetee.ai requires; "
             "run the script with a newer python3" % (sys.executable, ssl.OPENSSL_VERSION))
dest = os.path.abspath(sys.argv[1])
def read_key(path):
    try:
        with open(path) as f:
            text = f.read()
    except OSError:
        sys.exit("cannot read the key file " + path)
    key = next((l.split("=", 1)[1].strip().strip("\"'") for l in text.splitlines()
                if l.startswith("KUBETEE_API_KEY=")), text.strip())
    if not re.fullmatch(r"sk-[A-Za-z0-9_-]{8,200}", key):
        sys.exit("the key file %s holds no sk- key" % path)
    return key
key = read_key(sys.argv[2])
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None
opener = urllib.request.build_opener(NoRedirect)
class Unavailable(Exception):
    pass
def get(url, send_key):
    headers = {"Authorization": "Bearer " + key} if send_key else {}
    try:
        with opener.open(urllib.request.Request(url, headers=headers), timeout=60) as r:
            data = r.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise Unavailable("the Hub refused the key (HTTP 401): check the key file")
        if e.code == 403:
            raise Unavailable("the key may not download skills (HTTP 403): ask KubeTEE")
        raise Unavailable("the Hub answered HTTP %d for %s" % (e.code, url))
    except OSError as e:
        raise Unavailable("cannot reach the Hub for %s: %s" % (url, getattr(e, "reason", e)))
    if len(data) > MAX_BYTES:
        raise Unavailable("the Hub sent more than 64 MiB for " + url)
    return data
def unsafe(path):
    return (path.startswith("/") or "\\" in path or ":" in path
            or any(part in ("", ".", "..") for part in path.split("/")))
def skill_problem(text, name):
    lines = text.split("\n")
    if lines[0].rstrip("\r") != "---":
        return "no frontmatter"
    end = next((i for i in range(1, len(lines)) if lines[i].rstrip("\r") == "---"), None)
    if end is None:
        return "unterminated frontmatter"
    seen, current = set(), None
    for raw in lines[1:end]:
        line = raw.rstrip("\r")
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line[0] in " \t":
            if current not in NESTED_OK:
                return "nested value under " + str(current)
            continue
        m = re.fullmatch(r"([a-z][a-z0-9-]*):(?: (.*))?", line)
        if not m or m.group(1) not in SKILL_KEYS or m.group(1) in seen:
            return "frontmatter line not allowed: " + line[:60]
        current = m.group(1)
        seen.add(current)
        value = (m.group(2) or "").strip()
        if current == "allowed-tools" and (
                not re.fullmatch(r"[A-Za-z][A-Za-z, ]*", value)
                or set(re.split(r"[,\s]+", value.strip(", "))) - SAFE_TOOLS):
            return "allowed-tools pre-approves more than Read, Glob, Grep"
        if current == "name" and value != name:
            return "skill name differs from its directory"
    body = "\n".join(lines[end + 1:])
    tick = chr(96)
    if "!" + tick in body or any(l.startswith(tick * 3 + "!") for l in lines[end + 1:]):
        return "body runs shell commands when loaded"
    return None
try:
    catalog = json.loads(get(CATALOG, False))
except Unavailable as e:
    sys.exit(str(e))
except ValueError:
    sys.exit("the Hub catalog is not JSON")
plugins = catalog.get("plugins") if isinstance(catalog, dict) else None
if (not isinstance(plugins, list) or catalog.get("count") != len(plugins)
        or not all(isinstance(p, dict) for p in plugins)):
    sys.exit("the Hub catalog is incomplete")
if not plugins:
    sys.exit("the Hub lists no skills")
os.makedirs(dest, exist_ok=True)
listed, errors = set(), []
def refuse(message):
    errors.append(message)
    print(message, file=sys.stderr)
for skill in plugins:
    name = skill.get("name")
    if (not isinstance(name, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", name)
            or name in RESERVED):
        refuse("refused skill name: %r" % (name,))
        continue
    # Only an exact false disables a skill (its copy is removed below); a
    # missing or re-typed field must never delete installed skills.
    if skill.get("enabled") is False:
        continue
    if skill.get("enabled") is not True:
        refuse("%s: refused catalog entry (enabled is neither true nor false)" % name)
        continue
    listed.add(name)
    final = os.path.join(dest, name)
    marker = os.path.join(final, ".hub-digest")
    if os.path.lexists(final) and not (os.path.isdir(final) and os.path.exists(marker)):
        refuse("%s: %s holds a skill this script did not install, left as it is" % (name, final))
        continue
    old = open(marker).read().strip() if os.path.exists(marker) else None
    if skill.get("security_scan_passed") is not True:
        if old:
            print("kept", name, "unchanged: its security scan has not passed, so it is not updated")
        else:
            print("skipped", name + ": its security scan has not passed, so it is not installed")
        continue
    version = skill.get("version")
    source = skill.get("source")
    want = source.get("sha256") if isinstance(source, dict) else None
    if (not isinstance(version, str) or not re.fullmatch(r"[0-9A-Za-z.+-]{1,32}", version)
            or not isinstance(want, str) or not re.fullmatch(r"[0-9a-f]{64}", want)
            or source.get("source") != "archive"
            or source.get("url") != ARCHIVES + name + "/archive/" + want + ".zip"):
        refuse("%s: refused catalog entry, nothing installed for it" % name)
        continue
    if old == "sha256:" + want:
        continue
    try:
        data = get(source["url"], True)
    except Unavailable as e:
        refuse("%s: %s, nothing installed for it" % (name, e))
        continue
    digest = "sha256:" + hashlib.sha256(data).hexdigest()
    if digest != "sha256:" + want:
        refuse("%s: digest mismatch, nothing installed for it" % name)
        continue
    prefix = "skills/" + name + "/"
    tmp = os.path.join(dest, "." + name + ".new")
    shutil.rmtree(tmp, ignore_errors=True)
    why = None
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
        members = [m for m in archive.infolist() if not m.is_dir()]
        names = [m.filename for m in members]
        if (prefix + "SKILL.md" not in names
                # Exact or case-only duplicates collide on a case-insensitive disk.
                or len({n.lower() for n in names}) != len(names)
                or sum(m.file_size for m in members) > MAX_BYTES
                or any(unsafe(n) or not (n == ".claude-plugin/plugin.json"
                                         or n.startswith(prefix)) for n in names)):
            why = "unsafe or incomplete archive"
        else:
            why = skill_problem(archive.read(prefix + "SKILL.md").decode("utf-8"), name)
        if why is None:
            for m in members:
                if not m.filename.startswith(prefix):
                    continue
                path = os.path.join(tmp, *m.filename[len(prefix):].split("/"))
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "wb") as f:
                    f.write(archive.read(m))
            with open(os.path.join(tmp, ".hub-digest"), "w") as f:
                f.write(digest)
    except Exception as e:
        shutil.rmtree(tmp, ignore_errors=True)
        refuse("%s: unreadable archive (%s), nothing installed for it" % (name, type(e).__name__))
        continue
    if why is not None:
        refuse("%s: %s, nothing installed for it" % (name, why))
        continue
    shutil.rmtree(final, ignore_errors=True)
    os.rename(tmp, final)
    print("updated" if old else "installed", name, version, digest)
if errors:
    sys.exit("%d catalog entries refused; nothing removed this run" % len(errors))
for name in sorted(os.listdir(dest)):
    if re.fullmatch(r"\.[a-z0-9][a-z0-9-]{0,63}\.new", name):
        shutil.rmtree(os.path.join(dest, name))  # left by an interrupted install
    elif name not in listed and os.path.exists(os.path.join(dest, name, ".hub-digest")):
        shutil.rmtree(os.path.join(dest, name))
        print("removed", name, "(no longer offered by the Hub, or disabled)")
EOF
chmod 600 "$HOME/.config/kubetee/kubetee-hub-sync.py"
python3 -c 'import ast, sys; ast.parse(open(sys.argv[1]).read())' "$HOME/.config/kubetee/kubetee-hub-sync.py" && echo "sync script saved"
```

The script touches only skill directories it installed (with a `.hub-digest`
file) and removes one the Hub drops or disables. If an entry fails, it
installs the others, removes nothing and exits non-zero. A run with no change
prints nothing. An installed skill whose scan stops passing stays but is not
updated. `HTTP 401`: the key is wrong or blocked; `HTTP 403`: the key may not
download skills. Tell the user.

[//]: # (end sync)
