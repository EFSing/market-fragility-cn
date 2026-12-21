"""地道中文金融美元金额格式化工具（单一真相源，与前端 JS 镜像同构）。"""
from math import floor, isfinite

USD_UNIT_MULTIPLIERS = {
    "万亿美元": 1e12,
    "十亿美元": 1e9,
    "百万美元": 1e6,
    "美元": 1.0,
    "美元／1% 价格变动": 1.0,
}

USD_DISPLAY_UNITS = {
    "万亿美元": 1e12,
    "亿美元": 1e8,
    "万美元": 1e4,
    "美元": 1.0,
}


def _is_valid_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value)


def _round_dec(val: float, digits: int) -> float:
    factor = 10 ** digits
    return floor(val * factor + 0.5 + 1e-12) / factor


def _fmt_trimmed(val: float, max_digits: int) -> str:
    return f"{val:,.{max_digits}f}".rstrip("0").rstrip(".")


def _format_yi(abs_val: float, val_yi: float, sign: str, suffix: str) -> str:
    if val_yi >= 100:
        rounded = _round_dec(val_yi, 1)
        if rounded >= 10000:
            trillions = max(1.0, _round_dec(abs_val / 1e12, 2))
            return f"{sign}{trillions:,.2f} 万亿美元{suffix}"
        return f"{sign}{_fmt_trimmed(rounded, 1)} 亿美元{suffix}"
    rounded = _round_dec(val_yi, 2)
    if rounded >= 100:
        return f"{sign}{_fmt_trimmed(_round_dec(val_yi, 1), 1)} 亿美元{suffix}"
    return f"{sign}{_fmt_trimmed(rounded, 2)} 亿美元{suffix}"


def format_usd_cn(amount_usd: float | None, *, signed: bool = False, suffix: str = "") -> str:
    """将美元原值格式化为万亿美元 / 亿美元 / 万美元 / 美元四档表达。"""
    if not _is_valid_number(amount_usd):
        return "—"
    num = float(amount_usd)
    abs_val = abs(num)
    if abs_val == 0:
        return f"0 美元{suffix}"
    sign = "-" if num < 0 else ("+" if signed and num > 0 else "")

    if abs_val >= 1e12:
        trillions = _round_dec(abs_val / 1e12, 2)
        return f"{sign}{trillions:,.2f} 万亿美元{suffix}"
    if abs_val >= 1e8:
        return _format_yi(abs_val, abs_val / 1e8, sign, suffix)
    if abs_val >= 1e4:
        wan = abs_val / 1e4
        if wan >= 100:
            rounded = floor(wan + 0.5 + 1e-12)
            if rounded >= 10000:
                return _format_yi(abs_val, max(1.0, abs_val / 1e8), sign, suffix)
            return f"{sign}{int(rounded):,} 万美元{suffix}"
        rounded = _round_dec(wan, 1)
        if rounded >= 100:
            return f"{sign}100 万美元{suffix}"
        return f"{sign}{_fmt_trimmed(rounded, 1)} 万美元{suffix}"

    yuan = floor(abs_val + 0.5 + 1e-12)
    if yuan == 0:
        return f"0 美元{suffix}"
    if yuan >= 10000:
        return f"{sign}1 万美元{suffix}"
    return f"{sign}{int(yuan):,} 美元{suffix}"


def format_bn_usd_cn(amount_bn: float | None, *, signed: bool = False, suffix: str = "") -> str:
    """便捷封装：输入单位为十亿美元（*_bn），换算为美元原值后按四档格式化。"""
    if not _is_valid_number(amount_bn):
        return "—"
    return format_usd_cn(float(amount_bn) * 1e9, signed=signed, suffix=suffix)
