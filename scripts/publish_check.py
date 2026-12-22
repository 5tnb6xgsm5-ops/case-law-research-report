#!/usr/bin/env python3
"""发布前敏感项自检（文本 / 文件名 / DOCX 内部 / 二进制 / 垃圾文件 / git 历史）。

设计原则：
- 不在仓库里写死任何真实姓名、案号、本机用户名——检测名单本身也可能是泄露源。
- 项目特定敏感名单放 scripts/publish_check.local.txt（已 gitignore，不进公开包）；
  也可用 --local-list 指定（build_public 构建时显式传源目录名单路径）。
- 通用规则覆盖：本机绝对路径、当前用户名（动态获取）、私有工具名、凭证/密钥、个人信息（邮箱/手机号/身份证）、缓存垃圾。
- 命中日志只给规则名/名单序号，不回显命中的敏感原文。

用法：python3 scripts/publish_check.py [--local-list PATH] [--require-local-list]
退出码：0 通过 / 1 有阻断项（含未按要求提供本地名单）/ 2 参数错误。

已知边界：git 历史剥离 commit 抬头（作者/邮箱/日期）后扫描其余输出（含各次提交的文本 diff 与提交说明）；不逐个解包历史 DOCX/二进制；DOCX 图片不做 OCR；
「本地敏感名单」靠人工维护，自检通过不等于隐私合规证明，发布前仍需人工/多 Agent 复核。
"""
import argparse
import getpass
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LOCAL_LIST = Path(__file__).with_name("publish_check.local.txt")
TEXT_EXT = {".md", ".py", ".json", ".sh", ".txt", ".yaml", ".yml", ".js", ".mjs", ".xml", ".cfg"}
JUNK_DIRS = {"__pycache__"}
JUNK_FILES = {".DS_Store"}

PATH_RE = re.compile(r"/Users/[A-Za-z0-9._-]+|/home/[A-Za-z0-9._-]+|[A-Za-z]:\\Users\\|/Applications/")
PRIVATE_TOOL_RE = re.compile(r"legal-research|judgment-download|workbuddy-docx|WorkBuddy|wpsoffice\.app")

# 凭证/密钥（只报规则名，不回显原文）
CRED_PATTERNS = [
    ("GitHub token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b|\bgithub_pat_[A-Za-z0-9_]{20,}\b")),
    ("sk- API key", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    ("云访问密钥", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")),
    ("Bearer token", re.compile(r"Bearer\s+[A-Za-z0-9._-]{20,}")),
    ("密钥赋值", re.compile(r"(?i)\b(?:password|passwd|secret|api[_-]?key|access[_-]?token)\b\s*[:=]\s*['\"]?[^\s'\"]{6,}")),
    ("URL 含凭据", re.compile(r"https?://[^/\s:@]+:[^/\s@]+@")),
    ("私钥块", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("Cookie 赋值", re.compile(r"(?i)\b(?:set-)?cookie\s*[:=]\s*\S{10,}")),
    ("旧平台密钥", re.compile(r"ima-openapi-apikey|wr_vid")),
]
# 个人信息（只报规则名）
PII_PATTERNS = [
    ("邮箱", re.compile(r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9][A-Za-z0-9._%+-]*@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")),
    ("手机号", re.compile(r"(?<![0-9A-Za-z])1[3-9]\d{9}(?![0-9A-Za-z])")),
    ("身份证号", re.compile(
        r"(?<![0-9A-Za-z])[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])"
        r"(?:0[1-9]|[12]\d|3[01])\d{3}[0-9Xx](?![0-9A-Za-z])")),
]


def has_username(text, user):
    """用户名按词边界匹配：路径中的用户名命中，英文单词内的子串不算。"""
    if not user:
        return False
    return re.search(r"(?<![A-Za-z0-9_])" + re.escape(user) + r"(?![A-Za-z0-9_])", text) is not None


def iter_files():
    for p in sorted(ROOT.rglob("*")):
        if p.is_file() and ".git" not in p.relative_to(ROOT).parts:
            yield p


def load_local_terms(path):
    path = Path(path)
    if not path.exists():
        return None
    return [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.lstrip().startswith("#")]


def scan_text(label, text, terms, is_scanner=False):
    """返回命中描述列表（不含敏感原文）。is_scanner=True 时跳过规则自身的模式串。"""
    hits = []
    if not is_scanner and PATH_RE.search(text):
        hits.append("本机绝对路径")
    if not is_scanner:
        for name, rx in CRED_PATTERNS:
            if rx.search(text):
                hits.append("疑似凭证（%s）" % name)
        for name, rx in PII_PATTERNS:
            if rx.search(text):
                hits.append("个人信息（%s）" % name)
    for i, t in enumerate(terms, 1):
        if t and re.search(re.escape(t), text, re.IGNORECASE):
            hits.append("本地敏感名单第 %d 项" % i)
    if hits:
        print("  ✗ %s：%s" % (label, "；".join(hits)))
    return hits


def main(argv=None):
    ap = argparse.ArgumentParser(description="发布前敏感项自检")
    ap.add_argument("--local-list", default=None, help="本地敏感名单路径（默认 scripts/publish_check.local.txt）")
    ap.add_argument("--require-local-list", action="store_true", help="未提供本地名单时直接失败（发布阻断）")
    args = ap.parse_args(argv)

    fails = 0
    user = getpass.getuser()
    list_path = Path(args.local_list).expanduser() if args.local_list else DEFAULT_LOCAL_LIST
    terms = load_local_terms(list_path)
    print("🔍 发布前自检 — %s" % ROOT.name)
    print("  通用规则：本机路径 / 当前用户名 / 私有工具名 / 凭证 / 个人信息 / 缓存")
    if terms is not None:
        print("  本地名单：%d 项" % len(terms))
    else:
        msg = "未提供本地敏感名单（%s）" % list_path.name
        if args.require_local_list:
            print("  ✗ %s；--require-local-list 要求必须提供" % msg)
            fails += 1
        else:
            print("  ⚠️ %s，仅做通用扫描" % msg)
        terms = []

    # 1. 文本内容
    for p in iter_files():
        if p.suffix.lower() not in TEXT_EXT:
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        rel = p.relative_to(ROOT)
        if p.resolve() == list_path.resolve():
            continue  # 本地敏感名单自身不扫描
        is_scanner = p.name == "publish_check.py"
        hits = scan_text(str(rel), text, terms, is_scanner=is_scanner)
        if not is_scanner and has_username(text, user):
            hits.append("当前用户名")
            print("  ✗ %s：含当前用户名" % rel)
        if not is_scanner and PRIVATE_TOOL_RE.search(text):
            hits.append("私有工具名")
            print("  ✗ %s：含私有工具名（legal-research / WorkBuddy 等）" % rel)
        fails += len(hits)

    # 2. 文件名
    for p in iter_files():
        rel = str(p.relative_to(ROOT))
        bad = []
        if PATH_RE.search(rel) or has_username(rel, user):
            bad.append("路径/用户名")
        for i, t in enumerate(terms, 1):
            if t and t in rel:
                bad.append("本地敏感名单第 %d 项" % i)
        if bad:
            print("  ✗ 文件名 %s：%s" % (rel, "；".join(bad)))
            fails += 1

    # 3. DOCX 内部（正文 XML + 元数据 + 关系）
    for p in iter_files():
        if p.suffix.lower() != ".docx":
            continue
        try:
            with zipfile.ZipFile(p) as z:
                for name in z.namelist():
                    if not name.endswith((".xml", ".rels")):
                        continue
                    try:
                        text = z.read(name).decode("utf-8", "ignore")
                    except OSError:
                        continue
                    label = "%s!%s" % (p.relative_to(ROOT), name)
                    hits = scan_text(label, text, terms)
                    if PRIVATE_TOOL_RE.search(text):
                        print("  ✗ %s：含私有工具名（legal-research / WorkBuddy 等）" % label)
                        hits.append("私有工具名")
                    # w:t 被 run 拆开的文字拼接后再扫一次
                    joined = "".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", text))
                    if joined and joined != text:
                        hits += scan_text(label + "(拼接)", joined, terms)
                        if PRIVATE_TOOL_RE.search(joined):
                            print("  ✗ %s(拼接)：含私有工具名" % label)
                            hits.append("私有工具名")
                    if has_username(text, user):
                        print("  ✗ %s：含当前用户名" % label)
                        hits.append("用户名")
                    fails += len(hits)
        except zipfile.BadZipFile:
            print("  ✗ %s：不是合法 docx/zip" % p.relative_to(ROOT))
            fails += 1

    # 4. 其它二进制（.pyc 等）原始字节：只查路径/用户名形式与名单词，不回显命中值
    for p in iter_files():
        if p.suffix.lower() in TEXT_EXT or p.suffix.lower() == ".docx":
            continue
        if p.stat().st_size > 20 * 1024 * 1024:
            continue
        data = p.read_bytes()
        needles = [b"/Users/", b"/home/"]
        if user:
            needles += [("/Users/" + user).encode(), ("/home/" + user).encode(),
                        (b"\\Users\\" + user.encode())]
        needles += [t.encode("utf-8") for t in terms]
        count = sum(1 for n in needles if n and n in data)
        if count:
            print("  ✗ 二进制 %s：命中 %d 项敏感特征（已脱敏不回显）" % (p.relative_to(ROOT), count))
            fails += count

    # 5. 垃圾文件
    junk = [str(p.relative_to(ROOT)) for p in iter_files()
            if p.suffix == ".pyc" or p.name in JUNK_FILES or any(d in p.parts for d in JUNK_DIRS)]
    if junk:
        print("  ✗ 缓存/垃圾文件（发布前删除）：%s" % "、".join(junk))
        fails += len(junk)

    # 6. git 历史（若已 init）
    if (ROOT / ".git").exists():
        try:
            # 排除扫描器自身（其规则串里含 /Users/ 等模式，会被自己误报）
            r = subprocess.run(["git", "-C", str(ROOT), "log", "--all", "-p", "--", ".",
                                ":(exclude)scripts/publish_check.py"],
                               capture_output=True, text=True, timeout=120)
            if r.returncode != 0:
                print("  ✗ git 历史扫描失败（git log 返回 %d）：%s"
                      % (r.returncode, (r.stderr or "").strip()[:200]))
                fails += 1
            else:
                diff_text = "\n".join(
                    ln for ln in r.stdout.splitlines()
                    if not re.match(r"^(commit [0-9a-f]{7,40}|Author:|Date:|Merge:|AuthorDate:|CommitDate:)", ln))
                hits = scan_text("git 历史", diff_text, terms)
                fails += len(hits)
        except (subprocess.SubprocessError, OSError) as exc:
            print("  ✗ git 历史扫描失败：%s" % exc)
            fails += 1

    print("")
    if fails:
        print("❌ 发布前自检未通过：%d 处命中，修复后再发布" % fails)
        return 1
    print("✅ 发布前自检通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
