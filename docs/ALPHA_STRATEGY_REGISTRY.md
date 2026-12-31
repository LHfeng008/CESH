# 策略注册与配置
定义在 cesh/alpha/settings.json，分派在 signal_engine.STRATEGIES。以下是末批实际快照。API /api/v3/alpha 展示末次执行、下次计划、错误与开关，前端下批开关不改变本批配置。
|ID|模型|版本|开关|必要输入|周期|最少历史|参数|
|---|---|---|---|---|---|---|---|
|AH01|LAB Pattern Hunter|1.0.2-8f94cea87b|True|daily,15m,OI,funding,BTC|1Dutc,15m|90|{"low_rank": 0.35, "range7": 0.2, "vol_ratio": 1.2, "funding_cap": 0.0005, "oi_growth": 0.01}|
|AH02|RAVE Flash Hunter|1.0.2-3a34d9150f|True|1m,5m,15m,OI|1m,5m,15m|21|{"ratio": 2.0, "fast_ratio": 1.5, "max_gain": 0.12, "max_wick": 0.5, "min_turnover": 100000}|
|AH03|Capital Flow Hunter|1.0.2-8f93ad2d6a|True|15m,OI,funding|15m|21|{"flat": 0.005, "funding_cap": 0.0005, "min_growth": 0.02, "volume_ratio": 1.5}|
|AH04|Second Wave Hunter|1.0.2-e2dfb5d449|True|15m,OI,funding|15m|32|{"wave": 0.15, "breakout": 1.5, "min_box": 4, "max_box": 8, "box_range": 0.06, "volume_contraction": 0.8, "pullback_min": 0.025, "max_retrace": 0.618, "funding_cap": 0.0005, "wave_window": 16, "max_age": 20, "hold_bars": 1}|
|AH05|Historical Pattern Hunter|1.0.2-b1e9d768ee|True|15m,daily|15m,1Dutc|97|{"wave": 0.15, "control": 0.03, "max_retrace": 0.618, "window": 96}|

[OKX 资产类别](https://www.okx.com/docs-v5/en/) 中 1 是加密，3 是股票，4 是商品。前两批各含 288 个加密、261 个股票、9 个商品。现在机会中心及历史候选只纳入加密，原候选仅供审计，不再为已排除标的采集新行情。

AH01 最少历史按日，其余按 15 分钟。公共条件为至少 21 根连续 15m 且前 20 根平均成交额非零。AH02 还需至少 105 根连续 1m，AH05 至少 7 根日线。质量 BLOCKED 表示必要输入不足或异常，PARTIAL 表示仍有缺项。AH01 费率过热、AH02 冲高回落或风险、AH03 量仓不足、AH04 破位或超期、AH05 回撤过深分别拒绝或结束观察。各策略独立通过 evaluate 调用，状态与原因同事务存储。

在主工程运行 .venv/Scripts/python.exe -B -m cesh.alpha.versions AH04 查看版本，追加 --restore 版本号 恢复该策略历史参数。--parameters 接受参数 JSON，修改前后保存版本。不要绕开工具直接编辑。开关另存 switches，恢复参数不会回退公共阈值、算法或开关。
