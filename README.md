# 类案检索报告

> 按「**天同体例**」（体例称谓，非天同官方称谓；与天同律师事务所无隶属、合作或背书关系，下同）把「本案争点 → 类案怎么判 → 本案落点」写成一页可查、法官愿意读的类案检索报告：`.md` 母本 + `.docx` 成品（封面、七要素案例卡、反面案例卡、分页与留白控制）。体例框架源自天同律师事务所李攀燊《如何制作一份形式合格的类案检索报告》（天同诉讼圈，2024-08-27），谨致谢意。

[![Python](https://img.shields.io/badge/python-3.9%2B-blue)](scripts/)
[![license: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![version](https://img.shields.io/badge/version-v1.6.0-7c5e3e)](CHANGELOG.md)

**导航**：[它交付什么](#它交付什么) · [触发与调用](#触发与调用) · [获取与安装](#获取与安装) · [5 分钟上手](#5-分钟上手) · [依赖与环境](#依赖与环境) · [目录结构](#目录结构) · [核心规则](#核心规则) · [安全边界](#安全边界) · [验证与发布前检查](#验证与发布前检查) · [致谢与规则来源](#致谢与规则来源) · [License](#license)

## 什么时候需要它

1. 律师案件办理：准备向法院提交类案检索报告，希望符合「天同体例」（结论开篇、类案概要七要素、反面案例主动区分）。
2. 法学生、法学研究者：课堂研习、模拟法庭、论文或案例分析作业，需要一份体例完整的检索报告。
3. 法官、法官助理、公司法务：把类案与裁判要旨整理成结构化案例卡片与报告，供办案、合议或内部讨论参考。
4. 已有一份类案检索报告旧稿，需要按同一体例重排、重写或重排版。
5. 带教/团队内部需要一份成文版评估（M1）。

**不适合**：只查法条或找案例、下载单份判决书、普通 Word 排版。

## 触发与调用

**会加载本 skill**（任一命中）
- 「帮我写一份类案检索报告」「出一份向法院提交的类案检索报告」
- 「这几个争议焦点，按这个体例整理成报告」＋已有候选案例/案情材料
- 「把这份旧检索报告按体例改稿 / 重排 / 重排版」

**不会加载**（不归它管）
- 只查法条、找案例、检索调研——要的是检索结果，不是成文报告（本 skill 无内置检索工具，不自动检索）
- 只下载一份裁判文书；写代理词 / 起诉状 / 答辩状 / 律师函；普通 Word 排版

**怎么调用**（直接发这句话给 Agent）：

```text
用「类案检索报告」skill 帮我写一份向法院提交的类案检索报告。
争议焦点与案情：<贴争议焦点/事实要点>
已有材料：<候选案例清单或旧报告路径；没有就写「没有，先帮我检索」
```

没有候选案例时，先做检索拿到材料，再把材料交给本 skill 成文；它不会凭空编案例。**没配检索工具也不用慌**：skill 会先问/检测你这边有没有法律检索 MCP——北大法宝、华宇元典、企查查法律数据；没有就用联网搜索兜底，再不行你把检索好的材料贴进来。MCP 怎么配见 `references/08-retrieval-playbook.md` §五（密钥由你自己在客户端里填，skill 不碰凭证）。

**一键使用（小白模式）**：只发一句「帮我写一份类案检索报告 + 案情/材料」也行——skill 会先回一条不超过 200 字的确认：

> ① 我提炼的争议焦点是：1. …；2. …。是这几个吗？需要补充其他争议焦点吗？
> ② 手上有没有候选案例 / 判决书全文 / 旧报告？（没有的话这一步要先检索）
> ③ 给法院（对外标准版）还是内部评估？要不要 .docx？

回一句「都对，开始」即可；说「你看着办 / 直接做」会按默认（焦点照列、提法院走 M0 否则 M1、出 docx）直接推进，并在交付说明记一句假设。

## 它交付什么

| 产物 | 说明 |
|---|---|
| `report.md` | 母本：检索结论 → 类案概要（每案七要素两列卡）→ 综合意见 → 其他说明 |
| `report.docx` | 成品：A4 版式、仿宋 12pt／21pt 行距、封面、案例卡 8.5pt／13pt 固定行距、整卡不跨页、无浮动定位 |
| 质检结果 | `qc_check.py` 机检（卡片/引用/要素/禁用词/docx 版式）+ `04-qc-checklist.md` 人工清单 |
| 分页预警 | `sim_paginate.py` 粗模拟页底空白占比，仅作预警（以 WPS/Word 实看为准） |

示例：[`examples/sample/`](examples/sample/)（**标准完整示例**：定稿版式，11 张类案卡＋2 张反面七要素卡，可直接套用格式） · [`examples/mini/`](examples/mini/)（全虚构最小示例，冒烟夹具）



## 获取与安装

- 方式一（推荐）：把本 skill 目录或仓库地址交给 AI 工具，直接发这段话：

  ```text
  请先读这个目录里的 SKILL.md，严格按它的流程帮我制作类案检索报告：
  <skill 目录路径 / 仓库地址>
  ```
- 方式二：手动下载/克隆后，把整个目录放到你的 Agent 的 skills 目录（public 渠道目录名用 `case-law-research-report`，与 SKILL.md 的 `name` 一致；SkillHub 渠道为「类案检索报告」）。
- **自动更新（公开分发版 v1.6.0 起）**：GitHub 分发包的 SKILL.md 含「Step 0」，每次调用前执行 `python3 scripts/self_update.py --auto`；仅在 `.build-channel.json` 标明公开发布渠道（`public` / `github`）的构建产物中生效，本地源目录不生效。有更高稳定版本（semver `X.Y.Z`）时自动更新，不询问；网络、404、校验或写入失败静默跳过；本地有改动时跳过并提示。更新器不 stash、不 reset、不 clean、不强推；非 git 安装唯一会改写安装目录的操作是校验全部通过后的整目录切换（旧版先改名为同级备份，切换失败立即恢复），git 安装只执行 `git fetch origin main` 与 `git merge --ff-only`。**国内网络可达性**：`VERSION` 依次尝试 `api.github.com` → `raw.githubusercontent.com` → `cdn.jsdelivr.net`（都指向同一固定仓库）；包固定从 `codeload.github.com` 直链下载，不经过 `github.com` 网页。运行期生成物（如 `out.docx`）不随更新迁移，会留在备份目录里，二次更新轮换旧备份时被清理；需要保留请放到 skill 目录外。
  - `python3 scripts/self_update.py --check-only`：只检查（退出码 0 已最新 / 10 有新版 / 1 检查失败，含本地 `VERSION` 与 `SKILL.md` 版本不一致）。
  - `python3 scripts/self_update.py --rollback`：仅 public/github 构建产物；非 git 安装用同级备份（`.<目录名>.bak`）恢复上一版本，当前目录与包清单不一致时拒绝回滚；被替换的当前版本（含其运行期文件）改名保留在同级 `.<目录名>.rolled-back`（不自动删除，确认无误后可自行清理）；git 安装请用 git 自身历史。
  - git 安装：要求 `origin` 为固定仓库（同时校验展开 `url.*.insteadOf` 等重写规则后的实际地址，指向别处即拒绝）、工作区干净、当前在 `main`；git 调用清掉 `GIT_*` 环境变量、禁用钩子（`core.hooksPath` 指向空设备），并强制 `core.autocrlf=false`、`core.attributesFile=/dev/null`；提交树含 `.gitattributes` 或本地 `.git/info/attributes` 非空时拒绝更新（防止 `ident`/`filter`/换行转换改变检出字节）；执行 `git fetch origin main`，按 `ls-tree` 列提交树并用 `cat-file` 读原始 blob 做完整清单校验后，只做 `git merge --ff-only`。Windows 下 git 安装建议设 `core.autocrlf=false`，否则本地字节与清单不一致会被当作本地改动跳过。
  - 固定仓库：`5tnb6xgsm5-ops/case-law-research-report`（`VERSION` 与 `main.zip` 地址写死在 `self_update.py`，不接受外部传入）。
  - 非 git 安装：先按 `.package-manifest.json` 核对本地文件未被改动（`out.docx`、`__pycache__`/`*.pyc`、`.DS_Store`、`*.bak`、`.workbuddy/`、根目录 `tmp/` 及 `scripts/` 下的本地名单/可选 gate 脚本等运行期文件除外），再下载固定仓库的 `main.zip` 到同级临时目录，校验唯一顶层目录、路径、符号链接、文件数与体积、三方版本及逐文件 sha256（新包不得含清单外文件），切换前再次核对本地清单，全部通过后原子切换并保留旧版备份。
  - 信任边界：只信任固定 GitHub 仓库与 HTTPS；清单自校验可发现下载损坏、版本错配与本地漂移，但**不是发布者签名**，不能防御 GitHub 账号本身失陷（请为仓库开启分支保护、禁止强推，并保护账号安全）。
  - 手动更新：重新下载或克隆仓库并覆盖安装目录即可（请先备份旧目录）。
- 核心 DOCX 管线唯一第三方依赖：`python3 -m pip install python-docx`（build / postfix / cover / qc / sim / tune_layout 六个脚本）。原文归档（`references/07-case-pdf-archive.md`）是操作规范、不在脚本内实现，另需浏览器 CDP 截图、图片拼接与 PDF 生成工具（扫描件另需 OCR），按 07 自备。Windows 下把 `python3` 换成 `python`，输出文件写当前目录即可。

## 5 分钟上手

```bash
# 1. 装唯一依赖（python-docx）
python3 -m pip install python-docx

# 2. 在 skill 目录里跑通示例：md → docx → 版式 → 封面 → 机检
python3 scripts/build_docx.py examples/sample/report.md out.docx
python3 scripts/postfix_cards.py out.docx
python3 scripts/add_cover.py out.docx examples/sample/meta.json
python3 scripts/qc_check.py examples/sample/report.md out.docx
# 期望：QC: PASS 且无 WARN（cards=11 reverse=2）；card-evidence: SKIPPED 表示未做争点卡证据核验

# 3. 可选：分页粗模拟（预警页底空白）
python3 scripts/sim_paginate.py out.docx
```

也可以直接说触发词让 Agent 加载本 skill：`类案检索报告`、`向法官呈报类案检索`、`把这份检索报告改稿/重排`。

## 依赖与环境

| 项 | 要求 | 缺了会怎样 |
|---|---|---|
| Python | 3.9+ | — |
| `python-docx` | 生成/读取 docx | 仅 `sim_paginate.py`/`qc_check.py` 的 docx 部分与 build/postfix/cover/tune_layout 不可用 |
| 中文字体 仿宋 / 黑体 | docx 里只写字体名 | Windows 自带；macOS/Linux 缺字体只影响本机预览，不改文档结构 |
| WPS 或 Word | 人工实看分页 | 脚本本身不依赖；版式参数按 WPS 校准，Word/LibreOffice 分页可能相差一行，以自己环境实看为准 |

- 除自动更新器 `self_update.py` 外，核心脚本**不联网**，不读写任何密钥或账号（其余例外见「安全边界」）。
- 争点卡证据 QC（`--card-evidence`）是可选扩展，需要额外的 `card_output_gate.py`，`card_usage=used` 时还强制需要 `card_receipt_check.py`（分别用环境变量 `TIANTONG_CARD_GATE`、`TIANTONG_CARD_RECEIPT_CHECK` 指定路径，或放 `scripts/` 同目录；**不做任何宿主私有路径回退**；变量名沿用上游接口约定，不代表与天同官方有关联）；普通使用无需安装，详见 `references/card-evidence-qc.md`。
- **frontmatter 与分发渠道**：源码目录与 SkillHub 渠道保留腾讯 SkillHub 字段约定（中文 `name`、顶层 `version`、`agent_created`）；对外公开分发包（GitHub 仓库 / public 渠道）的 SKILL.md 已转为 Anthropic Agent Skills 规范——`name: case-law-research-report`（与包目录同名）、`license: MIT`、`version`/`agent_created` 移入 `metadata`。
- **默认 `QC: PASS` 不包含争点卡证据链验证**：输出 `card-evidence: SKIPPED` 即未做该项核验。接上游争点卡流水线时必须加 `--strict-cards`（或 `--stage`），此时报告含案号/已核实标记却无证据即 FAIL。

## 目录结构

```
case-law-research-report/
├── SKILL.md                     ← 技能主文档（触发词、铁律、工作流、版式）
├── README.md                    ← 使用说明、安装方式与渠道说明
├── AUTHORS.md                   ← 作者信息、方法来源致谢、权利边界
├── CHANGELOG.md                 ← 版本变更记录
├── LICENSE                      ← MIT License
├── references/
│   ├── 00-style-rules.md        ← 体例规则与出处
│   ├── 01-conclusion.md         ← 检索结论怎么写（只由类案概要生成）
│   ├── 02-case-summary.md       ← 类案概要：核验/挑选排序/七要素/整合
│   ├── 03-layout.md             ← 版式参数与分页治理
│   ├── 04-qc-checklist.md       ← 交付前人工＋机检清单
│   ├── 05-modes.md              ← M0/M0-lite/M1/M2/M3 模式差异
│   ├── 06-search-scope.md       ← 检索范围、关键词与优先级
│   ├── 07-case-pdf-archive.md   ← 定稿后原文下载、核对与归档
│   ├── 08-retrieval-playbook.md ← 从零检索、取全文、匿名判决三查操作卡
│   └── card-evidence-qc.md      ← 可选：争点卡证据 QC 扩展
├── templates/                   ← report-skeleton.md / case-card.md / counter-case-table.md / screening-ledger.md / meta.example.json
├── scripts/
│   ├── build_docx.py            ← md → docx
│   ├── postfix_cards.py         ← 案例卡版式/防断页/清浮动
│   ├── add_cover.py             ← M0 封面
│   ├── qc_check.py              ← 机检（交付前必跑）
│   ├── sim_paginate.py          ← 分页预警（粗模拟）
│   ├── tune_layout.py           ← 手工版式微调（--expand / --tighten-reverse / --break-before）
│   ├── self_update.py           ← 调用前自检更新（仅 public/github 构建产物生效；--check-only / --rollback）
│   ├── publish_check.py         ← 发布前敏感项自检（文本/文件名/DOCX/二进制）
│   ├── publish_check.sh         ← 上述脚本的 shell 入口
│   └── publish_check.example.txt← 本地敏感名单模板（真实名单写 .local.txt，已 gitignore）
├── examples/sample/             ← 标准完整示例（定稿版式·脱敏，直接照此产出）
├── examples/mini/               ← 全虚构最小示例（冒烟夹具）
└── tests/                       ← unittest（python3 -m unittest discover -s tests）
```

> 公开仓库为 text-only：不含 `assets/` 与 `examples/*/report.docx`（示例 docx 按上方命令生成）；另含 `.gitignore`、`.build-channel.json`（构建标记）、`VERSION` 与 `.package-manifest.json`（自动更新校验用；清单记录除自身外每个文件的 size 与 sha256）。

## 核心规则

- **先定模式后动笔**：M0 对外标准版 / M0-lite 简版 / M1 内部版 / M2 改稿版 / M3 口头版。
- **结论只能由类案概要生成**：结论里的每个规范命题、案例要旨、落点都要能在类案概要里找到出处。
- **七要素齐全**：标题、案号、裁判时间、基本事实、法院认为（原文）、裁判结果、其他备注。
- **反面案例主动列明**：只列可区分的，用与类案相同的七要素两列卡，备注写区分点。
- **少做加法**：不写检索用时、关键词、检索人、工具、平台。
- **不编造**：取不到全文的案例删卡；「法院认为」不得写成判项或事实段。

## 安全边界

- **核心脚本离线**：`build_docx.py` / `postfix_cards.py` / `add_cover.py` / `qc_check.py` / `sim_paginate.py` / `tune_layout.py` 不发起任何网络请求，只读写命令行传入的文件；`publish_check.py` 仅在包内存在 `.git` 时执行只读的本地 `git log`。
- **联网/外部执行项**：①`self_update.py`（仅 public/github 构建产物生效）：只访问固定 GitHub 仓库及其官方镜像/归档主机（`api.github.com`、`raw.githubusercontent.com`、`cdn.jsdelivr.net`、`codeload.github.com`、`objects.githubusercontent.com`）；git 安装另执行 `git fetch origin main`（仍只指向该固定仓库）；仅 HTTPS、重定向限白名单主机，不执行下载内容，校验失败不切换；②定稿后的原文归档（`references/07-case-pdf-archive.md`）需要联网和已登录的浏览器会话；③按 `references/08-retrieval-playbook.md` §五使用宿主法律检索 MCP 或联网搜索时，由宿主工具联网；④可选争点卡扩展会执行你指定的本地 gate 脚本并读取证据目录（本地执行）。其中①在公开版中每次调用都会由 Step 0 自动执行；②③④仅在使用对应功能时发生。
- **示例隐私**：`examples/sample/` 的**本案系作者自办案件，已重点脱敏**（当事人、法院、案号、日期、代理人化名/占位，不含具体金额与可识别财产信息）；类案（含反面案例）引自公开裁判文书（保留公开案号、法院、姓名、金额，精确住址已删；原文已匿名发表的照录其匿名表述；部分案例的法院、机构、案号、裁判时间按脱敏体例写为「某…」或占位、金额概括，事实段引自公开文书的年月与说理未改写；占位法院名、案号与代字均为模板写法，不代表真实法院或案件）；`examples/mini/` 全虚构。引用请回到原文核对。
- **不替代律师判断**：输出报告需由承办律师核验、签发。

## 验证与发布前检查

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests  # 单元测试（缺少可选组件如 gate 脚本、python-docx 时相关用例自动跳过）
bash scripts/publish_check.sh            # 发布前敏感项扫描（本机路径/用户名/私有工具名/凭证/缓存/DOCX 内部）
```

`scripts/publish_check.py` 不写死任何真实姓名：项目特定的敏感名单放 `scripts/publish_check.local.txt`（已 gitignore），模板见 `scripts/publish_check.example.txt`。存在 `.git` 时它会只读扫描本地 `git log`：先剥离 commit 抬头（作者/邮箱/日期），再检查其余输出（文本 diff 与提交说明）。

## 致谢与规则来源

本 skill 的规则框架来自天同律师事务所**李攀燊**律师《如何制作一份形式合格的类案检索报告》（天同诉讼圈，2024-08-27）。**特别感谢李攀燊律师与天同律师事务所的实务经验分享**——规则出处行号见 `references/00-style-rules.md`。

- 上述文章的著作权归原作者及原发布平台所有；本 skill 仅引用其观点、规则与框架并注明出处，不代表天同官方立场，详见 [`AUTHORS.md`](AUTHORS.md)。
- 版式参数（字号、行距、边距、分页）与 DOCX 管线为作者实务定稿总结，原文未规定，不得引原文为据。

## License

[MIT License](LICENSE) © 2026 吴超庆律师 · 作者信息与致谢见 [AUTHORS.md](AUTHORS.md)

许可仅覆盖作者原创的代码、模板、脚本与文档；李攀燊原文、裁判文书、法院发布稿、数据库材料及其标识不属于本许可授权对象，按原权利与适用法律使用。
