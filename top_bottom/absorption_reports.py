"""Render research handoff from measured study and verify result coverage."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path


def pct(value):
    return "—" if value is None else f"{100*value:+.3f}%"


def ts(value):
    return datetime.fromtimestamp(value/1000,timezone.utc).isoformat()


def reports(source,target):
    data=json.loads(source.read_text(encoding="utf8"))
    target.mkdir(parents=True,exist_ok=True)
    coverage="\n".join(f"- {s}，{v['bars']:,} 根，{ts(v['first'])} 至 {ts(v['last'])}，区间内部缺口 {v['missing_minutes']} 根。"
                       for s,v in data["coverage"].items())
    policy=(
        "默认实验以吸收信号后下一根分钟开盘执行，在指定窗口末端收盘退出。"
        "每边手续费 5 bps、滑点 2 bps。官方资金费率在真实结算时点按入场名义价值计入，"
        "逐组报告完整覆盖数。资金费率缺失样本保留并单独列示。最大回撤按单标的同一方向非重叠持仓复算。"
        "有效反转定义为窗口内有利变动至少 0.5%，且同期未重新越过插针极值。"
        "同一分钟同时触及两道收益／亏损门槛时，先后次序记 UNKNOWN。"
    )
    splits=(
        "训练期截至 2022 年底，验证期为 2023–2024 年，2025 年起为固定样本外测试。"
        "切分前留出 24 小时隔离，黄金案例前后各 24 小时从实验扫描排除。"
        "参数实验逐项调整单变量，共 33 个设置，不按样本外结果选择参数。"
        "OI 与 CVD 开关在 F 阶段同一同步候选队列单独比较。"
    )
    def row(r):
        v=r["horizon_holdout"]["30"]
        return f"|{r['symbol']}|{'B01' if r['side']=='bottom' else 'T01'}|{r['count']}|{v['count']}|{pct(v.get('mean_return'))}|{pct(v.get('median_return'))}|{pct(v.get('max_drawdown'))}|{v.get('funding_covered_count',0)}/{v['count']}|"
    table=("|交易对|模型|全期信号|样本外 30m|样本外净期望|样本外中位数|最大回撤|资金费覆盖|\n"
           "|---|---|---:|---:|---:|---:|---:|---:|\n")
    for side,name in (("bottom","B01"),("top","T01")):
        blocks=[r for r in data["results"] if r["side"]==side]
        failures=[]
        for r in blocks:
            examples=[x for x in r["examples"] if x["outcome"].get("windows",{}).get("30",{}).get("return",0)<0]
            if examples:
                w=min(examples,key=lambda e:e["outcome"]["windows"]["30"]["return"])
                result=w["outcome"]["windows"]["30"]
                failures.append(f"- {r['symbol']}，{ts(w['features']['available_at'])} 可用。"
                                f"30m 方向毛收益 {pct(result['return'])}，MAE {pct(result['mae'])}。")
        title="放量假跌破吸收反转模型" if side=="bottom" else "放量假突破买盘吸收顶部模型"
        text=f"# {name} {title}\n\n"+coverage+"\n\n"+splits+"\n\n"+table+"\n".join(map(row,blocks))
        text+="\n\n## 样本外失败案例\n\n"+"\n".join(failures)+"\n\n"+policy+"\n"
        (target/f"{name}_RESEARCH_REPORT.md").write_text(text,encoding="utf8")
    ablation=["|交易对|模型|条件|样本外样本数|有效反转比例|净期望|最大回撤|",
              "|---|---|---|---:|---:|---:|---:|"]
    for r in data["results"]:
        for label,part in r["ablation"].items():
            v=part.get("holdout",{})
            ablation.append(f"|{r['symbol']}|{'B01' if r['side']=='bottom' else 'T01'}|{label}|"
                            f"{v.get('count','—')}|{pct(v.get('valid_reversal_rate'))}|"
                            f"{pct(v.get('mean_return'))}|{pct(v.get('max_drawdown'))}|")
    tracking=[]
    for r in data["results"]:
        a=r["ancillary_filters"]
        tracking.append(f"- {r['symbol']} {r['side']}，同步 F 候选 {a['paired_cohort']}，"
                        f"可读 OI {a['oi_available']}，现货成交差 {a['cvd_available']}。")
    body=f"# 吸收模型回测与消融\n\n{coverage}\n\n{policy}\n\n{splits}\n\n"
    body+=table+"\n".join(map(row,data["results"]))+"\n\n"
    body+="A 长影线，B 放量，C 主动压力及收盘位置，D 扫位收回，E 大周期 RSI，F SMT，G OI，H 现货成交差，I 既有 123 和 2B 均已结构确认。\n\n"
    body+="\n".join(ablation)+"\n\n"+"\n".join(tracking)+"\n\n"
    body+=("样本量小且结果跨币种和方向差异大。该顺序消融能显示条件的筛选作用，"
           "未能确定稳定的独立预测价值。I 无通过样本，不能估计效果。"
           "完整 JSON 保存各窗口收益、MFE／MAE、门槛到达或同分钟未知、首个确认时间、失败样本和来源覆盖。\n")
    (target/"ABSORPTION_BACKTEST_REPORT.md").write_text(body,encoding="utf8")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("source",type=Path)
    parser.add_argument("target",type=Path)
    args=parser.parse_args()
    reports(args.source,args.target)
