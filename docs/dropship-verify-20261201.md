# 两单复制结果与 verify 修复（T-20261201-001 / 194-229）

执行：codex-dropship-verify-20261201；2026-12-01，店铺「销霁百货」。

## 实页结论

| 来源 ID | 复制历史 | 抖店结果 |
| --- | --- | --- |
| 964078170475 | 16:59「跳过复制」，商品 ID 为 `--`；妙手提示命中「跳过云违规低价SKU引流商品」过滤 | 商品管理/草稿箱查询来源 ID 与「猫窝」均无行；未发现目标商品 |
| 1003812380861 | 17:00「已成功复制」，目标 `3857125857361527236`；说明「生产企业名称」未填写，自动放至草稿箱 | 商品管理未命中；草稿箱唯一命中「待提交」，创建时间 17:02:05 |

两单原有 `/move/move` 页面均显示「已提交1个商品搬家」，无可见二次确认弹窗。不是尚未点最终提交；也不能将抓取计数 `success_count=1` 当作复制成功。

只执行了读页、查询、导航和受支持的 verify；没有重发 apply、点击重试、改搬家配置、补属性或提审。猫窝垫通过 verify 从 unknown 记为 blocked（copy_outcome=skipped）；狗狗衣服通过 verify 记为 copied，并生成缺属性清单。copied 只证明已创建，不表示已提审或上架。

## 根因与修复

- 原 reader 在匹配来源 ID 后先过滤掉无目标 ID 行，因此跳过/处理中行一律变成 `new_history_rowcount=0`。
- 后台复制异步，原 verify 查询一次便要求目标 ID 已出现；狗狗衣服稍后用原选择器即可读出目标，未发现来源筛选器失效证据。
- 实页虚拟列表会同时保留同一行的多个 DOM 副本。只在页面总数为 1 且匹配副本全文一致时折叠；不同内容或总数为 2 仍停止。
- reader 现在返回 copied / skipped / failed / pending / not_observed；复制状态只从实测第 5 列读取，避免标题或草稿失败说明误导。真实目标 ID 优先，草稿仍识别为已创建。
- verify 对 pending / not_observed 最多只读轮询 6 次（间隔 2 秒），未确认仍保持 unknown，明确跳过/失败才 blocked；基线、来源唯一性与禁止重提保护保留。
- 保留并一并提交接力前已存在的抓取 0/0 竞态修复与两项回归。

## 证据与后续

本机 gitignored：`work/investigate_dropship_readonly.json`、`work/check_cat_official.json`、`work/search_cat_official.json`、`work/dog-history-fixed.json`；任务目录在 `~/.doudian-auto/dropship/`。页面输入中的凭据不作为交付证据，不提交本机任务/浏览器记录。

狗狗衣服需要真实生产企业名称后才能继续草稿提审，供应商店名不能直接当生产企业名称。猫窝垫保留跳过结果，不自动取消过滤或重做。`read_history_baseline` 对无 ID 行仍保守记 pending，不解除既有复制门禁。

## 验证

- `.venv/Scripts/python.exe -m pytest -q`：944 passed（200.60s）。
- `.venv/Scripts/python.exe -m pytest -q tests/test_dropship.py`：83 passed。
- `.venv/Scripts/python.exe tests/verify_adapter_js.py`：45/45 段实际 JS 通过，含跳过/失败/处理中、空历史、草稿已有 ID、单记录 DOM 副本与真实多记录歧义。
- `npm test`：127 passed。
- 实页：猫窝垫修复后 verify 返回 skipped / blocked；狗狗衣服修复后 reader 返回 copied / 3857125857361527236，官方 product-status 返回草稿箱待提交。
