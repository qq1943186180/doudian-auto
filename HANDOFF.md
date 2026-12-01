# 抖店本地上传

🔴 **出图强制约定（用户 2026-11-14 重申，11-14 又纠正通道）**：所有商品图**一律用网页版 GPT/ChatGPT 生图，在「生图项目」`C:/Users/19431/tb-auto` 里做**，通道是 **ego-browser 直接**（`browser_command` → `ego_backend.command_ego`，在 ego 里打开 chatgpt.com）；**2026-11-04 起 Kimi WebBridge 回退已整体删除，10086 不用了**；零 API 成本；**禁止在本项目里调内置 ImageGen**。出好的图再拷回本项目素材目录。详见用户级 `MEMORY.md`。

## 当前现场

- 更新：2026-12-01；Agent：codex-official-push-20261201；T-20261201-002 `in_progress`：按新增授权核验 A 并尝试 B 官方创建至仓库，缺真实必填证照立即停止；关联 194-229 评论。
- 分支：`codex/miaoshou-reliability-20261029`；代码提交 `2251d15`。
- 最近任务：T-20261201-001 / [194-229](https://linear.app/1943186180/issue/194-229)，状态 `done`（排查与修复完成，商品后续另议）。
- 本轮只读核查与代码测试；没有重发复制、修改过滤配置、补属性、提审或上架。
- 原两会话 `dd-push-964078170475-r3` / `dd-push-1003812380861-r2` 各 4 个任务标签已关闭；本机任务与证据保留。

## 给人的说明

- `964078170475` 猫窝垫：妙手 16:59 历史为「跳过复制」，因云违规低价 SKU 过滤，商品 ID 为 `--`；verify 已读回 `skipped / blocked`。
- `1003812380861` 狗狗衣服：已创建目标 `3857125857361527236`，官方草稿箱「待提交」；缺真实「生产企业名称」，不是已提审或已上架。
- 两单原搬家页均已显示「已提交1个商品搬家」，无可见二次弹窗。
- verify 修复：不再漏掉无 ID 行；处理中/未发现记录只读轮询后仍 unknown；明确跳过/失败 blocked；总数为 1 且全文一致时才折叠重复 DOM。
- 抓取 `success_count=1` 只证明抓取成功，不证明复制成功。保留本轮接力前的 0/0 抓取竞态修复与回归。
- 完整结论、真实页面边界与证据指针：[本轮报告](docs/dropship-verify-20261201.md)。

## 验证

- `.venv/Scripts/python.exe -m pytest -q`：944 passed（200.60s）。
- 相关 `tests/test_dropship.py`：83 passed；`tests/verify_adapter_js.py`：45/45 JS 实跑；`npm test`：127 passed。
- 实页：猫窝垫 verify=skipped/blocked；狗狗衣服 reader=copied、product-status=草稿箱待提交。
- 运行时任务/素材/凭据均不入 Git；gitignored `work/` 与 `~/.doudian-auto/dropship/` 保留现场。

## 决策与后续

- unknown 仅可只读核查；不重复 apply，不换任务绕过，不手改状态解锁。
- 猫窝垫保持跳过；不自动取消平台过滤或点「编辑后重试」。
- 狗狗衣服后续需核实真实生产企业名称，供应商店名不能当生产企业名称；本轮不填值、不发布。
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
