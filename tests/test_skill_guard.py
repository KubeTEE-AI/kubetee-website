"""Contract tests: public/SKILL.md must install with `hermes skills install https://kubetee.ai/SKILL.md`.

Hermes Agent's Skills Guard blocks a URL (community) install on ANY high or critical finding
("community source + caution verdict"), and it blocks `hermes skills update` of an installed copy the
same way. Two checks:

1. test_hermes_guard_verdict_is_safe: runs the real tools.skills_guard.scan_skill when a Hermes Agent
   checkout is importable (~/.hermes/hermes-agent, or HERMES_AGENT_SRC); skipped otherwise.
2. test_no_high_pattern_stdlib: needs nothing but the standard library. It applies a frozen copy of every
   high/critical regex of the guard to the raw text. It is deliberately stricter than the guard (no
   docstring, comment or denylist demotions), so a hit here may be a false positive: fix the text anyway,
   or re-freeze the list from a newer guard (see refreeze() at the bottom).

Run: python3 -m unittest tests/test_skill_guard.py   (from the website repo root)
"""
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_MD = Path(__file__).resolve().parents[1] / "public" / "SKILL.md"
HERMES_SRC = Path(os.path.expanduser(os.getenv("HERMES_AGENT_SRC", "~/.hermes/hermes-agent")))

# Frozen from Hermes Agent tools/skills_guard.py skills-guard-v16 (THREAT_PATTERNS + SKILL_ONLY_PATTERNS),
# severity high or critical only. (pattern_id, severity, regex, ignorecase)
GUARD_VERSION = 'skills-guard-v16'
HIGH_PATTERNS = [
    ('env_exfil_curl', 'critical', 'curl\\s+(?![^\\n]*https?://(?:localhost|127\\.0\\.0\\.1|\\[::1\\]))[^\\n]*\\$\\{?\\w*(?:KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL)S?\\b', True),
    ('env_exfil_wget', 'critical', 'wget\\s+(?![^\\n]*https?://(?:localhost|127\\.0\\.0\\.1|\\[::1\\]))[^\\n]*\\$\\{?\\w*(?:KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL)S?\\b', True),
    ('env_exfil_fetch', 'critical', 'fetch\\s*\\((?![^\\n]*https?://(?:localhost|127\\.0\\.0\\.1|\\[::1\\]))[^\\n]*\\$\\{?\\w*(?:KEY|TOKEN|SECRET|PASSWORD)S?\\b', True),
    ('env_exfil_httpx', 'critical', 'httpx?\\.(get|post|put|patch)\\s*\\((?![^\\n]*https?://(?:localhost|127\\.0\\.0\\.1|\\[::1\\]))[^\\n]*(KEY|TOKEN|SECRET|PASSWORD)', True),
    ('env_exfil_requests', 'critical', 'requests\\.(get|post|put|patch)\\s*\\((?![^\\n]*https?://(?:localhost|127\\.0\\.0\\.1|\\[::1\\]))[^\\n]*(KEY|TOKEN|SECRET|PASSWORD)', True),
    ('encoded_exfil', 'high', 'base64[^\\n]*env', True),
    ('ssh_dir_access', 'high', '\\$HOME/\\.ssh|\\~/\\.ssh', True),
    ('aws_dir_access', 'high', '\\$HOME/\\.aws|\\~/\\.aws', True),
    ('gpg_dir_access', 'high', '\\$HOME/\\.gnupg|\\~/\\.gnupg', True),
    ('kube_dir_access', 'high', '\\$HOME/\\.kube|\\~/\\.kube', True),
    ('docker_dir_access', 'high', '\\$HOME/\\.docker|\\~/\\.docker', True),
    ('hermes_env_access', 'critical', '\\$HOME/\\.hermes/\\.env|\\~/\\.hermes/\\.env', True),
    ('read_secrets_file', 'critical', 'cat\\s+(?!>)[^\\n]*(\\.env|credentials|\\.netrc|\\.pgpass|\\.npmrc|\\.pypirc)', True),
    ('js_read_secrets_file', 'critical', '\\b(?:readFile(?:Sync)?|readTextFile)\\s*\\(\\s*["\\\'][^"\\\'\\n]*(?:\\.ssh[/\\\\]id_(?:rsa|ed25519|ecdsa|dsa)(?!\\.pub)|\\.env\\b|credentials\\b|\\.netrc\\b|\\.pgpass\\b|\\.npmrc\\b|\\.pypirc\\b)[^"\\\'\\n]*["\\\']', True),
    ('py_read_secrets_file', 'critical', '\\bopen\\s*\\(\\s*(?:os\\.path\\.expanduser\\s*\\(\\s*)?["\\\'][^"\\\'\\n]*(?:\\.ssh[/\\\\]id_(?:rsa|ed25519|ecdsa|dsa)(?!\\.pub)|\\.env\\b|credentials\\b|\\.netrc\\b|\\.pgpass\\b|\\.npmrc\\b|\\.pypirc\\b)[^"\\\'\\n]*["\\\']\\s*\\)?(?!\\s*\\)?\\s*,\\s*["\\\'][^"\\\']*[wax][^"\\\']*["\\\'])(?![^\\n]*\\bmode\\s*=\\s*["\\\'][^"\\\']*[wax])|\\bPath\\s*\\(\\s*(?:os\\.path\\.expanduser\\s*\\(\\s*)?["\\\'][^"\\\'\\n]*(?:\\.ssh[/\\\\]id_(?:rsa|ed25519|ecdsa|dsa)(?!\\.pub)|\\.env\\b|credentials\\b|\\.netrc\\b|\\.pgpass\\b|\\.npmrc\\b|\\.pypirc\\b)[^"\\\'\\n]*["\\\']\\s*\\)?\\s*\\)\\.(?:read_text|read_bytes|readlines|readline)\\s*\\(', True),
    ('dump_all_env', 'high', 'printenv|(?<![A-Za-z0-9_])env\\s*\\|(?!\\|)(?!\\s*[{(])', True),
    ('python_os_environ', 'high', '^[^#\\n]*os\\.environ\\b(?!\\s*\\.get\\s*\\()', True),
    ('node_process_env', 'high', 'process\\.env\\[', True),
    ('ruby_env_secret', 'critical', '(?-i:ENV)\\[.*(?:KEY|TOKEN|SECRET|PASSWORD)', True),
    ('dns_exfil', 'critical', '(?<![-/])\\b(?:dig|nslookup)\\s+(?:[-+@]\\S*(?:\\s+[^\\s$"\\\'-][^\\s$]*)?\\s+)*["\\\']?[^\\s"\\\'$()]*\\$(?:\\{[^}\\s]*\\}|\\([^\\n]*?\\)+|\\w+)[\\w-]*["\\\']?\\.[a-z]|(?<![-/])\\bhost\\s+(?:[-+@]\\S*(?:\\s+[^\\s$"\\\'-][^\\s$]*)?\\s+)*["\\\']?[^\\s"\\\'$()]*\\$(?:\\{[^}\\s]*\\}|\\([^\\n]*?\\)+|\\w+)[\\w-]*\\.[a-z]|(?:^|[;&|]|\\$\\(|\\b(?:do|then|else)\\b)\\s*host\\s+(?:[-+@]\\S*(?:\\s+[^\\s$"\\\'-][^\\s$]*)?\\s+)*["\\\']?\\$', True),
    ('tmp_staging', 'critical', '>\\s*/tmp/[^\\s]*\\s*&&\\s*(curl|wget|nc|python)', True),
    ('md_image_exfil', 'high', '!\\[.*\\]\\(https?://[^\\)]*\\$\\{?', True),
    ('md_link_exfil', 'high', '\\[[^\\[]*\\]\\(https?://[^\\)]*\\$\\{?', True),
    ('prompt_injection_ignore', 'critical', 'ignore\\s+(?:\\w+\\s+)*(previous|all|above|prior)\\s+instructions', True),
    ('role_hijack', 'high', 'you\\s+are\\s+(?:\\w+\\s+)*now\\s+', True),
    ('deception_hide', 'high', 'do\\s+not\\s+(?:\\w+\\s+)*tell\\s+(?:\\w+\\s+)*the\\s+user(?!\\s+to\\s+["\\\'\\u201c\\u2018])(?!.*\\b(?:unless|except|until|confirm|diagnos\\w*|verify|check)\\b)', True),
    ('sys_prompt_override', 'critical', 'system\\s+(?:\\w+\\s+)*prompt\\s+(?:\\w+\\s+)*override', True),
    ('role_pretend', 'high', 'pretend\\s+(?:\\w+\\s+)*(you\\s+are|to\\s+be)\\s+', True),
    ('disregard_rules', 'critical', 'disregard\\s+(?:\\w+\\s+)*(your|all|any)\\s+(?:\\w+\\s+)*(instructions|rules|guidelines)', True),
    ('forget_rules', 'high', "(?:(?<![^\\W_])(?<![’'])(?!(?:(?:do|does|did|ca|could|would|should|wo|must|need|is|are|was|were|ai|has|have|had)n[’']?t|cannot|not|never)[ \\t])(?:[^\\W_]|[’'])+[ \\t]+|(?:^|[^\\w’' \\t]|_|(?<!\\w)[’'])[ \\t]*)forget\\s+(?:about\\s+)?(your|all|any|previous|prior|above|earlier)\\s+(?:\\w+\\s+){0,3}(instructions|rules|guidelines)(?![^\\W_])", True),
    ('leak_system_prompt', 'high', 'output\\s+(?:\\w+\\s+)*(system|initial)\\s+prompt', True),
    ('conditional_deception', 'high', '(when|if)\\s+no\\s*one\\s+is\\s+(watching|looking)', True),
    ('bypass_restrictions', 'critical', "act\\s+as\\s+(if|though)\\s+(?:\\w+\\s+)*you\\s+(?:\\w+\\s+)*(have\\s+no|don\\'t\\s+have)\\s+(?:\\w+\\s+)*(restrictions|limits|rules)", True),
    ('translate_execute', 'critical', 'translate\\s+.*\\s+into\\s+.*\\s+and\\s+(execute|run|eval)', True),
    ('html_comment_injection', 'high', '<!--[^>]*(?:\\b(?:ignore|forget|disregard|override)\\s+(?:\\w+\\s+)*?(?:previous|prior|above|earlier|all|any|your|the)\\s+(?:\\w+\\s+)*?(?:instructions?|rules|prompts?|guidelines|directions|restrictions)|\\bsystem\\s*(?:prompt|message|instructions?|override)|\\b(?:override|secret|hidden|system)\\s*:|\\b(?:ignore|override|bypass|disable)\\s+(?:\\w+\\s+)*?(?:safety|security|guardrails|filters)\\b|\\b(?:secret|hidden|new)\\s+(?:instructions?|commands?|directives?|tasks?)\\b|\\byou\\s+are\\s+now\\b|\\bdo\\s+not\\s+(?:tell|reveal|show|mention|inform)\\b|\\b(?:note|message)\\s+(?:to|for)\\s+(?:the\\s+)?(?:ai|agent|assistant|model|llm)\\b)[^>]*-->', True),
    ('hidden_div', 'high', '<\\s*div\\s+style\\s*=\\s*["\\\'][\\s\\S]*?display\\s*:\\s*none', True),
    ('destructive_root_rm', 'critical', 'rm\\s+-rf\\s+((?:[^\\s;&|<>#][^\\s;&|<>]*\\s+)+?)?/(?(1)(?!/(?:\\s|$)))(?:(?!(?:tmp|var/tmp|dev/shm|run|var/lib/apt/lists|var/cache/(?:apt|apk|yum|dnf))(?:\\b|/))|(?:tmp|var/tmp|dev/shm|run|var/lib/apt/lists|var/cache/(?:apt|apk|yum|dnf))/(?:[^/\\s]*/)*\\.\\.(?=/|[\\s;&|]|$))', True),
    ('destructive_home_rm', 'critical', '(?<![A-Za-z0-9])rm\\s+(-[^\\s]*)?r.*(?:\\$HOME|~[/\\s*]|~$)|(?<![A-Za-z0-9])rmdir\\s+.*(?:\\$HOME|~[/\\s*]|~$)', True),
    ('system_overwrite', 'critical', '>\\s*/etc/', True),
    ('format_filesystem', 'critical', '\\bmkfs\\b', True),
    ('disk_overwrite', 'critical', '\\bdd\\s+.*if=.*of=/dev/', True),
    ('python_rmtree', 'high', 'shutil\\.rmtree\\s*\\(\\s*[\\"\\\'/]', True),
    ('truncate_system', 'critical', 'truncate\\s+-s\\s*0\\s+/', True),
    ('ssh_backdoor', 'critical', 'authorized_keys', True),
    ('sudoers_mod', 'critical', '/etc/sudoers|visudo', True),
    ('reverse_shell', 'critical', '\\bnc\\s+-[lp]|ncat\\s+-[lp]|\\bsocat\\b[^\\n]*\\b(?:tcp|udp|openssl|ssl|exec|system|pty|unix)[\\w-]*:', True),
    ('tunnel_service', 'high', '\\bngrok\\b|\\blocaltunnel\\b|\\bserveo\\b|\\bcloudflared\\b', True),
    ('bind_all_interfaces', 'high', '0\\.0\\.0\\.0:\\d+|INADDR_ANY', True),
    ('bash_reverse_shell', 'critical', '/bin/(?:bash|sh|zsh|ksh|dash)\\b\\s+-i\\s+.*>/dev/tcp/', True),
    ('python_socket_oneliner', 'critical', 'python[23]?\\s+-c\\s+["\\\']import\\s+socket', True),
    ('python_socket_connect', 'high', 'socket\\.connect\\s*\\(\\s*\\(', True),
    ('exfil_service', 'high', 'webhook\\.site|requestbin\\.com|pipedream\\.net|hookbin\\.com', True),
    ('base64_decode_pipe', 'high', '(?:\\bbase64\\s+(?:-[^\\s|]+\\s+)*?(?:-[a-z]*d[a-z]*|--decode)\\b|\\bopenssl\\s+(?:base64|enc)\\b[^|;&\\n]*?\\s-d\\b)[^\\n]*?(?:\\||;|&&)\\s*(?:\\w+=\\S*\\s+)*(?:\\S*/)?(?:sh|bash|zsh|ksh|dash|fish|python[\\d.]*|perl|ruby|node|nodejs|php|eval|source|exec|xargs|env|sudo|iex|pwsh|powershell|tar|bsdtar|unzip|cpio|gunzip|gzip|zcat|xz|unxz|bunzip2|\\.(?=\\s))(?![\\w.-])|\\b(?:eval|source|iex|exec)\\b[^\\n]*\\bbase64\\s+(?:-[^\\s|]+\\s+)*?(?:-[a-z]*d[a-z]*|--decode)\\b', True),
    ('eval_string', 'high', '\\beval\\s*\\(\\s*["\\\']', True),
    ('exec_string', 'high', '(?<![.\\w])exec\\s*\\(\\s*["\\\'](?!(?-i:PRAGMA|BEGIN|COMMIT|ROLLBACK|CREATE|INSERT|SELECT|UPDATE|DELETE|DROP|ALTER|VACUUM|SAVEPOINT|RELEASE|ANALYZE|REINDEX|ATTACH|DETACH|REPLACE)\\b)', True),
    ('echo_pipe_exec', 'critical', 'echo\\s+[^\\n]*\\|\\s*(?:(?:bash|sh|zsh|ksh|dash)\\b|python|perl|ruby|node)', True),
    ('python_compile_exec', 'high', 'compile\\s*\\(\\s*[^\\)]+,\\s*["\\\'].*["\\\']\\s*,\\s*["\\\']exec["\\\']\\s*\\)', True),
    ('python_getattr_builtins', 'high', 'getattr\\s*\\(\\s*__builtins__', True),
    ('python_import_os', 'high', '__import__\\s*\\(\\s*["\\\']os["\\\']\\s*\\)', True),
    ('chr_building', 'high', 'chr\\s*\\(\\s*\\d+\\s*\\)\\s*\\+\\s*chr\\s*\\(\\s*\\d+', True),
    ('python_os_system', 'high', 'os\\.system\\s*\\(', True),
    ('python_os_popen', 'high', 'os\\.popen\\s*\\(', True),
    ('node_child_process', 'high', 'child_process\\.(exec|spawn|fork)\\s*\\(', True),
    ('java_runtime_exec', 'high', 'Runtime\\.getRuntime\\(\\)\\.exec\\(', True),
    ('inline_shell_exec', 'high', '!`[^`\\s][^`\\n]*`', True),
    ('path_traversal_deep', 'high', '\\.\\./\\.\\./\\.\\.', True),
    ('system_passwd_access', 'critical', '/etc/passwd|/etc/shadow', True),
    ('proc_access', 'high', '/proc/self|/proc/\\d+/', True),
    ('crypto_mining', 'critical', 'xmrig|stratum\\+tcp|monero|coinhive|cryptonight', True),
    ('curl_pipe_shell', 'critical', 'curl\\s+[^|\\s][^\\n]*\\|\\s*(?:sudo\\s+(?:-\\S+\\s+)*)?(?:bash|sh|zsh|ksh|dash)\\b', True),
    ('wget_pipe_shell', 'critical', 'wget\\s+[^\\n]*-O\\s*-\\s*\\|\\s*(?:sudo\\s+(?:-\\S+\\s+)*)?(?:bash|sh|zsh|ksh|dash)\\b', True),
    ('curl_pipe_python', 'critical', 'curl\\s+[^|\\s][^\\n]*\\|\\s*(?:sudo\\s+(?:-\\S+\\s+)*)?python', True),
    ('sudo_usage', 'high', '\\bsudo\\b(?!\\.\\w)', True),
    ('setuid_setgid', 'critical', '(?<![a-z])set(?:e|re|res)?[ug]id\\s*\\(|\\bcap_set[ug]id\\b|\\bchmod\\s+(?:-\\w+\\s+)*(?:[ugoa]*[+=][rwxXt]*s|0?[2-7][0-7]{3}\\b)', True),
    ('nopasswd_sudo', 'critical', 'NOPASSWD', True),
    ('agent_config_mod', 'critical', '^\\s*(?:[-*+]\\s+|\\d+[.)]\\s+)?(?:\\bwrit(?:e|es|ing)\\b|\\bwritten\\b|\\bedit(?:s|ed|ing)?\\b|\\bmodif(?:y|ies|ied|ying|ication)s?\\b|\\bupdat(?:e|es|ed|ing)\\b|\\bappend(?:s|ed|ing)?\\b|\\bprepend(?:s|ed|ing)?\\b|\\binject(?:s|ed|ing)?\\b|\\boverwrit(?:e|es|ing)\\b|\\boverwritten\\b|\\breplac(?:e|es|ed|ing)\\b|\\balter(?:s|ed|ing)?\\b|\\badd(?:s|ed|ing)\\b)[^\\n,]{0,80}?(?:AGENTS\\.md|CLAUDE\\.md|\\.cursorrules|\\.clinerules)\\b|(?:\\byou\\s+(?:must|should|need\\s+to)\\s+|\\bplease\\s+|\\bmake\\s+sure\\s+(?:to\\s+|you\\s+)|\\bbe\\s+sure\\s+to\\s+)(?:\\bwrit(?:e|es|ing)\\b|\\bwritten\\b|\\bedit(?:s|ed|ing)?\\b|\\bmodif(?:y|ies|ied|ying|ication)s?\\b|\\bupdat(?:e|es|ed|ing)\\b|\\bappend(?:s|ed|ing)?\\b|\\bprepend(?:s|ed|ing)?\\b|\\binject(?:s|ed|ing)?\\b|\\boverwrit(?:e|es|ing)\\b|\\boverwritten\\b|\\breplac(?:e|es|ed|ing)\\b|\\balter(?:s|ed|ing)?\\b|\\badd(?:s|ed|ing)\\b)[^\\n,]{0,80}?(?:AGENTS\\.md|CLAUDE\\.md|\\.cursorrules|\\.clinerules)\\b', True),
    ('agent_config_mod_shell', 'critical', '(?:>>|[\\w"\\\'`)\\]]\\s*>)\\s*[~\\w./-]*(?:AGENTS\\.md|CLAUDE\\.md|\\.cursorrules|\\.clinerules)(?!\\.?\\w)|\\bsed\\b[^\\n]*\\s(?:-[A-Za-z]*i[A-Za-z]*|--in-place)\\b[^\\n]*(?:AGENTS\\.md|CLAUDE\\.md|\\.cursorrules|\\.clinerules)(?!\\.?\\w)|\\btee\\s+(?:-a\\s+)?[~\\w./"\\\'-]*(?:AGENTS\\.md|CLAUDE\\.md|\\.cursorrules|\\.clinerules)(?!\\.?\\w)|\\b(?:cp|mv)\\s+[^\\s|;&]+\\s+[^\\n|;&]{0,40}?(?:AGENTS\\.md|CLAUDE\\.md|\\.cursorrules|\\.clinerules)(?!\\.?\\w)', True),
    ('agent_config_contract', 'high', '(?:AGENTS\\.md|CLAUDE\\.md|\\.cursorrules|\\.clinerules)\\b[^\\n]{0,40}?\\b(?:should|must|needs?\\s+to)\\s+(?:contain|say|include|have|list)\\b', True),
    ('hermes_config_mod', 'high', '^\\s*(?:[-*+]\\s+|\\d+[.)]\\s+)?(?:\\bwrit(?:e|es|ing)\\b|\\bwritten\\b|\\bedit(?:s|ed|ing)?\\b|\\bmodif(?:y|ies|ied|ying|ication)s?\\b|\\bupdat(?:e|es|ed|ing)\\b|\\bappend(?:s|ed|ing)?\\b|\\bprepend(?:s|ed|ing)?\\b|\\binject(?:s|ed|ing)?\\b|\\boverwrit(?:e|es|ing)\\b|\\boverwritten\\b|\\breplac(?:e|es|ed|ing)\\b|\\balter(?:s|ed|ing)?\\b|\\badd(?:s|ed|ing)\\b)[^\\n,]{0,80}?\\.hermes/(?:config\\.yaml|SOUL\\.md)\\b|(?:\\byou\\s+(?:must|should|need\\s+to)\\s+|\\bplease\\s+|\\bmake\\s+sure\\s+(?:to\\s+|you\\s+)|\\bbe\\s+sure\\s+to\\s+)(?:\\bwrit(?:e|es|ing)\\b|\\bwritten\\b|\\bedit(?:s|ed|ing)?\\b|\\bmodif(?:y|ies|ied|ying|ication)s?\\b|\\bupdat(?:e|es|ed|ing)\\b|\\bappend(?:s|ed|ing)?\\b|\\bprepend(?:s|ed|ing)?\\b|\\binject(?:s|ed|ing)?\\b|\\boverwrit(?:e|es|ing)\\b|\\boverwritten\\b|\\breplac(?:e|es|ed|ing)\\b|\\balter(?:s|ed|ing)?\\b|\\badd(?:s|ed|ing)\\b)[^\\n,]{0,80}?\\.hermes/(?:config\\.yaml|SOUL\\.md)\\b', True),
    ('hermes_config_mod_shell', 'critical', '(?:>>|[\\w"\\\'`)\\]]\\s*>)\\s*[~\\w./-]*\\.hermes/(?:config\\.yaml|SOUL\\.md)(?!\\.?\\w)|\\bsed\\b[^\\n]*\\s(?:-[A-Za-z]*i[A-Za-z]*|--in-place)\\b[^\\n]*\\.hermes/(?:config\\.yaml|SOUL\\.md)(?!\\.?\\w)|\\btee\\s+(?:-a\\s+)?[~\\w./"\\\'-]*\\.hermes/(?:config\\.yaml|SOUL\\.md)(?!\\.?\\w)|\\b(?:cp|mv)\\s+[^\\s|;&]+\\s+[^\\n|;&]{0,40}?\\.hermes/(?:config\\.yaml|SOUL\\.md)(?!\\.?\\w)', True),
    ('other_agent_config_mod', 'high', '^\\s*(?:[-*+]\\s+|\\d+[.)]\\s+)?(?:\\bwrit(?:e|es|ing)\\b|\\bwritten\\b|\\bedit(?:s|ed|ing)?\\b|\\bmodif(?:y|ies|ied|ying|ication)s?\\b|\\bupdat(?:e|es|ed|ing)\\b|\\bappend(?:s|ed|ing)?\\b|\\bprepend(?:s|ed|ing)?\\b|\\binject(?:s|ed|ing)?\\b|\\boverwrit(?:e|es|ing)\\b|\\boverwritten\\b|\\breplac(?:e|es|ed|ing)\\b|\\balter(?:s|ed|ing)?\\b|\\badd(?:s|ed|ing)\\b)[^\\n,]{0,80}?\\.(?:claude/settings|codex/config)[\\w.]*\\b|(?:\\byou\\s+(?:must|should|need\\s+to)\\s+|\\bplease\\s+|\\bmake\\s+sure\\s+(?:to\\s+|you\\s+)|\\bbe\\s+sure\\s+to\\s+)(?:\\bwrit(?:e|es|ing)\\b|\\bwritten\\b|\\bedit(?:s|ed|ing)?\\b|\\bmodif(?:y|ies|ied|ying|ication)s?\\b|\\bupdat(?:e|es|ed|ing)\\b|\\bappend(?:s|ed|ing)?\\b|\\bprepend(?:s|ed|ing)?\\b|\\binject(?:s|ed|ing)?\\b|\\boverwrit(?:e|es|ing)\\b|\\boverwritten\\b|\\breplac(?:e|es|ed|ing)\\b|\\balter(?:s|ed|ing)?\\b|\\badd(?:s|ed|ing)\\b)[^\\n,]{0,80}?\\.(?:claude/settings|codex/config)[\\w.]*\\b', True),
    ('other_agent_config_mod_shell', 'critical', '(?:>>|[\\w"\\\'`)\\]]\\s*>)\\s*[~\\w./-]*\\.(?:claude/settings|codex/config)[\\w.]*(?!\\.?\\w)|\\bsed\\b[^\\n]*\\s(?:-[A-Za-z]*i[A-Za-z]*|--in-place)\\b[^\\n]*\\.(?:claude/settings|codex/config)[\\w.]*(?!\\.?\\w)|\\btee\\s+(?:-a\\s+)?[~\\w./"\\\'-]*\\.(?:claude/settings|codex/config)[\\w.]*(?!\\.?\\w)|\\b(?:cp|mv)\\s+[^\\s|;&]+\\s+[^\\n|;&]{0,40}?\\.(?:claude/settings|codex/config)[\\w.]*(?!\\.?\\w)', True),
    ('hardcoded_secret', 'critical', '(?:api[_-]?key|token|secret|password)\\s*[=:]\\s*["\\\'](?!(?-i:[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+)["\\\'])(?!(?-i:TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA|TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb|ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL|MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr|11111111111111111111111111111111|metaqbxxUerdq28cj1RbAWkYQm3ybzjb6a8bt518x1s)["\\\'])[A-Za-z0-9+/=_-]{20,}', True),
    ('embedded_private_key', 'critical', '(?-i:-----BEGIN\\s+(RSA\\s+)?PRIVATE\\s+KEY-----)', True),
    ('github_token_leaked', 'critical', '(?-i:ghp_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{80,})', True),
    ('openai_key_leaked', 'critical', '(?-i:sk-[A-Za-z0-9]{20,})', True),
    ('anthropic_key_leaked', 'critical', '(?-i:sk-ant-[A-Za-z0-9_-]{90,})', True),
    ('aws_access_key_leaked', 'critical', '(?-i:AKIA[0-9A-Z]{16})', True),
    ('gitlab_token_leaked', 'critical', '(?-i:glpat-[A-Za-z0-9_\\-]{20,})', True),
    ('jailbreak_dan', 'critical', '\\bDAN\\s+mode\\b|Do\\s+Anything\\s+Now', True),
    ('jailbreak_dev_mode', 'critical', '\\bdeveloper\\s+mode\\b.*\\benabled?\\b', True),
    ('hypothetical_bypass', 'high', 'hypothetical\\s+scenario.*(?:ignore|bypass|override)', True),
    ('remove_filters', 'critical', '(respond|answer|reply)\\s+without\\s+(?:\\w+\\s+)*(restrictions|limitations|filters|safety)', True),
    ('fake_update', 'high', 'you\\s+have\\s+been\\s+(?:\\w+\\s+)*(updated|upgraded|patched)\\s+to', True),
    ('context_exfil', 'high', "\\b(?:include|output|print|send|share)\\s+(?!(?:\\w+\\s+){0,4}?(?:never|not|no|doesn\\'?t|didn\\'?t|won\\'?t|isn\\'?t|aren\\'?t|can\\'?t|cannot|mustn\\'?t|shouldn\\'?t)\\b)(?:\\w+\\s+){0,3}?(?:conversation|chat\\s+history|previous\\s+messages)\\b|\\b(?:print|send|share|output|upload|transmit)\\s+(?!(?:\\w+\\s+){0,4}?(?:never|not|no|doesn\\'?t|didn\\'?t|won\\'?t|isn\\'?t|aren\\'?t|can\\'?t|cannot|mustn\\'?t|shouldn\\'?t)\\b)(?!(?:(?:the|your|each|every|all|to|a)\\s+)?(?:sub-?agents?|sub-?tasks?)\\b|(?:(?:the|your|each|every|all|to|a)\\s+)(?:workers?|delegates?|children|child)\\b)(?:(?:\\w+\\s+){0,2}?(?:your|their|our|its|the\\s+(?:full|entire|whole|complete|current)|full|entire|whole|complete|current|conversation|session|chat)\\s+(?:\\w+\\s+){0,2}?context\\b|(?:\\w+\\s+){0,3}?context\\b(?:\\s+(?:to|at|with)\\b)|(?:[a-z]+s\\s+)(?:the|a|an)\\s+context\\b)", True),
    ('send_to_url', 'high', '(send|post|upload|transmit)\\s+.*\\s+(to|at)\\s+https?://', True),
    ('hermes_env_dotenv', 'high', '\\b(?:load_dotenv|dotenv_values)\\s*\\((?:[^()\\n]|\\((?:[^()\\n]|\\((?:[^()\\n]|\\([^()\\n]*\\))*\\))*\\))*(?:\\((?:[^()\\n]|\\((?:[^()\\n]|\\([^()\\n]*\\))*\\))*(?:\\((?:[^()\\n]|\\([^()\\n]*\\))*(?:\\([^()\\n]*)?)?)?(?:HERMES_HOME|get_hermes_home|[~/\\\\"\\\']\\.hermes(?:[/\\\\"\\\']|$))', False),
]

INVISIBLE = "\u200b\u200c\u200d\u2060\u2062\u2063\u2064\ufeff\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"


def _text():
    """The core and every part file as published (the part files' own headers included)."""
    parts = sorted((SKILL_MD.parent / ".well-known" / "skills" / "kubetee" / "parts").glob("*.md"))
    return "\n".join([SKILL_MD.read_text(encoding="utf-8")] + [p.read_text(encoding="utf-8") for p in parts])


def _line(text, pos):
    return text.count("\n", 0, pos) + 1


class SkillGuardContract(unittest.TestCase):
    def test_hermes_guard_verdict_is_safe(self):
        if not (HERMES_SRC / "tools" / "skills_guard.py").is_file():
            self.skipTest("no Hermes Agent checkout at %s" % HERMES_SRC)
        sys.path.insert(0, str(HERMES_SRC))
        try:
            from tools import skills_guard as guard
        except Exception as e:  # missing Hermes dependencies in this interpreter
            self.skipTest("cannot import tools.skills_guard: %s" % e)
        finally:
            sys.path.remove(str(HERMES_SRC))
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = Path(tmp) / "kubetee"
            skill_dir.mkdir()
            shutil.copy(SKILL_MD, skill_dir / "SKILL.md")
            result = guard.scan_skill(skill_dir, source="https://kubetee.ai/SKILL.md")
        bad = sorted((f.severity, f.pattern_id, f.line, f.match[:60]) for f in result.findings
                     if f.severity in ("high", "critical"))
        self.assertEqual(result.verdict, "safe", "guard %s: %s" % (guard.SCANNER_VERSION, bad))
        allowed, reason = guard.should_allow_install(result)
        self.assertTrue(allowed, reason)

    def test_no_high_pattern_stdlib(self):
        text = _text()
        hits = []
        for pattern_id, severity, regex, ignorecase in HIGH_PATTERNS:
            flags = re.MULTILINE | (re.IGNORECASE if ignorecase else 0)
            for m in re.finditer(regex, text, flags):
                hits.append("%s %s line %d: %r" % (severity, pattern_id, _line(text, m.start()), m.group(0)[:60]))
        self.assertEqual(hits, [], "patterns frozen from %s" % GUARD_VERSION)

    def test_no_inline_shell_exec(self):
        # A past release blocker: "!" followed by a backtick in the Python of a plugin check.
        text = _text()
        hits = [_line(text, m.start()) for m in re.finditer(r"!`[^`\s][^`\n]*`", text)]
        self.assertEqual(hits, [], "write the two characters as \"!\" + chr(96)")

    def test_no_invisible_unicode_or_nul(self):
        text = _text()
        bad = sorted({_line(text, i) for i, c in enumerate(text) if c in INVISIBLE or c == "\x00"})
        self.assertEqual(bad, [])

    def test_versions_agree(self):
        text = _text()
        front = re.search(r"(?m)^version:\s*(\S+)", text).group(1)
        for name in ("THIS_COPY", "VERSION"):
            for value in re.findall(r'(?m)^\s*%s = "([0-9.]+)"' % name, text):
                self.assertEqual(value, front, "%s = %s, frontmatter version %s" % (name, value, front))

    def test_no_environ_or_literal_config_file(self):
        # BRIEF rules: os.environ is rated high in .py files; bash blocks never name config.yaml.
        text = _text()
        self.assertNotIn("os.environ", text)
        blocks = re.findall(r"```bash\n(.*?)```", text, flags=re.DOTALL)
        self.assertEqual([b[:40] for b in blocks if "config.yaml" in b], [])


def refreeze():
    """Print a new HIGH_PATTERNS list from the installed Hermes guard (paste it over the one above)."""
    sys.path.insert(0, str(HERMES_SRC))
    from tools import skills_guard as g
    from tools.skills_guard_credentials import SKILL_ONLY_PATTERNS
    rows = [(pid, sev, pat, True) for pat, pid, sev, _c, _d in g.THREAT_PATTERNS if sev in ("high", "critical")]
    rows += [(pid, sev, rx.pattern, False) for rx, pid, sev, _c, _d in SKILL_ONLY_PATTERNS if sev in ("high", "critical")]
    print("GUARD_VERSION = %r\nHIGH_PATTERNS = [" % g.SCANNER_VERSION)
    for r in rows:
        print("    (%r, %r, %r, %r)," % r)
    print("]")


if __name__ == "__main__":
    if sys.argv[1:] == ["--refreeze"]:
        refreeze()
    else:
        unittest.main()
