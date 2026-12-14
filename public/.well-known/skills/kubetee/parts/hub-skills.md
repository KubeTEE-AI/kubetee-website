# KubeTEE onboarding: the Hub sync script and the agent's instructions

Part of the KubeTEE onboarding skill, version 2.2.12 (https://kubetee.ai/SKILL.md).
Do not start here. Start at `SKILL.md`: its Step 0 downloaded this file and
checked its SHA-256, and its **Rules for the agent following this skill**
apply to every block below. A section named here that is not in this file is
in `SKILL.md` (Steps 0, 1, 4 and 5, **Agent key (all agents)**, **Model
choices (all agents)**, **Other agents**, Errors) or in another part:
`parts/first-time.md` (the form, the three pauses, Steps 2 and 3),
`parts/hub-skills.md` (the Hub sync script, the key choice), `parts/coding-clis.md` (what the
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
    quotes = "\"'"
    key = next((l.split("=", 1)[1].strip().strip(quotes) for l in text.splitlines()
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

**The agent's instructions.** A KubeTEE agent also needs to know what it runs
on. This block saves `~/.config/kubetee/kubetee-instructions.py`, the one
text every Confidential setup writes into the file its agent reads at the
start of each session (the agent's part names the file). The text names the
agent's model and says where the live lists are: the agent's own skills
directory, its tool list, `GET /v1/models` and the public catalog. It copies
no list, so it does not change when a model, a tool or a skill does. A re-run
replaces only its own marked section, in place, so the model line follows the
stored choice and the user's own text stays where it is:

```bash
mkdir -p "$HOME/.config/kubetee"
chmod 700 "$HOME/.config/kubetee"
cat > "$HOME/.config/kubetee/kubetee-instructions.py" <<'EOF'
"""Write the KubeTEE instructions into the file an agent reads at the start of every session.

usage: kubetee-instructions.py <agent> <file> <model id>
agent: claude-code, codex, opencode, kimi-code or hermes. Only the marked section is replaced.
"""
import os, re, stat, sys
START = {"claude-code": "claude-kubetee", "codex": "codex-kubetee", "opencode": "opencode-kubetee",
         "kimi-code": "kimi-kubetee", "hermes": "hermes -p kubetee-tee"}
SKILLS = {"claude-code": "`~/.claude-kubetee/skills`", "codex": "`~/.codex-kubetee/skills`",
          "opencode": "`~/.config/opencode-kubetee/config/opencode/skills`",
          "kimi-code": "`~/.kimi-code-kubetee/skills`",
          # Hermes keeps its own skills in the same `skills` directory: name the two KubeTEE places only.
          "hermes": "`skills/kubetee-hub` of this Hermes profile, plus the `kubetee` skill in `skills/kubetee`"}
# What to do when no tool of the server is in the tool list.
ABSENT = dict.fromkeys(START, "They may load on demand: if you see none,\n  search or list your tools again "
                              "before you say there are none.")
# Codex lists them in every mode, but `codex exec` cannot ask the user to approve a call.
ABSENT["codex"] = ("In `codex exec` a call of one of them is\n  refused, because approval cannot be asked there: "
                   "say so, and that the\n  interactive session can call them. Do not try to turn the approval off.")
BEGIN = "<!-- kubetee-instructions begin: written by https://kubetee.ai/SKILL.md, replaced on every re-run -->"
END = "<!-- kubetee-instructions end -->"
TEXT = """# Using KubeTEE

You run on KubeTEE: AI inference inside hardware trusted execution
environments, reached through https://llm.kubetee.ai. The user starts you
with `{start}`.

- Your model is `{model}`, unless the user started you with another id.
  Asked which model you are, answer with that id, not with a name from memory.
- The models this key may use: `GET https://llm.kubetee.ai/v1/models`.
- The public catalog, https://llm.kubetee.ai/gamma/pricing.json (no key),
  lists the models, the skills, the services behind your tools and what each
  costs. Read it before you name a model, a price or a service. Never answer
  those from memory. Its `mcp_servers` entries are the services behind the
  tools of your one `kubetee` server, not more MCP servers.
- Your KubeTEE skills are the folders in {skills}. Each one describes when to
  use it.
- You have one KubeTEE MCP server, `kubetee`. The `kubetee` MCP server gives
  you tools; each tool's name starts with the name of the service behind it
  and carries its own description. {absent} A tool sends
  its query to that service, outside the model's confidential path: keep
  confidential content out of tool queries.
- Keys, credit, a model change and updates of this setup: the `kubetee` skill.

Other tools and skills you see are built into this agent, not provided by
KubeTEE.
"""
def fail(text):
    sys.exit("check failed: " + text)
def main():
    if len(sys.argv) != 4 or sys.argv[1] not in START:
        sys.exit("usage: kubetee-instructions.py <%s> <file> <model id>" % "|".join(START))
    agent, path, model = sys.argv[1:4]
    if not re.fullmatch(r"[A-Za-z0-9._:/-]+", model):
        sys.exit("no usable model id: run the agent's model part first")
    section = "%s\n%s%s\n" % (BEGIN, TEXT.format(start=START[agent], model=model, skills=SKILLS[agent], absent=ABSENT[agent]), END)
    if os.path.islink(path):
        fail("%s is a symbolic link; nothing written. Make it a regular file, then run this again" % path)
    old, mode = "", 0o600
    try:
        with open(path, encoding="utf-8") as f:
            old = f.read()
        mode = stat.S_IMODE(os.stat(path).st_mode)
    except FileNotFoundError:
        pass
    except UnicodeDecodeError:
        fail("%s is not UTF-8 text; nothing written" % path)
    except OSError as e:
        fail("cannot read %s (%s); nothing written" % (path, e.strerror))
    b, e = "<!-- kubetee-instructions begin", END
    if old.count(b) == 1 and old.count(e) == 1 and old.index(b) < old.index(e):
        # Replace the section where it is: the text before and after it stays in place.
        i, j = old.index(b), old.index(e) + len(e)
        j += old[j:j + 1] == "\n"
        new, rest = old[:i] + section + old[j:], old[:i] + old[j:]
    elif b in old or e in old:
        fail("the kubetee-instructions markers in %s are damaged; nothing written. Clear the lines from "
             "'<!-- kubetee-instructions begin' to '%s' (or what is left of them), then run this again" % (path, e))
    else:
        rest = old
        new = (old.rstrip("\n") + "\n\n" if old.strip() else "") + section
    if new == old:
        print("instructions already current in", path)
        return
    # What is neither this section nor the confidential rule of a Hermes profile is the user's: keep one copy.
    own = re.sub(r"(?s)# KubeTEE confidential agent\n.*?say which rule stops it\.\n(?:<!-- kubetee-confidential-rule end -->)?", "", rest)
    backup = path + ".before-kubetee"
    try:
        if own.strip() and not os.path.lexists(backup):
            fd = os.open(backup, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(old)
            print("kept the previous file as", backup)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".kubetee-new"
        if os.path.lexists(tmp):
            os.remove(tmp)
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(new)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except OSError as e:
        fail("cannot write %s (%s)" % (path, e.strerror))
    print("instructions for %s (model %s) written to %s" % (agent, model, path))
if __name__ == "__main__":
    main()
EOF
chmod 600 "$HOME/.config/kubetee/kubetee-instructions.py"
python3 -c 'import ast, sys; ast.parse(open(sys.argv[1]).read())' "$HOME/.config/kubetee/kubetee-instructions.py" && echo "instructions script saved"
```

It must print `instructions script saved`. The script keeps the user's own
text: before it changes a file that holds any, it keeps one copy as
`<file>.before-kubetee` (mode 600, never overwritten). It writes nothing and
prints `check failed: …` when the file is a symbolic link, a directory or not
UTF-8 text, or when its two marker lines are not both there, once, in order:
tell the user which file to fix. The coding CLIs run it in
**KubeTEE instructions (coding CLIs)**, Hermes in **KubeTEE skills (Hermes)**.
A Default setup gets no such file: this skill does not edit the user's own
instruction file, and the installed `kubetee` skill and Hub skills carry the
guidance there.

[//]: # (end sync)

## One key or a key per agent (Step 4 and Step 5)

[//]: # (begin keys)
A re-run never looks a key up by its name: it uses the key the agent already
stores, so a key created by an earlier version under the plain agent name
keeps working.

#### Key choice (all agents)

The user's answer to the Keys question of the form is `KEYS`: `separate` (a
key for each agent) or `shared` (one key for all the agents chosen). It is
asked only when two or more agents are set up; with one agent it is
`separate`. The choice is stored in `~/.config/kubetee/key-mode`. A setup made
before version 2.2.5 has no such file and has a key for each agent: it keeps
what it has.

- **`separate`:** run **Agent key (all agents)** once for each agent, with
  `KEY_NAME` set to that agent's name, then the agent's key part. Nothing else
  changes.
- **`shared`:** run **Agent key (all agents)** once, with `KEY_NAME=shared`.
  Then, before each agent's key part, run the block below with `KEYS=shared`.
  The first time it keeps the new key in `~/.config/kubetee/shared.key` (mode
  600); every time it puts a copy in `$KEYDIR` for the next agent's key part,
  which moves it into that agent's store as usual. One key is created, and
  every agent holds the same key.

Tell the user the limits of a shared key before they choose it, and again
before you act on one: the gateway counts its spend for all the agents
together, so what one agent spent cannot be read; a cap (`CAP`) on it is one
cap for all of them; and blocking, deleting or replacing it stops every agent
that uses it. The daily update job never creates, changes or deletes a key,
with either choice.

With `KEYS` empty the block changes nothing. It prints the stored choice and
which agents on this computer hold which key, matched by the key's SHA-256
(the `token` of `list-keys`), never by its alias. Run it that way on a re-run
(Step 0), and show the user the stored choice. Ask keep or change only when
the user asks to change it:

```bash
KEYS=
python3 - "$KEYS" <<'EOF'
import glob, hashlib, os, sys
keys = sys.argv[1]
home = os.path.expanduser("~")
conf = os.path.join(home, ".config", "kubetee")
keydir = os.path.join(home, ".config", "kubetee-onboarding")
def read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read().strip()
    except (OSError, UnicodeDecodeError):
        return ""
def put(path, text):
    """Write a private file (mode 600) without following a link."""
    if os.path.lexists(path):
        os.remove(path)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(text)
def holders():
    """{sha256 of a key: [agents on this computer that hold it]}, and {sha256: its stored name}."""
    found, names = {}, {}
    def add(agent, key, alias):
        if key.startswith("sk-"):
            digest = hashlib.sha256(key.encode()).hexdigest()
            found.setdefault(digest, []).append(agent)
            if alias:
                names.setdefault(digest, alias)
    for path in sorted(glob.glob(os.path.join(conf, "*.key"))):
        agent = os.path.basename(path)[:-4]
        if agent != "shared":
            add(agent, read(path), read(path[:-4] + ".alias"))
    root = os.path.join(home, ".hermes")
    for h in [root] + sorted(glob.glob(os.path.join(root, "profiles", "*"))):
        line = [l for l in read(os.path.join(h, ".env")).splitlines() if l.startswith("KUBETEE_API_KEY=")]
        if line:
            add("hermes:" + ("default" if h == root else os.path.basename(h)), line[-1].split("=", 1)[1].strip(),
                read(os.path.join(h, "scripts", "kubetee-key-alias")))
    shared = read(os.path.join(conf, "shared.key"))
    if shared.startswith("sk-"):
        names[hashlib.sha256(shared.encode()).hexdigest()] = read(os.path.join(conf, "shared.alias")) or "shared"
        found.setdefault(hashlib.sha256(shared.encode()).hexdigest(), [])
    return found, names
if keys == "":
    stored = read(os.path.join(conf, "key-mode"))
    print("key choice:", stored or "separate (none stored: a key for each agent, as before version 2.2.5)")
    found, names = holders()
    for digest, agents in sorted(found.items(), key=lambda kv: kv[1]):
        print("key %s (token %s): %s" % (names.get(digest, "with no stored name"), digest,
                                         ("held by " + ", ".join(agents)) if agents else "held by no agent here"))
    if not found:
        print("no agent on this computer holds a KubeTEE key")
elif keys == "separate":
    os.makedirs(conf, mode=0o700, exist_ok=True)
    put(os.path.join(conf, "key-mode"), "separate\n")
    print("key choice stored: separate. Run Agent key (all agents) once for each agent")
elif keys == "shared":
    store, staged = os.path.join(conf, "shared.key"), os.path.join(keydir, "key")
    os.makedirs(conf, mode=0o700, exist_ok=True)
    if not read(store).startswith("sk-"):
        alias = read(os.path.join(keydir, "alias"))
        if not read(staged).startswith("sk-"):
            sys.exit("no shared key yet: run Agent key (all agents) with KEY_NAME=shared, then this block again")
        if not alias.startswith("shared-"):
            sys.exit("the key waiting in %s is named %s, not shared-...: use it in its agent's key part first, "
                     "then create the shared key" % (keydir, alias or "nothing"))
        put(store, read(staged) + "\n")
        put(os.path.join(conf, "shared.alias"), alias + "\n")
    put(os.path.join(conf, "key-mode"), "shared\n")
    alias = read(os.path.join(conf, "shared.alias")) or "shared"
    if read(staged).startswith("sk-") and read(staged) != read(store):
        sys.exit("another key is waiting in %s: use it in its agent's key part first" % keydir)
    os.makedirs(keydir, mode=0o700, exist_ok=True)
    os.chmod(keydir, 0o700)
    put(staged, read(store))
    put(os.path.join(keydir, "alias"), alias)
    print("shared key %s is ready in %s for the next agent's key part" % (alias, keydir))
else:
    sys.exit("KEYS must be empty (show), separate or shared")
EOF
```

It never prints a key. **To change the choice later** (only when the user
asks): from separate to shared, run **Agent key (all agents)** with
`KEY_NAME=shared`, then this block with `KEYS=shared` and each agent's key
part in turn, check each agent, and delete the old keys by their `token` only
on the user's yes (Step 5). From shared to separate, store `KEYS=separate`,
run **Agent key (all agents)** and the key part for each agent, and delete the
shared key only when this block, with `KEYS` empty, shows that no agent holds
it any more; then delete `shared.key` and `shared.alias` in
`~/.config/kubetee`.
[//]: # (end keys)

[//]: # (begin keys-step5)
**A key that agents share.** Before you rename, block, delete or replace a
key, run **Key choice (all agents)** (Step 4) with `KEYS` empty: it prints
which agents on this computer hold each key, with the key's `token`. It sees
this computer only: a key can also be in use on another one. When more than
one agent holds the key, say this to the user before you act, with the
agents' names, and wait for a yes: *"This key is shared by `<agents>`.
Blocking or deleting it stops all of them, and replacing it means giving each
of them the new key."* A shared key has one spend figure and one cap
(`max_budget`) for all its agents.

To remove one agent, never delete a key another agent still holds. For a
coding CLI, set `REMOVE` to its name: this block deletes only that agent's
local copy of the key and says whether the key is still held (for Hermes, run **Key choice** first, then
remove the `KUBETEE_API_KEY` line from the profile's `.env` as said below):

```bash
REMOVE=
python3 - "$REMOVE" <<'EOF'
import glob, hashlib, os, sys
cli = sys.argv[1]
if cli not in ("claude-code", "codex", "opencode", "kimi-code"):
    sys.exit("set REMOVE to claude-code, codex, opencode or kimi-code")
home = os.path.expanduser("~")
conf = os.path.join(home, ".config", "kubetee")
def read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read().strip()
    except (OSError, UnicodeDecodeError):
        return ""
key = read(os.path.join(conf, cli + ".key"))
if not key.startswith("sk-"):
    sys.exit("%s holds no key in %s: nothing removed" % (cli, conf))
alias = read(os.path.join(conf, cli + ".alias")) or "with no stored name"
others = [os.path.basename(p)[:-4] for p in sorted(glob.glob(os.path.join(conf, "*.key")))
          if os.path.basename(p)[:-4] not in (cli, "shared") and read(p) == key]
root = os.path.join(home, ".hermes")
for h in [root] + sorted(glob.glob(os.path.join(root, "profiles", "*"))):
    if any(l.split("=", 1)[1].strip() == key for l in read(os.path.join(h, ".env")).splitlines()
           if l.startswith("KUBETEE_API_KEY=")):
        others.append("hermes:" + ("default" if h == root else os.path.basename(h)))
for name in (cli + ".key", cli + ".alias"):
    if os.path.lexists(os.path.join(conf, name)):
        os.remove(os.path.join(conf, name))
token = hashlib.sha256(key.encode()).hexdigest()
if others:
    print("removed the key copy of %s. Key %s (token %s) is still held by %s: do NOT block or delete it"
          % (cli, alias, token, ", ".join(others)))
else:
    print("removed the key copy of %s. No other agent on this computer holds key %s (token %s): delete it "
          "(Step 5) only on the user's yes%s" % (cli, alias, token, ", then delete shared.key and shared.alias in "
          + conf if read(os.path.join(conf, "shared.key")) == key else ""))
EOF
```

To replace a shared key (when it may have leaked, for example): delete
`shared.key` and `shared.alias` in `~/.config/kubetee` (the agents keep their
copies and go on working), run **Agent key (all agents)** with
`KEY_NAME=shared`, then **Key choice** with `KEYS=shared` and each agent's key
part in turn, check each agent, and only then delete the old key by its
`token`.

[//]: # (end keys-step5)

## Rust for the verifier (Verify, in `SKILL.md`)

[//]: # (begin rust)
#### Rust for the verifier

The verifier is built with the user's Rust. This part is only about the Rust
toolchain: the verifier's commit (`VERIFIER_REV`) and `--locked` stay exactly
as they are. Run this block first. It changes nothing: it says which Rust is
used and whether rustup's stable toolchain is behind the latest stable:

```bash
RUSTC="$(command -v rustc || true)"
BIN="${CARGO_HOME:-$HOME/.cargo}/bin"
if [ -z "$RUSTC" ]; then
  echo "RUST: none found"; echo "RUST UPDATE: none"
elif ! command -v rustup >/dev/null 2>&1 || [ "${RUSTC#"$BIN"/}" = "$RUSTC" ]; then
  echo "RUST: $RUSTC, $(rustc --version 2>&1 | head -n 1), not installed by rustup: used as it is"
  echo "RUST UPDATE: none"
else
  DEFAULT="$(rustup default 2>&1 | head -n 1)"
  echo "RUST: rustup, default toolchain $DEFAULT, $(rustc --version 2>&1 | head -n 1)"
  case "$DEFAULT" in
    stable-*)
      CHECK="$(rustup check 2>/dev/null | grep '^stable-' | head -n 1)"
      case "$CHECK" in
        *"pdate available"*) echo "RUST UPDATE: offer ($CHECK)" ;;
        *"p to date"*) echo "RUST UPDATE: none (stable is the latest release)" ;;
        *) echo "RUST UPDATE: none (could not check for a newer stable)" ;;
      esac ;;
    *) echo "RUST UPDATE: none (the default toolchain is not stable: left as it is)" ;;
  esac
fi
```

- **`RUST UPDATE: offer`**: ask the user with a question card before you
  change anything. Say first, with the two versions the line shows: "Your
  Rust stable toolchain is behind the latest release. Updating it changes the
  Rust stable toolchain in `~/.rustup` to the latest release, and changes
  nothing else." Answers: **Update Rust stable**; **Keep the installed
  version**. On a yes run `rustup update --no-self-update stable`, then build.
  On a no, build with the installed version, and say in the report that Rust
  was not updated and which version built the verifier.
- **`RUST UPDATE: none`**: ask nothing and change nothing. Tell the user which
  Rust is used and its version, as the `RUST:` line says, and build. A Rust
  that rustup did not install (Homebrew, a system package) is never updated
  here. A default toolchain that is not stable (nightly, a pinned version) is
  never changed and never updated: the build uses it. If it is older than the
  verifier needs, cargo says so and the build stops: tell the user, who
  decides.
- **`RUST: none found`**: the build block prints `cargo does not work here`;
  see below.

The daily update job never checks or updates Rust: it asks nothing.

The build block in `SKILL.md` tests that `cargo` runs, not only that a file
of that name exists: a `cargo` installed by rustup with no default toolchain
is on `PATH` but fails. If it prints `cargo does not work here`, ask the user
whether to install Rust with its official installer (rustup, into `~/.cargo`
and `~/.rustup`, no system change; it installs the latest stable), and on a
yes run this, then the build block again. When rustup is already installed, the block runs `rustup default
stable` only if rustup has no default toolchain. With a default toolchain set
it changes nothing: it shows the `cargo` error and stops, so the user decides:

```bash
if command -v rustup >/dev/null 2>&1; then
  case "$(rustup default 2>&1)" in
    *"no default toolchain"*) rustup default stable && cargo --version ;;
    *) echo "rustup already has a default toolchain, so nothing was changed. The cargo error:"; cargo --version; false ;;
  esac
else
  F="$(mktemp)" &&
  curl --proto '=https' --tlsv1.2 -fsSL -o "$F" https://sh.rustup.rs &&
  sh "$F" -y --profile minimal && . "$HOME/.cargo/env" && cargo --version
  rc=$?
  rm -f "$F"
  test "$rc" = 0
fi
```
[//]: # (end rust)
