# 抖店本地上传

🔴 **出图强制约定（2026-12-12 切换 Banana 3）**：抖店新品及单品改版出图**一律使用 Vertex AI Nano Banana 3（`gemini-nano-banana-3`，`TB_AUTO_IMAGE_CHANNEL=vertex`，`visual_review` provenance 为 `vertex-nano-banana-3`）**，通过 `tb-auto` 分发包或 `scripts/banana3_image_gen.py` 生成；`web-gpt-ego`（ChatGPT 网页）仅作历史记录/兜底保留，**禁止调内置 ImageGen / Kimi WebBridge**。出图成本归入 GCP `$300` 赠金（硬上限 `$280/月`）。详见用户级 `MEMORY.md`。

## 当前现场

- 2026-12-14 12:27 · Antigravity · T-20261214-002 / [194-229](https://linear.app/1943186180/issue/194-229) · done（Vertex AI ADC 恢复同步至 E5 + `687738408517` 重绘发布核验；按用户指令保留 `949404027846`/`831894251402`/`792423997246` 暂不处理）。
  - Vertex AI ADC：已将本机新授权的 `application_default_credentials.json` 安全同步至 E5 锁定仅 `Administrator`/`SYSTEM` 权限，`banana3_image_gen.py --health` 返回 `Vertex AI 就绪`。
  - `687738408517` → `3859313314454700216`：通过 E5 `gemini-nano-banana-3` 参照 `main_1.jpg` 生成单件蓝色毛绒生日帽 `main_5_single.jpg`（`sha256=19875b29...`，视觉复核单件/无围兜杂字），确认 `已下架` + `warehouse_selected=true` 后依法 `abandon` 旧单 `e061d03fba03`，以 `main_1..4 + main_5_single` 与去「套装」标题（`宠物生日帽围兜猫咪狗狗派对饰品多款可选四季通用`）上传重提（新任务 `3859313314454700216-d213a696bd28` 停在 `uploaded`）。因 `main_1..4` 仍含帽+围兜同框图且标题含「围兜」而最低价 SKU 为单顶帽子（`¥17.88` vs 7 件套 `¥33.88`），仍触发抖店 `platform_validation`【低价SKU作弊】拦截；按「零改商业 SKU/价格」及暂存规则留置 `bundle_review_required`。
  - E5 终盘（`status`）：`warehouse_verified=10 / blocked=4 / manual_attributes_required=2 / bundle_review_required=2 / settings_verified=1`、`unknown_items=[]`、`circuit_breaker.tripped=false`、`daily_quotas=1/10`、`eligible_pack_count=2`（`971222653494`、`998215124271`）。
- 2026-12-14 11:16 · Antigravity · T-20261214-001 / [194-229](https://linear.app/1943186180/issue/194-229) · done（修复二维 `rowspan` 表格读回 `dropship_sku_duplicate` 并部署 E5 + 解卡 `966662516070` + 4 件历史读回）。
  - 代码修复 `3ba1cb1`（[dropship_pages.py](src/doudian_auto/dropship_pages.py)、[verify_adapter_js.py](tests/verify_adapter_js.py)、[test_dropship.py](tests/test_dropship.py)）：`read_sku_prices` 识别抖店虚拟表格内 `tr.ecom-g-table-row-extra td.attr-column-field_spec_*` 纵向坐标浮层并按 `>` 拼接多维规格名（保留歧义/缺失/越界安全门，Zero 反斜杠）。本机 `52/52` JS + `111 passed` + `128/128` npm 通过；E5 部署后 `111 passed` + `52/52` JS 通过。
  - 解卡 `966662516070` → `3859385190732398867`：新版完整读回全部 20 个二维 SKU（`民族风大红色围巾>S-...` 等）、公式 `.88` + 反推运费 `4.00/+4.80` `copy_confirmed`，完成只入仓图文发布 `3859385190732398867-b758328076fa` → `saved`（列表 `已下架`），记为今日第 1 件 `warehouse_verified`（`unknown_items=[]`）。
  - 其余 4 件历史二维商品只读 `dropship verify` 全部无 `dropship_sku_duplicate` 异常，完整读回各自真实 SKU 数与价格区间：`1047406269029`（20 SKU `¥26.36`）、`1081145717857`（30 SKU `¥16.88–¥24.88`）、`720521321170`（4 SKU `¥27.88–¥29.88`）、`1082206541802`（9 SKU `¥49.92–¥89.92`），均 `已下架`/`warehouse_selected=true`，但因历史铺货期仅采集了单色 `expected_skus`（5/2/2/3 行），现如实停在 `verification_pending`（`SKU 数量不一致`）并保持未放行。
  - 只读复核 `949404027846`（`3859379890826641923`，14 SKU）：`copy_confirmed`、`warehouse_selected=true`，抖店列表状态为 `审核驳回`（`2026/12/13 20:36:59`），昨晚挂机守门正确拦下未推入仓。
  - Vertex AI ADC（本机与 E5）仍待用户在浏览器交互完成一次 `gcloud auth application-default login` 后再同步 E5 重跑 `687738408517` 单件 `main_5.jpg`。
- 2026-12-13 21:17 · Antigravity · T-20261213-169 / [194-229](https://linear.app/1943186180/issue/194-229) · done（E5 实机清理与历史读回补全；全程严格保持只入仓、零修改商业 SKU/价格/类目）。当前 E5 `stage_counts`: `warehouse_verified=9 / blocked=4 / manual_attributes_required=2 / bundle_review_required=2`，`circuit_breaker.tripped=false`，零商品 `售卖中`：
  - `1036688115198` → `3859069605016371293`（藤编猫窝）：先诊断 12-12 `before.json` 唯一差异为平台新增横幅 `主图视频 一键生成`（`live_title == before_title`，`warehouse_selected=true`），依法 `abandon` 旧 `editing` 任务 `3859069605016371293-7a2e512562e4`，重跑全量发布新任务 `3859069605016371293-bc69ae8d742a` 得 `stage='saved'` / `verified=true`，列表 `审核中`，消除伪入仓 `media_not_saved` 缺口。
  - `1086856321158` → `3859119398828769809`（宠物围脖）：按 `5ca797e` 新公式只读 `dropship verify` 通过（7 SKU，`19.68/21.68/22.68`，反推来源运费 `4.00` + 加价 `4.80` 到北京市，`已下架`），完成 `3859119398828769809-c2c24398b48d` 图文发布 `saved`（列表 `已下架`），晋级 `warehouse_verified`。
  - `792423997246` → `3859332847924019674`（草稿箱圣诞围巾帽子）：确认 `draft_loaded=false`、`warehouse_selected=true`、4 SKU 一致后用 `publish_attributes` 填入 `尺寸=围巾1cm宽20cm长，帽子带球3.5cm*5cm高`（`attributes-3859332847924019674-c731dd800938`），提审被抖店前置校验 `validation_failed` 拦截（原 1688 主图/详情图驳回风险；页面亦提示类目改选建议），未改类目未重发，落盘 `blocked`。
  - `687738408517` → `3859313314454700216`（生日帽套装）：只读 `dropship verify` 已通过 `copy_confirmed`（9 SKU `17.88/21.88/33.88`，反推来源运费 `5.00` + 加价 `6.00`，`已下架`）；因主机与 E5 Vertex ADC 均失效无法生成单件替代 `main_5.jpg`，暂保 `3859313314454700216-e061d03fba03` 置 `bundle_review_required`。
  - `831894251402` → `3859342060628869242`（公主派对帽围兜）：确认 `已下架` 与 `warehouse_selected=true` 后 `abandon` 旧 `uploaded` 任务 `3859342060628869242-a159e263d0ad`，以去「套装」标题（28 字）上传新图文仍被抖店 `platform_validation` 拦截（主图帽+围兜同框 vs 最低价单件 SKU 价差；`dropship verify` 亦因历史 1688 仅采 1 行 vs 抖店 42 SKU 停 `verification_pending`），零商业改动，转 `bundle_review_required`（新任务 `3859342060628869242-5ffef0220f3f` 留 `uploaded`）。
  - 6 件历史 `warehouse_verified` 只读读回：`841210519386`（`3859355639159587261`，8 SKU，运费 `2.00/+2.40`）与 `914604357825`（`3859362622726078917`，16 SKU，运费 `4.00/+4.80`）均 `copy_confirmed`、`已下架`，`warehouse_audit_gaps` 由 7 件降至 4 件；其余 4 件二维多色规格商品（`1047406269029`、`1081145717857`、`720521321170`、`1082206541802`）实测暴露 `read_sku_prices` 对抖店跨行 `rowspan` 表格会漏读首列颜色并触发 `SKU 名称重复`（`dropship_sku_duplicate`，未改代码、未发现低价错价）。
- 2026-12-13 · Antigravity · T-20261213-168 / [194-229](https://linear.app/1943186180/issue/194-229) · done（独立复审与 P0/P1 修复部署）。完成 `3b0a403..b866ae9` 独立审查并修复提交 `5ca797e`（已推送并在 E5 快进部署）：① 定价与反推运费加硬上限（`MAX_REASONABLE_SOURCE_FREIGHT = 15.00`）、同键 SKU 防串价、非 `0.05` 倍数运费/单 SKU/包邮截尾容差、禁停用尾数放宽及设置页 `pricing_mode` 前置校验；② 1688 逐色采集跳过 `disabled` 轴、展开折叠并轮询稳定 DOM；抖店虚拟表限域 `#goodsEditScrollContainer-价格库存` 160 轮/220ms 底部复稳；③ 挂机状态机保留 `审核中/待审核` 重试、修复二阶段草稿重载 `manual-attributes.json`、`unknown` 超时转 `unknown_stale_review` 防队头饥饿、图文提交后核列表终态、`warehouse_audit_gaps` 与 `pending_fixes` 暴露旧版缺口（查出 E5 `3859069605016371293` 图文停 `editing` 假入仓、另 6 件旧 `warehouse_verified` 缺 `target-readback.json`、`687738408517`/`831894251402` 主图仍与单件低价 SKU 冲突且存在 `uploaded` 占锁）。
- 验证：本机全量 `pytest 971 passed`（207.96s）、`verify_adapter_js.py` 49/49、`npm test` 128/128；E5 `test_autopilot.py + test_dropship.py` 110 passed（17.41s）、JS 49/49，`status` 与 `--dry-run` 返回 0 且 `state.json` SHA256 不变（仅只读，未改商品/未清队列）；E5 `920201481607 → 3859369941258076493` 在 20:07 已入仓闭环；对草稿 `3859332847924019674` 只读探测遇 `WaitingHuman`（未绕过，保留原状）。
- 2026-12-13 · Codex · T-20261213-167 / [194-229](https://linear.app/1943186180/issue/194-229) · done（代码与部署）。E5 销霁百货沿用只入仓，禁止自动转售。代码 `03b2020`、`7d4420a`、`058232a` 已推送并在 E5 原分支快进。
- 先查复制历史再按 ID 读官方价格和下架选择，提交前与重开后核验下架，草稿或未保存不记成功。1688 双轴逐色采、官方虚拟表滚动采。实页只读 `831894251402` 原只采到均码 1 行，现源站与抖店各 42 行。其余官方样本 4、7、9、16 行。
- 妙手手动 .88，非包邮按北京运费 120% 加到计算后售价。旧任务须只读复核全部原字段，缺失历史模式单列。7 行与 16 行实价在隔离副本按价格回放均可还原统一加价 4.80 元。4 元为反推来源运费，无独立报价。
- `scripts/e5_doudian_autopilot.py status` 的 `pending_fixes` 给出两个去套装标题、按 SKU 分组的尺寸与一项价格复核。未重放旧任务、未修改旧价或提交旧商品。图片仍有套装宣传时单独挂起。只在唯一缺尺寸、来源和官方全量规格一致、明确下架的匹配草稿走属性核验流程。
- 验证：本机 pytest 965 项通过，随后标题截词修正重跑挂机 18 项通过，DOM 128 项、JS 适配 47 项通过。E5 部署后 113 项通过，正式参数 dry-run 返回 0 且 state.json 哈希不变。未触发线上写入验收。19:59 原 `920201481607` 状态 unknown，按原任务只读查历史，不重铺。

- 2026-12-03 17:54 · Codex · **T-20261203-002**（`done`）。销霁百货两件新品各提交一次，审核通过后由「已下架」上架，关闭操作页后在新列表按 ID 独立读回「售卖中」。[194-229 核验评论](https://linear.app/1943186180/issue/194-229#comment-ae58fc94-8fbe-450a-8335-56b7bfcae604)
- 蜜罐猫窝（1688 `1081112463803`），抖店 `3857503108146004160`。3 SKU，单独垫子 ¥20.90、小号 ¥37.90、特大号 ¥43.90，总库存 297950。提交时出现低价 SKU 提示，原三规格随后通过审核。
- 宠物生日口水巾与帽子套装（1688 `826819468876`），抖店 `3857504138887823485`。粉、天蓝、黄、红、紫、绿共 6 SKU，均 ¥14.90，总库存 5922100。
- 独立编辑页逐行核对两件商品的规格、售价及库存，各 5 张主图和 6 张标准详情图的 CDN 标识均按槽位匹配分发包文件 MD5。本机证据在 `work/ego-pet-20261203-r1/`。本轮 p1–p7 全部关闭，Ego 保留 1 个未接管标签。

- 2026-12-03 15:56 · Antigravity · **T-20261203-001**（`done`）：完成第 5 批（全店扫尾）7 件裸图重点品首图重绘（`tb-auto` 网页 GPT）与目检，经抖店官方编辑页上传 **`4/7` 立即过审生效 `售卖中`**（`3848317016867995934` 旋转吸盘抹布架、`3848308435624001949` 二合一纱窗刷、`3848316916011762046` 磁吸折叠扫把簸箕、`3850072322857894188` 行李箱万向轮防尘套，`main1_changed=true`）；另 `3/7`（`3848315195902525900` 搓背刷、`3848319372858884337` 毛衣晾晒网、`3848315275342643596` 白色三杆毛巾架）因抖店近期规则更新新增必填属性/类目调整拦截而保持原图在售未硬改（成图已留存本地 `work/materials-20261203/hero-main1-wave5/`）。截至本批，全店累计已成功上传替换 **17 件** 重点品新首图（Waves 1–5 共出图 20 件）。
- 2026-12-02 18:47 · Antigravity · **T-20261202-004**（`done`）：完成第 4 批 5 件裸图重点品（`3848315786359865811` 马桶疏通器、`3848316074122674584` 吸盘姜蒜收纳篮、`3848319935382159544` 免打孔吹风机架、`3850072460296847576` 汽车扶手箱增高垫、`3848317919012454651` 轻奢波纹吸盘置物架）首图重绘、目检与抖店官方替换，**5/5 全部 `publish=accepted` 且抖店 `/ffa/g/list` 实读 `main1_changed=true`、`售卖中`**；同时复核第 3 批 `3848316155827716392`/`3848331817417572422`/`3848322649918930992` 已过审生效 `售卖中`（`3850072589246529727`/`3850071620530078120` 仍 `售卖中 新版本状态`）。证据：`work/materials-20261202/hero-main1-wave4/`。
- 2026-12-02 14:50 · Antigravity · **T-20261202-003**（`done`）：修通抖店官方发布按钮真点触发（`b.command("click")` + 2.5s 校验后等待），完成第 3 批 2 件裸图重绘（`3850071620530078120` 黄铜五帝钱钥匙扣、`3848322649918930992` 壁挂筷子收纳盒）及连同前批 3 件待传图（`3850072589246529727` 高跟鞋防滑贴、`3848316155827716392` 卡通熊脸小矮凳、`3848331817417572422` 镜柜挂篮）共 **5/5 首图替换并发布受理**，抖店 `/ffa/g/list` 实读均呈 `售卖中 新版本状态`。证据：`work/materials-20261202/hero-main1-wave3/`。
- 2026-12-02 13:18 · Antigravity · **T-20261202-002**（`done`）：罗盘 7 日复核 + 第 2 批 3 件零点击重点品首图重绘（`tb-auto` 网页 GPT）与抖店官方替换。
  - 上批 `3848317832962113825`（伸缩硅胶地刮）已过审生效 `售卖中`（`jpeg_m_cc72d9277650f86fcf29c3dc0b43bde9_sx_364522_www1024-1024`）；`3793434417251352651`（门禁卡）近 7 日成交人数 `2`、点击-成交率 `51.77%`。
  - 本批 3 张新首图均经 `read_file` 目检通过并无损压至 `1024×1024`（`< 420 KB` JPEG），仅替换主图第 1 张：`3848318346160374034`（浴室壁挂拖鞋架）`publish=accepted` 且抖店 `/ffa/g/list` 实读 `main1_changed=true`、`售卖中`；`3848316155827716392`（卡通熊脸小矮凳）与 `3848331817417572422`（镜柜挂篮）点「发布商品」后未发提交 POST 请求，保持 `售卖中` 原图未动。证据：`work/materials-20261202/hero-main1-wave2/`。
- 2026-12-02 · Codex · T-20261202-001 `done`。[194-229 上架核验评论](https://linear.app/1943186180/issue/194-229#comment-1bd1c80b-c736-44d1-9a36-9373b680930d)
- 销霁百货官方商品管理中，两件商品操作前均为「已下架」。分别确认上架一次，关闭操作页后独立打开列表，按 ID 读回「售卖中」，操作列均显示「下架」。规格来自独立打开的编辑页。
- 狗狗珊瑚绒四脚衣 `3857125857361527236`，¥42.28，总库存 1915，绿色小鸭绒四脚款，S、M、L、XL、2XL 共 5 个 SKU。
- 兔毛绒泡泡圆形猫窝垫 `3857136989908369555`，¥23.90–71.90，总库存 794259，绒布，4 色 × 4 种直径（40/50/60/80 cm），共 16 个 SKU。
- Ego space 1 已结束。操作页 p1、核验列表 p2、编辑页 p3 和 p4 均已关闭。

## 2026-12-01 入仓记录

- 更新：2026-12-01 18:28；Agent：codex-official-push-20261201；T-20261201-002 `done`：A 只读确认已下架，B 官方创建并独立确认已下架入仓；关联 194-229 评论。
- 分支：`codex/miaoshou-reliability-20261029`；代码提交 `2251d15`。
- 最近任务：T-20261201-002 / [194-229](https://linear.app/1943186180/issue/194-229)，状态 `done`；[官方实推报告](docs/official-push-20261201.md)。
- A `3857125857361527236`：官方全部商品列表「已下架」，¥42.28、库存1915；生产企业补填已持久化；本轮只读。
- B `3857136989908369555`：官方单次提交成功，独立编辑页+列表「已下架」；16 SKU / ¥23.90–71.90 / 总库存794259，5主图+6详情顺序与物料标识匹配。
- 本轮 Ego 23/24 两个独立 space、共4标签已关闭；无源码变更，无 pytest 重跑；证据 `work/official-push-20261201/` 不入 Git。

## 17:18 历史现场（最新商品状态见上方）

- `964078170475` 猫窝垫：妙手 16:59 历史为「跳过复制」，因云违规低价 SKU 过滤，商品 ID 为 `--`；verify 已读回 `skipped / blocked`。
- `1003812380861` 狗狗衣服：已创建目标 `3857125857361527236`，官方草稿箱「待提交」；缺真实「生产企业名称」，不是已提审或已上架。
- 两单原搬家页均已显示「已提交1个商品搬家」，无可见二次弹窗。
- verify 修复：不再漏掉无 ID 行；处理中/未发现记录只读轮询后仍 unknown；明确跳过/失败 blocked；总数为 1 且全文一致时才折叠重复 DOM。
- 抓取 `success_count=1` 只证明抓取成功，不证明复制成功。保留本轮接力前的 0/0 抓取竞态修复与回归。
- 完整结论、真实页面边界与证据指针：[本轮报告](docs/dropship-verify-20261201.md)。

## 上轮代码验证（本轮未重跑）

- `.venv/Scripts/python.exe -m pytest -q`：944 passed（200.60s）。
- 相关 `tests/test_dropship.py`：83 passed；`tests/verify_adapter_js.py`：45/45 JS 实跑；`npm test`：127 passed。
- 实页：猫窝垫 verify=skipped/blocked；狗狗衣服 reader=copied、product-status=草稿箱待提交。
- 运行时任务/素材/凭据均不入 Git；gitignored `work/` 与 `~/.doudian-auto/dropship/` 保留现场。

## 决策与后续

- unknown 仅可只读核查；不重复 apply，不换任务绕过，不手改状态解锁。
- 猫窝垫妙手原复制仍为跳过，不重试；新增官方商品与原妙手任务分别记账。
- A/B 于 12 月 1 日完成入仓核验，12 月 2 日完成上架，后台读回结果见「当前现场」。
- 不编造证照；B 官方检查未遇必填证照拦截，非必填货号4被格式校验拒绝后留空。
- `read_history_baseline` 对无 ID 行仍保守记 pending；本轮未放宽复制前门禁。
- 默认只改标题、方主图、标准详情，保留商业字段；提交超时先 verify，不重复发布。
- 详情采集用 `editor.wait_details()`；运行时 writer 就绪以当前 `execution_readiness` 为准，历史联调不能当全类目验收。

## 历史摘要

- 原 HANDOFF 超出 250 行，全文按字节保存在 [2026-12-01 归档](docs/handoff-history/2026-12-01-before-verify-handoff.md)，未丢弃历史或改写旧证据。
- 归档包含 T-20261128-001 与此前任务、数据与算法、Ego 通道验收、素材与批次证据；续办旧任务先读对应章节。
- 上轮 2026-11-28 快照（非本轮重新核验）：55 verified / 6 closed_unreachable；2 件属性检查、3 件首图替换及缺监管属性 7 品，详见归档开头。
- 旧快照不可当实时商品状态；商品上架、审核与消费者端生效分别核实。

## 交接事件

- 2026-12-01：codex-dropship-verify-20261201 完成 T-20261201-001，实页两单分诊、修复与测试；代码 `2251d15`，Linear `194-229`。
- 2026-12-01：codex-official-push-20261201 完成 T-20261201-002，A 独立核验已下架，B 官方单次创建至已下架并核验16 SKU及11图，Linear 194-229 已回写。
