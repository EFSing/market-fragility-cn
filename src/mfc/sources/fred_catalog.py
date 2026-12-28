from dataclasses import dataclass
from datetime import date
from typing import Literal


@dataclass(frozen=True, slots=True)
class SeriesSpec:
    id: str
    name_zh: str
    name_en: str
    block: str
    original_unit: str
    display_unit: str
    multiplier: float
    frequency: str
    max_age_days: int
    start_date: date
    role: Literal["state", "context"]
    official_url: str
    provider: Literal["FRED", "NY Fed"]
    discontinued_after: date | None = None
    batch_lagged: bool = False


PERCENT = ("Percent", "%", 1.0)
SPREAD = ("Percent", "基点", 100.0)
BILLIONS = ("Billions of U.S. Dollars", "十亿美元", 1.0)
BILLIONS_US = ("Billions of US Dollars", "十亿美元", 1.0)
MILLIONS = ("Millions of U.S. Dollars", "十亿美元", 0.001)
INDEX = ("Index", "指数点", 1.0)
DAILY = "Daily"
WED_LEVEL = "Weekly, As of Wednesday"
WED_AVG = "Weekly, Ending Wednesday"
FRI = "Weekly, Ending Friday"
DAILY_CLOSE = "Daily, Close"
DAILY_7 = "Daily, 7-Day"


def spec(
    id: str, zh: str, en: str, block: str, start: str, unit=PERCENT,
    frequency: str = DAILY, days: int = 5, role: Literal["state", "context"] = "state",
    provider: Literal["FRED", "NY Fed"] = "FRED",
    discontinued_after: str | None = None,
    batch_lagged: bool = False,
) -> SeriesSpec:
    url = (
        f"https://fred.stlouisfed.org/series/{id}" if provider == "FRED"
        else "https://www.newyorkfed.org/markets/reference-rates/bgcr"
    )
    return SeriesSpec(id, zh, en, block, *unit, frequency, days,
                      date.fromisoformat(start), role, url, provider,
                      date.fromisoformat(discontinued_after) if discontinued_after is not None else None,
                      batch_lagged)


# ICE BofA 序列的起始日为核验时公开窗口的首个观测日，公开窗口会滚动。
_ICE_START = "2023-12-05"

CATALOG = {item.id: item for item in (
    spec("SOFR", "有担保隔夜融资利率", "Secured Overnight Financing Rate", "funding", "2018-04-03"),
    spec("IORB", "准备金余额利率", "Interest Rate on Reserve Balances (IORB Rate)", "funding", "2021-07-29", frequency=DAILY_7, days=10),
    spec("IOER", "超额准备金利率（已停更）", "Interest Rate on Excess Reserves (IOER Rate) (DISCONTINUED)", "funding", "2008-10-09", frequency=DAILY_7, days=30, role="context", discontinued_after="2021-07-28"),
    spec("DFF", "联邦基金有效利率（日历日）", "Federal Funds Effective Rate", "funding", "1954-07-01", frequency=DAILY_7, days=8, role="context"),
    spec("TGCRRATE", "三方一般抵押品利率", "Tri-Party General Collateral Rate", "funding", "2018-04-02"),
    spec("EFFR", "有效联邦基金利率", "Effective Federal Funds Rate", "funding", "2000-07-03"),
    spec("OBFR", "隔夜银行融资利率", "Overnight Bank Funding Rate", "funding", "2016-03-01"),
    spec("EFFRVOL", "有效联邦基金成交量", "Effective Federal Funds Volume", "funding", "2016-03-01", BILLIONS),
    spec("OBFRVOL", "隔夜银行融资成交量", "Overnight Bank Funding Volume", "funding", "2016-03-01", BILLIONS),
    spec("TGCRVOLUME", "三方一般抵押品回购成交量", "Tri-Party General Collateral Rate Volume", "funding", "2018-04-02", BILLIONS),
    spec("SOFR1", "有担保隔夜融资利率第 1 百分位", "Secured Overnight Financing Rate: 1st Percentile", "funding", "2018-04-03"),
    spec("SOFR25", "有担保隔夜融资利率第 25 百分位", "Secured Overnight Financing Rate: 25th Percentile", "funding", "2018-04-03"),
    spec("SOFR75", "有担保隔夜融资利率第 75 百分位", "Secured Overnight Financing Rate: 75th Percentile", "funding", "2018-04-03"),
    spec("SOFR99", "有担保隔夜融资利率第 99 百分位", "Secured Overnight Financing Rate: 99th Percentile", "funding", "2018-04-03"),
    spec("SOFRVOL", "有担保隔夜融资成交量", "Secured Overnight Financing Volume", "funding", "2018-04-03", BILLIONS),
    spec("BGCR", "广义一般抵押品利率", "Broad General Collateral Rate", "funding", "2018-04-02", provider="NY Fed"),
    spec("BGCRVOL", "广义一般抵押品回购成交量", "Broad General Collateral Rate Volume", "funding", "2018-04-02", BILLIONS, provider="NY Fed"),
    spec("RPONTSYD", "美联储隔夜国债正回购成交额", "Overnight Repurchase Agreements: Treasury Securities Purchased by the Federal Reserve in the Temporary Open Market Operations", "backstop", "2000-01-03", BILLIONS_US),
    spec("WLCFLPCL", "美联储贴现窗口一级信贷（周三余额）", "Assets: Liquidity and Credit Facilities: Loans: Primary Credit: Wednesday Level", "backstop", "2002-12-18", MILLIONS, WED_LEVEL, 12),
    spec("SWPT", "央行流动性互换（周三余额）", "Assets: Central Bank Liquidity Swaps: Central Bank Liquidity Swaps: Wednesday Level", "backstop", "2002-12-18", MILLIONS, WED_LEVEL, 12),
    spec("H41RESPPALGTRFNWW", "美联储对外国官方机构的正回购（周三余额）", "Assets: Other: Repurchase Agreements - Foreign Official: Wednesday Level", "backstop", "2002-12-18", MILLIONS, WED_AVG, 12),
    spec("WLRRAFOIAL", "外国官方和国际账户逆回购（周三余额）", "Liabilities and Capital: Liabilities: Reverse Repurchase Agreements: Foreign Official and International Accounts: Wednesday Level", "backstop", "2002-12-18", MILLIONS, WED_LEVEL, 12),
    spec("WSHOBL", "美联储持有的美国国库券（周三余额）", "Assets: Securities Held Outright: U.S. Treasury Securities: Bills: Wednesday Level", "fedbs", "2002-12-18", MILLIONS, WED_LEVEL, 12),
    spec("WSHOSHO", "美联储直接持有的证券总额（周三余额）", "Assets: Securities Held Outright: Securities Held Outright: Wednesday Level", "fedbs", "2002-12-18", MILLIONS, WED_LEVEL, 12),
    spec("WSHONBNL", "美联储持有的名义中长期国债（周三余额）", "Assets: Securities Held Outright: U.S. Treasury Securities: Notes and Bonds, Nominal: Wednesday Level", "fedbs", "2002-12-18", MILLIONS, WED_LEVEL, 12),
    spec("WSHOMCB", "美联储持有的抵押贷款支持证券（周三余额）", "Assets: Securities Held Outright: Mortgage-Backed Securities: Wednesday Level", "fedbs", "2002-12-18", MILLIONS, WED_LEVEL, 12),
    spec("WSEFINTL1", "美联储为外国官方和国际账户托管的证券（周三余额）", "Memorandum Items: Custody Holdings: Securities in Custody for Foreign and International Accounts: Wednesday Level", "fedbs", "2002-12-18", MILLIONS, WED_LEVEL, 12, "context"),
    spec("RRPONTSYD", "美联储隔夜国债逆回购成交额", "Overnight Reverse Repurchase Agreements: Treasury Securities Sold by the Federal Reserve in the Temporary Open Market Operations", "fedbs", "2003-02-07", BILLIONS_US),
    spec("WALCL", "美联储总资产（周三余额）", "Assets: Total Assets: Total Assets (Less Eliminations from Consolidation): Wednesday Level", "fedbs", "2002-12-18", MILLIONS, WED_LEVEL, 12),
    spec("WRESBAL", "银行在美联储的准备金余额（周均）", "Liabilities and Capital: Other Factors Draining Reserve Balances: Reserve Balances with Federal Reserve Banks: Week Average", "fedbs", "2002-12-18", MILLIONS, WED_AVG, 12),
    spec("WTREGEN", "美国财政部一般账户余额（周均）", "Liabilities and Capital: Liabilities: Deposits with F.R. Banks, Other Than Reserve Balances: U.S. Treasury, General Account: Week Average", "fedbs", "2002-12-18", MILLIONS, WED_AVG, 12),
    spec("GDP", "美国名义国内生产总值（季调年率）", "Gross Domestic Product", "fedbs", "1947-01-01", ("Billions of Dollars", "十亿美元", 1.0), "Quarterly", 180, "context"),
    spec("BAMLH0A0HYM2", "美国高收益债指数期权调整利差", "ICE BofA US High Yield Index Option-Adjusted Spread", "credit", _ICE_START, SPREAD, DAILY_CLOSE),
    spec("BAMLC0A0CM", "美国公司债指数期权调整利差", "ICE BofA US Corporate Index Option-Adjusted Spread", "credit", _ICE_START, SPREAD, DAILY_CLOSE),
    spec("BAMLC0A4CBBB", "美国 BBB 级公司债指数期权调整利差", "ICE BofA BBB US Corporate Index Option-Adjusted Spread", "credit", _ICE_START, SPREAD, DAILY_CLOSE),
    spec("BAMLH0A1HYBB", "美国 BB 级高收益债指数期权调整利差", "ICE BofA BB US High Yield Index Option-Adjusted Spread", "credit", _ICE_START, SPREAD, DAILY_CLOSE),
    spec("BAMLH0A2HYB", "美国 B 级高收益债指数期权调整利差", "ICE BofA Single-B US High Yield Index Option-Adjusted Spread", "credit", _ICE_START, SPREAD, DAILY_CLOSE),
    spec("BAMLH0A3HYC", "美国 CCC 级及以下高收益债指数期权调整利差", "ICE BofA CCC & Lower US High Yield Index Option-Adjusted Spread", "credit", _ICE_START, SPREAD, DAILY_CLOSE),
    spec("BAMLEMCBPIOAS", "新兴市场公司债增强指数期权调整利差", "ICE BofA Emerging Markets Corporate Plus Index Option-Adjusted Spread", "credit", _ICE_START, SPREAD),
    spec("NFCI", "芝加哥联储全国金融条件指数", "Chicago Fed National Financial Conditions Index", "credit", "1971-01-08", INDEX, FRI, 14),
    spec("ANFCI", "芝加哥联储调整后全国金融条件指数", "Chicago Fed Adjusted National Financial Conditions Index", "credit", "1971-01-08", INDEX, FRI, 14),
    spec("STLFSI4", "圣路易斯联储金融压力指数（第 4 版）", "St. Louis Fed Financial Stress Index", "credit", "1993-12-31", INDEX, FRI, 14),
    spec("DCPF3M", "90 天 AA 级金融商业票据利率", "90-Day AA Financial Commercial Paper Interest Rate", "credit", "1997-01-02", days=8),
    spec("DTB3", "3 个月美国国库券二级市场利率（贴现口径）", "3-Month Treasury Bill Secondary Market Rate, Discount Basis", "credit", "1954-01-04", days=8),
    spec("DGS2", "2 年期美国国债恒定期限收益率", "Market Yield on U.S. Treasury Securities at 2-Year Constant Maturity, Quoted on an Investment Basis", "rates", "1976-06-01", days=8),
    spec("DGS5", "5 年期美国国债恒定期限收益率", "Market Yield on U.S. Treasury Securities at 5-Year Constant Maturity, Quoted on an Investment Basis", "rates", "1962-01-02", days=8),
    spec("DGS10", "10 年期美国国债恒定期限收益率", "Market Yield on U.S. Treasury Securities at 10-Year Constant Maturity, Quoted on an Investment Basis", "rates", "1962-01-02", days=8),
    spec("DGS30", "30 年期美国国债恒定期限收益率", "Market Yield on U.S. Treasury Securities at 30-Year Constant Maturity, Quoted on an Investment Basis", "rates", "1977-02-15", days=8),
    spec("T10Y2Y", "10 年与 2 年期美债收益率之差", "10-Year Treasury Constant Maturity Minus 2-Year Treasury Constant Maturity", "rates", "1976-06-01", SPREAD),
    spec("T10Y3M", "10 年与 3 个月期美债收益率之差", "10-Year Treasury Constant Maturity Minus 3-Month Treasury Constant Maturity", "rates", "1982-01-04", SPREAD),
    spec("DFII10", "10 年期通胀保值美债恒定期限实际收益率", "Market Yield on U.S. Treasury Securities at 10-Year Constant Maturity, Quoted on an Investment Basis, Inflation-Indexed", "rates", "2003-01-02", days=8),
    spec("T10YIE", "10 年期盈亏平衡通胀率", "10-Year Breakeven Inflation Rate", "rates", "2003-01-02"),
    spec("THREEFYTP10", "10 年期零息债券期限溢价", "Term Premium on a 10 Year Zero Coupon Bond", "rates", "1990-01-02", SPREAD, DAILY, 14, batch_lagged=True),
    spec("TASACBW027SBOG", "美国商业银行持有的国债和机构证券", "Treasury and Agency Securities, All Commercial Banks", "rates", "1973-01-03", BILLIONS, WED_AVG, 21, "context"),
    spec("DTWEXBGS", "名义广义美元指数", "Nominal Broad U.S. Dollar Index", "rates", "2006-01-02", ("Index Jan 2006=100", "指数点（2006 年 1 月=100）", 1.0), DAILY, 14, "context", batch_lagged=True),
    spec("VIXCLS", "Cboe 波动率指数 VIX", "CBOE Volatility Index: VIX", "vol", "1990-01-02", INDEX, DAILY_CLOSE, 5, "context"),
    spec("VXVCLS", "Cboe 标普 500 三个月波动率指数", "CBOE S&P 500 3-Month Volatility Index", "vol", "2007-12-04", INDEX, DAILY_CLOSE, 5, "context"),
    spec("BAMLC0A0CMEY", "美国投资级公司债有效收益率", "US Investment Grade Corporate Effective Yield",
         "credit", _ICE_START, PERCENT, DAILY_CLOSE),
    spec("BAMLH0A0HYM2EY", "美国高收益债有效收益率", "US High Yield Effective Yield",
         "credit", _ICE_START, PERCENT, DAILY_CLOSE),
    spec("BAMLH0A3HYCEY", "美国 CCC 及以下高收益债有效收益率", "US CCC & Lower High Yield Effective Yield",
         "credit", _ICE_START, PERCENT, DAILY_CLOSE),
)}

FRED_IDS = tuple(id for id, item in CATALOG.items() if item.provider == "FRED")
