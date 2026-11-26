"""Local screening for common sensitive patterns in human-authored draft text."""

import html
import ipaddress
import re
import unicodedata
from urllib.parse import unquote, urlsplit


MAX_BYTES = 256 * 1024

PATTERNS = {
    "credential": (
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----"
        r"|\b(?:sk-(?:proj-)?[A-Za-z0-9_-]{12,}|gh[pousr]_[A-Za-z0-9]{12,}"
        r"|github_pat_[A-Za-z0-9_]{12,}|(?:AKIA|ASIA)[A-Z0-9]{16}"
        r"|eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)\b"
        r"|\b(?:api[ _-]?key|access[ _-]?token|refresh[ _-]?token|token|secret|password|passwd"
        r"|authorization|cookie|client[ _-]?secret|凭证|密钥|密码|口令|访问令牌)"
        r"""['"]?\s*[:=：]\s*['"]?[^\s'"\x60,;<>}{\[\]]+"""
        r"|\bBearer\s+[A-Za-z0-9._+/=-]{8,}"
    ),
    "personal-data": (
        r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b"
        r"|(?<![\w\d])(?:\+?86[ -]?)?1[3-9]\d(?:[ -]?\d){8}(?![\w\d])"
        r"|(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)"
        r"|(?<![\w\d])(?:\+?1[ -]?)?(?:\(\d{3}\)|\d{3})[ .-]\d{3}[ .-]\d{4}(?![\w\d])"
        r"|(?<!\d)\d{17}[\dXx](?!\w)"
        r"|\b(?:full[ _-]?name|legal[ _-]?name|home[ _-]?address|personal[ _-]?address"
        r"|social[ _-]?security|passport[ _-]?(?:id|number)|phone[ _-]?number|date[ _-]?of[ _-]?birth)"
        r"""['"]?\s*[:=：]\s*\S"""
        r"|(?:手机号|电话号码|身份证(?:号)?|家庭住址|出生日期|真实姓名)\s*[:=：]\s*\S"
    ),
    "patient-data": (
        r"\b(?:patient(?:[ _-]?(?:id|name|number))?"
        r"|medical[ _-]?record(?:[ _-]?(?:id|number))?|MRN|diagnosis[ _-]?identifier)"
        r"""['"]?\s*[:=：]\s*\S"""
        r"|(?:患者(?:编号|姓名|身份证)?|病历(?:号|编号)?|住院号|就诊号)\s*[:=：]\s*\S"
    ),
    "session-data": (
        r"\b(?:auth\.json|history\.jsonl|(?:sessions?|transcripts?|logs?)\.(?:jsonl|log))\b"
        r"""|\b(?:session[ _-]?(?:id|token|record)|conversation[ _-]?id|thread[ _-]?id)['"]?\s*[:=：]\s*\S"""
        r"""|["'](?:role|type)["']\s*:\s*["'](?:user|assistant|developer|system|session_meta|response_item)["']"""
        r"|(?:会话记录|原始聊天记录|会话标识)\s*[:=：]\s*\S"
    ),
    "absolute-path": (
        r"\bfile\s*://|(?<![\w])[A-Za-z]:[\\/]"
        r"|\\\\[^\\\s]+[\\/]"
        r"|(?<![\w./:\\])/(?:[A-Za-z0-9_.~\u0080-\uffff -]+/)+[A-Za-z0-9_.~\u0080-\uffff-]+"
        r"|(?<![\w/])/(?:home|users|root|tmp|var|opt|mnt|private|etc|workspace|workspaces)(?=[/\s`'\"]|$)"
        r"|(?:\$HOME|%USERPROFILE%|~)[/\\]"
    ),
    "embedded-resource": (
        r"!\[[^\]\n]*\]"
        r"|<\s*/?\s*(?!(?:https?://))[A-Za-z][A-Za-z0-9:-]*(?:\s|/?>)"
        r"|(?:javascript|data|vbscript)\s*:"
    ),
}
PATTERNS = {name: re.compile(pattern, re.IGNORECASE) for name, pattern in PATTERNS.items()}

URL = re.compile(
    r"""(?:(?:https?|ssh|git|ftp)://|(?<![\w:/])//)(?:\[[0-9A-Fa-f:.%]+\]|[^\s<>\[\]"'`()/]+)"""
    r"""[^\s<>\[\]"'`]*""",
    re.IGNORECASE,
)
INTERNAL_SUFFIXES = (".internal", ".intranet", ".corp", ".local", ".localhost", ".lan", ".home", ".private")


def safe_text(text):
    return all(char in "\n\t" or not unicodedata.category(char).startswith("C") for char in text)


def internal_url(match):
    value = match.group().rstrip(".,;:!?)")
    try:
        parts = urlsplit(value)
        host = parts.hostname
    except ValueError:
        return True
    if not host or parts.username is not None or parts.password is not None:
        return True
    host = host.rstrip(".").lower()
    try:
        return not ipaddress.ip_address(host).is_global
    except ValueError:
        numeric = all(re.fullmatch(r"(?:0x[0-9a-f]+|[0-9]+)", part) for part in host.split("."))
        return numeric or "." not in host or host.endswith(INTERNAL_SUFFIXES)


def findings(text, private_names=()):
    """Return stable categories only. Keep source text and matched spans private."""
    result = set()
    if not safe_text(text):
        result.add("unsafe-characters")
    variants = {text}
    for _ in range(2):
        variants.update(
            unicodedata.normalize("NFKC", html.unescape(unquote(value))) for value in tuple(variants)
        )
    for value in variants:
        if not safe_text(value):
            result.add("unsafe-characters")
        for name, pattern in PATTERNS.items():
            if pattern.search(value):
                result.add(name)
        if any(internal_url(match) for match in URL.finditer(value)):
            result.add("internal-url")
        folded = unicodedata.normalize("NFKC", value).casefold()
        for name in private_names:
            normalized = unicodedata.normalize("NFKC", name).casefold()
            if len(normalized) >= 4 and re.search(r"(?<!\w)" + re.escape(normalized) + r"(?!\w)", folded):
                result.add("private-project-identity")
    return sorted(result)
