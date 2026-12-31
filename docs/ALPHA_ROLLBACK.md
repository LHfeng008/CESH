# 回滚操作
在 D:/ai/Crypto_Early_Signal_Hunter 当前分支操作。优先在妖币猎手关闭具体策略，下批生效。单独参数回退见 ALPHA_STRATEGY_REGISTRY。需要停止新增研究时，在 control_center 中运行 .venv/Scripts/python.exe -B alpha_start.py stop，等待当前批完成并确认锁释放。恢复用相同命令把 stop 改为 resume。停止研究不需要停止其他行情或观察任务。

完整回滚前用 git status 核查本地变更。保留 control_center/state/alpha，使用 SQLite 在线 backup 另存研究库，核验 integrity_check 和核心表行数。确认后在主工程执行 git revert 7ea342e 5d43e37，冲突时先中止并核查，避免覆盖其他修改。进入 control_center 运行 npm.cmd run build，再运行 .venv/Scripts/python.exe -B operator_local.py restart cc。检查 8765 健康、其他服务、观察 PID 和原菜单。文档可留作审计证据。重新应用用 git cherry-pick 5d43e37 7ea342e，重建前端并重载控制中心，按需 resume。未演练生产回滚，历史数据库无需降级。
