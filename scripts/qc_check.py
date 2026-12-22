# -*- coding: utf-8 -*-
"""交付前机检：python3 qc_check.py report.md [out.docx] [--mode m0|m0-lite|m1] [--allow-legacy]

  --mode m0|m0-lite|m1     默认 m0。M1 内部版传 --mode m1：跳过结论段/落点/综上/
                           检索过程词/其他说明等 M0 检查，卡片与引用检查不变。
  --allow-legacy            旧稿迁移时允许旧版四列反面表（默认按 FAIL 处理）。

可选（仅接上游争点卡证据包时使用，需 card_output_gate.py）：
  --card-evidence <dir>    争点卡证据目录
  --stage draft|external   证据阶段（由调用方指定）
  --strict-cards           报告含案号/已核实标记却无证据即 FAIL（默认关闭）

模式矩阵：
  默认                    不做争点卡证据核验，输出 card-evidence: SKIPPED
  --strict-cards          无证据目录而报告含案号/已核实标记 → FAIL
  --stage draft|external  指定 stage 即隐式 strict（接上游流水线）
  --card-evidence DIR     进入证据核验；used 需要 card_output_gate.py，
                          not_applicable 仅核 manifest/理由（缺 gate 不阻断）
"""
import os, sys, re, io, zipfile, json, subprocess, hashlib
from pathlib import Path


def hashlib_sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# 案号识别：全角/半角圆括号、六角括号、方括号均可，年份不限 20xx。
CASE_NO_RE = re.compile(r"[（(〔\[]\s*(?:19|20)\d{2}\s*[)）〕\]][^\s|]{1,30}号")
# 已核实来源标签：与 build_docx.clean_text 的剥离清单保持一致。
SOURCE_TAGS = ("本地KB", "北大法宝", "元典", "WebSearch", "IMA", "企查查", "案卷",
               "CITE NEEDED", "裁判文书", "公报案例", "入库案例", "典型案例", "指导案例")
VERIFIED_TAG_RE = re.compile(r"\[(?:" + "|".join(SOURCE_TAGS) + r")[^\]]*已核实[^\]]*\]")
ANY_VERIFY_MARK_RE = re.compile(r"\[[^\]]{0,40}(?:已核实|北大法宝|元典|CITE NEEDED)[^\]]*\]")


def has_case_proposition(text):
    """报告是否含案例命题（strict 模式下要求有争点卡证据）。"""
    return bool(VERIFIED_TAG_RE.search(text) or CASE_NO_RE.search(text)
                or "卡片eligible：true" in text)

def _resolve_optional_script(env_name, filename):
    """定位上游争点卡流水线附带的可选校验脚本；找不到返回 None。

    只认两个位置：环境变量 → 本目录。不做任何宿主私有路径回退，
    保证同一份代码在任何机器上行为一致。
    """
    candidates = []
    env = os.environ.get(env_name)
    if env:
        candidates.append(Path(env).expanduser())
    candidates.append(Path(__file__).resolve().parent / filename)
    for c in candidates:
        if c.is_file():
            return c
    return None


def resolve_card_gate():
    return _resolve_optional_script("TIANTONG_CARD_GATE", "card_output_gate.py")


def resolve_card_receipt_check():
    return _resolve_optional_script("TIANTONG_CARD_RECEIPT_CHECK", "card_receipt_check.py")


_CN_DIGITS = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}


def cn_to_int(s):
    """中文数字转整数（一…九十九）；无法解析返回 None。"""
    if not s or any(ch not in "一二三四五六七八九十" for ch in s):
        return None
    if "十" not in s:
        return _CN_DIGITS.get(s) if len(s) == 1 else None
    if s.count("十") > 1:
        return None
    left, _, right = s.partition("十")
    if left and (len(left) != 1 or left not in _CN_DIGITS):
        return None
    if right and (len(right) != 1 or right not in _CN_DIGITS):
        return None
    return (_CN_DIGITS[left] if left else 1) * 10 + (_CN_DIGITS[right] if right else 0)


def int_to_cn(n):
    d = "零一二三四五六七八九"
    if n < 10:
        return d[n]
    if n < 100:
        tens, ones = divmod(n, 10)
        return ("" if tens == 1 else d[tens]) + "十" + (d[ones] if ones else "")
    return str(n)


def check_numbering(labels, kind):
    """案例编号必须按出现顺序从「一」起连续（乱序、缺号、重号均报错）。"""
    nums = [cn_to_int(re.sub(r"^(?:反面)?案例", "", x)) for x in labels]
    if any(n is None for n in nums):
        return ["%s编号无法解析：%s" % (kind, "、".join(labels))]
    if nums != list(range(1, len(nums) + 1)):
        return ["%s编号须按出现顺序从「一」起连续（应为案例一至案例%d，删卡须全稿重编）：%s"
                % (kind, len(nums), "、".join(labels))]
    return []


def check_card_evidence(report_text, evidence_dir, report_path=None, stage=None, docx_path=None, strict=False):
    """争点卡证据检查（可选扩展）。

    默认只做一件事：报告含 [card: 标记却没带 --card-evidence → FAIL。
    strict=True 恢复上游流水线的「不得无标记复制绕过」：报告含案号/已核实标记
    而无证据目录即 FAIL（仅在接卡片流水线时使用，公开环境默认关闭）。
    """
    errs = []
    if evidence_dir is None:
        if "[card:" in report_text:
            errs.append("报告含争点卡标记但未提供 --card-evidence")
        if strict and has_case_proposition(report_text):
            errs.append("报告含案例命题但未提供 --card-evidence（strict 模式）；不能用无标记复制绕过")
        return errs
    root = Path(evidence_dir).resolve()
    if not root.is_dir():
        return ["争点卡证据目录不存在：%s" % root]
    manifest_path = root / "answer_manifest.json"
    log_path = root / "card-verification.jsonl"
    receipt_path = root / "card-receipt.json"
    if not manifest_path.exists():
        return ["争点卡证据缺文件：answer_manifest.json"]
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if stage not in ("draft", "external"):
            return ["调用方须用 --stage 独立指定 draft（内部）或 external（对外），任何 usage 不得跳过"]
        if manifest.get("stage") != stage:
            errs.append("manifest.stage 与调用方 stage 不一致")
        if report_path is None or Path(manifest.get("answer_path", "")).resolve() != Path(report_path).resolve():
            return errs + ["manifest.answer_path 不是当前被检查的 MD 报告"]
        if Path(report_path).read_bytes() != report_text.encode("utf-8"):
            errs.append("传入 QC 的报告文本与当前 MD 文件字节不一致")
        usage = manifest.get("card_usage")
        if usage not in ("used", "not_applicable"):
            return errs + ["card_usage 必须为 used 或 not_applicable"]
        # DOCX 检查属于所有 usage 的最终交付件门禁，不能放在 used 或提前 return 之后。
        if docx_path:
            from docx import Document
            document = Document(docx_path)
            docx_text = "\n".join(p.text for p in document.paragraphs) + "\n" + "\n".join(
                cell.text for table in document.tables for row in table.rows for cell in row.cells)
            for claim in manifest.get("claims", []):
                if claim.get("text") not in docx_text:
                    errs.append("DOCX 缺 manifest 命题：%s" % claim.get("claim_id"))
            if stage == "draft" and (manifest.get("draft_label") or "Draft") not in docx_text:
                errs.append("内部 Draft 的 DOCX 缺 Draft 标识")
            if stage == "external":
                signoff = manifest.get("responsible_signoff") or {}
                if signoff.get("docx_sha256") != hashlib_sha256(docx_path):
                    errs.append("正式对外签发未绑定当前 DOCX 字节")
        if usage == "not_applicable":
            if not manifest.get("reason"):
                errs.append("not_applicable 缺理由")
            if "[card:" in report_text or has_case_proposition(report_text):
                errs.append("not_applicable 与报告中的卡片/案例命题并存")
            gate_script = resolve_card_gate()
            if gate_script is None:
                # 未装可选扩展：manifest/理由/标记检查已完成，不阻断。
                return errs
            gate = subprocess.run([
                sys.executable, str(gate_script), "--answer", str(Path(report_path).resolve()),
                "--manifest", str(manifest_path), "--verification-log", str(log_path),
                "--stage", stage, "--usage", "not_applicable",
            ], text=True, capture_output=True, timeout=30)
            gate_result = json.loads(gate.stdout)
            if gate.returncode != 0 or not gate_result.get("passed"):
                errs.extend("争点卡门禁：" + e for e in gate_result.get("errors", ["未知门禁错误"]))
            return errs
        if not manifest.get("claims"):
            return errs + ["使用争点卡时 claims 非空"]
        for path in (log_path, receipt_path):
            if not path.exists():
                errs.append("争点卡证据缺文件：%s" % path.name)
        if errs:
            return errs
        gate_script = resolve_card_gate()
        if gate_script is None:
            errs.append("争点卡证据核验（card_usage=used）需要 card_output_gate.py："
                        "请设置环境变量 TIANTONG_CARD_GATE 指向该脚本，或放入 scripts/ 同目录")
            return errs
        gate = subprocess.run([
            sys.executable, str(gate_script), "--answer", manifest.get("answer_path", ""),
            "--manifest", str(manifest_path), "--verification-log", str(log_path),
            "--stage", stage, "--usage", "used",
        ], text=True, capture_output=True, timeout=30)
        gate_result = json.loads(gate.stdout)
        if gate.returncode != 0 or not gate_result.get("passed"):
            errs.extend("争点卡门禁：" + e for e in gate_result.get("errors", ["未知门禁错误"]))

        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        for field in ("session_id", "flow_id", "actual_capabilities", "calls", "snapshot", "event_log_path"):
            if not receipt.get(field):
                errs.append("card-receipt 缺 %s" % field)
        if "card_search" not in receipt.get("actual_capabilities", []):
            errs.append("card-receipt 未实际调用 card_search")
        if (manifest.get("session_id") != receipt.get("session_id") or
                manifest.get("flow_id") != receipt.get("flow_id")):
            errs.append("manifest 与 receipt 的 session/flow 不一致")
        snapshot_sha = (receipt.get("snapshot") or {}).get("sha256")
        if (manifest.get("snapshot") or {}).get("sha256") != snapshot_sha:
            errs.append("manifest 与 receipt 的 DB 快照不一致")
        verifications = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        for record in verifications:
            if record.get("session_id") != receipt.get("session_id") or record.get("flow_id") != receipt.get("flow_id") or record.get("snapshot_sha256") != snapshot_sha:
                errs.append("verification 与 receipt 的 session/flow/snapshot 不一致")
        if resolve_card_receipt_check() is None:
            errs.append("card_receipt_check.py 缺失：请设置 TIANTONG_CARD_RECEIPT_CHECK")
            return errs
        checked = subprocess.run([sys.executable, str(resolve_card_receipt_check()), str(receipt_path), str(root)],
                                 text=True, capture_output=True, timeout=30)
        receipt_result = json.loads(checked.stdout)
        if checked.returncode != 0 or not receipt_result.get("passed"):
            errs.extend("共享 receipt 校验：" + e for e in receipt_result.get("errors", ["未知错误"]))
    except Exception as exc:
        errs.append("争点卡证据解析/执行失败：%s: %s" % (type(exc).__name__, exc))
    return errs


def main(md_path, docx_path=None, evidence_dir=None, stage=None, strict=False,
         mode="m0", allow_legacy=False):
    s = io.open(md_path, encoding="utf-8").read()
    lines = s.split("\n")
    errs, warns = [], []
    # 0 排版符号自检（引文外）：build 不再静默替换字符，禁用符号在源稿改
    for ln_no, line in enumerate(lines, 1):
        if re.match(r"^\| 法院认为 \|", line):
            continue  # 「法院认为」引文照录原文，不改字
        if "→" in line or "／" in line:
            errs.append("第%d行含禁用符号（→ 或 ／）：build 不再自动替换，请在源稿改正" % ln_no)
        if '"' in line or "'" in line:
            errs.append("第%d行含 ASCII 直引号：请改为中文引号「」/“”" % ln_no)
    # 1 卡片与引用
    cards = re.findall(r"^\| (案例[一二三四五六七八九十]+) \|", s, re.M)
    revs = re.findall(r"^\| (反面案例[一二三四五六七八九十]+) \|", s, re.M)
    refs = set(re.findall(r"（见(案例[一二三四五六七八九十]+)）", s))
    if len(cards) != len(set(cards)): errs.append("卡片编号重复")
    errs.extend(check_numbering(cards, "案例"))
    errs.extend(check_numbering(revs, "反面案例"))
    miss = refs - set(cards); unused = set(cards) - refs
    if miss: errs.append("引用无对应卡：%s" % "、".join(sorted(miss)))
    if unused: errs.append("有卡未被结论引用（见案例X 与卡片须一一对应）：%s" % "、".join(sorted(unused)))
    # 2 每卡7行/要素
    blocks = re.split(r"(?=^\| (?:案例|反面案例)[一二三四五六七八九十]+ \|)", s, flags=re.M)[1:]
    labels = ["案号","裁判时间","基本事实","法院认为","裁判结果","其他备注"]
    for b in blocks:
        head = re.match(r"^\| ((?:案例|反面案例)[一二三四五六七八九十]+) \|", b).group(1)
        rows = dict(re.findall(r"^\| (案号|裁判时间|基本事实|法院认为|裁判结果|其他备注) \| (.*?) \|$", b, re.M))
        for lb in labels[:-1]:
            if lb not in rows or not rows[lb].strip():
                errs.append("%s 缺要素：%s" % (head, lb))
        if "其他备注" not in rows:
            errs.append("%s 缺要素：其他备注" % head)
        res = rows.get("裁判结果","")
        if "同上" in res: errs.append("%s 裁判结果写「同上」" % head)
        if ANY_VERIFY_MARK_RE.search(rows.get("法院认为", "")):
            errs.append("%s 法院认为含核验标记（[xx·已核实] 只能留在工作稿，交付 MD 须净化）" % head)
        note = rows.get("其他备注","").strip()
        if note == "—": warns.append("%s 其他备注为「—」" % head)
        for kw in ["到庭","缺席","简易程序","公告送达","二审程序","再审程序"]:
            if kw in note: warns.append("%s 其他备注含程序性记载：%s" % (head, kw))
    # 3 禁用词（检索过程）— M1 内部版允许写检索过程（05-modes）
    if mode != "m1":
        for w in ["检索用时","检索关键词","检索人：","检索工具","检索平台","检索关键词："]:
            if w in s: errs.append("出现检索过程词：%s" % w)
    # 4 结论段（仅 M0/M0-lite；M1 内部版结构不同，跳过）
    sec, n_concl, n_issues = "", 0, 0
    if mode != "m1":
        sec = s.split("## 一、检索结论")[1].split("## 二、类案概要")[0] if "## 一、检索结论" in s else ""
        n_concl = sec.count("**结论：")
        issue_blocks = [b for b in re.split(r"(?=^### （[一二三四五六七八九十]+）)", sec, flags=re.M)
                        if re.match(r"^### （[一二三四五六七八九十]+）", b)]
        n_issues = len(issue_blocks)
        if not n_issues:
            errs.append("检索结论无（一）（二）…小节")
        for b in issue_blocks:
            title = b.splitlines()[0].strip()
            if "**结论：" not in b:
                errs.append("%s 缺「**结论：」加粗" % title)
            if not re.search(r"依(?:据|照)?《[^》]+》", b):
                errs.append("%s 缺「依《…》规范」落点" % title)
            body = [ln.strip() for ln in b.splitlines()[1:] if ln.strip()]
            if body and not body[0].startswith("**结论："):
                warns.append("%s 的「**结论：」不在争点首句" % title)
        if "综上" not in sec: errs.append("检索结论缺「综上」")
        if not re.search(r"^##\s*(?:[一二三四五六七八九十]+、)?其他说明\s*$", s, re.M):
            errs.append("缺「## 其他说明」节（M0/M0-lite 必含；内部版可用 --mode m1）")
    # 5 四层顺序与总体
    rev_head = re.search(r"^###\s*（([一二三四五六七八九十]+)）反面案例", s, re.M)
    if not rev_head:
        warns.append("未见反面案例节")
    elif mode != "m1":
        # 反面节序号 = 争点数 + 1（数「## 二、类案概要」中反面节之前的争点小节）
        body_start = s.find("## 二、类案概要")
        if body_start != -1 and rev_head.start() > body_start:
            head_part = s[body_start:rev_head.start()]
            n_focus = len(re.findall(r"^###\s*（[一二三四五六七八九十]+）", head_part, re.M))
            expected = int_to_cn(n_focus + 1)
            if expected and rev_head.group(1) != expected:
                errs.append("反面节序号应为（%s）（%d 个争点＋1），实为（%s）"
                            % (expected, n_focus, rev_head.group(1)))
    # 6 docx 检查
    if docx_path:
        from docx import Document
        d = Document(docx_path)
        from docx.oxml.ns import qn
        n_cards = len(cards) + len(revs)
        if len(d.tables) == n_cards:
            pass
        elif len(d.tables) == len(cards) + 1:
            msg = ("docx 表格数为类案卡+1（旧版四列反面表）；新稿须改为反面案例七要素两列卡，"
                   "使表数=类案卡+反面卡")
            if allow_legacy:
                warns.append(msg + "（已按 --allow-legacy 放行）")
            else:
                errs.append(msg + "（确需迁移旧稿请显式加 --allow-legacy）")
        else:
            errs.append("docx 表格数 %d ≠ 类案卡+反面卡 %d" % (len(d.tables), n_cards))
        for ti, tb in enumerate(d.tables):
            if tb._tbl.tblPr.find(qn("w:tblpPr")) is not None:
                errs.append("docx 表%d 存在 tblpPr 浮动定位（会造成大空白/分页错位）" % (ti+1))
            if tb._tbl.tblPr.find(qn("w:tblOverlap")) is not None:
                errs.append("docx 表%d 存在 tblOverlap 重叠属性（须清除，见 postfix_cards.py）" % (ti+1))
            if len(tb.columns) == 2 and len(tb.rows) != 7:
                errs.append("docx 表%d 为两列表但行数=%d（应为7行案例卡）" % (ti+1, len(tb.rows)))
            if len(tb.columns) not in (2, 4):
                errs.append("docx 表%d 列数=%d（应为2列案例卡；4列仅兼容旧稿）" % (ti+1, len(tb.columns)))
        txt = "\n".join(p.text for p in d.paragraphs) + "\n" + "\n".join(c.text for t in d.tables for r in t.rows for c in r.cells)
        for bad in ["**","##","|","北大法宝","已核实"]:
            if bad in txt: errs.append("docx 残留：%s" % bad)
        if re.search(r"[\u4e00-\u9fff]  +[\u4e00-\u9fff]", txt): warns.append("docx 存在双空格")
    else:
        print("docx-check: SKIPPED（未传 out.docx：仅完成 MD 检查，表格数/浮动定位/DOCX 残留未检）")
    strict_mode = strict or stage is not None
    errs.extend(check_card_evidence(s, evidence_dir, md_path, stage, docx_path, strict_mode))
    if evidence_dir is None:
        status = "STRICT（未提供证据目录）" if strict_mode else "SKIPPED（非 strict，未做争点卡证据核验）"
    else:
        gate = resolve_card_gate()
        status = ("CHECKED（gate=%s）" % gate) if gate else "MANIFEST-ONLY（缺 card_output_gate.py；used 模式将 FAIL）"
    print("card-evidence:", status)
    for e in errs: print("[FAIL]", e)
    for w in warns: print("[WARN]", w)
    print("cards=%d reverse=%d refs=%d issues=%d conclusions=%d" % (len(cards), len(revs), len(refs), n_issues, n_concl))
    print("QC:", "PASS" if not errs else "FAIL")
    return 1 if errs else 0

if __name__ == "__main__":
    argv = sys.argv[1:]
    if not argv:
        print(__doc__)
        sys.exit(2)
    evidence = None
    stage = None
    strict = False
    mode = "m0"
    allow_legacy = False
    if "--strict-cards" in argv:
        strict = True
        argv.remove("--strict-cards")
    if "--allow-legacy" in argv:
        allow_legacy = True
        argv.remove("--allow-legacy")
    if "--mode" in argv:
        i = argv.index("--mode")
        if i + 1 >= len(argv) or argv[i + 1] not in ("m0", "m0-lite", "m1"):
            print("[FAIL] --mode 必须为 m0 | m0-lite | m1")
            sys.exit(2)
        mode = argv[i + 1]
        argv = argv[:i] + argv[i + 2:]
    if "--stage" in argv:
        i = argv.index("--stage")
        if i + 1 >= len(argv) or argv[i + 1] not in ("draft", "external"):
            print("[FAIL] --stage 必须为 draft 或 external")
            sys.exit(2)
        stage = argv[i + 1]
        argv = argv[:i] + argv[i + 2:]
    if "--card-evidence" in argv:
        i = argv.index("--card-evidence")
        if i + 1 >= len(argv):
            print("[FAIL] --card-evidence 缺目录")
            sys.exit(2)
        evidence = argv[i + 1]
        argv = argv[:i] + argv[i + 2:]
    sys.exit(main(argv[0], argv[1] if len(argv) > 1 else None, evidence, stage, strict,
                  mode, allow_legacy))
