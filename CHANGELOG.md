# CHANGELOG

## v1.6.0 — 2026-12-22（公开分发版：调用前自动更新）

- 新增 `scripts/self_update.py`（仅标准库）：`--auto` / `--check-only` / `--rollback`。固定仓库与 HTTPS、重定向白名单；版本只接受稳定 semver `X.Y.Z` 并按整数元组比较，只升不降；仅 `.build-channel.json` 标明公开发布渠道（`public` / `github`）的构建产物生效，本地源目录与 skillhub 渠道不生效。
  - 国内可达端点：`VERSION` 依次尝试 `api.github.com`（Contents API）→ `raw.githubusercontent.com` → `cdn.jsdelivr.net`（同一固定仓库）；归档固定从 `codeload.github.com/.../zip/refs/heads/main` 直链下载（不经 `github.com` 网页）。
  - git 安装：校验 `origin` 为固定仓库并核对展开 `url.*.insteadOf` 等重写规则后的实际地址、工作区干净、当前在 `main`；所有 git 调用清掉 `GIT_*` 环境变量、禁用钩子并强制 `core.autocrlf=false`、`core.attributesFile=/dev/null`；拒绝提交树中的 `.gitattributes` 与非空 `.git/info/attributes`（防 `ident`/`filter`/换行转换改变检出字节导致 merge 后校验失败）；`git fetch origin main` 后先校验 `FETCH_HEAD` 版本与清单：`ls-tree` 列提交树（拒绝非普通文件/非法路径），`cat-file` 读原始 blob 到临时目录走同一套清单校验（不用 `git archive`），再只做 `git merge --ff-only`。
  - 非 git 安装：先按 `.package-manifest.json` 核对本地未被改动（生成物与缓存除外），下载 `main.zip` 到同级临时目录；校验唯一顶层目录、拒绝路径穿越/符号链接/特殊文件/加密项/重复路径、文件数与解压体积上限、`VERSION`/SKILL.md/清单三方版本一致与逐文件 sha256；全部通过后在最后一刻原子切换，同级保留旧版备份供 `--rollback`。
  - 失败静默不阻断主流程；本地有改动时跳过并一句话提示；不 stash/reset/clean；不执行、不导入下载包内的任何脚本。
- `SKILL.md` 增「**Step 0 · 调用前自动更新（必做）**」：调用前在 skill 根目录执行 `python3 scripts/self_update.py --auto`；更新成功后提示并继续本次主流程，不重新运行更新器。
- 新增 `tests/test_self_update.py`（52 项）：semver 比较与解析、网络失败/404/响应大小上限、重定向白名单与处理器、非公开安装跳过、zip 路径穿越/符号链接/加密/炸弹/多根/重复/文件目录冲突、本地改动与额外文件跳过（含本地 VERSION/SKILL 被改时的提示）、可选 gate 脚本/本地名单等运行期文件忽略、新包含清单外文件拒绝、错误哈希/缺必需文件/版本不一致、切换失败恢复（含已有旧备份时两份都保留）与旧备份轮换、回滚（仅 public/github 安装、当前目录有本地改动时拒绝、运行期文件随旧版一起回滚、被替换版本改名保留）、git 脏工作区/不可信或被重写规则改写的 origin/非 fast-forward/版本不符/钩子不执行、`export-ignore` 隐藏清单外文件被拦截、提交树 `.gitattributes` 与本地 `.git/info/attributes` 被拒、全局 attributes 的 `ident` 被中和、删除 VERSION 时提示本地改动、版本源降级顺序（api→raw→jsDelivr）与 API base64 解析、端点主机校验，以及「绝不执行下载文件」；`tests/test_regressions.py` 增「git log 抬头邮箱不误报」「邮箱正则不误报装饰器」用例（全套 109 项；本地 9 项按可选组件跳过，公开包内 14 项跳过）。
- `publish_check.py`：git 历史扫描剥离 commit 抬头（作者/邮箱/日期）后再检查其余输出（文本 diff 与提交说明）；邮箱正则要求本地部分以字母数字开头，避免 `+@unittest.skipUnless(...)` 一类装饰器被误报。
- `.gitignore`：增 `scripts/card_output_gate.py`、`scripts/card_receipt_check.py`（本地可选 gate 脚本不入库）。
- 文档：`README.md` 补自动更新、检查、回滚、国内可达端点与 Windows `core.autocrlf` 建议；目录树补 `self_update.py`；离线脚本清单补 `tune_layout.py` 并改列「联网/外部执行项」；`publish_check.py` 的只读 `git log` 行为注明。
- 版本 1.6.0。

## v1.5.3 — 2026-12-22（示例来源口径校正：本案重点脱敏，类案系公开文书）

- **明确示例构成**：`examples/sample/` 的「本案」系作者自办案件，是**重点脱敏对象**（当事人、法院、案号、日期、代理人化名/占位，不含具体金额与可识别财产信息，仅保留争点所必需的法律关系结构）；其余类案（含反面案例）均引自**公开裁判文书**，保留公开案号、法院、姓名与金额，其中案例八、案例十、反面案例一、反面案例二按脱敏体例将法院名、机构名、案号、日期与金额写为「某…」、占位或概括，事实与说理未作改写。
- 更正此前「本地案例 / 原属本地」的不准确表述（易被误读为自办案件）：`examples/sample/README.md`、`README.md`、`AUTHORS.md`、`SKILL.md` 的示例隐私说明统一为「本案重点脱敏＋类案公开文书」口径；历史条目中的旧措辞一并更正。
- `examples/sample/report.md`：「其他说明」第 2 条补类案来源与占位范围说明，第 5 条检索时点改占位「20XX年X月」。
- 通用规则与模板去具体个案痕迹：`references/01-conclusion.md` 坏例、`references/02-case-summary.md` 区分点示例、`templates/counter-case-table.md` 区分点占位改中性表述。
- `README.md` 目录树补 `README.md` 一行；`CHANGELOG.md` v1.5.2 条目字数改约数（实际 4 争点 1531/1089/931/996 字，全节 4,809 字）；`references/01-conclusion.md` 示例字数改约 930–1,530 字。
- 版本 1.5.3。

## v1.5.2 — 2026-12-22（按定稿体例恢复检索结论长版，撤销 250–400 字自定限制）

- `references/01-conclusion.md`：§四「字数与句式」改为「篇幅与句式」——**不设硬字数上限**（原「每争点 250–400 字 / 全节 1,500–2,000 字」作废；该数字是自定约束，天同原文没有字数规定，见 `00-style-rules.md` §9）；标准改为「不看卡片也能读懂」：按案逐案写（法院全称＋案号（见案例X）＋关键事实＋法院认为要点＋裁判结果）再落点；示例案定稿每争点约 960–1,530 字、全节约 4,800 字。§一/§二/§三 同步去掉「短引≤30 字」「缩到一句话」口径。
- `SKILL.md` 铁律 4 改为「结论自足、卡片详载」：按案写清关键事实、裁判理由要点与裁判结果，可引用关键原文，不整段照搬「本院认为」或判项；删「结论短…短引≤30 字」，补「不设硬字数上限」。
- `examples/sample/report.md`：检索结论恢复 v1.4.8 定稿长版（4 争点，全节约 4,800 字）；其余修订保留（「四、其他说明」5 条、反面节「本方」、类案概要（三）裁判要点补 496②/498 出处）；docx 用新管线重建，`QC: PASS`（cards=11 reverse=2 refs=11）。
- 版本 1.5.2。

## v1.5.1 — 2026-12-22（P2 清理 + 手工调版脚本化）

- **手工调版脚本化**：新增 `scripts/tune_layout.py`（`--list` / `--expand 卡片名` / `--tighten-reverse` / `--break-before 卡片名`，幂等、可组合）；`references/03-layout.md` §七/§九、`SKILL.md` §5 管线改为调用它，不再手写 python。
- **Agent Skills 兼容**：public 渠道 frontmatter 增 `license: MIT`（`name: case-law-research-report`、`license: MIT`、`metadata.version/agent_created`、zip 根目录同名；结束分隔线完整）。
- **SKILL.md 瘦身**（§4–§6 细则下沉，主文档精简）：§4–§6 细则下沉 `02/03/04`，主文档只留硬规则、命令与指针；「结论只能由类案概要生成」引用改「见铁律 5」；加载地图改「原文底本行号」并补 `references/card-evidence-qc.md` 一行。
- `postfix_cards.py` 幂等：`shade`/`cantSplit`/`tblHeader`/`tblLayout` 先查后补，重复执行不叠加节点；docstring 改为「所有行（含末行）keepNext」。
- `add_cover.py`：空 DOCX 不再因 `paragraphs[0]` 崩溃（无段落时新建锚点段）；检测已有封面（26pt 黑体标题）后拒绝重复插入。
- `qc_check.py`：中文数字改通用解析（`cn_to_int` / `int_to_cn`，支持到九十九），不再限于「二十」。
- `publish_check.py`：用户名改词边界匹配（英文单词内的同名子串不再误报）；二进制只查用户主目录路径形式。
- `references/07-case-pdf-archive.md`：去掉写死「2550px 宽」验收，改「宽度等于实际截图宽度且各页一致」。
- `build_public.py` 使用说明去本机路径写法；`README.md` 目录树补 `tune_layout.py`（`build_public.py` 仅源码仓库持有，不随公开包分发）。
- 测试：新增中文数字、用户名边界、postfix 幂等、add_cover 空稿/重复、tune_layout（放大/压紧/分页/幂等/机检仍过）用例；全量 55 tests OK（9 skipped）。
- 版本 1.5.1。

## v1.5.0 — 2026-12-22（按 kimi 审查修 P0/P1）

**P0（阻断项）**
- `build_docx.py`：`clean_text` 只剥溯源标记（`[xx·已核实]`、规范核验来源括注），不再替换 `·`、`→`、`／` 与引号——正文与「法院认为」引文一字不改；`→`、`／`、ASCII 直引号改由 `qc_check.py` 在引文（`| 法院认为 |` 行）之外报错，回源稿改。
- `references/08-retrieval-playbook.md`：修正「再审文书本身即终审」——按一审程序再审的判决仍可上诉，按审理程序、文书类型及后续上诉/生效情况逐案判断。
- `SKILL.md` §6 机检命令固定为 `python3 scripts/qc_check.py report.md report.docx`；`qc_check.py` 未传 out.docx 时打印 `docx-check: SKIPPED（仅完成 MD 检查）`。
- `qc_check.py` 新增 `--mode m0|m0-lite|m1`：m1 跳过结论段/落点/综上/过程词/其他说明等 M0 检查（卡片、引用不变）；M0/M0-lite 缺「## 其他说明」节 FAIL。
- `examples/sample/report.md`：检索结论按 `01-conclusion.md` 重写为「结论＋每案一句要旨＋规范落点」（各争点 301–374 字，全节 1587 字，短引 ≤5 字）；补「四、其他说明」五条（范围/匿名/原文可应法庭要求提交/逐字核对/关联案件核验）；类案概要（三）裁判要点补 496②、498 出处。
- `build_public.py`：`--out` 非空且没有本工具构建标记 `.build-channel.json` → 直接报错（不靠目录内容猜）；有标记须 `--force`，非交互环境还须 `--yes` 二次确认（交互终端须输入 yes），重建保留 `.git`；构建成功后写入标记；复制改为真白名单（顶层固定文件＋ references/templates/scripts/tests/examples/assets 六目录，目录内再过排除表），不再 `rglob` 全量复制。

**P1（应修项）**
- `README.md` / `build_public.py`：移除 Anthropic「Agent Skills-compatible」徽章；frontmatter 分渠道——SkillHub 渠道保留中文 `name` 与顶层 `version`/`agent_created`，public 渠道构建时自动转 Agent Skills 规范（`name: case-law-research-report` 与 zip 根目录同名、`version`/`agent_created` 移入 `metadata`）；README 写明两种渠道。
- `qc_check.py`：新增反面节序号校验——应为「争点数＋1」（4 争点为（五）、2 争点为（三）），不符报 FAIL（M1 跳过）。
- `SKILL.md` description 增「整理成七要素案例卡」触发语，泛称触限定为「类案检索报告」；「不执行检索」口径统一为「无内置检索工具；可用宿主 MCP / 联网协助检索并按 08 核验」。
- Phase 7 判据改为「MD 保留约定 `**` 标记（build 转加粗）；DOCX 不得残留 `**`、`##`」。
- `references/04-qc-checklist.md` 与脚本对齐：DOCX 文本层 `|` 残留检查；引文外 `→`/`／`/ASCII 直引号源稿报错；「每争点 3–5 件」移入人工 P1；「其他说明」缺节 FAIL 写入 P0。
- `qc_check.py`：编号按出现顺序连续（乱序/缺号/重号 FAIL）；旧版四列反面表默认 FAIL，仅 `--allow-legacy` 放行。
- `postfix_cards.py`：反面节标题后的首个非空「引言」段设 `keep_with_next`。
- `sim_paginate.py`：识别 `w:br[@w:type="page"]` 显式分页符；修正 keepNext 链末段被重复计数；页面高宽、卡片列宽与单元格边距从 DOCX 读取（默认内容宽 394.4pt、上下边距合计 2pt）。
- 反面节编号改为「争点数＋1」、角色词改「本方」（SKILL / 02 / 04 / 模板 / sample / mini / qc / postfix 同步）。
- `examples/mini/report.md` 其他说明第 3 条改为「本示例为虚构材料，无原文附件」；`templates/report-skeleton.md` 第 3 条改二选一、第 5 条改三选一条件句。
- `SKILL.md` 铁律 8 补披露边界：真不利且不可区分的只入内部风险备忘，但指导性/入库案例、法院要求或足以影响中立判断的不利材料仍须按 06 披露，不得静默删除。
- `README.md` 依赖说明区分核心 DOCX 管线（唯一依赖 python-docx）与 07 原文归档所需外部工具；可选扩展补齐 `card_receipt_check.py` 与 `TIANTONG_CARD_RECEIPT_CHECK`。
- `publish_check.py`：`git log` 返回码非 0 或异常 → FAIL（不再仅 WARN 后可能整体 PASS）。
- 测试：新增 `tests/test_regressions.py`（clean_text 不改字符、引文外禁用符号/ASCII 引号、编号乱序/缺号/重号、反面节序号校验、DOCX `|` 残留、m1 模式、其他说明必含、旧四列表 FAIL/`--allow-legacy`、反面引言 keepNext、分页符新页/不重复计、列宽边距读取、build_public 白名单/目录保护/标记与 `--yes`/public 渠道 frontmatter 转换、publish_check git 失败）；`tests/test_qc_rules.py` BASE 增「其他说明」。
- 版本 1.5.0。

## v1.4.8 — 2026-12-19（腾讯 SkillHub 上传包）

- `build_public.py` 新增 `--target skillhub`：生成腾讯 SkillHub 上传专用包（平台只收文本类文件、拒收无扩展名/二进制）——删 `.gitignore`、`assets/sample-preview.png`、两个 `report.docx`；`LICENSE` 改名 `LICENSE.txt` 并同步 README/AUTHORS 引用；README 去掉图片行与结构树 assets 行；sample README 注明 docx 由命令生成。构建前硬校验无无扩展名/二进制残留。
- 冒烟测试：sample 的 docx 缺失时 `test_standard_sample_qc_clean` 自动跳过，SkillHub 包单测仍全绿。
- 版本 1.4.8。

## v1.4.7 — 2026-12-19（宣传口径：天同体例与致谢）

- 上传简介/介绍补回「天同体例」与对天同律师事务所李攀燊《如何制作一份形式合格的类案检索报告》（天同诉讼圈，2024-08-27）的致谢，作为宣传亮点；介绍中「写作亮点」第 1 条明确为「天同体例固定」，并保留「不代表天同官方立场」边界说明。
- README 首屏导语与「什么时候需要它」第 1 条同步写「天同体例」并保留致谢；skill 名称 `name`、目录与触发词仍为「类案检索报告」，不含「天同」。
- 版本 1.4.7。

## v1.4.6 — 2026-12-19（许可证改为 MIT）

- `LICENSE` 由 CC BY-SA 4.0 改为 **MIT License**（Copyright 2026 吴超庆律师）；仍保留说明：许可适用于作者原创的代码、模板、脚本与文档，李攀燊原文、裁判文书、法院发布稿、数据库材料及其标识不属于本许可授权对象。
- README 许可徽章与 License 段、`AUTHORS.md` 的许可表述同步改为 MIT；方法来源与致谢不变。
- 版本 1.4.6。

## v1.4.5 — 2026-12-19（简介/适用人群扩宽）

- 上传简介改为面向法律共同体的宽口径：法学生、法学研究者、律师、法官、公司法务等；适用场景补课堂研习、论文写作、裁判参考、团队讨论。
- README「什么时候需要它」同步扩为 5 条（律师办案 / 法学生与研究者 / 法官与法务 / 旧稿重排 / 内部评估）。
- 版本 1.4.5。

## v1.4.4 — 2026-12-19（SkillHub 提交兼容）

- `SKILL.md` frontmatter `version` 去掉引号（`version: 1.4.4`）：腾讯 SkillHub 服务端校验要求 semver 不带引号（带引号报 `semver part not integer`）。
- `scripts/build_public.py` 版本号解析兼容带/不带引号的两种写法。
- 版本 1.4.4。

## v1.4.3 — 2026-12-19（检索通道询问 / MCP 配置指引）

- `references/08-retrieval-playbook.md` 新增 §五「检索通道确认（MCP / 联网搜索）与配置询问」：北大法宝 / 华宇元典 / 企查查法律数据等法律检索 MCP 的可用性确认（能读工具列表则自检，读不到则问用户）、无通道时的降级顺序（联网搜索 → 请用户贴材料）、MCP 配置入口指引（客户端连接器/插件/MCP 设置，填自己的账号或 Key，以官方文档为准）、密钥卫生。
- `SKILL.md` §1.1 开场引导第 ② 问扩为「材料 + 检索通道」，新增「检索通道」要点；§1.4 第一步同步。
- README「触发与调用」补检索通道与 MCP 说明；版本 1.4.3。

## v1.4.2 — 2026-12-19（开场引导 / 小白一键使用）

- `SKILL.md` 新增 §1.1 开场引导：第一轮回复先确认三件事——① 争议焦点（编号列出，主动问「是这几个吗？需要补充其他争议焦点吗？」）② 材料状态（有全文/只有摘要/没有）③ 用途与交付（M0/M1/M2/M3、要不要 docx、封面字段）；给可直接改写的确认话术模板。
- 省事规则：用户已说清 → 一句话复述即可开工；说「你看着办/直接做」→ 默认策略（焦点照列；提法院走 M0 否则 M1；出 docx；交付说明记假设）；只发一句无材料 → 发确认模板，最多问一轮，不连环追问；开场引导完成前不写 md、不 build。
- 原 §1.1–1.4 顺延为 §1.2–1.6，新增 §1.5 调用顺序速查；README「触发与调用」补「一键使用（小白模式）」示例；版本 1.4.2。

## v1.4.1 — 2026-12-19（触发词与调用逻辑优化）

- `SKILL.md` frontmatter `description` 重写：触发场景前置（「用户说…时触发」），保留真实口语触发词，明确不触发边界（只检索/下载判决/写其他文书/普通排版）；删去与检索类 skill 冲突的泛化触发词（类案检索、检索报告、裁判要点等）。
- `SKILL.md` §1 扩为「触发、调用与模式」：§1.1 何时加载（四条命中）／§1.2 何时不加载（转交表）／§1.3 调用流程五步（确认输入→定模式→渐进加载→产出→收尾）／§1.4 模式选择（原 Phase 0 内容）。
- README 新增「触发与调用」节（会加载/不会加载/调用示例 prompt），导航与触发词同步。

## v1.4.0 — 2026-12-19（更名为「类案检索报告」）

- skill 名称由 `tiantong-case-report` 改为 **类案检索报告**（目录、frontmatter `name`、README 标题同步）；名称、标题与触发词中不再使用「天同体例」标识，改称「本 skill 体例」。
- 保留出处与致谢：`AUTHORS.md` / `LICENSE` / README 致谢与规则来源 / `SKILL.md` §0 / `references/00-style-rules.md` 文首仍注明规则框架引自李攀燊《如何制作一份形式合格的类案检索报告》（天同诉讼圈，2024-08-27，天同律师事务所），并声明非官方产物。
- `references/04-qc-checklist.md` 文件命名模板去掉「（天同体例）」后缀；`scripts/build_public.py` 默认输出目录与 zip 名改为「类案检索报告」。

## v1.3.1 — 2026-12-19（示例同构警示 + README 展示）

- 示例同构警示：`SKILL.md` §0 与 `examples/sample/README.md` 顶部加醒目提示——示例与常见实务争点同构，只作格式模板，同题案件须自行检索核验，不得复用示例类案、案号与结论。
- README：新增版式示意图 `assets/sample-preview.png`（sample 内容渲染的封面＋正文首页示意）、章节锚点导航、可复制的安装 prompt；目录树补 `assets/`；「核心规则（详见 SKILL.md）」标题简化以便锚点。
- 版本 1.3.1。

## v1.3.0 — 2026-12-19（根据沙盒盲测反馈补操作层）

- 新增 `references/08-retrieval-playbook.md`：从零检索操作卡——各法律数据库返回什么、什么算「取到全文」（五项标准）、匿名判决下的三查执行与如实披露话术、最小操作顺序。
- 新增 `templates/screening-ledger.md`：内部筛选台账模板（来源/是否全文/审级/到庭/去留理由），对外卡片「其他备注」不写程序性记载的落点。
- 目录规则统一：脚本不生成目录，删除「满足阈值即生成三级目录」硬触发；确需时手工写静态目录或在 Word/WPS 插目录域。
- `references/03-layout.md` 新增 §九「手工调优操作步骤」：短卡放大、反面压紧、1pt 空段承载分页符的可执行做法。
- `references/06-search-scope.md` 增第 8、9 条：元数据交叉核对（省份/年份与落款互校）、控制数据库调用输出（先题录后详情）。
- `templates/report-skeleton.md` 「其他说明」第 3 条改为条件写法（未附原文不得写「另行编印附后」）；`04-qc-checklist.md` 增对应人工检查项。
- README 目录结构同步；版本 1.3.0。

## v1.2.0 — 2026-12-19（标准示例升级为定稿版式）

- `examples/sample/` 从旧版四列反面表重构为 **2026-12-17 定稿版式**：11 张类案卡（案例一至十一）＋ 2 张反面案例七要素卡（反面案例一、二）、其他备注不写程序性记载、交付 MD 无核验标记；由定稿 docx 反推脱敏 md 并重建 docx，`qc_check.py` 输出 `QC: PASS`、0 WARN。
- README 快速上手改用 `examples/sample/`（标准完整示例）；`examples/mini/` 定位为全虚构冒烟夹具。
- 脱敏：本案当事人、法院、案号、日期、代理人化名/占位；案例八、案例十、反面案例二（公开裁判文书）法院/案号/机构/当事人占位化；判决书中的精确住址改「某处房产」。
- 示例计数与目录说明同步（README / SKILL / examples/sample/README）。

## v1.1.1 — 2026-12-19（多 Agent 对抗核查修复）

- **QC 规则补齐**：卡片与「见案例X」双向一一对应（未引用卡由 WARN 改 FAIL）；逐争点检查「**结论：**」与「依…规范」落点（不再全文计数）；MD 卡片「法院认为」含 `[xx·已核实]` 标记即 FAIL；DOCX 增查 `w:tblOverlap`。
- **strict 防绕过**：案号识别统一 `CASE_NO_RE`（全角/半角/六角括号、不限 20xx 年份）；已核实标签覆盖全部来源枚举（含公报案例等）；新增 8 组正反例回归测试。
- **状态透明**：输出新增 `card-evidence:` 行（SKIPPED / STRICT / CHECKED / MANIFEST-ONLY），默认 PASS 不再冒充证据已核验。
- **环境一致**：删除对宿主私有 skill 路径的自动回退，只认 `TIANTONG_CARD_GATE` / 同目录；not_applicable 缺 gate 时只核 manifest/理由不阻断；used 缺 gate 明确报错。任何机器单测结果一致（24 项，9 项按可选扩展跳过）。
- **示例**：新增 `examples/mini/`（全虚构、七要素两列反面卡、零 WARN）作为默认 Showcase 与冒烟夹具；`examples/sample/` 保留为历史完整示例（旧版式），剥离核验标记、删精确住址、修半匿半露。
- **模板**：`templates/report-skeleton.md` 反面案例改七要素两列卡；其他备注去「审级/到庭」；其他说明不再把个案范围写成通用。
- **发布自检**：`publish_check.py` 取代纯 grep 版本——不写死真实姓名/用户名（本地名单 `publish_check.local.txt`，已 gitignore），覆盖文本、文件名、DOCX 内部 XML 与元数据、二进制字节、缓存、git 历史。
- **文档**：修正 references 之间「程序信息写不写备注」的矛盾；README 补获取安装、mini 快速上手、默认 PASS 证明范围、第三方内容许可边界；SKILL 质检段加状态说明。
- **第二轮复审续修**：落点检查由「含依字」改为必须匹配「依《…》」（防「依旧」绕过）；新增争点首句结论 WARN 与案例/反面案例编号连续性 FAIL；发布自检补 DOCX 私有工具名与 w:t 拼接文本扫描、本地名单忽略大小写；sample 进一步匿名化（本案法院/案号/日期/支行占位、可识别住址信息清除）；README 删「全流程不联网」绝对表述。

## v1.1.0 — 2026-12-19（公开发布版）

- **公共可移植**：`qc_check.py` 的争点卡检查改为可选扩展（环境变量 `TIANTONG_CARD_GATE` / `TIANTONG_CARD_RECEIPT_CHECK` 或同目录脚本）；未安装扩展时常规 QC 正常通过。默认模式不再要求 `--card-evidence`；上游争点卡流水线可加 `--strict-cards` 开启严格模式（含案号而未带证据即 FAIL）。
- **示例脱敏**：示例案当事人化名（林某、林某甲、林某乙、某银行某支行），案号化名；目录更名为 `examples/sample`。
- **文档去本机化**：移除对私有 skill 名、macOS 专用路径、本机桌面自动化工具的依赖描述；WPS 校准说明改为「以自己环境渲染为准」。
- **新增**：README（安装/快速上手/依赖/结构/许可）、LICENSE（CC BY-SA 4.0）、`.gitignore`、`scripts/publish_check.sh`（发布前敏感项自检）。
- **测试**：新增默认 QC 行为用例；依赖外部 gate 的用例在缺扩展时自动跳过。
- **作者与致谢**：新增 `AUTHORS.md`；`LICENSE` 补作者信息、对天同律师事务所李攀燊的特别致谢与权利边界声明；README / SKILL / 00-style-rules 同步来源标注。

## v1.0.5 — 2026-12-19

- 修复整页截图截断：`deviceScaleFactor=2` 必须在导航到文书详情页前设置；先加载后改 DSF 会使 `scrollHeight` 报缩小值而画面按旧排版绘制，截图止于中段（818 实测 6692 vs 实际 7940 CSS）。
- 截图前等 `scrollHeight` / 文本长度稳定并滚到底再回顶复测；`scrollHeight×2 > 16000px` 分段截图纵向拼接；切片页数改为 `ceil(H/(sliceH×1.05))`。
- 新增强制完成标志：末页必须实见审判人员、日期、落款与红色版权栏；无红栏＝截断须重截。同一管线发现一份截断，逐份复核同批全部 PDF。
- 07-case-pdf-archive、04-qc-checklist、SKILL.md 铁律 11 同步。

## v1.0.4 — 2026-12-17

- 修正原文归档成品标准：默认交付「裁判文书网网页整页截图切成的 A4 纯图片 PDF」（1280 视口×2 倍图、空白行处切页、无文字层、保留红头），不是浏览器打印另存文本版，也不是自排重写。
- 明确检索必须用「高级检索→案号」（`s7=`）；首页关键词（`s21=`）会误命中提及案号的其他裁定。
- 07-case-pdf-archive、04-qc-checklist、SKILL.md 第 11 条铁律同步修正。

## v1.0.3 — 2026-12-17

- 新增 `references/07-case-pdf-archive.md`：定稿后原文下载、核对与归档规则。
- 铁律新增第 11 条：报告定稿后必须主动提出下载各案原文核对；最终案例清单确认后统一下载、核对、统一命名（避免边改边下）。
- 固化命名：`案例X（（案号））.pdf`、`反面案例X（（案号））.pdf`；重复扫描版加 `（A4版）`；未采用旧案保留原名。
- 固化裁判文书网方法：必须用「高级检索→案号」字段（页面 URL 带 `s7=`），首页关键词搜索（`s21=`）会返回仅提及案号的再审/执行裁定，不得替代原判决。

## v1.0.2 — 2026-12-16

- 固化提示报告定稿格式规则：普通案例卡 8.5pt/13pt 固定行距、上下边距 1pt；首列 1300 / 正文列 8104 twips；行距必须 ≥ 字号 1.35 倍，禁止顶格排版。
- 反面案例由四列表改为与类案一致的七要素两列案例卡（「反面案例一」另编号，备注写「区分点：1. … 2. …」）；引言固定在标题后、第一卡前。
- 表格禁止 `tblpPr/tblOverlap` 浮动定位；WPS 拖动/文字环绕残留绝对定位会造成标题后大空白，脚本自动清除、机检报错。
- 定型分页规则：整卡不跨页、标题行不得单独留页底、分页符前置于卡片；短卡可同页、短卡可放大填页，反面部分两页收尾。
- 其他备注只留实质区别/法律依归/风险，不写审级、到庭、缺席、简易程序、公告送达等程序记载；无实质内容可留空但保留行。
- 同步更新 references/02、03、04、06，templates/case-card、counter-case-table，以及 build_docx.py、postfix_cards.py、qc_check.py。

## v1.0.1 — 2026-12-15

- 新增 `references/06-search-scope.md`：检索范围、关键词、优先级（来自检索实战复盘）。
- 个案专属范围（如只收金融机构为一方、不含民间借贷）只写示例 README，不作为通用规则。

## v1.0.0 — 2026-12-15

- 首次建包：SKILL.md + 6 references + 4 templates + 5 scripts + 示例（14 案）。
- 固化规则：检索结论只能由类案概要生成；结论短、卡片长；少做加法。
- 固化 WPS 实测版式：页边距 900/1200 twips、表格 8.5pt/13pt、所有行（含末行）keepNext、cantSplit、tblHeader。
- 固化实务核验教训：无全文不入卡；法院认为不得为判项/事实段；裁判结果禁「同上」。
