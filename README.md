# CESH 家庭开发
main 来自公司主工程与独立巨鲸程序的脱敏源码快照。巨鲸位于 labs/whale_v03。仅在独立克隆中开发。首次安装使用 Windows x64、Python 3.12、Git 与 Node.js 24，运行 Setup-Home.cmd。Start-Home.cmd 仅打开控制中心。未同步生产配置、数据库、钱包名单、WCI 优先地址、研究归档或运行状态。涉及本地数据的模块需要另行从授权的离线备份恢复。禁止提交这些数据，禁止实盘或自动发送通知。
 
每天开发前在干净的 main 执行 git pull --ff-only origin main。首次使用 git switch -c dev/home，以后切换到已有个人分支并合并 main。仅提交检查过的源码到个人分支，推送前排除凭据和数据。合并回公司工程需要单独审核。不要覆盖公司 main。
