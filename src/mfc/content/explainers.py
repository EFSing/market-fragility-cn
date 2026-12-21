from math import isfinite

from mfc.content.formatting import USD_UNIT_MULTIPLIERS, format_bn_usd_cn, format_usd_cn
from mfc.metrics.stats import CONTEXT, ELEVATED, NORMAL, STRESS, UNAVAILABLE, WATCH, Indicator
from mfc.models import SourceStatus
from mfc.sources.fred_catalog import CATALOG

WHAT_TO_WATCH = {
    "corporate-private-credit": "比较债券、贷款、私人信贷和银行股，看有多少市场同时反映融资变难。",
    "ai-capex-sensitivity": "比较重资产基建、数据中心和芯片，并看压力是否扩大到更多 AI 公司。",
    "HYG_IEI": "用 3–7 年美债作久期较接近的参照，比值下跌说明高收益债相对走弱。",
    "HYG_LQD": "比值下跌说明高收益债落后于投资级债，信用较弱的借款人更受压力。",
    "BIZD_SPY": "比值下跌说明向中型企业放贷的上市机构跑输大盘，可用来观察私人信贷压力。",
    "BKLN_IEI": "比值下跌说明杠杆贷款跑输中期美债，浮息借款人的融资压力值得关注。",
    "BANK_SPILLOVER": "同时观察商业银行和区域银行相对大盘的表现，读数是两者中较小的回撤幅度（负值）。",
    "AI_CAPEX_VS_HYPERSCALER": "比值下跌说明重资产基建公司落后于现金流充裕的大厂，可能反映对融资和回报的担忧。",
    "DC_REIT_SPY": "比值下跌说明两家数据中心地产信托整体跑输大盘，可观察扩建融资的敏感度。",
    "SMH_SPY_STRESS": "比较芯片股和大盘过去 20 日与 60 日的表现，比值下行说明上游相对走弱。",
    "AI_BREADTH_STRESS": "看过去 20 日跌幅至少一成的公司占比，再核对站上中长期均线的公司是否也在减少。",
    "fragility_chain": "把融资到市场波动的五个阶段串起来，看压力走到了哪一步。",
    "FSI": "把回购、银行间融资和成交尾端的压力放在一起比较。",
    "recent_changes": "回看一周前的状态，找到变化最大的指标和传导阶段。",
    "takeaway": "把背景、融资、传导和放大器证据放在一处综合判断。",
    "LPI": "把短端利率、发债、净流动性和波动率放在一起看。",
    "tail_returns": "按当时的流动性压力分组，回看标普随后收益和回撤。",
    "funding_resonance": "看融资价格、银行准备金和财政部账户是否同时承压。",
    "funding_price": "剔除月末等日历扰动，看隔夜融资是否持续比准备金利率贵。",
    "reserves_pressure": "看银行在美联储的资金余额是否偏低，而且还在下降。",
    "tga_pressure": "看财政部在美联储的账户是否偏高，而且还在吸收资金。",
    "reserves_gdp": "看银行准备金相对经济规模，在近三年处于什么位置。",
    "NYFED_REPO": "看机构通过纽约联储回购借走多少资金，以及近期使用频率。",
    "funding_locus": "分别比较有抵押和无抵押融资，找出压力主要来自哪里。",
    "secured_median": "把几种有抵押融资成本放在一起，看整体是否偏贵。",
    "repo_tail": "看融资成本最高的一批成交，比市场中位利率贵多少。",
    "active_backstops": "看常备回购、央行互换和外国官方工具有几项明显升温。",
    "net_liquidity": "用联储资产扣掉财政部存款和逆回购，看资金余量怎么变。",
    "RMP": "看联储持有的短期国库券本周增减，与之前周均节奏相比。",
    "HY_IG": "比较高收益债和投资级债的额外利息，看信用分化。",
    "BAMLC0A0CMEY": "看信用较好的美国企业按当前市场价格再融资，每年大致要承担多少利息。",
    "BAMLH0A0HYM2EY": "看高收益债整体的借款成本。即使信用利差平稳，基准利率升高也会推高新借款的利息。",
    "BAMLH0A3HYCEY": "看信用最弱一档企业的再融资成本。收益率越高，到期债务续借时的利息负担通常越重。",
    "CCC_BB": "比较最弱一档和较强高收益债的利差，看风险是否集中。",
    "CP_TBILL": "比较金融机构短期借钱和国库券收益，观察短期信用压力。",
    "TBILL_SOFR": "比较短期国库券和有抵押隔夜融资利率，观察资金价格偏差。",
    "basis_trade": "比较资管多头和杠杆基金空头是否同时处在历史高位。",
    "spy_top5": "看标普五百基金的前五大持仓占了多少，判断集中程度。",
    "spy_top10": "看标普五百基金的前十大持仓占了多少，判断集中程度。",
    "ai_breadth_50": "看 AI 篮子里多少成分站上中期均线，判断走势是否普遍。",
    "ai_breadth_200": "看 AI 篮子里多少成分站上长期均线，判断强势覆盖面。",
    "SPY_VOLUME": "把今天的成交量和前二十天比较，看股价下跌时是否放量。",
    "GLD": "看黄金基金近期收益，补充观察避险资产的价格变化。",
    "USO": "看原油基金近期收益，补充观察能源资产的价格变化。",
    "SPY_GEX": "估算标普期权持仓对冲是否容易放大标的价格波动。",
    "QQQ_GEX": "估算纳指期权持仓对冲是否容易放大标的价格波动。",
    "recovery": "只在能核实的信号里计数，看去杠杆现象有没有同时出现。",
    "DIX": "看标普成分股在暗池里的机构买入占比，越高说明大资金逢低承接越积极。",
    "SM_GEX": "看标普做市商日频伽马敞口，可在盘外与期权链估值相互印证。",
    "vix_inversion": "比较近月和三个月预期波动，判断市场是否更担心眼前。",
    "BTC_funding": "看比特币永续合约最近一期资金费率，观察哪一边更拥挤。",
    "ETH_funding": "看以太币永续合约最近一期资金费率，观察哪一边更拥挤。",
    "ndx_cover": "看纳指杠杆基金净持仓是否低到历史极端，或从低位回升。",
    "sector_correlation": "看各板块近两周是否比近一个月更容易同时涨跌。",
    "liquidity_calendar": "把近期发债结算、议息和缴税排在一起，找出事件密集的周。",
    "DGS2_VOL": "看两年期美债收益率最近一个月的实际波动是否偏大。",
    "DGS10_VOL": "看十年期美债收益率最近一个月的实际波动是否偏大。",
    "T10Y2Y": "看十年与两年美债利差是否跌破零轴倒挂，以及解倒挂后的宏观滞后风险。",
    "WLCFLPCL": "看银行向美联储贴现窗口借了多少钱，判断需求是否升温。",
    "RPONTSYD": "看机构通过常备回购获得了多少短期资金，判断工具使用强度。",
    "SWPT": "看央行间美元互换的余额是否明显增加，观察境外融资需求。",
    "H41RESPPALGTRFNWW": "看外国官方机构是否更多用美债向美联储换取短期美元。",
    "WLRRAFOIAL": "看外国官方机构存放在联储逆回购的资金，补充判断流向。",
    "NFCI": "看利率和市场风险综合指数是否高于通常水平。",
    "ANFCI": "扣除经济背景影响后，再看融资和信用条件是否偏紧。",
    "STLFSI4": "看多种市场压力合起来是否超过平常，判断异常是否广泛。",
}
for id in ("RSP", "IWM", "QQQ", "SMH", "SOXX"):
    WHAT_TO_WATCH[f"{id}_SPY"] = "把这只基金和标普基金相比，看近期谁更强以及差距是否少见。"
for id, spec in CATALOG.items():
    if id in WHAT_TO_WATCH:
        continue
    WHAT_TO_WATCH[id] = {
        "funding": ("看实际成交有多少，判断这一融资市场的价格有多少交易支持。"
                    if "VOL" in id else "看短期资金成交的价格，和美联储支付的准备金利率比较。"),
        "backstop": "看官方流动性支持工具的余额，判断应急资金需求有多强。",
        "fedbs": "看联储资产或负债的规模变化，理解资金在哪里增加或减少。",
        "credit": "看债券相对基准需要加多少利息，判断市场担心的信用风险。",
        "rates": "看利率或相关指标在近期怎么变，观察融资环境的压力。",
        "vol": "看期权价格反映的预期波动，判断市场对风险的关注程度。",
    }[spec.block]

STAGE_TERMS = ("背景", "回购承压", "准备金稀缺", "跨资产传导", "放大器触发")
STAGE_STATES = {"confirmed": "确认", "partial": "部分触发", "quiet": "平静", "unavailable": "不可用"}
SIGNAL_STATES = {"on": "触发", "off": "未触发", "unavailable": "不可用"}
STAGE_EXPLAINERS = (
    "看系统流动性和机构仓位，判断市场背景是否容易放大压力。",
    "看几种有抵押融资利差，判断回购市场压力是否同时出现。",
    "看银行间借钱价格和联储工具使用情况，判断准备金是否偏紧。",
    "看信用债、国债和美元的变化，判断资金压力有没有传到其他市场。",
    "看期权敞口、波动率、板块和成交量，判断价格波动是否容易被放大。",
)


_UNTRIGGERED_RECOVERY_IDS = frozenset({
    "vix_inversion", "BTC_funding", "ETH_funding", "ndx_cover", "sector_correlation",
})


def state_label(metric: Indicator) -> str:
    if metric.source_status in {SourceStatus.CACHED, SourceStatus.STALE}:
        return metric.source_status.label_zh
    if "label_zh" in metric.details and "evaluable_count" in metric.details:
        return metric.details["label_zh"]
    if metric.state == CONTEXT:
        if metric.id in _UNTRIGGERED_RECOVERY_IDS or (
            metric.id == "recovery" and not metric.details.get("confirmed")
        ):
            return "未触发"
        if metric.id in {"spy_top5", "spy_top10"} and metric.details.get("insufficient_60_days"):
            return "样本累积中"
    return metric.state.label_zh


def format_value(value, unit=""):
    if value is None or isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        return "—"
    if value == 0:
        value = 0
    if unit in USD_UNIT_MULTIPLIERS:
        return format_usd_cn(float(value) * USD_UNIT_MULTIPLIERS[unit])
    if unit in {"%", "% / 8 小时结算期"}:
        number = f"{value:,.3f}".rstrip("0").rstrip(".") + "%"
    elif unit in {"腿", "张", "项"}:
        number = f"{value:,.0f} {unit}"
    else:
        number = f"{value:,.3f}".rstrip("0").rstrip(".") if not float(value).is_integer() else f"{value:,.0f}"
        number += f" {unit}" if unit else ""
    return number


def _current(metric):
    value = format_value(metric.value, metric.unit)
    if metric.source_status == SourceStatus.STALE:
        date_ = metric.observation_date.isoformat() if metric.observation_date else "最后对应周"
        return f"观测停在 {date_}，鲜度不足，暂不作当前判断。"
    if metric.id == "DIX" and metric.value is not None:
        mean = metric.details["ma_5"]
        average = f"，五日均值 {mean:.1f}%" if mean is not None else ""
        rank = f"，历史第 {metric.percentile:.1f} 分位" if metric.percentile is not None else ""
        label = "缓存读数" if metric.source_status == SourceStatus.CACHED else "最新读数"
        return f"{label} {metric.value:.1f}%{average}{rank}，属于{metric.details['regime_zh']}。"
    if metric.id == "SM_GEX" and metric.value is not None:
        label = "缓存读数" if metric.source_status == SourceStatus.CACHED else "最新读数"
        effect = "负敞口容易放大波动" if metric.value < 0 else "正敞口有助缓冲波动" if metric.value > 0 else "敞口接近中性"
        return f"{label} {format_bn_usd_cn(metric.value, signed=True)}，{effect}。"
    if metric.source_status == SourceStatus.CACHED:
        return f"缓存读数为 {value}，以卡片所示观测日为准。"
    if metric.state == UNAVAILABLE or metric.value is None:
        return "当前缺少有效读数或足够历史，暂不判断压力。"
    if metric.id == "fragility_chain":
        confirmed = len(metric.details.get("confirmed_stages", ()))
        state = metric.state.label_zh
        if not confirmed:
            return f"当前暂无阶段确认，传导链处于{state}状态。"
        return f"已确认 {confirmed}/5 个阶段，综合传导链等级为{state}。"
    if metric.id == "FSI" and metric.state in {NORMAL, WATCH, ELEVATED, STRESS}:
        if metric.state == NORMAL:
            return f"读数 {value}，低于 60 的观察线。"
        return f"读数 {value}，达到 {({WATCH: 60, ELEVATED: 80, STRESS: 95}[metric.state])} 的{metric.state.label_zh}线。"
    if metric.id == "LPI":
        return f"共同观测周读数为 {value}，流动性背景为{metric.reason.split('，', 1)[0]}。"
    if metric.id == "funding_resonance":
        return f"{int(metric.value)}/3 条腿触发，{metric.reason}。"
    if metric.id == "recovery":
        return f"{metric.details.get('confirmed', 0)}/{metric.details.get('evaluable', 0)} 个可评估信号确认。"
    if metric.id == "reserves_gdp" and metric.percentile is not None:
        return f"比重 {value}，位于历史第 {metric.percentile:.1f} 分位，状态{metric.state.label_zh}。"
    if metric.id == "funding_price":
        label = metric.reason.split("，", 1)[0]
        statement = {
            "升高": "达到 5 基点升高线", "激活": "五次中位数和最近三次均达到 3 基点",
            "接近": "只满足一项 3 基点条件", "正常": "未达到完整的持续压力条件",
        }.get(label, label)
        return f"五次中位数为 {value}，{statement}。"
    if metric.id in {"reserves_pressure", "tga_pressure"}:
        delta = format_bn_usd_cn(metric.details.get("change_4w_bn"), signed=True)
        condition = {"激活": "余额和四周变化均达到门槛", "升高": "余额和四周变化同时承压且有一项达到升高线",
                     "接近": "仅余额或四周变化达到门槛", "正常": "两项门槛均未触发"}.get(metric.reason, metric.reason)
        return f"余额 {value}、四周变化 {delta}，{condition}。"
    if metric.id in {"BTC_funding", "ETH_funding", "vix_inversion", "ndx_cover", "sector_correlation", "SPY_VOLUME"}:
        return f"读数 {value}，{'满足本项触发条件' if metric.state == WATCH else '本项未触发'}。"
    if metric.id in {"spy_top5", "spy_top10"} and metric.details.get("insufficient_60_days"):
        return f"权重 {value}，已累积 {metric.details['sample_count']}/60 天。"
    if metric.id == "funding_locus":
        return f"融资压力定位为{metric.reason}。"
    if metric.id.endswith("_GEX"):
        return f"读数 {value}，{'为负，波动可能放大' if metric.value < 0 else '未见负敞口信号'}。"
    if metric.state == CONTEXT:
        return f"最新读数为 {value}，用于补充市场背景。"
    if metric.state == NORMAL:
        return f"读数 {value}，未达到本项压力门槛。"
    rank = f"（历史第 {metric.percentile:.1f} 分位）" if metric.percentile is not None else ""
    return f"读数 {value}{rank}，达到{metric.state.label_zh}条件。"


def explain_yield_curve_card(alert: dict | None, fallback_current: str) -> str:
    if not isinstance(alert, dict) or not alert.get("status"):
        return fallback_current
    status = alert.get("status")
    spread = alert.get("spread_bp")
    confirm = str(alert.get("t10y3m_confirm_label_zh") or "").strip()
    confirm_part = f"，{confirm}" if confirm else ""
    if status == "unavailable":
        if alert.get("is_stale"):
            return "最新 2Y-10Y 利差已超过鲜度门槛，暂停曲线状态判断。"
        return fallback_current
    if spread is None or not isinstance(spread, (int, float)) or not isfinite(spread):
        return fallback_current
    spread_txt = f"{spread:+g} bp"
    if status == "inverted":
        days = int(alert.get("consecutive_inverted_days") or 0)
        trough = alert.get("trough_bp")
        trough_txt = f"（本轮最深 {trough:+g} bp）" if isinstance(trough, (int, float)) and isfinite(trough) else ""
        return f"当前利差 {spread_txt}，已连续倒挂 {days} 个交易日{trough_txt}{confirm_part}；仅作宏观背景提醒，不计入评分。"
    if status == "post_inversion_watch":
        dur = int(alert.get("last_inversion_duration_days") or 0)
        since = int(alert.get("days_since_uninversion") or 0)
        return (f"当前利差 {spread_txt}，上轮倒挂 {dur} 个交易日、解倒挂已过 {since} 日{confirm_part}；"
                "历史上衰退与下行压力常在牛陡阶段滞后显现。")
    if status == "near_inversion":
        near_bp = alert.get("near_threshold_bp")
        near_txt = f"{near_bp:g} bp" if isinstance(near_bp, (int, float)) and isfinite(near_bp) else "15 bp"
        return f"当前利差 {spread_txt}，距 0 bp 倒挂线不足 {near_txt}{confirm_part}，尚未倒挂但宜留意曲线走平。"
    return f"当前利差 {spread_txt}，曲线保持正斜率{confirm_part}，仅作慢变量背景观察。"


def explain_metric(metric: Indicator) -> tuple[str, str]:
    what = WHAT_TO_WATCH.get(metric.id)
    if what is None and metric.id.endswith(".net"):
        what = "看这类机构的多空净持仓，并与过去的仓位水平比较。"
    if what is None:
        what = "看本项实际观测与历史范围，补充判断当前市场压力。"
    return what, _current(metric)


def explain_stage(stage) -> tuple[str, str]:
    what = STAGE_EXPLAINERS[stage.index]
    hard = [item.name_zh for item in stage.hard_triggers if item.state.value == "on"]
    if hard:
        return what, f"「{'、'.join(hard)}」已达到硬触发条件，本阶段确认。"
    if not stage.evaluable_count:
        return what, "暂时没有可评估的子项，无法判断本阶段。"
    return what, f"{stage.on_count}/{stage.evaluable_count} 个可评估子项触发，阶段{STAGE_STATES[stage.status.value]}。"


def key_takeaway(metrics) -> str:
    chain, fsi = metrics.chain.headline, metrics.fsi.headline
    grade = f"传导链处于{chain.state.label_zh}" if chain.available else "传导链数据暂不足"
    fsi_desc = f"资金压力指数 {format_value(fsi.value)}" if fsi.available else "资金压力指数暂不可用"
    parts = [grade, fsi_desc, f"融资三腿 {metrics.funding.active_count}/3 条触发"]
    if metrics.lpi.stale:
        parts.append("流动性背景过期，暂不作背景研判")
    elif metrics.lpi.band is not None:
        parts.append(f"流动性背景为{metrics.lpi.band.label_zh}")
    else:
        parts.append("流动性背景暂不可用")
    recovery = metrics.recovery
    parts.append(f"恢复信号 {recovery.confirmed}/{recovery.evaluable} 项确认" if recovery.evaluable else "恢复信号暂无可评估项")
    return "，".join(parts) + "。"


def takeaway_context(metrics) -> str:
    if metrics.lpi.stale:
        return "流动性背景已过期，暂不作背景定调，本摘要仅用于监测已确认的压力。"
    return "这组证据用于监测压力如何累积和传导，不能据此预测市场方向。"
