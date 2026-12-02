

# ==================== SECTION: config.py ====================

from dataclasses import dataclass, field
from datetime import datetime, time as dtime
import json
import logging
import os
import subprocess
import threading
import time
import hashlib
import ctypes
import urllib.parse
import urllib.request
import MetaTrader5 as mt5


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_MT5_PROCESS = None
_MT5_CONNECT_LOCK = threading.RLock()
_MT5_MUTEX_HANDLE = None
_MT5_MUTEX_NAME = None
CONFIG_PATH = os.path.join(BASE_DIR, "dp_gui_config.json")
_GLOBAL_LAST_EXTRA_SNAPSHOT: tuple | None = None

logger = logging.getLogger("dp_engine.config")
if not logging.getLogger().handlers and not logger.handlers:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

DEFAULT_RISK_MANAGEMENT: dict = {
    "targets": {
        "tp1_atr_mult": 0.8,
        "tp2_atr_mult": 1.6,
        "tp3_atr_mult": 3.2,
        "tp1_exit_pct": 40.0,
        "tp2_exit_pct": 35.0,
        "tp3_exit_pct": 25.0,
        "tp1_enabled": True,
        "tp2_enabled": True,
        "tp3_enabled": True,
    },
    "stop_loss": {
        "sl_atr_mult": 1.6,
    },
    "break_even": {
        "enabled": True,
        "trigger_atr_mult": 0.75,
        "offset_atr_mult": 0.05,
    },
    "initial_trailing_stop": {
        "enabled": True,
        "start_atr_mult": 1.0,
        "min_atr_mult": 0.5,
        "step_points": 50.0,
        "step_atr_mult": 0.25,
    },
    "ladder_trailing_stop": {
        "enabled": False,
        "steps": [],
    },
}

DEFAULT_GUI_CONFIG: dict = {
    "bale_enabled": True,
    "bale_bot_token": "",
    "bale_chat_id": "",
    "bale_notify_open": True,
    "bale_notify_close": True,
    "bale_notify_signal": False,
    "bale_send_balance_after_close": True,
    "portable_mt5_enabled": True,
    "portable_mt5_dir": "MT5",
    "auto_launch_portable_mt5": True,
    "entry_strategy": {
        "mode": "MACD_MAIN_SIGNAL_CROSS_TREND_FILTER",
        "macd_fast": 12,
        "macd_slow": 26,
        "macd_signal": 9,
        "ema_period": 26,
        "histogram_sign_change_is_entry": False,
    },
    "dark_mode": True,
    "live_trading_enabled": False,
    "recover_open_positions_on_start": True,
    "allow_multiple_positions_per_symbol": False,
    "trailing_enabled": True,
    "max_trail_steps": 10,
    "max_risk_percent_per_trade": 1.0,
    "default_account_balance": 500.0,
    "min_hit_rate": 75.0,
    "scan_interval_sec": 2.0,
    "eval_interval_sec": 15.0,
    "order_magic": 20261126,
    "order_deviation": 25,
    "order_comment": "DP_Engine",
    "log_enabled": True,
    "log_dir": "logs",
    "csv_log_file": "signals.csv",
    "json_log_file": "signals.json",
    "risk_management": json.loads(json.dumps(DEFAULT_RISK_MANAGEMENT)),
    "extra_scan_symbols": ["EURUSD.", "GBPUSD.", "USDJPY."],
    "extra_symbols_min_hit_rate": 85.0,
    "extra_symbols_min_signals": 5,
    "extra_symbol_timeframes": {
        "EURUSD.": "AUTO",
        "GBPUSD.": "AUTO",
        "USDJPY.": "AUTO",
    },
    "account_guard": {
        "enabled": True,
        "allowed_logins": [302085],
        "allowed_servers": ["AronMarkets-Demo"],
        "demo_only": True,
        "strict_stop_on_mismatch": True,
    },
    "global_trading_hours": {
        "enabled": False,
        "start": "00:00",
        "end": "23:59",
    },
    "symbol_filters": {
        "XAUUSD.": {
            "enabled": True,
            "max_spread": 25.0,
            "max_bars": 640,
            "time_enabled": False,
            "start": "00:00",
            "end": "23:59",
        },
        "SPXUSD.": {
            "enabled": True,
            "max_spread": 45.0,
            "max_bars": 640,
            "time_enabled": False,
            "start": "00:00",
            "end": "23:59",
        },
        "NDXUSD.": {
            "enabled": True,
            "max_spread": 15.0,
            "max_bars": 640,
            "time_enabled": False,
            "start": "00:00",
            "end": "23:59",
        },
        "BRNUSD.": {
            "enabled": True,
            "max_spread": 25.0,
            "max_bars": 640,
            "time_enabled": False,
            "start": "00:00",
            "end": "23:59",
        },
    },
}


def _safe_float(val, default: float) -> float:
    try:
        if val is None or isinstance(val, bool):
            return default
        return float(val)
    except (TypeError, ValueError):
        return default


def _safe_int(val, default: int) -> int:
    try:
        if val is None or isinstance(val, bool):
            return default
        return int(float(val))
    except (TypeError, ValueError):
        return default


def _parse_hhmm(hhmm: str, fallback: dtime) -> dtime:
    try:
        parts = str(hhmm).strip().split(":")
        h = max(0, min(23, int(parts[0])))
        m = max(0, min(59, int(parts[1]) if len(parts) > 1 else 0))
        return dtime(hour=h, minute=m)
    except Exception:
        return fallback


def _is_time_in_window(now_t: dtime, start_str: str, end_str: str) -> bool:
    start_t = _parse_hhmm(start_str, dtime(0, 0))
    end_t = _parse_hhmm(end_str, dtime(23, 59))
    if start_t <= end_t:
        return start_t <= now_t <= end_t
    return (now_t >= start_t) or (now_t <= end_t)


@dataclass
class EngineConfig:
    mt5_terminal_path: str = ""
    log_enabled: bool = True
    log_dir: str = "logs"
    csv_log_file: str = "signals.csv"
    json_log_file: str = "signals.json"
    symbols: list[str] = field(
        default_factory=lambda: ["XAUUSD.", "SPXUSD.", "NDXUSD.", "BRNUSD."]
    )
    extra_scan_symbols: list[str] = field(
        default_factory=lambda: ["EURUSD.", "GBPUSD.", "USDJPY."]
    )
    extra_symbols_min_hit_rate: float = 85.0
    extra_symbols_min_signals: int = 5
    extra_symbol_timeframes: dict[str, str] = field(
        default_factory=lambda: {
            "EURUSD.": "AUTO",
            "GBPUSD.": "AUTO",
            "USDJPY.": "AUTO",
        }
    )

    candidate_timeframes: dict[str, int] = field(
        default_factory=lambda: {
            "M1": mt5.TIMEFRAME_M1,
            "M2": mt5.TIMEFRAME_M2,
            "M3": mt5.TIMEFRAME_M3,
            "M5": mt5.TIMEFRAME_M5,
            "M6": mt5.TIMEFRAME_M6,
            "M10": mt5.TIMEFRAME_M10,
            "M15": mt5.TIMEFRAME_M15,
            "M30": mt5.TIMEFRAME_M30,
            "H1": mt5.TIMEFRAME_H1,
        }
    )

    macd_fast: int = 12
    macd_slow: int = 26
    macd_signal: int = 9
    ema_period: int = 26
    atr_period: int = 14
    b1_hist_step_mult: float = 1.35
    b1_require_zero_cross_or_extreme: bool = True

    eval_forward_bars: int = 24
    min_eval_signals: int = 5
    eval_sl_atr: float = 1.6
    tp1_atr_mult: float = 0.8
    tp2_atr_mult: float = 1.6
    tp3_atr_mult: float = 3.2
    tp2_lock_r: float = 0.5
    count_tp1_as_win: bool = True

    live_trading_enabled: bool = True
    recover_open_positions_on_start: bool = True
    allow_multiple_positions_per_symbol: bool = False
    trailing_enabled: bool = True
    max_trail_steps: int = 10
    max_risk_percent_per_trade: float = 1.0
    default_account_balance: float = 500.0
    min_hit_rate: float = 75.0
    scan_interval_sec: float = 2.0
    eval_interval_sec: float = 15.0
    order_magic: int = 20261126
    order_deviation: int = 25
    order_comment: str = "DP_Engine"

    risk_management: dict = field(
        default_factory=lambda: json.loads(json.dumps(DEFAULT_RISK_MANAGEMENT))
    )
    account_guard: dict = field(
        default_factory=lambda: json.loads(json.dumps(DEFAULT_GUI_CONFIG["account_guard"]))
    )
    global_trading_hours: dict = field(
        default_factory=lambda: json.loads(json.dumps(DEFAULT_GUI_CONFIG["global_trading_hours"]))
    )
    symbol_filters: dict = field(
        default_factory=lambda: json.loads(json.dumps(DEFAULT_GUI_CONFIG["symbol_filters"]))
    )

    def __post_init__(self):
        self.load_gui_config()

    def _log_extra_config_if_changed(self) -> None:
        global _GLOBAL_LAST_EXTRA_SNAPSHOT
        tf_items = tuple(sorted(self.extra_symbol_timeframes.items()))
        snapshot = (
            tuple(self.extra_scan_symbols),
            self.extra_symbols_min_hit_rate,
            self.extra_symbols_min_signals,
            tf_items,
        )
        if snapshot != _GLOBAL_LAST_EXTRA_SNAPSHOT:
            _GLOBAL_LAST_EXTRA_SNAPSHOT = snapshot
            logger.info(
                "تنظیمات نمادهای اضافه بارگذاری شد | حداقل وین‌ریت=%.2f%% | حداقل سیگنال=%d | تایم‌فریم‌ها=%s",
                self.extra_symbols_min_hit_rate,
                self.extra_symbols_min_signals,
                dict(self.extra_symbol_timeframes),
            )

    def _apply_risk_management(self, data: dict) -> None:
        base_rm = json.loads(json.dumps(DEFAULT_RISK_MANAGEMENT))
        raw_rm = data.get("risk_management") if isinstance(data.get("risk_management"), dict) else {}

        raw_targets = raw_rm.get("targets") if isinstance(raw_rm.get("targets"), dict) else {}
        tp1 = max(
            0.05,
            _safe_float(
                raw_targets.get("tp1_atr_mult", data.get("tp1_atr_mult")),
                base_rm["targets"]["tp1_atr_mult"],
            ),
        )
        tp2 = max(
            tp1,
            _safe_float(
                raw_targets.get("tp2_atr_mult", data.get("tp2_atr_mult")),
                base_rm["targets"]["tp2_atr_mult"],
            ),
        )
        tp3 = max(
            tp2,
            _safe_float(
                raw_targets.get("tp3_atr_mult", data.get("tp3_atr_mult")),
                base_rm["targets"]["tp3_atr_mult"],
            ),
        )

        raw_sl = raw_rm.get("stop_loss") if isinstance(raw_rm.get("stop_loss"), dict) else {}
        sl_mult = max(
            0.05,
            _safe_float(
                raw_sl.get("sl_atr_mult", data.get("eval_sl_atr")),
                base_rm["stop_loss"]["sl_atr_mult"],
            ),
        )

        raw_be = raw_rm.get("break_even") if isinstance(raw_rm.get("break_even"), dict) else {}
        be_enabled = bool(raw_be.get("enabled", base_rm["break_even"]["enabled"]))
        be_trigger_atr = max(
            0.0,
            _safe_float(
                raw_be.get("trigger_atr_mult"),
                base_rm["break_even"]["trigger_atr_mult"],
            ),
        )
        be_offset_atr = _safe_float(
            raw_be.get("offset_atr_mult"),
            base_rm["break_even"]["offset_atr_mult"],
        )

        raw_trail = (
            raw_rm.get("initial_trailing_stop")
            if isinstance(raw_rm.get("initial_trailing_stop"), dict)
            else {}
        )
        trail_enabled = bool(
            raw_trail.get("enabled", base_rm["initial_trailing_stop"]["enabled"])
        )
        trail_start_atr = max(
            0.0,
            _safe_float(
                raw_trail.get("start_atr_mult"),
                base_rm["initial_trailing_stop"]["start_atr_mult"],
            ),
        )
        trail_min_atr_mult = max(
            0.0,
            _safe_float(
                raw_trail.get("min_atr_mult"),
                base_rm["initial_trailing_stop"]["min_atr_mult"],
            ),
        )
        trail_step_pts = max(
            1.0,
            _safe_float(
                raw_trail.get("step_points"),
                base_rm["initial_trailing_stop"]["step_points"],
            ),
        )
        trail_step_atr = max(
            0.0,
            _safe_float(
                raw_trail.get("step_atr_mult"),
                base_rm["initial_trailing_stop"]["step_atr_mult"],
            ),
        )

        raw_ladder = raw_rm.get("ladder_trailing_stop") if isinstance(raw_rm.get("ladder_trailing_stop"), dict) else {}
        ladder_steps_raw = raw_ladder.get("steps") if isinstance(raw_ladder.get("steps"), list) else []
        ladder_steps = []
        for idx in range(10):
            item = ladder_steps_raw[idx] if idx < len(ladder_steps_raw) and isinstance(ladder_steps_raw[idx], dict) else {}
            ladder_steps.append({
                "step": idx + 1,
                "enabled": bool(item.get("enabled", False)),
                "trigger_atr": max(0.0, _safe_float(item.get("trigger_atr"), 0.0)),
                "lock_atr": max(0.0, _safe_float(item.get("lock_atr"), 0.0)),
            })

        raw_tp1_pct = _safe_float(raw_targets.get("tp1_exit_pct"), base_rm["targets"]["tp1_exit_pct"])
        raw_tp2_pct = _safe_float(raw_targets.get("tp2_exit_pct"), base_rm["targets"]["tp2_exit_pct"])
        raw_tp1_pct = max(0.0, min(100.0, raw_tp1_pct))
        raw_tp2_pct = max(0.0, min(100.0 - raw_tp1_pct, raw_tp2_pct))
        raw_tp3_pct = max(0.0, 100.0 - raw_tp1_pct - raw_tp2_pct)

        self.risk_management = {
            "targets": {
                "tp1_atr_mult": tp1,
                "tp2_atr_mult": tp2,
                "tp3_atr_mult": tp3,
                "tp1_exit_pct": raw_tp1_pct,
                "tp2_exit_pct": raw_tp2_pct,
                "tp3_exit_pct": raw_tp3_pct,
                "tp1_enabled": bool(raw_targets.get("tp1_enabled", True)),
                "tp2_enabled": bool(raw_targets.get("tp2_enabled", True)),
                "tp3_enabled": bool(raw_targets.get("tp3_enabled", True)),
            },
            "stop_loss": {
                "sl_atr_mult": sl_mult,
            },
            "break_even": {
                "enabled": be_enabled,
                "trigger_atr_mult": be_trigger_atr,
                "offset_atr_mult": be_offset_atr,
            },
            "initial_trailing_stop": {
                "enabled": trail_enabled,
                "start_atr_mult": trail_start_atr,
                "min_atr_mult": trail_min_atr_mult,
                "step_points": trail_step_pts,
                "step_atr_mult": trail_step_atr,
            },
            "ladder_trailing_stop": {
                "enabled": bool(raw_ladder.get("enabled", False)),
                "steps": ladder_steps,
            },
        }
        self.tp1_atr_mult = tp1
        self.tp2_atr_mult = tp2
        self.tp3_atr_mult = tp3
        self.eval_sl_atr = sl_mult

    def get_risk_management_summary(self) -> dict:
        rm = json.loads(json.dumps(self.risk_management))
        return {
            "risk_management": rm,
            "max_risk_percent_per_trade": self.max_risk_percent_per_trade,
            "default_account_balance": self.default_account_balance,
            "trailing_enabled": self.trailing_enabled,
            "max_trail_steps": self.max_trail_steps,
        }

    def update_risk_management(self, rm_update: dict) -> dict:
        merged = {
            "risk_management": {
                **self.risk_management,
                **(rm_update if isinstance(rm_update, dict) else {}),
            },
            "tp1_atr_mult": self.tp1_atr_mult,
            "tp2_atr_mult": self.tp2_atr_mult,
            "tp3_atr_mult": self.tp3_atr_mult,
            "eval_sl_atr": self.eval_sl_atr,
        }
        self._apply_risk_management(merged)
        return json.loads(json.dumps(self.risk_management))

    def load_gui_config(self, path: str = CONFIG_PATH) -> dict:
        if not os.path.exists(path):
            try:
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(DEFAULT_GUI_CONFIG, f, indent=2, ensure_ascii=False)
                logger.info("فایل تنظیمات پیش‌فرض در مسیر %s ساخته شد.", path)
            except Exception as exc:
                logger.warning("خطا در ساخت فایل تنظیمات پیش‌فرض در %s: %s", path, exc)
            data = json.loads(json.dumps(DEFAULT_GUI_CONFIG))
        else:
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if not isinstance(data, dict):
                    logger.warning(
                        "ساختار JSON در %s نامعتبر است؛ از مقادیر پیش‌فرض استفاده می‌شود.", path
                    )
                    data = json.loads(json.dumps(DEFAULT_GUI_CONFIG))
            except Exception as exc:
                logger.error("خطا در خواندن فایل %s: %s — معاملات زنده قفل شد.", path, exc)
                self.live_trading_enabled = False
                self._apply_risk_management({})
                return {}

        if isinstance(data.get("mt5_terminal_path"), str):
            self.mt5_terminal_path = data["mt5_terminal_path"].strip()

        strategy_cfg = data.get("entry_strategy") if isinstance(data.get("entry_strategy"), dict) else {}
        self.ema_period = max(2, _safe_int(strategy_cfg.get("ema_period", data.get("ema_period", self.ema_period)), self.ema_period))
        self.macd_fast = max(2, _safe_int(strategy_cfg.get("macd_fast", self.macd_fast), self.macd_fast))
        self.macd_slow = max(self.macd_fast + 1, _safe_int(strategy_cfg.get("macd_slow", self.macd_slow), self.macd_slow))
        self.macd_signal = max(2, _safe_int(strategy_cfg.get("macd_signal", self.macd_signal), self.macd_signal))

        self.log_enabled = bool(data.get("log_enabled", self.log_enabled))

        if isinstance(data.get("log_dir"), str) and data["log_dir"].strip():
            self.log_dir = data["log_dir"].strip()

        if isinstance(data.get("csv_log_file"), str) and data["csv_log_file"].strip():
            self.csv_log_file = data["csv_log_file"].strip()

        if isinstance(data.get("json_log_file"), str) and data["json_log_file"].strip():
            self.json_log_file = data["json_log_file"].strip()

        self._apply_risk_management(data)

        self.live_trading_enabled = bool(
            data.get("live_trading_enabled", self.live_trading_enabled)
        )
        self.recover_open_positions_on_start = bool(
            data.get("recover_open_positions_on_start", self.recover_open_positions_on_start)
        )
        self.allow_multiple_positions_per_symbol = bool(
            data.get(
                "allow_multiple_positions_per_symbol",
                self.allow_multiple_positions_per_symbol,
            )
        )
        self.trailing_enabled = bool(data.get("trailing_enabled", self.trailing_enabled))
        self.max_trail_steps = max(
            1, _safe_int(data.get("max_trail_steps"), self.max_trail_steps)
        )
        self.max_risk_percent_per_trade = max(
            0.05,
            _safe_float(
                data.get("max_risk_percent_per_trade"), self.max_risk_percent_per_trade
            ),
        )
        self.default_account_balance = max(
            1.0,
            _safe_float(data.get("default_account_balance"), self.default_account_balance),
        )
        self.min_hit_rate = max(
            0.0,
            min(100.0, _safe_float(data.get("min_hit_rate"), self.min_hit_rate)),
        )
        self.scan_interval_sec = max(
            0.5, _safe_float(data.get("scan_interval_sec"), self.scan_interval_sec)
        )
        self.eval_interval_sec = max(
            2.0, _safe_float(data.get("eval_interval_sec"), self.eval_interval_sec)
        )
        self.order_magic = _safe_int(data.get("order_magic"), self.order_magic)
        self.order_deviation = max(
            1, _safe_int(data.get("order_deviation"), self.order_deviation)
        )
        if isinstance(data.get("order_comment"), str) and data["order_comment"].strip():
            self.order_comment = data["order_comment"].strip()

        raw_extra = data.get("extra_scan_symbols")
        if isinstance(raw_extra, list):
            cleaned_extra: list[str] = []
            seen: set[str] = set()
            for item in raw_extra:
                sym = str(item).strip()
                if sym and sym not in seen:
                    seen.add(sym)
                    cleaned_extra.append(sym)
            self.extra_scan_symbols = cleaned_extra

        self.extra_symbols_min_hit_rate = max(
            0.0,
            min(
                100.0,
                _safe_float(
                    data.get("extra_symbols_min_hit_rate"),
                    self.extra_symbols_min_hit_rate,
                ),
            ),
        )
        self.extra_symbols_min_signals = max(
            1,
            _safe_int(
                data.get("extra_symbols_min_signals"),
                self.extra_symbols_min_signals,
            ),
        )

        raw_tf_map = data.get("extra_symbol_timeframes")
        normalized_tf_map: dict[str, str] = {}
        if isinstance(raw_tf_map, dict):
            valid_tfs = {"AUTO", *self.candidate_timeframes.keys()}
            for raw_sym, raw_tf in raw_tf_map.items():
                sym_key = str(raw_sym).strip()
                tf_val = str(raw_tf or "AUTO").strip().upper()
                if sym_key:
                    if tf_val not in valid_tfs:
                        logger.warning(
                            "تایم‌فریم '%s' برای نماد اضافه '%s' نامعتبر است؛ AUTO قرار داده شد.",
                            tf_val,
                            sym_key,
                        )
                        tf_val = "AUTO"
                    normalized_tf_map[sym_key] = tf_val
        for sym in self.extra_scan_symbols:
            normalized_tf_map.setdefault(sym, "AUTO")
        self.extra_symbol_timeframes = normalized_tf_map
        self._log_extra_config_if_changed()

        if isinstance(data.get("account_guard"), dict):
            self.account_guard = {
                **self.account_guard,
                **data["account_guard"],
            }
        if isinstance(data.get("global_trading_hours"), dict):
            self.global_trading_hours = {
                **self.global_trading_hours,
                **data["global_trading_hours"],
            }
        if isinstance(data.get("symbol_filters"), dict):
            merged_filters = dict(self.symbol_filters)
            for sym, f_cfg in data["symbol_filters"].items():
                if isinstance(f_cfg, dict):
                    base_sym = {
                        "enabled": True,
                        "max_spread": 99999.0,
                        "max_bars": 640,
                        "time_enabled": False,
                        "start": "00:00",
                        "end": "23:59",
                    }
                    combined = {**base_sym, **merged_filters.get(sym, {}), **f_cfg}
                    combined["max_bars"] = max(50, _safe_int(combined.get("max_bars"), 640))
                    merged_filters[sym] = combined
            self.symbol_filters = merged_filters
            self.symbols = list(self.symbol_filters.keys())

        return data

    @property
    def strict_stop_on_mismatch(self) -> bool:
        return bool(self.account_guard.get("strict_stop_on_mismatch", True))

    def get_lookback_bars(self, symbol: str) -> int:
        sym_cfg = self.symbol_filters.get(str(symbol).strip())
        if isinstance(sym_cfg, dict):
            return max(50, _safe_int(sym_cfg.get("max_bars"), 640))
        return 640

    def get_extra_symbol_timeframe(self, symbol: str) -> str:
        tf = str(self.extra_symbol_timeframes.get(symbol, "AUTO")).strip().upper()
        if tf == "AUTO" or tf in self.candidate_timeframes:
            return tf
        return "AUTO"

    def check_account_guard(self, account_info) -> tuple[bool, str]:
        if account_info is None:
            return False, "اطلاعات حساب MT5 در دسترس نیست"

        login = _safe_int(getattr(account_info, "login", 0), 0)
        server = str(getattr(account_info, "server", "") or "").strip()
        trade_mode = _safe_int(getattr(account_info, "trade_mode", -1), -1)
        is_demo = trade_mode == mt5.ACCOUNT_TRADE_MODE_DEMO

        if not bool(self.account_guard.get("enabled", True)):
            return True, f"Login={login} | Server={server} (Guard Off)"

        if bool(self.account_guard.get("demo_only", True)) and not is_demo:
            return False, f"حساب غیر دمو مسدود شد: Login={login} | Server={server}"

        allowed_logins = self.account_guard.get("allowed_logins", [])
        if isinstance(allowed_logins, list) and len(allowed_logins) > 0:
            allowed_int = {_safe_int(x, -1) for x in allowed_logins}
            if login not in allowed_int:
                return False, f"شماره حساب {login} در لیست مجاز نیست"

        allowed_servers = self.account_guard.get("allowed_servers", [])
        if isinstance(allowed_servers, list) and len(allowed_servers) > 0:
            allowed_srv_set = {str(s).strip() for s in allowed_servers if str(s).strip()}
            if server not in allowed_srv_set:
                return False, f"سرور {server} در لیست مجاز نیست"

        return True, f"Login={login} | Server={server} | Demo={is_demo}"

    def check_trading_filters(
        self, symbol: str, spread_points: float, now_dt: datetime | None = None
    ) -> tuple[bool, str]:
        now_t = (now_dt or datetime.now()).time()

        if bool(self.global_trading_hours.get("enabled", False)):
            g_start = str(self.global_trading_hours.get("start", "00:00"))
            g_end = str(self.global_trading_hours.get("end", "23:59"))
            if not _is_time_in_window(now_t, g_start, g_end):
                return False, f"SKIP_GLOBAL_TIME ({g_start}-{g_end})"

        sym_cfg = self.symbol_filters.get(symbol)
        if isinstance(sym_cfg, dict):
            if not bool(sym_cfg.get("enabled", True)):
                return False, "SKIP_SYMBOL_DISABLED"

            max_sp = _safe_float(sym_cfg.get("max_spread"), 99999.0)
            if spread_points > max_sp:
                return False, f"SKIP_SPREAD ({spread_points:.1f} > {max_sp:.1f})"

            if bool(sym_cfg.get("time_enabled", False)):
                s_start = str(sym_cfg.get("start", "00:00"))
                s_end = str(sym_cfg.get("end", "23:59"))
                if not _is_time_in_window(now_t, s_start, s_end):
                    return False, f"SKIP_SYMBOL_TIME ({s_start}-{s_end})"
        else:
            default_extra_max_spread = 25.0
            if spread_points > default_extra_max_spread:
                return (
                    False,
                    f"SKIP_EXTRA_SPREAD ({spread_points:.1f} > {default_extra_max_spread:.1f})",
                )

        return True, "OK"



# ==================== PORTABLE MT5 + BALE NOTIFICATIONS ====================

def _read_runtime_config() -> dict:
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def resolve_mt5_executable(cfg=None) -> tuple[str | None, bool]:
    """Return terminal executable and whether portable mode is requested."""
    data = _read_runtime_config()
    portable_enabled = bool(data.get("portable_mt5_enabled", True))
    if portable_enabled:
        folder = str(data.get("portable_mt5_dir", "MT5") or "MT5")
        folder_path = folder if os.path.isabs(folder) else os.path.join(BASE_DIR, folder)
        exe = os.path.join(folder_path, "terminal64.exe")
        return (exe if os.path.isfile(exe) else None), True
    configured = (getattr(cfg, "mt5_terminal_path", "") or data.get("mt5_terminal_path", "")).strip()
    if configured and os.path.isdir(configured):
        configured = os.path.join(configured, "terminal64.exe")
    return (configured if configured and os.path.isfile(configured) else None), False


def _portable_mt5_process_running(exe: str) -> bool:
    """Check whether this exact terminal executable is already running."""
    try:
        import psutil
        target = os.path.normcase(os.path.realpath(exe))
        for proc in psutil.process_iter(["name", "exe"]):
            try:
                proc_exe = proc.info.get("exe")
                if proc_exe and os.path.normcase(os.path.realpath(proc_exe)) == target:
                    return True
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
        return False
    except ImportError:
        return bool(_MT5_PROCESS is not None and _MT5_PROCESS.poll() is None)


def _claim_mt5_single_instance(exe: str) -> bool:
    """Cross-process Windows mutex: only one Python process may launch this MT5."""
    global _MT5_MUTEX_HANDLE, _MT5_MUTEX_NAME
    if _MT5_MUTEX_HANDLE is not None:
        return True  # this Python process already owns the launch gate
    if os.name != "nt":
        return not _portable_mt5_process_running(exe)
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        digest = hashlib.sha256(os.path.normcase(os.path.realpath(exe)).encode("utf-8")).hexdigest()[:20]
        mutex_name = "Local\\DarkPoint_MT5_" + digest
        handle = kernel32.CreateMutexW(None, False, mutex_name)
        if not handle:
            logger.warning("ساخت قفل سراسری MT5 ناموفق بود؛ بررسی پردازش جایگزین اجرا می‌شود.")
            return not _portable_mt5_process_running(exe)
        if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
            kernel32.CloseHandle(handle)
            return False
        _MT5_MUTEX_HANDLE = handle  # keep handle alive for the lifetime of this process
        _MT5_MUTEX_NAME = mutex_name
        return True
    except Exception as exc:
        logger.warning("قفل تک‌نمونه MT5 در دسترس نیست: %s", exc)
        return not _portable_mt5_process_running(exe)


def ensure_mt5_connection(cfg=None, timeout: float = 35.0, allow_launch: bool = True) -> bool:
    """Connect to MT5. Only the scanner worker may launch the terminal; GUI is attach-only."""
    global _MT5_PROCESS
    with _MT5_CONNECT_LOCK:
        if mt5.terminal_info() is not None and mt5.account_info() is not None:
            return True

        exe, portable = resolve_mt5_executable(cfg)
        if not exe:
            if portable:
                logger.error(
                    "ترمینال پرتابل پیدا نشد؛ فایل‌های MT5 را داخل پوشه %s قرار دهید.",
                    os.path.join(BASE_DIR, "MT5"),
                )
            else:
                logger.error("مسیر terminal64.exe در تنظیمات معتبر نیست.")
            return False

        try:
            # The GUI polls positions frequently. It must NEVER start/restart MT5.
            # If the user closes the terminal, GUI polling simply reports no connection.
            if not allow_launch and not _portable_mt5_process_running(exe):
                logger.info("MT5 بسته است؛ GUI اجازه راه‌اندازی مجدد ترمینال را ندارد.")
                return False

            auto_launch = bool(_read_runtime_config().get("auto_launch_portable_mt5", True))
            if portable and auto_launch and allow_launch:
                may_launch = _claim_mt5_single_instance(exe)
                if may_launch:
                    if not _portable_mt5_process_running(exe):
                        _MT5_PROCESS = subprocess.Popen(
                            [exe, "/portable"], cwd=os.path.dirname(exe),
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        )
                        logger.info("یک نمونه MT5 پرتابل اجرا شد: %s", exe)
                    else:
                        logger.info("MT5 پرتابل از قبل باز است؛ به همان نمونه متصل می‌شویم.")
                else:
                    logger.info("پردازش دیگری در حال راه‌اندازی همین MT5 است؛ نمونه دوم اجرا نمی‌شود.")
                    wait_deadline = time.monotonic() + min(timeout, 25.0)
                    while time.monotonic() < wait_deadline and not _portable_mt5_process_running(exe):
                        time.sleep(0.25)
                    if not _portable_mt5_process_running(exe):
                        logger.error("نمونه اول MT5 در زمان مجاز اجرا نشد؛ از اجرای نمونه دوم خودداری شد.")
                        return False

            deadline = time.monotonic() + timeout
            last_error = None
            while time.monotonic() < deadline:
                if mt5.initialize(path=exe, timeout=5000):
                    logger.info("MT5 متصل شد | مسیر=%s | Portable=%s", exe, portable)
                    return True
                last_error = mt5.last_error()
                time.sleep(1.0)
            logger.error("اتصال Python به MT5 ناموفق بود: %s", last_error)
            return False
        except Exception as exc:
            logger.exception("خطا در راه‌اندازی MT5: %s", exc)
            return False


class BaleNotifier:
    """One-way notifications only. It never returns data to or controls the trading engine."""
    def __init__(self):
        self.last_error = None
        self._in_flight: set[str] = set()
        self._lock = threading.Lock()

    def send_async(self, message: str, kind: str = "general", on_success=None) -> bool:
        key = str(hash((message, kind)))
        with self._lock:
            if key in self._in_flight:
                return False
            self._in_flight.add(key)

        def worker():
            try:
                for attempt in range(5):
                    if self.send(message, kind=kind):
                        if on_success:
                            try:
                                on_success()
                            except Exception as exc:
                                logger.warning("ثبت تأیید ارسال بله ناموفق بود: %s", exc)
                        return
                    if attempt < 4:
                        time.sleep(2.0)
            finally:
                with self._lock:
                    self._in_flight.discard(key)

        threading.Thread(target=worker, name="DarkPoint-Bale", daemon=True).start()
        return True

    def send(self, message: str, kind: str = "general") -> bool:
        cfg = _read_runtime_config()
        if not bool(cfg.get("bale_enabled", True)):
            return False
        token = str(cfg.get("bale_bot_token", "") or "").strip()
        chat_id = str(cfg.get("bale_chat_id", "") or "").strip()
        if not token or not chat_id:
            logger.warning("ارسال بله فعال است اما Bale token یا chat_id در dp_gui_config.json خالی است.")
            return False
        if kind == "open" and not bool(cfg.get("bale_notify_open", True)):
            return False
        if kind == "close" and not bool(cfg.get("bale_notify_close", True)):
            return False
        if kind == "signal" and not bool(cfg.get("bale_notify_signal", False)):
            return False
        url = f"https://tapi.bale.ai/bot{token}/sendMessage"
        payload = urllib.parse.urlencode({"chat_id": chat_id, "text": message}).encode("utf-8")
        try:
            req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/x-www-form-urlencoded"}, method="POST")
            with urllib.request.urlopen(req, timeout=8) as response:
                body = response.read(4096).decode("utf-8", errors="replace")
                ok = 200 <= response.status < 300 and ('"ok":true' in body.replace(" ", "").lower())
                if not ok:
                    logger.warning("پاسخ API بله موفق نبود: %s", body[:300])
                return ok
        except Exception as exc:
            # Notification failure must never block, reject, or alter a trade.
            self.last_error = str(exc)
            logger.warning("ارسال اعلان بله ناموفق بود (بدون اثر بر معامله): %s", exc)
            return False


BALE = BaleNotifier()


# ==================== SECTION: market_data.py ====================

import os
from datetime import datetime
import MetaTrader5 as mt5


class MarketDataProvider:
    def __init__(self, terminal_path: str | None = None):
        self.terminal_path = terminal_path
        self._rates_cache: dict[tuple[str, str, int], object] = {}

    def connect(self) -> bool:
        return ensure_mt5_connection(self)

    def shutdown(self) -> None:
        mt5.shutdown()

    def ensure_symbol(self, symbol: str) -> bool:
        info = mt5.symbol_info(symbol)
        if info is None:
            return False
        if not info.visible:
            return mt5.symbol_select(symbol, True)
        return True

    def get_spread_points(self, symbol: str) -> float | None:
        info = mt5.symbol_info(symbol)
        tick = mt5.symbol_info_tick(symbol)
        if info is None or tick is None or info.point <= 0:
            return None
        return round((tick.ask - tick.bid) / info.point, 2)

    def get_account_equity_or_balance(self, fallback_balance: float = 10000.0) -> float:
        acc = mt5.account_info()
        if acc is None:
            return fallback_balance
        val = float(acc.equity) if float(acc.equity) > 0 else float(acc.balance)
        return val if val > 0 else fallback_balance

    def get_symbol_lot_specs(self, symbol: str) -> dict[str, float]:
        info = mt5.symbol_info(symbol)
        if info is None:
            return {
                "volume_min": 0.01,
                "volume_max": 100.0,
                "volume_step": 0.01,
                "trade_contract_size": 1.0,
                "trade_tick_size": 0.0,
                "trade_tick_value": 0.0,
                "trade_tick_value_loss": 0.0,
                "point": 0.01,
                "digits": 2,
            }
        return {
            "volume_min": float(info.volume_min) if info.volume_min > 0 else 0.01,
            "volume_max": float(info.volume_max) if info.volume_max > 0 else 100.0,
            "volume_step": float(info.volume_step) if info.volume_step > 0 else 0.01,
            "trade_contract_size": float(info.trade_contract_size) if info.trade_contract_size > 0 else 1.0,
            "trade_tick_size": float(getattr(info, "trade_tick_size", 0.0) or 0.0),
            "trade_tick_value": float(getattr(info, "trade_tick_value", 0.0) or 0.0),
            "trade_tick_value_loss": float(getattr(info, "trade_tick_value_loss", 0.0) or 0.0),
            "point": float(info.point) if info.point > 0 else 0.01,
            "digits": int(info.digits),
        }

    def get_rates(self, symbol: str, tf_label: str, tf_mt5: int, count: int):
        rates = mt5.copy_rates_from_pos(symbol, tf_mt5, 0, count)
        if rates is None or len(rates) == 0:
            return None

        last_bar_time = int(rates[-1]["time"])
        cache_key = (symbol, tf_label, last_bar_time)
        self._rates_cache[cache_key] = rates
        return rates

    @staticmethod
    def calc_atr_wilder(rates, period: int = 14) -> tuple[float, str]:
        """
        محاسبه ATR استاندارد متاتریدر (Wilder Smoothing) روی کندل‌های بسته‌شده (بدون کندل جاری)
        """
        if rates is None or len(rates) < period + 2:
            return 0.0, ""

        closed_rates = rates[:-1]
        trs = []
        for i in range(1, len(closed_rates)):
            high = float(closed_rates[i]["high"])
            low = float(closed_rates[i]["low"])
            prev_close = float(closed_rates[i - 1]["close"])
            tr = max(high - low, abs(high - prev_close), abs(low - prev_close))
            trs.append(tr)

        if len(trs) < period:
            return 0.0, ""

        atr = sum(trs[:period]) / period
        for tr in trs[period:]:
            atr = ((atr * (period - 1)) + tr) / period

        bar_dt = datetime.fromtimestamp(int(closed_rates[-1]["time"])).strftime("%Y.%m.%d %H:%M")
        return float(atr), bar_dt



# ==================== SECTION: risk_manager.py ====================

from dataclasses import dataclass


@dataclass
class RiskPlan:
    symbol: str
    direction: str
    entry_price: float
    atr: float
    initial_sl: float
    tp1: float
    tp2: float
    tp3: float
    tp2_trail_trigger: float
    tp2_locked_sl: float
    risk_amount_usd: float
    lot_size: float
    sl_distance: float


def simulate_stepped_trade(
    direction: str,
    entry: float,
    atr: float,
    highs: list[float],
    lows: list[float],
    start_eval_idx: int,
    end_eval_idx: int,
    sl_atr_mult: float,
    tp1_atr_mult: float,
    tp2_atr_mult: float,
    tp2_lock_r: float,
    count_tp1_as_win: bool = True,
    tp3_atr_mult: float | None = None,
) -> str:
    if atr <= 0 or end_eval_idx <= start_eval_idx:
        return "OPEN/NONE"

    risk_dist = sl_atr_mult * atr
    if risk_dist <= 0:
        return "OPEN/NONE"

    tp1_dist = tp1_atr_mult * atr
    tp2_dist = tp2_atr_mult * atr
    tp3_dist = (
        tp3_atr_mult if tp3_atr_mult is not None else max(tp2_atr_mult * 1.5, tp2_atr_mult + 1.0)
    ) * atr
    lock_dist = tp2_lock_r * risk_dist

    reached_tp1 = False
    reached_tp2 = False
    reached_tp3 = False

    if direction == "BUY":
        sl = entry - risk_dist
        tp1 = entry + tp1_dist
        tp2 = entry + tp2_dist
        tp3 = entry + tp3_dist
        locked_sl = entry + lock_dist

        for j in range(start_eval_idx, end_eval_idx + 1):
            if lows[j] <= sl:
                if reached_tp3:
                    return "WIN_TP3_TRAIL"
                if reached_tp2:
                    return "WIN_TP2_TRAIL"
                if reached_tp1:
                    return "WIN_TP1_BE" if count_tp1_as_win else "BREAKEVEN"
                return "LOSS"

            if highs[j] >= tp3:
                reached_tp3 = True
                reached_tp2 = True
                reached_tp1 = True
                sl = max(sl, tp2)
            elif highs[j] >= tp2:
                reached_tp2 = True
                reached_tp1 = True
                sl = max(sl, locked_sl)
            elif highs[j] >= tp1:
                reached_tp1 = True
                sl = max(sl, entry)

        if reached_tp3:
            return "WIN_TP3_TRAIL"
        if reached_tp2:
            return "WIN_TP2_TRAIL"
        if reached_tp1 and count_tp1_as_win:
            return "WIN_TP1_BE"
        return "OPEN/NONE"

    else:
        sl = entry + risk_dist
        tp1 = entry - tp1_dist
        tp2 = entry - tp2_dist
        tp3 = entry - tp3_dist
        locked_sl = entry - lock_dist

        for j in range(start_eval_idx, end_eval_idx + 1):
            if highs[j] >= sl:
                if reached_tp3:
                    return "WIN_TP3_TRAIL"
                if reached_tp2:
                    return "WIN_TP2_TRAIL"
                if reached_tp1:
                    return "WIN_TP1_BE" if count_tp1_as_win else "BREAKEVEN"
                return "LOSS"

            if lows[j] <= tp3:
                reached_tp3 = True
                reached_tp2 = True
                reached_tp1 = True
                sl = min(sl, tp2)
            elif lows[j] <= tp2:
                reached_tp2 = True
                reached_tp1 = True
                sl = min(sl, locked_sl)
            elif lows[j] <= tp1:
                reached_tp1 = True
                sl = min(sl, entry)

        if reached_tp3:
            return "WIN_TP3_TRAIL"
        if reached_tp2:
            return "WIN_TP2_TRAIL"
        if reached_tp1 and count_tp1_as_win:
            return "WIN_TP1_BE"
        return "OPEN/NONE"


class RiskManager:
    def __init__(self, cfg: EngineConfig):
        self.cfg = cfg

    def build_plan(
        self,
        symbol: str,
        direction: str,
        entry_price: float,
        atr: float,
        account_balance: float,
        lot_specs: dict[str, float],
    ) -> RiskPlan:
        rm_cfg = self.cfg.risk_management if isinstance(self.cfg.risk_management, dict) else {}
        targets_cfg = rm_cfg.get("targets") if isinstance(rm_cfg.get("targets"), dict) else {}
        sl_cfg = rm_cfg.get("stop_loss") if isinstance(rm_cfg.get("stop_loss"), dict) else {}

        sl_mult = float(sl_cfg.get("sl_atr_mult", self.cfg.eval_sl_atr))
        tp1_mult = float(targets_cfg.get("tp1_atr_mult", self.cfg.tp1_atr_mult))
        tp2_mult = float(targets_cfg.get("tp2_atr_mult", self.cfg.tp2_atr_mult))
        tp3_mult = float(targets_cfg.get("tp3_atr_mult", self.cfg.tp3_atr_mult))

        sl_dist = max(sl_mult * atr, 1e-9)
        tp1_dist = tp1_mult * atr
        tp2_dist = tp2_mult * atr
        tp3_dist = tp3_mult * atr
        lock_dist = self.cfg.tp2_lock_r * sl_dist

        if direction == "BUY":
            initial_sl = entry_price - sl_dist
            tp1 = entry_price + tp1_dist
            tp2 = entry_price + tp2_dist
            tp3 = entry_price + tp3_dist
            tp2_locked_sl = entry_price + lock_dist
        else:
            initial_sl = entry_price + sl_dist
            tp1 = entry_price - tp1_dist
            tp2 = entry_price - tp2_dist
            tp3 = entry_price - tp3_dist
            tp2_locked_sl = entry_price - lock_dist

        risk_pct = min(max(self.cfg.max_risk_percent_per_trade, 0.01), 10.0)
        risk_amount_usd = account_balance * (risk_pct / 100.0)

        # Convert price distance to account-currency loss using the symbol's
        # tick economics. Contract-size approximation is unsafe for CFDs/FX.
        tick_size = float(lot_specs.get("trade_tick_size", 0.0) or 0.0)
        tick_value = float(
            lot_specs.get("trade_tick_value_loss", 0.0)
            or lot_specs.get("trade_tick_value", 0.0)
            or 0.0
        )
        if tick_size <= 0 or tick_value <= 0:
            lot_size = 0.0
            loss_per_lot = 0.0
        else:
            loss_per_lot = (sl_dist / tick_size) * tick_value
            raw_lot = (risk_amount_usd / loss_per_lot) if loss_per_lot > 0 else 0.0
            step = float(lot_specs.get("volume_step", 0.01) or 0.01)
            vmin = float(lot_specs.get("volume_min", 0.01) or 0.01)
            vmax = float(lot_specs.get("volume_max", 100.0) or 100.0)
            if step <= 0 or vmin <= 0 or vmax < vmin or raw_lot <= 0:
                lot_size = 0.0
            else:
                # Preserve the configured minimum lot. It is accepted only when
                # its actual stop-loss exposure remains within MAX_RISK.
                steps_count = int(raw_lot / step)
                lot_size = max(vmin, min(vmax, steps_count * step))
                lot_size = round(lot_size, 8)
                actual_risk = loss_per_lot * lot_size
                if actual_risk > risk_amount_usd + 1e-8:
                    lot_size = 0.0
        digits = int(lot_specs.get("digits", 2))

        return RiskPlan(
            symbol=symbol,
            direction=direction,
            entry_price=round(entry_price, digits),
            atr=atr,
            initial_sl=round(initial_sl, digits),
            tp1=round(tp1, digits),
            tp2=round(tp2, digits),
            tp3=round(tp3, digits),
            tp2_trail_trigger=round(tp2, digits),
            tp2_locked_sl=round(tp2_locked_sl, digits),
            risk_amount_usd=round(risk_amount_usd, 2),
            lot_size=lot_size,
            sl_distance=sl_dist,
        )



# ==================== SECTION: signal_logic.py ====================

from dataclasses import dataclass
from datetime import datetime


@dataclass
class TradeSignal:
    symbol: str
    timeframe: str
    signal_time: str
    direction: str  # "BUY" یا "SELL"
    variant: str    # "1" یا "B1"
    entry_price: float
    atr: float
    atr_bar_time: str
    wins: int
    signals: int
    hit_rate: float
    spread_points: float
    lookback_bars: int


@dataclass
class VariantStats:
    variant: str
    wins: int
    signals: int
    hit_rate: float


def _ema(values: list[float], period: int) -> list[float]:
    n = len(values)
    if n == 0 or period <= 0:
        return []
    k = 2.0 / (period + 1.0)
    one_minus_k = 1.0 - k
    out = [0.0] * n
    prev = values[0]
    out[0] = prev
    for i in range(1, n):
        prev = values[i] * k + prev * one_minus_k
        out[i] = prev
    return out


def calc_macd(closes: list[float], fast: int = 12, slow: int = 26, signal: int = 9):
    if len(closes) < slow + signal + 3:
        return [], [], []
    ema_fast = _ema(closes, fast)
    ema_slow = _ema(closes, slow)
    macd_line = [f - s for f, s in zip(ema_fast, ema_slow)]
    signal_line = _ema(macd_line, signal)
    hist = [m - s for m, s in zip(macd_line, signal_line)]
    return macd_line, signal_line, hist


def calc_ema(values: list[float], period: int = 26) -> list[float]:
    """EMA used by the DarkPoint trend filter."""
    return _ema(values, period)


def _calc_wilder_atr_series(
    highs: list[float], lows: list[float], closes: list[float], period: int
) -> list[float]:
    n = len(closes)
    if n == 0 or period <= 0 or len(highs) != n or len(lows) != n:
        return []

    tr = [0.0] * n
    tr[0] = max(0.0, highs[0] - lows[0])
    for i in range(1, n):
        hl = highs[i] - lows[i]
        hc = abs(highs[i] - closes[i - 1])
        lc = abs(lows[i] - closes[i - 1])
        tr[i] = max(hl, hc, lc)

    atr_series = [0.0] * n
    if n < period:
        return atr_series

    seed = sum(tr[:period]) / period
    atr_series[period - 1] = seed
    inv_p = 1.0 / period
    mult = (period - 1) * inv_p
    prev = seed
    for i in range(period, n):
        prev = prev * mult + tr[i] * inv_p
        atr_series[i] = prev

    return atr_series


class ReversalSignalEngine:
    def __init__(self, cfg: EngineConfig, data_provider: MarketDataProvider):
        self.cfg = cfg
        self.dp = data_provider

    def _is_bull_entry(
        self,
        macd_line: list[float],
        signal_line: list[float],
        ema_line: list[float],
        closes: list[float],
        idx: int,
    ) -> bool:
        # Closed-candle MACD main/signal crossover + zero-line + EMA26 trend filter.
        return (
            idx >= 2
            and macd_line[idx - 1] <= signal_line[idx - 1]
            and macd_line[idx] > signal_line[idx]
            and macd_line[idx] > 0.0
            and closes[idx] > ema_line[idx]
            and ema_line[idx] > ema_line[idx - 1]
        )

    def _is_bear_entry(
        self,
        macd_line: list[float],
        signal_line: list[float],
        ema_line: list[float],
        closes: list[float],
        idx: int,
    ) -> bool:
        # Closed-candle bearish crossover + zero-line + EMA26 trend filter.
        return (
            idx >= 2
            and macd_line[idx - 1] >= signal_line[idx - 1]
            and macd_line[idx] < signal_line[idx]
            and macd_line[idx] < 0.0
            and closes[idx] < ema_line[idx]
            and ema_line[idx] < ema_line[idx - 1]
        )

    def classify_variant(self, hist: list[float], direction: str, idx: int) -> str:
        win_start = max(1, idx - 14)
        step_sum = 0.0
        step_cnt = 0
        for k in range(win_start, idx + 1):
            step_sum += abs(hist[k] - hist[k - 1])
            step_cnt += 1
        avg_step = (step_sum / step_cnt) if step_cnt > 0 else 0.0
        current_step = abs(hist[idx] - hist[idx - 1])

        strong_step = avg_step > 0.0 and current_step >= (self.cfg.b1_hist_step_mult * avg_step)

        if not self.cfg.b1_require_zero_cross_or_extreme:
            return "B1" if strong_step else "1"

        if direction == "BUY":
            zone_ok = (hist[idx - 1] < 0.0) or (hist[idx - 1] <= 0.0 < hist[idx])
        else:
            zone_ok = (hist[idx - 1] > 0.0) or (hist[idx - 1] >= 0.0 > hist[idx])

        return "B1" if (strong_step and zone_ok) else "1"

    def evaluate_timeframe_variants(
        self, symbol: str, tf_label: str, tf_mt5: int, spread: float
    ) -> tuple[dict[str, VariantStats], dict[str, TradeSignal]]:
        bars_to_scan = self.cfg.get_lookback_bars(symbol)
        rates = self.dp.get_rates(symbol, tf_label, tf_mt5, bars_to_scan)
        if rates is None or len(rates) < 60:
            return {}, {}

        opens = [float(r["open"]) for r in rates]
        highs = [float(r["high"]) for r in rates]
        lows = [float(r["low"]) for r in rates]
        closes = [float(r["close"]) for r in rates]
        times = [int(r["time"]) for r in rates]

        macd_line, signal_line, hist = calc_macd(
            closes, self.cfg.macd_fast, self.cfg.macd_slow, self.cfg.macd_signal
        )
        if len(hist) != len(closes):
            return {}, {}

        ema_period = int(getattr(self.cfg, "ema_period", 26))
        ema_line = calc_ema(closes, ema_period)
        if len(ema_line) != len(closes):
            return {}, {}

        atr_series = _calc_wilder_atr_series(highs, lows, closes, self.cfg.atr_period)
        if len(atr_series) != len(closes):
            return {}, {}

        start_idx = max(
            self.cfg.macd_slow + self.cfg.macd_signal + 2,
            self.cfg.atr_period + 2,
            ema_period + 2,
        )
        last_closed_idx = len(closes) - 2

        counts = {
            "1": {"wins": 0, "signals": 0},
            "B1": {"wins": 0, "signals": 0},
        }

        for idx in range(start_idx, last_closed_idx):
            is_buy = self._is_bull_entry(macd_line, signal_line, ema_line, closes, idx)
            is_sell = self._is_bear_entry(macd_line, signal_line, ema_line, closes, idx)
            if not (is_buy or is_sell):
                continue

            direction = "BUY" if is_buy else "SELL"
            variant = self.classify_variant(hist, direction, idx)

            local_atr = atr_series[idx]
            if local_atr <= 0.0:
                continue

            entry = closes[idx]
            end_idx = min(last_closed_idx, idx + self.cfg.eval_forward_bars)
            if end_idx <= idx:
                continue

            outcome = simulate_stepped_trade(
                direction=direction,
                entry=entry,
                atr=local_atr,
                highs=highs,
                lows=lows,
                start_eval_idx=idx + 1,
                end_eval_idx=end_idx,
                sl_atr_mult=self.cfg.eval_sl_atr,
                tp1_atr_mult=self.cfg.tp1_atr_mult,
                tp2_atr_mult=self.cfg.tp2_atr_mult,
                tp2_lock_r=self.cfg.tp2_lock_r,
                count_tp1_as_win=self.cfg.count_tp1_as_win,
                tp3_atr_mult=getattr(self.cfg, "tp3_atr_mult", None),
            )

            if outcome != "OPEN/NONE":
                counts[variant]["signals"] += 1
                if outcome.startswith("WIN"):
                    counts[variant]["wins"] += 1

        stats: dict[str, VariantStats] = {}
        for var_name, c in counts.items():
            hr = round((c["wins"] / c["signals"]) * 100.0, 2) if c["signals"] > 0 else 0.0
            stats[var_name] = VariantStats(
                variant=var_name,
                wins=c["wins"],
                signals=c["signals"],
                hit_rate=hr,
            )

        signals_now: dict[str, TradeSignal] = {}
        last_dir = None
        if self._is_bull_entry(macd_line, signal_line, ema_line, closes, last_closed_idx):
            last_dir = "BUY"
        elif self._is_bear_entry(macd_line, signal_line, ema_line, closes, last_closed_idx):
            last_dir = "SELL"

        if last_dir is not None:
            atr_now = atr_series[last_closed_idx]
            if atr_now > 0.0:
                var_now = self.classify_variant(hist, last_dir, last_closed_idx)
                st = stats[var_now]
                sig_time = datetime.fromtimestamp(times[last_closed_idx]).strftime("%Y.%m.%d %H:%M")
                atr_bar_time = datetime.fromtimestamp(times[last_closed_idx]).strftime("%Y.%m.%d %H:%M")
                signals_now[var_now] = TradeSignal(
                    symbol=symbol,
                    timeframe=tf_label,
                    signal_time=sig_time,
                    direction=last_dir,
                    variant=var_now,
                    entry_price=closes[last_closed_idx],
                    atr=atr_now,
                    atr_bar_time=atr_bar_time,
                    wins=st.wins,
                    signals=st.signals,
                    hit_rate=st.hit_rate,
                    spread_points=spread,
                    lookback_bars=len(closes),
                )

        return stats, signals_now

    def evaluate_best_timeframe(
        self, symbol: str
    ) -> tuple[TradeSignal | None, dict[str, dict[str, VariantStats]]]:
        if not self.dp.ensure_symbol(symbol):
            return None, {}

        spread = self.dp.get_spread_points(symbol)
        if spread is None:
            return None, {}

        all_stats: dict[str, dict[str, VariantStats]] = {}
        tf_signals: dict[str, dict[str, TradeSignal]] = {}
        candidates: list[tuple[str, str, float, int, int]] = []

        for tf_label, tf_mt5 in self.cfg.candidate_timeframes.items():
            v_stats, v_sigs = self.evaluate_timeframe_variants(symbol, tf_label, tf_mt5, spread)
            if not v_stats:
                continue
            all_stats[tf_label] = v_stats
            tf_signals[tf_label] = v_sigs

            for var_name, st in v_stats.items():
                if st.signals >= self.cfg.min_eval_signals:
                    candidates.append((tf_label, var_name, st.hit_rate, st.wins, st.signals))

        if not candidates:
            return None, all_stats

        best_tf, best_var, _, _, _ = max(candidates, key=lambda item: (item[2], item[3], item[4]))
        return tf_signals.get(best_tf, {}).get(best_var), all_stats



# ==================== SECTION: signal_logger.py ====================

import csv
from dataclasses import asdict
from datetime import datetime
import json
import os


CSV_COLUMNS = [
    "logged_at",
    "signal_time",
    "symbol",
    "timeframe",
    "variant",
    "direction",
    "entry_price",
    "atr",
    "lookback_bars",
    "wins",
    "signals",
    "hit_rate",
    "spread_points",
    "status",
    "lot_size",
    "risk_amount_usd",
    "initial_sl",
    "tp1",
    "tp2",
    "tp2_locked_sl",
]


class SignalLogger:
    def __init__(self, cfg: EngineConfig):
        self.cfg = cfg
        os.makedirs(self.cfg.log_dir, exist_ok=True)
        self.csv_path = os.path.join(self.cfg.log_dir, self.cfg.csv_log_file)
        self.json_path = os.path.join(self.cfg.log_dir, self.cfg.json_log_file)

    def log_pass_signal(self, sig: TradeSignal, plan: RiskPlan, status: str = "PASS") -> dict:
        record = {
            "logged_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "signal_time": sig.signal_time,
            "symbol": sig.symbol,
            "timeframe": sig.timeframe,
            "variant": sig.variant,
            "direction": sig.direction,
            "entry_price": sig.entry_price,
            "atr": sig.atr,
            "lookback_bars": sig.lookback_bars,
            "wins": sig.wins,
            "signals": sig.signals,
            "hit_rate": sig.hit_rate,
            "spread_points": sig.spread_points,
            "status": status,
            "lot_size": plan.lot_size,
            "risk_amount_usd": plan.risk_amount_usd,
            "initial_sl": plan.initial_sl,
            "tp1": plan.tp1,
            "tp2": plan.tp2,
            "tp2_locked_sl": plan.tp2_locked_sl,
            "risk_plan_detail": asdict(plan),
        }

        if not self.cfg.log_enabled:
            return record

        file_exists = os.path.exists(self.csv_path) and os.path.getsize(self.csv_path) > 0
        with open(self.csv_path, "a", newline="", encoding="utf-8-sig") as f_csv:
            writer = csv.DictWriter(f_csv, fieldnames=CSV_COLUMNS)
            if not file_exists:
                writer.writeheader()
            writer.writerow({col: record.get(col) for col in CSV_COLUMNS})

        with open(self.json_path, "a", encoding="utf-8") as f_json:
            f_json.write(json.dumps(record, ensure_ascii=False) + "\n")

        return record



# ==================== SECTION: trade_executor.py ====================

from dataclasses import dataclass
import logging
import math
import json
import os
import subprocess
import time
import urllib.parse
import urllib.request
import MetaTrader5 as mt5


logger = logging.getLogger("dp_engine.executor")


@dataclass
class ManagedPosition:
    ticket: int
    symbol: str
    direction: str  # "BUY" or "SELL"
    volume: float
    entry_price: float
    initial_sl: float
    tp1: float
    tp2: float
    tp3: float
    atr: float
    be_done: bool = False
    init_trail_active: bool = False
    trail_step: int = 0
    original_volume: float = 0.0
    tp1_done: bool = False
    tp2_done: bool = False


class TradeExecutor:
    def __init__(
        self,
        cfg: EngineConfig | None = None,
        magic: int | None = None,
        deviation: int | None = None,
    ):
        self.cfg = cfg if cfg is not None else EngineConfig()
        if magic is not None:
            self.cfg.order_magic = int(magic)
        if deviation is not None:
            self.cfg.order_deviation = int(deviation)
        self.managed: dict[int, ManagedPosition] = {}
        self.state_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs", "managed_positions.json")
        self._managed_state = self._load_managed_state()

    def _load_managed_state(self) -> dict:
        try:
            with open(self.state_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _save_managed_state(self) -> None:
        try:
            os.makedirs(os.path.dirname(self.state_path), exist_ok=True)
            payload = {
                str(ticket): {
                    "original_volume": mp.original_volume or mp.volume,
                    "tp1_done": mp.tp1_done,
                    "tp2_done": mp.tp2_done,
                    "atr": mp.atr,
                    "tp1": mp.tp1,
                    "tp2": mp.tp2,
                    "tp3": mp.tp3,
                    "entry_price": mp.entry_price,
                    "initial_sl": mp.initial_sl,
                    "direction": mp.direction,
                    "be_done": mp.be_done,
                    "init_trail_active": mp.init_trail_active,
                    "trail_step": mp.trail_step,
                }
                for ticket, mp in self.managed.items()
            }
            tmp = self.state_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self.state_path)
        except Exception as exc:
            logger.warning("ذخیره وضعیت مدیریت پوزیشن ناموفق بود: %s", exc)

    def _close_partial(self, pos, mp: ManagedPosition, pct: float) -> bool:
        info = mt5.symbol_info(mp.symbol)
        tick = mt5.symbol_info_tick(mp.symbol)
        if info is None or tick is None:
            return False
        step = float(info.volume_step) if info.volume_step > 0 else 0.01
        vmin = float(info.volume_min) if info.volume_min > 0 else step
        original = mp.original_volume or float(pos.volume)
        raw_close = original * max(0.0, min(100.0, pct)) / 100.0
        close_volume = math.floor((raw_close + 1e-10) / step) * step
        close_volume = round(close_volume, 8)
        remaining = float(pos.volume) - close_volume
        if close_volume < vmin or remaining < -1e-8:
            return False
        # Do not leave an invalid dust position; defer this partial if broker min lot would be violated.
        if 1e-8 < remaining < vmin - 1e-8:
            return False
        is_buy_pos = pos.type == mt5.POSITION_TYPE_BUY
        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": mp.symbol,
            "position": int(pos.ticket),
            "volume": close_volume,
            "type": mt5.ORDER_TYPE_SELL if is_buy_pos else mt5.ORDER_TYPE_BUY,
            "price": float(tick.bid if is_buy_pos else tick.ask),
            "deviation": int(self.cfg.order_deviation),
            "magic": int(self.cfg.order_magic),
            "comment": "DP partial TP"[:31],
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": mt5.ORDER_FILLING_IOC,
        }
        result = mt5.order_send(request)
        if result is None or result.retcode != mt5.TRADE_RETCODE_DONE:
            logger.warning("خروج پله‌ای ناموفق | Ticket=%s | Result=%s", pos.ticket, getattr(result, "retcode", mt5.last_error()))
            return False
        executed_volume = float(getattr(result, "volume", close_volume) or close_volume)
        if executed_volume + max(1e-8, step * 1e-5) < close_volume:
            logger.warning("خروج پله‌ای ناقص بود؛ وضعیت برای تلاش مجدد حفظ شد | Ticket=%s", pos.ticket)
            return False
        mp.volume = max(0.0, float(pos.volume) - close_volume)
        return True

    def recover_plans_for_open_positions(
        self,
        cfg: EngineConfig | None = None,
        dp=None,
        rm: dict | None = None,
        balance: float | None = None,
    ) -> dict[int, ManagedPosition]:
        if cfg is not None:
            self.cfg = cfg
        if isinstance(rm, dict) and rm:
            self.cfg.risk_management = rm
        if balance is not None:
            try:
                self.cfg.default_account_balance = float(balance)
            except (TypeError, ValueError):
                pass

        self.recover_open_positions()
        return self.managed

    def _round_price(self, symbol: str, price: float) -> float:
        info = mt5.symbol_info(symbol)
        if info is None:
            return round(price, 5)
        tick_size = float(getattr(info, "trade_tick_size", 0.0) or 0.0)
        digits = int(getattr(info, "digits", 5) or 5)
        if tick_size > 0:
            steps = round(price / tick_size)
            return round(steps * tick_size, digits)
        return round(price, digits)

    def _normalize_volume(self, symbol: str, raw_lots: float) -> float:
        info = mt5.symbol_info(symbol)
        if info is None:
            return max(0.01, round(raw_lots, 2))
        vmin = float(info.volume_min)
        vmax = float(info.volume_max)
        vstep = float(info.volume_step) if info.volume_step > 0 else 0.01
        clamped = max(vmin, min(vmax, raw_lots))
        steps = math.floor(clamped / vstep)
        vol = max(vmin, steps * vstep)
        decimals = len(str(vstep).split(".")[1]) if "." in str(vstep) else 2
        return round(vol, decimals)

    def calculate_lot_size(self, symbol: str, sl_distance: float) -> float:
        """Legacy helper retained with the same strict tick-value/MAX_RISK rules."""
        if sl_distance <= 0:
            return 0.0
        acc = mt5.account_info()
        balance = float(acc.equity) if acc is not None and float(acc.equity) > 0 else self.cfg.default_account_balance
        info = mt5.symbol_info(symbol)
        if info is None:
            return 0.0
        tick_size = float(getattr(info, "trade_tick_size", 0.0) or 0.0)
        tick_value = float(getattr(info, "trade_tick_value_loss", 0.0) or getattr(info, "trade_tick_value", 0.0) or 0.0)
        if tick_size <= 0 or tick_value <= 0:
            return 0.0
        loss_per_lot = (sl_distance / tick_size) * tick_value
        if loss_per_lot <= 0:
            return 0.0
        risk_budget = balance * (float(self.cfg.max_risk_percent_per_trade) / 100.0)
        raw = risk_budget / loss_per_lot
        step = float(info.volume_step) if info.volume_step > 0 else 0.01
        vmin = float(info.volume_min) if info.volume_min > 0 else step
        vmax = float(info.volume_max) if info.volume_max > 0 else 100.0
        lots = max(vmin, min(vmax, math.floor(raw / step) * step))
        if loss_per_lot * lots > risk_budget + 1e-8:
            return 0.0
        return round(lots, 8)

    def _modify_sl_tp(self, ticket: int, symbol: str, new_sl: float, new_tp: float) -> bool:
        pos_list = mt5.positions_get(ticket=ticket)
        if not pos_list:
            return False
        pos = pos_list[0]

        rounded_sl = self._round_price(symbol, new_sl) if new_sl > 0 else float(pos.sl)
        rounded_tp = self._round_price(symbol, new_tp) if new_tp > 0 else float(pos.tp)

        info = mt5.symbol_info(symbol)
        point = float(info.point) if info and info.point > 0 else 1e-5
        if abs(rounded_sl - float(pos.sl)) < (point * 0.5) and abs(rounded_tp - float(pos.tp)) < (
            point * 0.5
        ):
            return False

        request = {
            "action": mt5.TRADE_ACTION_SLTP,
            "symbol": symbol,
            "position": ticket,
            "sl": rounded_sl,
            "tp": rounded_tp,
            "magic": self.cfg.order_magic,
        }
        result = mt5.order_send(request)
        if result is None or result.retcode != mt5.TRADE_RETCODE_DONE:
            err = result.retcode if result else mt5.last_error()
            logger.warning("خطا در تغییر SL/TP تیکت %d (%s): %s", ticket, symbol, err)
            return False
        return True

    def open_trade(
        self,
        symbol: str,
        direction: str,
        entry_price: float,
        atr: float,
        comment_suffix: str = "",
    ) -> int | None:
        if not self.cfg.live_trading_enabled or atr <= 0:
            return None
        info = mt5.symbol_info(symbol)
        acc = mt5.account_info()
        if info is None or acc is None:
            return None
        specs = {
            "trade_tick_size": float(getattr(info, "trade_tick_size", 0.0) or 0.0),
            "trade_tick_value": float(getattr(info, "trade_tick_value", 0.0) or 0.0),
            "trade_tick_value_loss": float(getattr(info, "trade_tick_value_loss", 0.0) or 0.0),
            "volume_min": float(info.volume_min),
            "volume_max": float(info.volume_max),
            "volume_step": float(info.volume_step),
            "digits": int(info.digits),
        }
        plan = RiskManager(self.cfg).build_plan(
            symbol=symbol,
            direction=direction.upper(),
            entry_price=float(entry_price),
            atr=float(atr),
            account_balance=float(acc.equity if acc.equity > 0 else acc.balance),
            lot_specs=specs,
        )
        ok, message = self.send_order_from_plan(plan, comment=f"{self.cfg.order_comment}{comment_suffix}")
        if not ok:
            logger.error("اجرای معامله از مسیر قدیمی ناموفق بود: %s", message)
            return None
        matches = [ticket for ticket, mp in self.managed.items() if mp.symbol == symbol and mp.direction == direction.upper()]
        return matches[-1] if matches else None

    def send_order_from_plan(self, plan, comment: str = "") -> tuple[bool, str]:
        """Submit a market order using a previously risk-checked RiskPlan."""
        if not self.cfg.live_trading_enabled:
            return False, "معاملات زنده غیرفعال است."
        if not plan or float(getattr(plan, "lot_size", 0.0)) <= 0:
            return False, "حجم معتبر نیست؛ مشخصات Tick یا سقف ریسک اجازه معامله نمی‌دهد."

        symbol = str(plan.symbol)
        info = mt5.symbol_info(symbol)
        tick = mt5.symbol_info_tick(symbol)
        if info is None or tick is None:
            return False, f"اطلاعات بازار برای {symbol} در دسترس نیست."
        if not info.visible and not mt5.symbol_select(symbol, True):
            return False, f"فعال‌سازی نماد {symbol} ناموفق بود."

        is_buy = str(plan.direction).upper() == "BUY"
        price = float(tick.ask if is_buy else tick.bid)
        sl_dist = float(plan.sl_distance)
        if price <= 0 or sl_dist <= 0:
            return False, "قیمت یا فاصله استاپ نامعتبر است."

        # Keep the ATR distances from the plan but anchor them to the executable price.
        tp1_dist = abs(float(plan.tp1) - float(plan.entry_price))
        tp2_dist = abs(float(plan.tp2) - float(plan.entry_price))
        tp3_dist = abs(float(plan.tp3) - float(plan.entry_price))
        if is_buy:
            sl = self._round_price(symbol, price - sl_dist)
            tp1 = self._round_price(symbol, price + tp1_dist)
            tp2 = self._round_price(symbol, price + tp2_dist)
            tp3 = self._round_price(symbol, price + tp3_dist)
            order_type = mt5.ORDER_TYPE_BUY
        else:
            sl = self._round_price(symbol, price + sl_dist)
            tp1 = self._round_price(symbol, price - tp1_dist)
            tp2 = self._round_price(symbol, price - tp2_dist)
            tp3 = self._round_price(symbol, price - tp3_dist)
            order_type = mt5.ORDER_TYPE_SELL

        volume = float(plan.lot_size)
        vmin = float(info.volume_min)
        vmax = float(info.volume_max)
        step = float(info.volume_step) if info.volume_step > 0 else 0.01
        if volume < vmin - 1e-9 or volume > vmax + 1e-9:
            return False, f"حجم {volume} خارج محدوده مجاز بروکر ({vmin} تا {vmax})."
        if abs(round(volume / step) * step - volume) > max(1e-8, step * 1e-5):
            return False, "حجم با گام حجمی نماد مطابقت ندارد."

        filling_candidates = []
        filling_mode = int(getattr(info, "filling_mode", 0) or 0)
        for mode in (mt5.ORDER_FILLING_IOC, mt5.ORDER_FILLING_FOK, mt5.ORDER_FILLING_RETURN):
            if mode not in filling_candidates:
                filling_candidates.append(mode)
        targets_cfg = self.cfg.risk_management.get("targets", {})
        server_tp3 = tp3 if bool(targets_cfg.get("tp3_enabled", True)) else 0.0
        request_base = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": symbol,
            "volume": volume,
            "type": order_type,
            "price": price,
            "sl": sl,
            "tp": server_tp3,
            "deviation": int(self.cfg.order_deviation),
            "magic": int(self.cfg.order_magic),
            "comment": (comment or self.cfg.order_comment)[:31],
            "type_time": mt5.ORDER_TIME_GTC,
        }
        last_error = None
        result = None
        for fill in filling_candidates:
            request = dict(request_base, type_filling=fill)
            check = mt5.order_check(request)
            if check is None:
                last_error = mt5.last_error()
                continue
            check_code = int(getattr(check, "retcode", 0) or 0)
            if check_code not in (0, mt5.TRADE_RETCODE_DONE):
                last_error = f"order_check retcode={check_code}: {getattr(check, 'comment', '')}"
                continue
            result = mt5.order_send(request)
            if result is not None and result.retcode == mt5.TRADE_RETCODE_DONE:
                break
            last_error = (result.retcode, getattr(result, "comment", "")) if result else mt5.last_error()
            result = None

        if result is None:
            return False, f"ارسال سفارش ناموفق بود: {last_error}"

        ticket = int(getattr(result, "order", 0) or getattr(result, "deal", 0) or 0)
        fill_price = float(getattr(result, "price", 0.0) or price)
        # Resolve the position ticket (important on netting/hedging accounts).
        positions = mt5.positions_get(symbol=symbol) or []
        matching = [p for p in positions if int(p.magic) == int(self.cfg.order_magic)]
        if matching:
            pos = max(matching, key=lambda x: int(x.time))
            ticket = int(pos.ticket)
            fill_price = float(pos.price_open)
        if ticket <= 0:
            return True, f"سفارش پذیرفته شد؛ شناسه سفارش={getattr(result, 'order', '-')}. بازیابی پوزیشن در چرخه بعد انجام می‌شود."

        self.managed[ticket] = ManagedPosition(
            ticket=ticket, symbol=symbol, direction="BUY" if is_buy else "SELL",
            volume=volume, entry_price=fill_price, initial_sl=sl,
            tp1=tp1, tp2=tp2, tp3=tp3, atr=float(plan.atr), original_volume=volume,
        )
        self._save_managed_state()
        BALE.send_async(
            f"🟢 DarkPoint | معامله باز شد\nنماد: {symbol}\nجهت: {plan.direction}\nحجم: {volume:.2f}\nورود: {fill_price:.5f}\nحد ضرر: {sl:.5f}\nهدف نهایی: {tp3:.5f}\nTicket: {ticket}",
            kind="open",
        )
        return True, f"سفارش ثبت شد | Ticket={ticket} | {symbol} {plan.direction} | Lot={volume:.4f} | Entry={fill_price:.5f}"

    def recover_open_positions(self, atr_lookup: dict[str, float] | None = None) -> int:
        if not self.cfg.recover_open_positions_on_start:
            return 0
        positions = mt5.positions_get()
        if not positions:
            return 0

        rm = self.cfg.risk_management
        sl_mult = max(0.05, float(rm.get("stop_loss", {}).get("sl_atr_mult", self.cfg.eval_sl_atr)))
        targets = rm.get("targets", {})
        tp1_mult = float(targets.get("tp1_atr_mult", self.cfg.tp1_atr_mult))
        tp2_mult = float(targets.get("tp2_atr_mult", self.cfg.tp2_atr_mult))
        tp3_mult = float(targets.get("tp3_atr_mult", self.cfg.tp3_atr_mult))

        recovered = 0
        for pos in positions:
            if int(pos.magic) != int(self.cfg.order_magic):
                continue
            ticket = int(pos.ticket)
            if ticket in self.managed:
                continue

            symbol = str(pos.symbol)
            is_buy = pos.type == mt5.POSITION_TYPE_BUY
            entry = float(pos.price_open)
            cur_sl = float(pos.sl)

            saved = self._managed_state.get(str(ticket), {})
            atr = float(saved.get("atr", 0.0) or (atr_lookup or {}).get(symbol, 0.0))
            if atr <= 0 and cur_sl > 0:
                atr = abs(entry - cur_sl) / sl_mult
            if atr <= 0:
                info = mt5.symbol_info(symbol)
                atr = (float(info.point) * 100.0) if info and info.point > 0 else 0.001

            if is_buy:
                calc_tp1 = self._round_price(symbol, entry + tp1_mult * atr)
                calc_tp2 = self._round_price(symbol, entry + tp2_mult * atr)
                calc_tp3 = self._round_price(symbol, entry + tp3_mult * atr)
            else:
                calc_tp1 = self._round_price(symbol, entry - tp1_mult * atr)
                calc_tp2 = self._round_price(symbol, entry - tp2_mult * atr)
                calc_tp3 = self._round_price(symbol, entry - tp3_mult * atr)
            tp1 = float(saved.get("tp1", calc_tp1))
            tp2 = float(saved.get("tp2", calc_tp2))
            tp3 = float(saved.get("tp3", calc_tp3))
            self.managed[ticket] = ManagedPosition(
                ticket=ticket,
                symbol=symbol,
                direction="BUY" if is_buy else "SELL",
                volume=float(pos.volume),
                entry_price=float(saved.get("entry_price", entry)),
                initial_sl=float(saved.get("initial_sl", cur_sl)),
                tp1=tp1,
                tp2=tp2,
                tp3=tp3,
                atr=atr,
                original_volume=float(saved.get("original_volume", pos.volume)),
                tp1_done=bool(saved.get("tp1_done", False)),
                tp2_done=bool(saved.get("tp2_done", False)),
                be_done=bool(saved.get("be_done", False)),
                init_trail_active=bool(saved.get("init_trail_active", False)),
                trail_step=int(saved.get("trail_step", 0)),
            )
            recovered += 1

        if recovered:
            logger.info("%d پوزیشن باز با Magic=%d بازیابی شد.", recovered, self.cfg.order_magic)
            self._save_managed_state()
        return recovered

    def _notify_closed_position(self, ticket: int, mp: ManagedPosition) -> None:
        """Send one final close report with net result and post-close account balance."""
        sent_path = os.path.join(BASE_DIR, "logs", "bale_closed_tickets.json")
        try:
            with open(sent_path, "r", encoding="utf-8") as f:
                sent = set(int(x) for x in json.load(f))
        except Exception:
            sent = set()
        if ticket in sent:
            return
        try:
            deals = mt5.history_deals_get(position=ticket)
            if deals is None:
                logger.warning("تاریخچه معامله برای گزارش بستن تیکت %s در دسترس نیست: %s", ticket, mt5.last_error())
                return
            # history_deals_get(position=ticket) is already scoped to this position; include every deal so broker-side SL/TP closes and entry commissions are counted.
            relevant = list(deals)
            close_entries = {getattr(mt5, "DEAL_ENTRY_OUT", 1), getattr(mt5, "DEAL_ENTRY_OUT_BY", 3), getattr(mt5, "DEAL_ENTRY_INOUT", 2)}
            closing = [d for d in relevant if getattr(d, "entry", None) in close_entries]
            if not closing:
                return
            net = sum(float(getattr(d, "profit", 0.0) or 0.0) + float(getattr(d, "commission", 0.0) or 0.0) + float(getattr(d, "swap", 0.0) or 0.0) + float(getattr(d, "fee", 0.0) or 0.0) for d in relevant)
            acc = mt5.account_info()
            balance = float(acc.balance) if acc else None
            equity = float(acc.equity) if acc else None
            sign = "+" if net >= 0 else ""
            msg = (
                f"{'✅' if net >= 0 else '🔴'} DarkPoint | نتیجه معامله بسته‌شده\n"
                f"نماد: {mp.symbol}\nجهت: {mp.direction}\nTicket: {ticket}\n"
                f"نتیجه خالص (با کمیسیون و Swap): {sign}{net:.2f}"
            )
            runtime_cfg = _read_runtime_config()
            if bool(runtime_cfg.get("bale_send_balance_after_close", True)):
                if balance is not None:
                    currency = str(getattr(acc, "currency", "") or "")
                    msg += f"\nموجودی کل حساب پس از بسته‌شدن: {balance:.2f} {currency}".rstrip()
                else:
                    msg += "\nموجودی کل حساب: در دسترس نیست"
            if equity is not None and bool(runtime_cfg.get("bale_send_balance_after_close", True)):
                msg += f"\nEquity: {equity:.2f}"
            def mark_close_notice_sent():
                sent.add(ticket)
                os.makedirs(os.path.dirname(sent_path), exist_ok=True)
                tmp = sent_path + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(sorted(sent), f)
                os.replace(tmp, sent_path)

            BALE.send_async(msg, kind="close", on_success=mark_close_notice_sent)
        except Exception as exc:
            logger.warning("ساخت گزارش بستن معامله ناموفق بود: %s", exc)

    def manage_open_positions(self) -> None:
        positions = mt5.positions_get()
        if positions is None:
            return

        active_tickets = {
            int(p.ticket): p for p in positions if int(p.magic) == int(self.cfg.order_magic)
        }

        removed_any = False
        for ticket in list(self.managed.keys()):
            if ticket not in active_tickets:
                closed_mp = self.managed[ticket]
                self._notify_closed_position(ticket, closed_mp)
                del self.managed[ticket]
                removed_any = True
        if removed_any:
            self._save_managed_state()

        rm = self.cfg.risk_management
        be_cfg = rm.get("break_even", {})
        be_enabled = bool(be_cfg.get("enabled", True))
        be_trigger_atr = max(0.0, float(be_cfg.get("trigger_atr_mult", 0.75)))
        be_offset_atr = float(be_cfg.get("offset_atr_mult", 0.05))

        init_cfg = rm.get("initial_trailing_stop", {})
        init_enabled = bool(init_cfg.get("enabled", True))
        init_start_atr = max(0.0, float(init_cfg.get("start_atr_mult", 1.0)))
        init_min_atr = max(0.0, float(init_cfg.get("min_atr_mult", 0.5)))
        init_step_pts = max(1.0, float(init_cfg.get("step_points", 50.0)))
        init_step_atr = max(0.0, float(init_cfg.get("step_atr_mult", 0.25)))
        ladder_cfg = rm.get("ladder_trailing_stop", {})
        ladder_enabled = bool(ladder_cfg.get("enabled", False)) and self.cfg.trailing_enabled
        ladder_steps = ladder_cfg.get("steps", []) if isinstance(ladder_cfg.get("steps"), list) else []

        for ticket, mp in list(self.managed.items()):
            pos = active_tickets.get(ticket)
            if pos is None:
                continue

            tick = mt5.symbol_info_tick(mp.symbol)
            info = mt5.symbol_info(mp.symbol)
            if tick is None or info is None:
                continue

            point = float(info.point) if info.point > 0 else 1e-5
            stops_level_pts = float(getattr(info, "trade_stops_level", 0) or 0)
            min_stop_dist = stops_level_pts * point

            is_buy = mp.direction == "BUY"
            cur_price = float(tick.bid if is_buy else tick.ask)
            profit_dist = (cur_price - mp.entry_price) if is_buy else (mp.entry_price - cur_price)
            current_sl = float(pos.sl)
            current_tp = float(pos.tp)
            candidate_sl = current_sl
            old_be_done = mp.be_done
            old_init_trail_active = mp.init_trail_active
            old_trail_step = mp.trail_step

            # Partial exits: TP1 and TP2 close configured portions of the original volume.
            targets_cfg = rm.get("targets", {})
            tp1_pct = float(targets_cfg.get("tp1_exit_pct", 40.0))
            tp2_pct = float(targets_cfg.get("tp2_exit_pct", 35.0))
            tp1_enabled = bool(targets_cfg.get("tp1_enabled", True))
            tp2_enabled = bool(targets_cfg.get("tp2_enabled", True))
            tp1_hit = cur_price >= mp.tp1 if is_buy else cur_price <= mp.tp1
            tp2_hit = cur_price >= mp.tp2 if is_buy else cur_price <= mp.tp2
            if not mp.tp1_done and (not tp1_enabled or tp1_pct <= 0):
                mp.tp1_done = True
            if not mp.tp2_done and (not tp2_enabled or tp2_pct <= 0):
                mp.tp2_done = True
            if not mp.tp1_done and tp1_hit and tp1_pct > 0:
                if self._close_partial(pos, mp, tp1_pct):
                    mp.tp1_done = True
                    logger.info("خروج پله‌ای TP1 انجام شد | Ticket=%d | %.1f%%", ticket, tp1_pct)
                    self._save_managed_state()
            if mp.tp1_done and not mp.tp2_done and tp2_hit and tp2_pct > 0:
                # Refresh current position volume after TP1 before the next partial close.
                refreshed = mt5.positions_get(ticket=ticket)
                if refreshed and self._close_partial(refreshed[0], mp, tp2_pct):
                    mp.tp2_done = True
                    logger.info("خروج پله‌ای TP2 انجام شد | Ticket=%d | %.1f%%", ticket, tp2_pct)
                    self._save_managed_state()

            # 1) منطق بریک‌ایون بر اساس trigger_atr_mult و offset_atr_mult
            if be_enabled and not mp.be_done and mp.atr > 0:
                trigger_dist = be_trigger_atr * mp.atr
                if profit_dist >= trigger_dist:
                    offset_dist = be_offset_atr * mp.atr
                    be_sl = (
                        (mp.entry_price + offset_dist)
                        if is_buy
                        else (mp.entry_price - offset_dist)
                    )

                    if is_buy:
                        max_allowed_sl = cur_price - min_stop_dist
                        be_sl = min(be_sl, max_allowed_sl)
                        if current_sl <= 0 or be_sl > current_sl:
                            candidate_sl = be_sl
                            mp.be_done = True
                    else:
                        min_allowed_sl = cur_price + min_stop_dist
                        be_sl = max(be_sl, min_allowed_sl)
                        if current_sl <= 0 or be_sl < current_sl:
                            candidate_sl = be_sl
                            mp.be_done = True

                    if mp.be_done:
                        logger.info(
                            "بریک‌ایون ATR فعال شد | Ticket=%d (%s) | Trigger=%.2f*ATR | NewSL=%.5f",
                            ticket,
                            mp.symbol,
                            be_trigger_atr,
                            candidate_sl,
                        )

            # 2) منطق تریل استاپ اولیه بر اساس start_atr_mult، min_atr_mult و step_points
            if init_enabled and mp.atr > 0:
                start_dist = init_start_atr * mp.atr
                if profit_dist >= start_dist:
                    mp.init_trail_active = True
                    step_dist = init_step_pts * point
                    trail_gap = max(init_min_atr * mp.atr, init_step_atr * mp.atr, step_dist, min_stop_dist)

                    if is_buy:
                        raw_trail_sl = cur_price - trail_gap
                        if candidate_sl <= 0 or (raw_trail_sl - candidate_sl) >= step_dist:
                            candidate_sl = raw_trail_sl
                    else:
                        raw_trail_sl = cur_price + trail_gap
                        if candidate_sl <= 0 or (candidate_sl - raw_trail_sl) >= step_dist:
                            candidate_sl = raw_trail_sl

            # 3) Configurable ATR ladder trailing from the GUI.
            if ladder_enabled and mp.atr > 0:
                for ladder_index, ladder_step in enumerate(ladder_steps, start=1):
                    if not isinstance(ladder_step, dict) or not ladder_step.get("enabled", False):
                        continue
                    trigger = max(0.0, float(ladder_step.get("trigger_atr", 0.0)))
                    lock = max(0.0, float(ladder_step.get("lock_atr", 0.0)))
                    if trigger <= 0 or lock <= 0 or profit_dist < trigger * mp.atr:
                        continue
                    step_sl = mp.entry_price + lock * mp.atr if is_buy else mp.entry_price - lock * mp.atr
                    if is_buy:
                        step_sl = min(step_sl, cur_price - min_stop_dist)
                        if candidate_sl <= 0 or step_sl > candidate_sl:
                            candidate_sl = step_sl
                            mp.trail_step = max(mp.trail_step, ladder_index)
                    else:
                        step_sl = max(step_sl, cur_price + min_stop_dist)
                        if candidate_sl <= 0 or step_sl < candidate_sl:
                            candidate_sl = step_sl
                            mp.trail_step = max(mp.trail_step, ladder_index)

            # 4) Classic stepped trailing is the fallback when the ATR ladder is disabled.
            if self.cfg.trailing_enabled and not ladder_enabled and mp.atr > 0 and mp.trail_step < self.cfg.max_trail_steps:
                tp1_dist = abs(mp.tp1 - mp.entry_price)
                if tp1_dist > 0 and profit_dist >= tp1_dist:
                    step_unit = tp1_dist / max(1, self.cfg.max_trail_steps)
                    reached_steps = min(
                        self.cfg.max_trail_steps,
                        int((profit_dist - tp1_dist) / max(step_unit, point)) + 1,
                    )
                    if reached_steps > mp.trail_step:
                        lock_offset = reached_steps * step_unit * 0.5
                        step_sl = (
                            (mp.entry_price + lock_offset)
                            if is_buy
                            else (mp.entry_price - lock_offset)
                        )
                        if is_buy:
                            step_sl = min(step_sl, cur_price - min_stop_dist)
                            if candidate_sl <= 0 or step_sl > candidate_sl:
                                candidate_sl = step_sl
                                mp.trail_step = reached_steps
                        else:
                            step_sl = max(step_sl, cur_price + min_stop_dist)
                            if candidate_sl <= 0 or step_sl < candidate_sl:
                                candidate_sl = step_sl
                                mp.trail_step = reached_steps

            if candidate_sl != current_sl and candidate_sl > 0:
                if self._modify_sl_tp(ticket, mp.symbol, candidate_sl, current_tp):
                    self._save_managed_state()
                    logger.info(
                        "آپدیت استاپ‌لاس | Ticket=%d (%s) | OldSL=%.5f -> NewSL=%.5f | InitTrail=%s | Step=%d",
                        ticket,
                        mp.symbol,
                        current_sl,
                        candidate_sl,
                        mp.init_trail_active,
                        mp.trail_step,
                    )
                else:
                    mp.be_done = old_be_done
                    mp.init_trail_active = old_init_trail_active
                    mp.trail_step = old_trail_step



# ==================== SECTION: run_scanner.py ====================

from datetime import datetime
import json
import os
import sys
import time
import MetaTrader5 as mt5


LIVE_WINRATES_PATH = os.path.join("logs", "live_winrates.json")
CORE_SYMBOLS = ("XAUUSD.", "SPXUSD.", "NDXUSD.", "BRNUSD.")
DEFAULT_EXTRA_MAJORS = ("EURUSD.", "GBPUSD.", "USDJPY.")
EXTRA_MIN_HIT_RATE = 85.0
EXTRA_MIN_SIGNALS = 5
DEFAULT_EVAL_INTERVAL_SEC = 15.0


def _configure_utf8_io() -> None:
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _save_live_winrates(live_stats: dict[str, dict], log_dir: str = "logs") -> None:
    try:
        out_path = os.path.join(log_dir or "logs", "live_winrates.json")
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        tmp_path = out_path + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(live_stats, f, indent=2, ensure_ascii=False)
        os.replace(tmp_path, out_path)
    except Exception:
        pass


def _has_open_position_for_symbol(symbol: str, magic: int) -> bool:
    positions = mt5.positions_get(symbol=symbol)
    if not positions:
        return False
    return any(int(p.magic) == magic for p in positions)


def _safe_float(val, default: float = 0.0) -> float:
    try:
        if val is None or isinstance(val, bool):
            return default
        return float(val)
    except (TypeError, ValueError):
        return default


def _safe_int(val, default: int = 0) -> int:
    try:
        if val is None or isinstance(val, bool):
            return default
        return int(float(val))
    except (TypeError, ValueError):
        return default


def _build_scan_universe(cfg: EngineConfig) -> tuple[list[str], set[str]]:
    base_syms = [str(s).strip() for s in getattr(cfg, "symbols", CORE_SYMBOLS) if str(s).strip()]
    if not base_syms:
        base_syms = list(CORE_SYMBOLS)

    raw_extra = getattr(cfg, "extra_scan_symbols", None)
    if isinstance(raw_extra, (list, tuple, set)):
        extra_syms = [str(s).strip() for s in raw_extra if str(s).strip()]
    else:
        extra_syms = list(DEFAULT_EXTRA_MAJORS)

    core_set = set(CORE_SYMBOLS)
    ordered: list[str] = []
    seen: set[str] = set()
    for sym in base_syms + extra_syms:
        if sym not in seen:
            seen.add(sym)
            ordered.append(sym)

    extra_only_set = {s for s in extra_syms if s not in core_set}
    return ordered, extra_only_set


def _get_custom_tf_for_symbol(cfg: EngineConfig, symbol: str) -> str:
    raw_map = getattr(cfg, "extra_symbol_timeframes", None)
    if isinstance(raw_map, dict):
        val = str(raw_map.get(symbol, "AUTO")).strip().upper()
        if val and val != "AUTO":
            return val
    return "AUTO"


def _evaluate_forced_timeframe(
    engine: ReversalSignalEngine, cfg: EngineConfig, symbol: str, tf_label: str
) -> tuple[TradeSignal | None, dict[str, dict[str, VariantStats]]]:
    if not engine.dp.ensure_symbol(symbol):
        return None, {}
    spread = engine.dp.get_spread_points(symbol)
    if spread is None:
        return None, {}

    tf_mt5 = cfg.candidate_timeframes.get(tf_label)
    if tf_mt5 is None:
        return engine.evaluate_best_timeframe(symbol)

    v_stats, v_sigs = engine.evaluate_timeframe_variants(symbol, tf_label, tf_mt5, spread)
    if not v_stats:
        return None, {}

    all_stats = {tf_label: v_stats}
    qualified = [
        name for name, st in v_stats.items()
        if int(st.signals) >= int(cfg.min_eval_signals)
    ]
    if not qualified:
        return None, all_stats
    best_var = max(
        qualified,
        key=lambda k: (v_stats[k].hit_rate, v_stats[k].wins, v_stats[k].signals),
    )
    return v_sigs.get(best_var), all_stats


def _extract_best_from_all_stats(all_stats) -> dict | None:
    if not isinstance(all_stats, dict):
        return None

    best_entry = None
    best_key = (-1.0, -1, -1)

    for tf_label, var_map in all_stats.items():
        if not isinstance(var_map, dict):
            continue
        for var_name, st in var_map.items():
            wins = _safe_int(
                st.get("wins") if isinstance(st, dict) else getattr(st, "wins", 0), 0
            )
            sigs = _safe_int(
                st.get("signals") if isinstance(st, dict) else getattr(st, "signals", 0), 0
            )
            hr = _safe_float(
                st.get("hit_rate") if isinstance(st, dict) else getattr(st, "hit_rate", 0.0), 0.0
            )
            if sigs <= 0:
                continue
            key = (hr, wins, sigs)
            if key > best_key:
                best_key = key
                best_entry = {
                    "hit_rate": round(hr, 2),
                    "wins": wins,
                    "signals": sigs,
                    "timeframe": str(tf_label or "-"),
                    "variant": str(var_name or ""),
                    "direction": "",
                }

    return best_entry


def run_scanner_main():
    _configure_utf8_io()
    os.chdir(os.path.dirname(os.path.abspath(__file__)))

    cfg = EngineConfig()
    dp = MarketDataProvider(cfg.mt5_terminal_path)
    rm = RiskManager(cfg)
    logger = SignalLogger(cfg)
    executor = TradeExecutor(cfg=cfg)

    if not dp.connect():
        print("اتصال به متاتریدر برقرار نشد:", mt5.last_error())
        return

    term_info = mt5.terminal_info()
    print("متصل شد به مسیر:", term_info.path if term_info else cfg.mt5_terminal_path)

    acc_info = mt5.account_info()
    acc_ok, acc_msg = cfg.check_account_guard(acc_info)
    print(f"[ACCOUNT] {acc_msg}")
    if not acc_ok and cfg.strict_stop_on_mismatch:
        print("[STOP] اتصال به حساب غیرمجاز تشخیص داده شد؛ اجرای ربات متوقف شد.")
        dp.shutdown()
        return

    balance = dp.get_account_equity_or_balance(cfg.default_account_balance)
    engine = ReversalSignalEngine(cfg, dp)
    seen_bars: set[tuple[str, str, str, str]] = set()
    live_winrates: dict[str, dict] = {}
    last_eval_ts = 0.0

    if cfg.recover_open_positions_on_start:
        recovered_count = executor.recover_open_positions()
        if recovered_count:
            print(f"[RECOVER] {recovered_count} پوزیشن باز برای مدیریت بازیابی شد.")

    print(
        "[ENTRY] MACD main/signal crossover on closed candle + zero-line filter + EMA26 trend filter; "
        "histogram sign/slope alone never triggers an entry."
    )
    print(
        f"اسکنر چرخشی شروع به کار کرد | Balance=${balance:.2f} | "
        f"LiveTrading={cfg.live_trading_enabled} | Recover={cfg.recover_open_positions_on_start} | "
        f"TrailSteps={cfg.max_trail_steps} | Magic={cfg.order_magic}"
    )

    try:
        while True:
            loop_start = time.monotonic()
            cfg.load_gui_config()
            executor.magic = cfg.order_magic

            # The terminal is owned by the active scanner worker. If it crashes or
            # is closed while the bot is running, reconnect/relaunch it here. The
            # GUI remains attach-only and can never start the terminal by itself.
            if mt5.terminal_info() is None or mt5.account_info() is None:
                print("[MT5] اتصال ترمینال قطع شده؛ تلاش برای اتصال مجدد و بازیابی پوزیشن‌ها...")
                try:
                    mt5.shutdown()
                except Exception:
                    pass
                if not dp.connect():
                    print(f"[MT5] اتصال مجدد ناموفق بود: {mt5.last_error()} | تلاش مجدد در 3 ثانیه")
                    time.sleep(3.0)
                    continue
                term_info = mt5.terminal_info()
                acc_info = mt5.account_info()
                print("[MT5] اتصال مجدد برقرار شد | مسیر:", term_info.path if term_info else "-")
                acc_ok, acc_msg = cfg.check_account_guard(acc_info)
                print(f"[ACCOUNT] {acc_msg}")
                if not acc_ok and cfg.strict_stop_on_mismatch:
                    print("[STOP] حساب پس از اتصال مجدد مجاز نیست؛ خروج ایمن اسکنر.")
                    break
                if cfg.recover_open_positions_on_start:
                    recovered_count = executor.recover_open_positions()
                    if recovered_count:
                        print(f"[RECOVER] پس از اتصال مجدد، {recovered_count} پوزیشن بازیابی شد.")

            acc_ok, acc_msg = cfg.check_account_guard(mt5.account_info())
            if not acc_ok and cfg.strict_stop_on_mismatch:
                print(f"[STOP] {acc_msg} — خروج ایمن اسکنر.")
                break

            balance = dp.get_account_equity_or_balance(cfg.default_account_balance)

            if cfg.live_trading_enabled:
                if cfg.recover_open_positions_on_start:
                    executor.recover_open_positions()
                executor.manage_open_positions()

            eval_interval = _safe_float(
                getattr(cfg, "eval_interval_sec", DEFAULT_EVAL_INTERVAL_SEC),
                DEFAULT_EVAL_INTERVAL_SEC,
            )
            if (loop_start - last_eval_ts) >= max(2.0, eval_interval):
                last_eval_ts = loop_start
                scan_symbols, extra_only_set = _build_scan_universe(cfg)
                extra_min_hr = _safe_float(
                    getattr(cfg, "extra_symbols_min_hit_rate", EXTRA_MIN_HIT_RATE),
                    EXTRA_MIN_HIT_RATE,
                )
                extra_min_sigs = _safe_int(
                    getattr(cfg, "extra_symbols_min_signals", EXTRA_MIN_SIGNALS),
                    EXTRA_MIN_SIGNALS,
                )
                stats_changed = False

                for symbol in scan_symbols:
                    is_extra = symbol in extra_only_set
                    custom_tf = _get_custom_tf_for_symbol(cfg, symbol) if is_extra else "AUTO"
                    if custom_tf != "AUTO":
                        best_sig, all_evals = _evaluate_forced_timeframe(
                            engine, cfg, symbol, custom_tf
                        )
                    else:
                        best_sig, all_evals = engine.evaluate_best_timeframe(symbol)

                    now_str = datetime.now().strftime("%H:%M:%S")

                    if best_sig is not None:
                        live_winrates[symbol] = {
                            "hit_rate": round(_safe_float(best_sig.hit_rate, 0.0), 2),
                            "wins": _safe_int(best_sig.wins, 0),
                            "signals": _safe_int(best_sig.signals, 0),
                            "timeframe": str(best_sig.timeframe or "-"),
                            "variant": str(best_sig.variant or ""),
                            "direction": str(best_sig.direction or ""),
                            "spread": round(_safe_float(best_sig.spread_points, 0.0), 1),
                            "is_extra": is_extra,
                            "tf_mode": custom_tf,
                            "updated_at": now_str,
                        }
                        stats_changed = True
                    else:
                        fallback_stat = _extract_best_from_all_stats(all_evals)
                        if fallback_stat is not None:
                            live_winrates[symbol] = {
                                **fallback_stat,
                                "spread": 0.0,
                                "is_extra": is_extra,
                                "tf_mode": custom_tf,
                                "updated_at": now_str,
                            }
                            stats_changed = True
                        elif symbol not in live_winrates:
                            live_winrates[symbol] = {
                                "hit_rate": 0.0,
                                "wins": 0,
                                "signals": 0,
                                "timeframe": custom_tf if custom_tf != "AUTO" else "-",
                                "variant": "",
                                "direction": "",
                                "spread": 0.0,
                                "is_extra": is_extra,
                                "tf_mode": custom_tf,
                                "updated_at": now_str,
                            }
                            stats_changed = True

                    if best_sig is None:
                        continue

                    bar_key = (
                        best_sig.symbol,
                        best_sig.timeframe,
                        best_sig.variant,
                        best_sig.signal_time,
                    )
                    if bar_key in seen_bars:
                        continue
                    seen_bars.add(bar_key)

                    filter_ok, filter_reason = cfg.check_trading_filters(
                        symbol=best_sig.symbol,
                        spread_points=best_sig.spread_points,
                    )

                    status = "PASS"
                    if not filter_ok:
                        status = filter_reason
                    elif is_extra:
                        if _safe_int(best_sig.signals, 0) < extra_min_sigs:
                            status = f"SKIP_EXTRA_SIGNALS ({best_sig.signals} < {extra_min_sigs})"
                        elif _safe_float(best_sig.hit_rate, 0.0) < extra_min_hr:
                            status = f"SKIP_EXTRA_HITRATE ({best_sig.hit_rate}% < {extra_min_hr}%)"
                    elif _safe_float(best_sig.hit_rate, 0.0) < cfg.min_hit_rate:
                        status = f"SKIP_HITRATE ({best_sig.hit_rate}% < {cfg.min_hit_rate}%)"

                    specs = dp.get_symbol_lot_specs(best_sig.symbol)
                    plan = rm.build_plan(
                        symbol=best_sig.symbol,
                        direction=best_sig.direction,
                        entry_price=best_sig.entry_price,
                        atr=best_sig.atr,
                        account_balance=balance,
                        lot_specs=specs,
                    )

                    if status == "PASS" and plan.lot_size <= 0:
                        status = "SKIP_RISK_OR_TICK_SPEC"

                    logged_flag = ""
                    if status == "PASS":
                        logger.log_pass_signal(best_sig, plan, status=status)
                        logged_flag = " | LOGGED(CSV+JSON)"

                    tag_label = f" [EXTRA>={extra_min_hr:.0f}%/{custom_tf}]" if is_extra else ""
                    print(
                        f"[{best_sig.signal_time}] {best_sig.symbol}{tag_label} "
                        f"BEST={best_sig.timeframe}({best_sig.variant}) | "
                        f"Bars={best_sig.lookback_bars} | {best_sig.direction} @ {best_sig.entry_price} | "
                        f"HitRate={best_sig.hit_rate}% ({best_sig.wins}/{best_sig.signals}) | "
                        f"Spread={best_sig.spread_points} | {status}{logged_flag}"
                    )
                    print(
                        f"   -> RiskPlan: Lot={plan.lot_size} (RiskBudget=${plan.risk_amount_usd}) | "
                        f"SL={plan.initial_sl} | TP1={plan.tp1} | TP2={plan.tp2} | TP3={plan.tp3}"
                    )
                    if status == "SKIP_RISK_OR_TICK_SPEC":
                        print("   [SKIP_ORDER] حجم معتبر نیست یا سقف ریسک اجازه معامله نمی‌دهد.")

                    if status == "PASS":
                        BALE.send_async(
                            f"📡 DarkPoint | سیگنال تأییدشده\nنماد: {best_sig.symbol}\n"
                            f"جهت: {best_sig.direction}\nتایم‌فریم: {best_sig.timeframe}\n"
                            f"Hit Rate: {best_sig.hit_rate:.1f}% ({best_sig.wins}/{best_sig.signals})\n"
                            f"Entry: {best_sig.entry_price:.5f}\nSL: {plan.initial_sl:.5f}\n"
                            f"TP3: {plan.tp3:.5f}",
                            kind="signal",
                        )

                    if status == "PASS" and cfg.live_trading_enabled:
                        if not acc_ok:
                            print(f"   [SKIP_ORDER] {acc_msg}")
                            continue

                        if (
                            not cfg.allow_multiple_positions_per_symbol
                        ) and _has_open_position_for_symbol(best_sig.symbol, cfg.order_magic):
                            print(f"   [SKIP_ORDER] پوزیشن باز قبلی روی {best_sig.symbol} وجود دارد.")
                            continue

                        ok, info_msg = executor.send_order_from_plan(plan, comment=cfg.order_comment)
                        if ok:
                            print(f"   [ORDER_OK] {info_msg}")
                        else:
                            print(f"   [ORDER_FAIL] {info_msg}")

                if stats_changed:
                    _save_live_winrates(live_winrates, getattr(cfg, "log_dir", "logs"))

            sleep_sec = max(0.5, _safe_float(cfg.scan_interval_sec, 2.0))
            time.sleep(sleep_sec)
    except KeyboardInterrupt:
        print("توقف اسکنر.")
    finally:
        dp.shutdown()



# ==================== SECTION: gui_app.py ====================

from datetime import time as dtime
import json
import os
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import ttk, messagebox
import MetaTrader5 as mt5


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_MT5_PROCESS = None
CONFIG_PATH = os.path.join(BASE_DIR, "dp_gui_config.json")
LIVE_WINRATES_PATH = os.path.join(BASE_DIR, "logs", "live_winrates.json")
EXTRA_MAJORS_DISPLAY = ("EURUSD.", "GBPUSD.", "USDJPY.")
EXTRA_TF_CHOICES = ("AUTO", "M1", "M2", "M5", "M15", "M30", "H1")
EXTRA_MIN_HIT_RATE_DEFAULT = 85.0

DEFAULT_LADDER_STEPS = [
    {"enabled": True, "trigger_atr": 1.2, "lock_atr": 0.6},
    {"enabled": True, "trigger_atr": 2.0, "lock_atr": 1.1},
    {"enabled": True, "trigger_atr": 2.8, "lock_atr": 1.7},
    {"enabled": False, "trigger_atr": 0.0, "lock_atr": 0.0},
    {"enabled": False, "trigger_atr": 0.0, "lock_atr": 0.0},
    {"enabled": False, "trigger_atr": 0.0, "lock_atr": 0.0},
    {"enabled": False, "trigger_atr": 0.0, "lock_atr": 0.0},
    {"enabled": False, "trigger_atr": 0.0, "lock_atr": 0.0},
    {"enabled": False, "trigger_atr": 0.0, "lock_atr": 0.0},
    {"enabled": False, "trigger_atr": 0.0, "lock_atr": 0.0},
]


def _split_24h_to_12h(hhmm: str) -> tuple[str, str]:
    try:
        parts = str(hhmm).strip().split(":")
        hour24 = max(0, min(23, int(parts[0])))
        minute = max(0, min(59, int(parts[1]) if len(parts) > 1 else 0))
        ampm = "PM" if hour24 >= 12 else "AM"
        hour12 = hour24 % 12
        if hour12 == 0:
            hour12 = 12
        return f"{hour12:02d}:{minute:02d}", ampm
    except Exception:
        return "12:00", "AM"


def _combine_12h_to_24h(time_str: str, ampm: str) -> str:
    try:
        parts = str(time_str).strip().split(":")
        raw_h = int(parts[0])
        minute = max(0, min(59, int(parts[1]) if len(parts) > 1 else 0))
        period = str(ampm).strip().upper()

        if period == "AM":
            hour24 = 0 if raw_h == 12 else max(0, min(11, raw_h))
        else:
            hour24 = 12 if raw_h == 12 else max(12, min(23, raw_h + 12))

        dtime(hour=hour24, minute=minute)
        return f"{hour24:02d}:{minute:02d}"
    except Exception:
        return "00:00"


def _safe_float(val, default: float = 0.0) -> float:
    try:
        if val is None or isinstance(val, bool):
            return default
        return float(val)
    except (TypeError, ValueError):
        return default


def _safe_int(val, default: int = 0) -> int:
    try:
        if val is None or isinstance(val, bool):
            return default
        return int(float(val))
    except (TypeError, ValueError):
        return default


class DarkPointGuiApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("DP Engine Control Panel - ارون گروپ")
        self.root.geometry("1360x860")
        self.process: subprocess.Popen | None = None
        self._closing = False
        self._mt5_lock = threading.Lock()
        self._refresh_inflight = False
        self._digits_cache: dict[str, int] = {}
        self._last_winrates_mtime: float = -1.0
        self._cached_winrates_data: dict | None = None

        self.data = self._load_json()
        self.dark_mode = bool(self.data.get("dark_mode", True))
        self.symbol_vars: dict[str, dict] = {}
        self.extra_symbol_rows: dict[str, dict] = {}
        self.ladder_rows: list[dict] = []

        self._build_ui()
        self._populate_from_data()
        self.apply_theme(self.dark_mode)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._schedule_positions_poll()

    def _load_json(self) -> dict:
        if not os.path.exists(CONFIG_PATH):
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(DEFAULT_GUI_CONFIG, f, indent=2, ensure_ascii=False)
            return json.loads(json.dumps(DEFAULT_GUI_CONFIG))
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
        except Exception as exc:
            messagebox.showwarning(
                "تنظیمات نامعتبر",
                f"فایل تنظیمات قابل خواندن نیست؛ تنظیمات ایمن پیش‌فرض بارگذاری می‌شود.\n{exc}",
            )
        safe_data = json.loads(json.dumps(DEFAULT_GUI_CONFIG))
        safe_data["live_trading_enabled"] = False
        return safe_data

    def apply_theme(self, dark: bool):
        self.dark_mode = dark
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        if dark:
            bg_main = "#11161f"
            bg_panel = "#18202c"
            bg_input = "#222c3c"
            bg_header = "#1f293a"
            fg_main = "#e6edf3"
            fg_muted = "#9aa7b8"
            accent = "#2563eb"
            accent_hover = "#1d4ed8"
            border = "#2d394d"
            select_bg = "#2b4c7e"
            profit_pos = "#34d399"
            profit_neg = "#f87171"
            profit_zero = "#cbd5e1"
        else:
            bg_main = "#f3f4f6"
            bg_panel = "#ffffff"
            bg_input = "#ffffff"
            bg_header = "#e5e7eb"
            fg_main = "#111827"
            fg_muted = "#4b5563"
            accent = "#2563eb"
            accent_hover = "#1d4ed8"
            border = "#d1d5db"
            select_bg = "#bfdbfe"
            profit_pos = "#0a7d28"
            profit_neg = "#b01414"
            profit_zero = "#333333"

        self.root.configure(bg=bg_main)

        style.configure(
            ".",
            background=bg_main,
            foreground=fg_main,
            bordercolor=border,
            darkcolor=bg_panel,
            lightcolor=bg_panel,
        )
        style.configure("TFrame", background=bg_main)
        style.configure("TLabel", background=bg_main, foreground=fg_main)
        style.configure("Panel.TLabel", background=bg_panel, foreground=fg_main)
        style.configure(
            "Muted.TLabel",
            background=bg_panel,
            foreground=fg_muted,
            font=("TkDefaultFont", 8),
        )
        style.configure(
            "TfBadge.TLabel",
            background=bg_panel,
            foreground="#60a5fa" if dark else "#1d4ed8",
            font=("TkDefaultFont", 9, "bold"),
        )
        style.configure(
            "WinPass.TLabel",
            background=bg_panel,
            foreground=profit_pos,
            font=("TkDefaultFont", 9, "bold"),
        )
        style.configure(
            "WinFail.TLabel",
            background=bg_panel,
            foreground=profit_neg,
            font=("TkDefaultFont", 9, "bold"),
        )
        style.configure(
            "WinIdle.TLabel",
            background=bg_panel,
            foreground=fg_muted,
            font=("TkDefaultFont", 9),
        )

        style.configure("TLabelframe", background=bg_panel, foreground=fg_main, bordercolor=border)
        style.configure(
            "TLabelframe.Label",
            background=bg_panel,
            foreground=fg_main,
            font=("TkDefaultFont", 9, "bold"),
        )
        style.configure("TCheckbutton", background=bg_panel, foreground=fg_main)
        style.map(
            "TCheckbutton",
            background=[("active", bg_panel)],
            foreground=[("active", fg_main)],
        )

        style.configure(
            "TButton",
            background=bg_input,
            foreground=fg_main,
            bordercolor=border,
            padding=(8, 4),
        )
        style.map(
            "TButton",
            background=[("active", accent_hover), ("disabled", bg_panel)],
            foreground=[("active", "#ffffff"), ("disabled", fg_muted)],
        )

        style.configure(
            "TEntry",
            fieldbackground=bg_input,
            foreground=fg_main,
            insertcolor=fg_main,
            bordercolor=border,
        )

        style.configure(
            "TCombobox",
            fieldbackground=bg_input,
            background=bg_input,
            foreground=fg_main,
            arrowcolor=fg_main,
            bordercolor=border,
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", bg_input)],
            foreground=[("readonly", fg_main)],
            selectbackground=[("readonly", bg_input)],
            selectforeground=[("readonly", fg_main)],
        )

        style.configure("TNotebook", background=bg_main, bordercolor=border)
        style.configure(
            "TNotebook.Tab",
            background=bg_panel,
            foreground=fg_muted,
            padding=(12, 5),
            bordercolor=border,
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", accent)],
            foreground=[("selected", "#ffffff")],
        )

        style.configure(
            "Treeview",
            background=bg_input,
            foreground=fg_main,
            fieldbackground=bg_input,
            bordercolor=border,
            rowheight=26,
        )
        style.configure(
            "Treeview.Heading",
            background=bg_header,
            foreground=fg_main,
            bordercolor=border,
        )
        style.map(
            "Treeview",
            background=[("selected", select_bg)],
            foreground=[("selected", "#ffffff" if dark else fg_main)],
        )

        self.txt_log.configure(
            bg=bg_input,
            fg=fg_main,
            insertbackground=fg_main,
            selectbackground=select_bg,
            selectforeground="#ffffff" if dark else fg_main,
            highlightbackground=border,
            highlightcolor=accent,
        )
        self.log_menu.configure(
            bg=bg_panel,
            fg=fg_main,
            activebackground=accent,
            activeforeground="#ffffff",
        )
        self.pos_tree.tag_configure("profit_pos", foreground=profit_pos)
        self.pos_tree.tag_configure("profit_neg", foreground=profit_neg)
        self.pos_tree.tag_configure("profit_zero", foreground=profit_zero)

        if hasattr(self, "btn_theme"):
            self.btn_theme.config(text="تم روشن (Light)" if dark else "تم دارک (Dark)")

    def toggle_theme(self):
        self.apply_theme(not self.dark_mode)
        self.data["dark_mode"] = self.dark_mode
        try:
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2, ensure_ascii=False)
        except Exception:
            pass

    def _build_ui(self):
        top_bar = ttk.Frame(self.root, padding=8)
        top_bar.pack(fill="x")

        self.btn_save = ttk.Button(top_bar, text="ذخیره تنظیمات (JSON)", command=self.save_config)
        self.btn_save.pack(side="left", padx=4)

        self.btn_start = ttk.Button(top_bar, text="شروع اسکنر / ترید", command=self.start_bot)
        self.btn_start.pack(side="left", padx=4)

        self.btn_stop = ttk.Button(top_bar, text="توقف اسکنر", command=self.stop_bot, state="disabled")
        self.btn_stop.pack(side="left", padx=4)

        self.btn_copy = ttk.Button(top_bar, text="کپی کل لاگ", command=self.copy_all_logs)
        self.btn_copy.pack(side="left", padx=4)

        self.btn_clear = ttk.Button(top_bar, text="پاک کردن لاگ", command=self.clear_logs)
        self.btn_clear.pack(side="left", padx=4)

        self.btn_theme = ttk.Button(top_bar, text="تم روشن (Light)", command=self.toggle_theme)
        self.btn_theme.pack(side="left", padx=4)

        self.lbl_status = ttk.Label(top_bar, text="وضعیت: متوقف")
        self.lbl_status.pack(side="right", padx=8)

        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill="both", expand=True, padx=8, pady=4)

        self.tab_control = ttk.Frame(self.notebook)
        self.tab_positions = ttk.Frame(self.notebook)
        self.tab_risk = ttk.Frame(self.notebook)

        self.notebook.add(self.tab_control, text="تنظیمات و کنسول زنده")
        self.notebook.add(self.tab_positions, text="پوزیشن‌های باز (Magic)")
        self.notebook.add(self.tab_risk, text="تنظیمات ریسک و تریل")

        self._build_control_tab(self.tab_control)
        self._build_positions_tab(self.tab_positions)
        self._build_risk_tab(self.tab_risk)

    def _build_control_tab(self, parent: ttk.Frame):
        guard_frame = ttk.LabelFrame(
            parent, text="گارد امنیتی حساب (جلوگیری از اتصال به حساب اشتباه)", padding=6
        )
        guard_frame.pack(fill="x", padx=4, pady=3)

        self.var_guard_en = tk.BooleanVar()
        self.var_demo_only = tk.BooleanVar()
        self.var_strict_stop = tk.BooleanVar()
        self.var_allowed_logins = tk.StringVar()
        self.var_allowed_servers = tk.StringVar()
        self.lbl_guard_status = ttk.Label(
            guard_frame, text="حساب فعلی: نامشخص", style="Panel.TLabel"
        )

        ttk.Checkbutton(guard_frame, text="فعال‌سازی گارد حساب", variable=self.var_guard_en).grid(
            row=0, column=0, sticky="w", padx=4
        )
        ttk.Checkbutton(
            guard_frame, text="فقط حساب دمو (مسدود کردن Real)", variable=self.var_demo_only
        ).grid(row=0, column=1, sticky="w", padx=4)
        ttk.Checkbutton(
            guard_frame, text="توقف فوری در صورت مغایرت", variable=self.var_strict_stop
        ).grid(row=0, column=2, sticky="w", padx=4)
        self.lbl_guard_status.grid(row=0, column=3, sticky="e", padx=6)

        ttk.Label(guard_frame, text="شماره حساب‌های مجاز (با کاما):", style="Panel.TLabel").grid(
            row=1, column=0, sticky="w", padx=4, pady=3
        )
        ttk.Entry(guard_frame, textvariable=self.var_allowed_logins, width=24).grid(
            row=1, column=1, sticky="w", padx=4
        )

        ttk.Label(guard_frame, text="سرورهای مجاز (با کاما):", style="Panel.TLabel").grid(
            row=1, column=2, sticky="w", padx=4, pady=3
        )
        ttk.Entry(guard_frame, textvariable=self.var_allowed_servers, width=28).grid(
            row=1, column=3, sticky="w", padx=4
        )

        gen_frame = ttk.LabelFrame(parent, text="تنظیمات عمومی، ریسک و زمان ترید کلی", padding=6)
        gen_frame.pack(fill="x", padx=4, pady=3)

        self.var_live = tk.BooleanVar()
        self.var_recover = tk.BooleanVar()
        self.var_trailing = tk.BooleanVar()
        self.var_multi_pos = tk.BooleanVar()
        self.var_global_time_en = tk.BooleanVar()

        self.var_risk_pct = tk.StringVar()
        self.var_balance = tk.StringVar()
        self.var_min_hit = tk.StringVar()
        self.var_trail_steps = tk.StringVar()
        self.var_magic = tk.StringVar()
        self.var_extra_majors = tk.StringVar()
        self.var_extra_min_hit = tk.StringVar(value="85.0")
        self.var_g_start = tk.StringVar()
        self.var_g_start_ampm = tk.StringVar(value="AM")
        self.var_g_end = tk.StringVar()
        self.var_g_end_ampm = tk.StringVar(value="PM")

        ttk.Checkbutton(gen_frame, text="معامله واقعی (Live Trading)", variable=self.var_live).grid(
            row=0, column=0, sticky="w", padx=4
        )
        ttk.Checkbutton(
            gen_frame, text="بازیابی پوزیشن بعد از ری‌استارت", variable=self.var_recover
        ).grid(row=0, column=1, sticky="w", padx=4)
        ttk.Checkbutton(
            gen_frame, text="تریلینگ پله‌ای فعال (تا ۱۰ پله)", variable=self.var_trailing
        ).grid(row=0, column=2, sticky="w", padx=4)
        ttk.Checkbutton(
            gen_frame, text="چند پوزیشن هم‌زمان روی یک نماد", variable=self.var_multi_pos
        ).grid(row=0, column=3, sticky="w", padx=4)

        ttk.Label(gen_frame, text="درصد ریسک هر معامله:", style="Panel.TLabel").grid(
            row=1, column=0, sticky="w", padx=4, pady=3
        )
        ttk.Entry(gen_frame, textvariable=self.var_risk_pct, width=10).grid(
            row=1, column=1, sticky="w"
        )

        ttk.Label(gen_frame, text="بالانس پیش‌فرض ($):", style="Panel.TLabel").grid(
            row=1, column=2, sticky="w", padx=4
        )
        ttk.Entry(gen_frame, textvariable=self.var_balance, width=10).grid(
            row=1, column=3, sticky="w"
        )

        ttk.Label(gen_frame, text="حداقل HitRate (%):", style="Panel.TLabel").grid(
            row=2, column=0, sticky="w", padx=4, pady=3
        )
        ttk.Entry(gen_frame, textvariable=self.var_min_hit, width=10).grid(
            row=2, column=1, sticky="w"
        )

        ttk.Label(gen_frame, text="حداکثر پله تریل:", style="Panel.TLabel").grid(
            row=2, column=2, sticky="w", padx=4
        )
        ttk.Entry(gen_frame, textvariable=self.var_trail_steps, width=10).grid(
            row=2, column=3, sticky="w"
        )

        ttk.Label(gen_frame, text="Magic Number:", style="Panel.TLabel").grid(
            row=3, column=0, sticky="w", padx=4, pady=3
        )
        ttk.Entry(gen_frame, textvariable=self.var_magic, width=14).grid(
            row=3, column=1, sticky="w"
        )

        ttk.Checkbutton(
            gen_frame, text="فیلتر ساعت ترید کلی", variable=self.var_global_time_en
        ).grid(row=3, column=2, sticky="w", padx=4)

        t_box = ttk.Frame(gen_frame)
        t_box.grid(row=3, column=3, sticky="w")
        ttk.Entry(t_box, textvariable=self.var_g_start, width=6).pack(side="left")
        ttk.Combobox(
            t_box, textvariable=self.var_g_start_ampm, values=["AM", "PM"], width=4, state="readonly"
        ).pack(side="left", padx=(2, 4))
        ttk.Label(t_box, text=" تا ").pack(side="left")
        ttk.Entry(t_box, textvariable=self.var_g_end, width=6).pack(side="left", padx=(4, 0))
        ttk.Combobox(
            t_box, textvariable=self.var_g_end_ampm, values=["AM", "PM"], width=4, state="readonly"
        ).pack(side="left", padx=(2, 0))

        ttk.Label(gen_frame, text="جفت‌ارزهای اصلی اضافه:", style="Panel.TLabel").grid(
            row=4, column=0, sticky="w", padx=4, pady=3
        )
        ttk.Entry(gen_frame, textvariable=self.var_extra_majors, width=28).grid(
            row=4, column=1, sticky="w"
        )

        ttk.Label(gen_frame, text="آستانه وین‌ریت اضافه (>= %):", style="Panel.TLabel").grid(
            row=4, column=2, sticky="w", padx=4
        )
        ttk.Entry(gen_frame, textvariable=self.var_extra_min_hit, width=10).grid(
            row=4, column=3, sticky="w"
        )

        sym_frame = ttk.LabelFrame(
            parent,
            text="فیلتر اسپرد، ماکزیمم بار، ساعت ترید، تایم‌فریم و وین‌ریت زنده هر نماد",
            padding=6,
        )
        sym_frame.pack(fill="x", padx=4, pady=3)

        headers = [
            "نماد",
            "فعال",
            "مکس اسپرد",
            "Max Bars",
            "فیلتر ساعت",
            "شروع",
            "AM/PM",
            "پایان",
            "AM/PM",
            "تایم‌فریم (TF)",
            "وین‌ریت زنده (WinRate)",
            "جزئیات / آپدیت",
        ]
        for col_idx, h in enumerate(headers):
            ttk.Label(
                sym_frame, text=h, font=("TkDefaultFont", 9, "bold"), style="Panel.TLabel"
            ).grid(row=0, column=col_idx, padx=5, pady=2)

        for row_idx, sym in enumerate(DEFAULT_GUI_CONFIG["symbol_filters"].keys(), start=1):
            v_en = tk.BooleanVar()
            v_sp = tk.StringVar()
            v_bars = tk.StringVar(value="640")
            v_ten = tk.BooleanVar()
            v_st = tk.StringVar()
            v_st_ampm = tk.StringVar(value="AM")
            v_nd = tk.StringVar()
            v_nd_ampm = tk.StringVar(value="PM")

            ttk.Label(
                sym_frame, text=sym, style="Panel.TLabel", font=("TkDefaultFont", 9, "bold")
            ).grid(row=row_idx, column=0, padx=5, pady=2)
            ttk.Checkbutton(sym_frame, variable=v_en).grid(row=row_idx, column=1)
            ttk.Entry(sym_frame, textvariable=v_sp, width=8).grid(row=row_idx, column=2)
            ttk.Entry(sym_frame, textvariable=v_bars, width=7).grid(row=row_idx, column=3)
            ttk.Checkbutton(sym_frame, variable=v_ten).grid(row=row_idx, column=4)
            ttk.Entry(sym_frame, textvariable=v_st, width=6).grid(row=row_idx, column=5)
            ttk.Combobox(
                sym_frame, textvariable=v_st_ampm, values=["AM", "PM"], width=4, state="readonly"
            ).grid(row=row_idx, column=6)
            ttk.Entry(sym_frame, textvariable=v_nd, width=6).grid(row=row_idx, column=7)
            ttk.Combobox(
                sym_frame, textvariable=v_nd_ampm, values=["AM", "PM"], width=4, state="readonly"
            ).grid(row=row_idx, column=8)

            lbl_tf = ttk.Label(
                sym_frame, text="-", style="TfBadge.TLabel", width=11, anchor="center"
            )
            lbl_tf.grid(row=row_idx, column=9, padx=5)

            lbl_wr = ttk.Label(
                sym_frame,
                text="در انتظار اسکن...",
                style="WinIdle.TLabel",
                width=19,
                anchor="center",
            )
            lbl_wr.grid(row=row_idx, column=10, padx=5)

            lbl_info = ttk.Label(
                sym_frame, text="-", style="Panel.TLabel", width=21, anchor="center"
            )
            lbl_info.grid(row=row_idx, column=11, padx=5)

            self.symbol_vars[sym] = {
                "enabled": v_en,
                "max_spread": v_sp,
                "max_bars": v_bars,
                "time_enabled": v_ten,
                "start": v_st,
                "start_ampm": v_st_ampm,
                "end": v_nd,
                "end_ampm": v_nd_ampm,
                "lbl_tf": lbl_tf,
                "lbl_winrate": lbl_wr,
                "lbl_info": lbl_info,
            }

        self.extra_frame = ttk.LabelFrame(
            parent,
            text="جفت‌ارزهای اصلی اضافه (اسکن سفارشی و معامله فقط با وین‌ریت >= 85%)",
            padding=6,
        )
        self.extra_frame.pack(fill="x", padx=4, pady=3)

        for offset, sym in enumerate(EXTRA_MAJORS_DISPLAY):
            v_tf = tk.StringVar(value="AUTO")
            ttk.Label(
                self.extra_frame,
                text=sym,
                style="Panel.TLabel",
                font=("TkDefaultFont", 9, "bold"),
                width=12,
            ).grid(row=offset, column=0, padx=5, pady=2, sticky="w")

            cmb_tf = ttk.Combobox(
                self.extra_frame,
                textvariable=v_tf,
                values=list(EXTRA_TF_CHOICES),
                width=7,
                state="readonly",
            )
            cmb_tf.grid(row=offset, column=1, padx=4)

            lbl_cond = ttk.Label(
                self.extra_frame,
                text="شرط: >=85%",
                style="WinIdle.TLabel",
                width=14,
                anchor="center",
            )
            lbl_cond.grid(row=offset, column=2, padx=5)

            lbl_tf = ttk.Label(
                self.extra_frame, text="-", style="TfBadge.TLabel", width=10, anchor="center"
            )
            lbl_tf.grid(row=offset, column=3, padx=5)

            lbl_wr = ttk.Label(
                self.extra_frame,
                text="در انتظار اسکن...",
                style="WinIdle.TLabel",
                width=20,
                anchor="center",
            )
            lbl_wr.grid(row=offset, column=4, padx=5)

            lbl_info = ttk.Label(
                self.extra_frame, text="-", style="Panel.TLabel", width=28, anchor="center"
            )
            lbl_info.grid(row=offset, column=5, padx=5)

            self.extra_symbol_rows[sym] = {
                "tf_var": v_tf,
                "lbl_cond": lbl_cond,
                "lbl_tf": lbl_tf,
                "lbl_winrate": lbl_wr,
                "lbl_info": lbl_info,
            }

        log_frame = ttk.LabelFrame(parent, text="لاگ زنده اجرای ربات", padding=6)
        log_frame.pack(fill="both", expand=True, padx=4, pady=3)

        self.txt_log = tk.Text(log_frame, height=10, wrap="none", relief="flat", borderwidth=1)
        self.txt_log.pack(fill="both", expand=True)

        self.log_menu = tk.Menu(self.txt_log, tearoff=0)
        self.log_menu.add_command(label="کپی انتخاب‌شده", command=self.copy_selected_logs)
        self.log_menu.add_command(label="کپی کل لاگ", command=self.copy_all_logs)
        self.log_menu.add_separator()
        self.log_menu.add_command(label="پاک کردن لاگ", command=self.clear_logs)
        self.txt_log.bind("<Button-3>", self._show_log_menu)

    def _build_positions_tab(self, parent: ttk.Frame):
        pos_top = ttk.Frame(parent, padding=8)
        pos_top.pack(fill="x")

        self.btn_refresh_pos = ttk.Button(
            pos_top, text="به‌روزرسانی پوزیشن‌ها", command=self.refresh_positions_now
        )
        self.btn_refresh_pos.pack(side="left", padx=4)

        self.lbl_pos_magic = ttk.Label(pos_top, text="Magic: -")
        self.lbl_pos_magic.pack(side="left", padx=12)

        self.lbl_pos_summary = ttk.Label(
            pos_top, text="تعداد: 0 | سود لحظه‌ای کل: $0.00", font=("TkDefaultFont", 9, "bold")
        )
        self.lbl_pos_summary.pack(side="right", padx=8)

        table_frame = ttk.Frame(parent, padding=(8, 0, 8, 8))
        table_frame.pack(fill="both", expand=True)

        columns = (
            "ticket",
            "magic",
            "symbol",
            "side",
            "volume",
            "open_price",
            "current_price",
            "sl",
            "profit",
        )
        self.pos_tree = ttk.Treeview(table_frame, columns=columns, show="headings", height=18)

        headings_map = {
            "ticket": "تیکت",
            "magic": "مجیک",
            "symbol": "نماد",
            "side": "جهت",
            "volume": "حجم (Lot)",
            "open_price": "قیمت ورود",
            "current_price": "قیمت لحظه‌ای",
            "sl": "حد ضرر (SL)",
            "profit": "سود لحظه‌ای ($)",
        }
        widths_map = {
            "ticket": 95,
            "magic": 95,
            "symbol": 100,
            "side": 75,
            "volume": 85,
            "open_price": 115,
            "current_price": 115,
            "sl": 115,
            "profit": 120,
        }

        for col in columns:
            self.pos_tree.heading(col, text=headings_map[col])
            self.pos_tree.column(col, width=widths_map[col], anchor="center")

        self.pos_tree.tag_configure("profit_pos", foreground="#34d399")
        self.pos_tree.tag_configure("profit_neg", foreground="#f87171")
        self.pos_tree.tag_configure("profit_zero", foreground="#cbd5e1")

        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=self.pos_tree.yview)
        self.pos_tree.configure(yscrollcommand=scrollbar.set)

        self.pos_tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

    def _build_risk_tab(self, parent: ttk.Frame):
        self.var_atr_calc_enabled = tk.BooleanVar(value=True)
        self.var_sl_atr = tk.StringVar(value="1.6")

        self.var_tp1_enabled = tk.BooleanVar(value=True)
        self.var_tp1_atr = tk.StringVar(value="0.8")
        self.var_tp1_exit_pct = tk.StringVar(value="40.0")

        self.var_tp2_enabled = tk.BooleanVar(value=True)
        self.var_tp2_atr = tk.StringVar(value="1.6")
        self.var_tp2_exit_pct = tk.StringVar(value="35.0")

        self.var_tp3_enabled = tk.BooleanVar(value=True)
        self.var_tp3_atr = tk.StringVar(value="3.2")
        self.var_tp3_exit_pct = tk.StringVar(value="25.0")

        self.var_be_enabled = tk.BooleanVar(value=True)
        self.var_be_trigger_atr = tk.StringVar(value="0.75")
        self.var_be_offset_atr = tk.StringVar(value="0.05")

        self.var_init_trail_enabled = tk.BooleanVar(value=True)
        self.var_init_trail_start_atr = tk.StringVar(value="1.0")
        self.var_init_trail_step_atr = tk.StringVar(value="0.25")

        self.var_ladder_enabled = tk.BooleanVar(value=True)
        self.ladder_rows = []

        # نوار بالای تب ریسک
        top_risk_bar = ttk.Frame(parent, padding=(6, 4))
        top_risk_bar.pack(fill="x")

        ttk.Button(
            top_risk_bar, text="ذخیره تنظیمات ریسک (JSON)", command=self.save_config
        ).pack(side="left", padx=4)
        ttk.Label(
            top_risk_bar,
            text="تغییرات این تب با زدن دکمه ذخیره تنظیمات ریسک در dp_gui_config.json ثبت می‌شود (بر مبنای ATR).",
            style="Muted.TLabel",
        ).pack(side="left", padx=8)

        # ۱) حد ضرر (SL) و اهداف سود (TP1 / TP2 / TP3) با ضریب ATR
        tp_sl_frame = ttk.LabelFrame(
            parent, text="حد ضرر (SL) و اهداف سود (TP1 / TP2 / TP3) با ضریب ATR", padding=6
        )
        tp_sl_frame.pack(fill="x", padx=6, pady=3)

        ttk.Checkbutton(
            tp_sl_frame,
            text="فعال بودن محاسبه SL و TP با ضریب ATR",
            variable=self.var_atr_calc_enabled,
        ).grid(row=0, column=0, columnspan=2, sticky="w", padx=4, pady=2)

        ttk.Label(tp_sl_frame, text="ضریب استاپ‌لاس (SL ATR):", style="Panel.TLabel").grid(
            row=0, column=2, sticky="e", padx=4, pady=2
        )
        ttk.Entry(tp_sl_frame, textvariable=self.var_sl_atr, width=8).grid(
            row=0, column=3, sticky="w", padx=4, pady=2
        )

        # TP1
        ttk.Checkbutton(tp_sl_frame, text="فعال‌سازی TP1", variable=self.var_tp1_enabled).grid(
            row=1, column=0, sticky="w", padx=4, pady=2
        )
        ttk.Label(tp_sl_frame, text="ضریب TP1 (ATR):", style="Panel.TLabel").grid(
            row=1, column=1, sticky="e", padx=4, pady=2
        )
        ttk.Entry(tp_sl_frame, textvariable=self.var_tp1_atr, width=8).grid(
            row=1, column=2, sticky="w", padx=4, pady=2
        )
        ttk.Label(tp_sl_frame, text="درصد خروج حجم (%):", style="Panel.TLabel").grid(
            row=1, column=3, sticky="e", padx=4, pady=2
        )
        ttk.Entry(tp_sl_frame, textvariable=self.var_tp1_exit_pct, width=8).grid(
            row=1, column=4, sticky="w", padx=4, pady=2
        )

        # TP2
        ttk.Checkbutton(tp_sl_frame, text="فعال‌سازی TP2", variable=self.var_tp2_enabled).grid(
            row=2, column=0, sticky="w", padx=4, pady=2
        )
        ttk.Label(tp_sl_frame, text="ضریب TP2 (ATR):", style="Panel.TLabel").grid(
            row=2, column=1, sticky="e", padx=4, pady=2
        )
        ttk.Entry(tp_sl_frame, textvariable=self.var_tp2_atr, width=8).grid(
            row=2, column=2, sticky="w", padx=4, pady=2
        )
        ttk.Label(tp_sl_frame, text="درصد خروج حجم (%):", style="Panel.TLabel").grid(
            row=2, column=3, sticky="e", padx=4, pady=2
        )
        ttk.Entry(tp_sl_frame, textvariable=self.var_tp2_exit_pct, width=8).grid(
            row=2, column=4, sticky="w", padx=4, pady=2
        )

        # TP3
        ttk.Checkbutton(tp_sl_frame, text="فعال‌سازی TP3", variable=self.var_tp3_enabled).grid(
            row=3, column=0, sticky="w", padx=4, pady=2
        )
        ttk.Label(tp_sl_frame, text="ضریب TP3 (ATR):", style="Panel.TLabel").grid(
            row=3, column=1, sticky="e", padx=4, pady=2
        )
        ttk.Entry(tp_sl_frame, textvariable=self.var_tp3_atr, width=8).grid(
            row=3, column=2, sticky="w", padx=4, pady=2
        )
        ttk.Label(tp_sl_frame, text="درصد خروج حجم (%):", style="Panel.TLabel").grid(
            row=3, column=3, sticky="e", padx=4, pady=2
        )
        ttk.Entry(tp_sl_frame, textvariable=self.var_tp3_exit_pct, width=8).grid(
            row=3, column=4, sticky="w", padx=4, pady=2
        )

        # ۲) تنظیمات بریک‌ایون (Break-Even) بر اساس ATR
        be_frame = ttk.LabelFrame(
            parent, text="تنظیمات بریک‌ایون (Break-Even - بر اساس ATR)", padding=6
        )
        be_frame.pack(fill="x", padx=6, pady=3)

        ttk.Checkbutton(
            be_frame, text="روشن/خاموش کردن بریک‌ایون", variable=self.var_be_enabled
        ).grid(row=0, column=0, sticky="w", padx=6, pady=2)

        ttk.Label(be_frame, text="نقطه فعال‌سازی (ATR):", style="Panel.TLabel").grid(
            row=0, column=1, sticky="e", padx=6, pady=2
        )
        ttk.Entry(be_frame, textvariable=self.var_be_trigger_atr, width=8).grid(
            row=0, column=2, sticky="w", padx=4, pady=2
        )

        ttk.Label(be_frame, text="آفست قفل سود (ATR):", style="Panel.TLabel").grid(
            row=0, column=3, sticky="e", padx=6, pady=2
        )
        ttk.Entry(be_frame, textvariable=self.var_be_offset_atr, width=8).grid(
            row=0, column=4, sticky="w", padx=4, pady=2
        )

        # ۳) تریل استاپ اولیه (Initial Trailing Stop) بر اساس ATR
        init_trail_frame = ttk.LabelFrame(
            parent,
            text="تریل استاپ اولیه (Initial Trailing Stop - متفاوت از تریل پله‌ای ۱ تا ۱۰ - بر اساس ATR)",
            padding=6,
        )
        init_trail_frame.pack(fill="x", padx=6, pady=3)

        ttk.Checkbutton(
            init_trail_frame,
            text="روشن/خاموش کردن تریل استاپ اولیه",
            variable=self.var_init_trail_enabled,
        ).grid(row=0, column=0, sticky="w", padx=6, pady=2)

        ttk.Label(init_trail_frame, text="حداقل شروع تریل اولیه (ATR):", style="Panel.TLabel").grid(
            row=0, column=1, sticky="e", padx=6, pady=2
        )
        ttk.Entry(init_trail_frame, textvariable=self.var_init_trail_start_atr, width=8).grid(
            row=0, column=2, sticky="w", padx=4, pady=2
        )

        ttk.Label(init_trail_frame, text="گام حرکت تریل اولیه (ATR):", style="Panel.TLabel").grid(
            row=0, column=3, sticky="e", padx=6, pady=2
        )
        ttk.Entry(init_trail_frame, textvariable=self.var_init_trail_step_atr, width=8).grid(
            row=0, column=4, sticky="w", padx=4, pady=2
        )

        # ۴) تریل استاپ پله‌ای (Ladder Trailing Stop - تا ۱۰ پله) بر اساس ATR
        ladder_frame = ttk.LabelFrame(
            parent,
            text="تریل استاپ پله‌ای (Ladder Trailing Stop - تا ۱۰ پله - بر اساس ATR)",
            padding=6,
        )
        ladder_frame.pack(fill="x", padx=6, pady=3)

        ladder_top = ttk.Frame(ladder_frame)
        ladder_top.grid(row=0, column=0, columnspan=10, sticky="w", pady=(0, 4))

        ttk.Checkbutton(
            ladder_top,
            text="روشن/خاموش کردن تریل استاپ پله‌ای (۱ تا ۱۰)",
            variable=self.var_ladder_enabled,
        ).pack(side="left", padx=4)
        ttk.Label(
            ladder_top,
            text="برای هر پله: تیک فعال بودن، تریگر شروع (ضریب ATR) و مقدار قفل استاپ (ضریب ATR) را تنظیم کنید.",
            style="Muted.TLabel",
        ).pack(side="left", padx=8)

        # چیدمان ۵ ردیف × ۲ ستون (جمعاً ۱۰ پله) مشابه تصویر
        for idx in range(10):
            col_group = 0 if idx < 5 else 5
            row_idx = (idx % 5) + 1

            v_en = tk.BooleanVar(value=DEFAULT_LADDER_STEPS[idx]["enabled"])
            v_trig = tk.StringVar(value=str(DEFAULT_LADDER_STEPS[idx]["trigger_atr"]))
            v_lock = tk.StringVar(value=str(DEFAULT_LADDER_STEPS[idx]["lock_atr"]))

            ttk.Checkbutton(ladder_frame, text=f"پله {idx + 1}", variable=v_en).grid(
                row=row_idx, column=col_group + 0, sticky="w", padx=6, pady=2
            )
            ttk.Label(ladder_frame, text="تریگر (ATR):", style="Panel.TLabel").grid(
                row=row_idx, column=col_group + 1, sticky="e", padx=3, pady=2
            )
            ttk.Entry(ladder_frame, textvariable=v_trig, width=7).grid(
                row=row_idx, column=col_group + 2, sticky="w", padx=3, pady=2
            )
            ttk.Label(ladder_frame, text="قفل (ATR):", style="Panel.TLabel").grid(
                row=row_idx, column=col_group + 3, sticky="e", padx=3, pady=2
            )
            ttk.Entry(ladder_frame, textvariable=v_lock, width=7).grid(
                row=row_idx, column=col_group + 4, sticky="w", padx=(3, 14), pady=2
            )

            self.ladder_rows.append({
                "enabled": v_en,
                "trigger_atr": v_trig,
                "lock_atr": v_lock,
            })

    def _current_magic(self) -> int:
        try:
            return int(str(self.var_magic.get()).strip())
        except Exception:
            return int(self.data.get("order_magic", 20261126))

    def _read_winrates_cached(self) -> dict | None:
        if not os.path.exists(LIVE_WINRATES_PATH):
            self._last_winrates_mtime = -1.0
            self._cached_winrates_data = None
            return None
        try:
            mtime = os.path.getmtime(LIVE_WINRATES_PATH)
            if mtime != self._last_winrates_mtime:
                with open(LIVE_WINRATES_PATH, "r", encoding="utf-8") as f:
                    self._cached_winrates_data = json.load(f)
                self._last_winrates_mtime = mtime
            return self._cached_winrates_data
        except Exception:
            return self._cached_winrates_data

    def _extract_winrate_entry(self, raw_stats, sym: str) -> dict | None:
        if not isinstance(raw_stats, dict):
            return None
        entry = raw_stats.get(sym)
        if isinstance(entry, dict):
            return entry
        symbols_map = raw_stats.get("symbols")
        if isinstance(symbols_map, dict) and isinstance(symbols_map.get(sym), dict):
            return symbols_map.get(sym)
        return None

    def _update_live_winrates_ui(self):
        if self._closing:
            return
        min_hr = _safe_float(
            self.var_min_hit.get(), _safe_float(self.data.get("min_hit_rate", 55.0), 55.0)
        )
        extra_hr_thr = _safe_float(
            self.var_extra_min_hit.get(),
            _safe_float(
                self.data.get("extra_symbols_min_hit_rate", EXTRA_MIN_HIT_RATE_DEFAULT),
                EXTRA_MIN_HIT_RATE_DEFAULT,
            ),
        )
        stats = self._read_winrates_cached()

        if hasattr(self, "extra_frame"):
            self.extra_frame.configure(
                text=f"جفت‌ارزهای اصلی اضافه (اسکن سفارشی و معامله فقط با وین‌ریت >= {extra_hr_thr:.0f}%)"
            )

        for sym, widgets in self.symbol_vars.items():
            lbl_tf: ttk.Label = widgets["lbl_tf"]
            lbl_wr: ttk.Label = widgets["lbl_winrate"]
            lbl_info: ttk.Label = widgets["lbl_info"]

            if not bool(widgets["enabled"].get()):
                lbl_tf.config(text="-")
                lbl_wr.config(text="غیرفعال", style="WinIdle.TLabel")
                lbl_info.config(text="-")
                continue

            item = self._extract_winrate_entry(stats, sym)
            if item is None:
                lbl_tf.config(text="-")
                lbl_wr.config(text="در انتظار اسکن...", style="WinIdle.TLabel")
                lbl_info.config(text="-")
                continue

            hr = _safe_float(item.get("hit_rate"), 0.0)
            wins = _safe_int(item.get("wins"), 0)
            sigs = _safe_int(item.get("signals"), 0)
            tf = str(item.get("timeframe") or "-").strip() or "-"
            var = str(item.get("variant") or "").strip()
            direction = str(item.get("direction") or "").strip()
            updated = str(item.get("updated_at") or "").strip()

            wr_text = f"{hr:.1f}% ({wins}/{sigs})"
            info_parts = [p for p in (var, direction, f"[{updated}]" if updated else "") if p]
            info_text = " ".join(info_parts) if info_parts else "-"

            lbl_tf.config(text=tf)
            lbl_wr.config(
                text=wr_text,
                style="WinPass.TLabel" if hr >= min_hr else "WinFail.TLabel",
            )
            lbl_info.config(text=info_text)

        for sym, widgets in self.extra_symbol_rows.items():
            lbl_cond: ttk.Label = widgets["lbl_cond"]
            lbl_tf: ttk.Label = widgets["lbl_tf"]
            lbl_wr: ttk.Label = widgets["lbl_winrate"]
            lbl_info: ttk.Label = widgets["lbl_info"]

            lbl_cond.config(text=f"شرط: >={extra_hr_thr:.0f}%")
            item = self._extract_winrate_entry(stats, sym)
            if item is None:
                lbl_tf.config(text="-")
                lbl_wr.config(text="در انتظار اسکن...", style="WinIdle.TLabel")
                lbl_info.config(text="-")
                continue

            hr = _safe_float(item.get("hit_rate"), 0.0)
            wins = _safe_int(item.get("wins"), 0)
            sigs = _safe_int(item.get("signals"), 0)
            tf = str(item.get("timeframe") or "-").strip() or "-"
            updated = str(item.get("updated_at") or "").strip()
            elig = (
                f"مجاز (>={extra_hr_thr:.0f}%)"
                if hr >= extra_hr_thr
                else f"رد (<{extra_hr_thr:.0f}%)"
            )

            lbl_tf.config(text=tf)
            lbl_wr.config(
                text=f"{hr:.1f}% ({wins}/{sigs})",
                style="WinPass.TLabel" if hr >= extra_hr_thr else "WinFail.TLabel",
            )
            lbl_info.config(text=f"{elig} {f'[{updated}]' if updated else ''}".strip())

    def refresh_positions_now(self):
        if self._closing:
            return
        self._update_live_winrates_ui()
        if self._refresh_inflight:
            return
        self._refresh_inflight = True
        magic_val = self._current_magic()
        threading.Thread(
            target=self._fetch_positions_worker, args=(magic_val,), daemon=True
        ).start()

    def _fetch_positions_worker(self, magic_val: int):
        rows: list[tuple] = []
        total_profit = 0.0
        error_msg: str | None = None
        guard_label = "حساب فعلی: نامشخص"

        with self._mt5_lock:
            if self._closing:
                self._refresh_inflight = False
                return

            cfg = EngineConfig()
            term_info = mt5.terminal_info()
            if term_info is None:
                ok = ensure_mt5_connection(cfg, allow_launch=False)
                if not ok:
                    error_msg = f"MT5 init error: {mt5.last_error()}"

            if error_msg is None:
                acc_info = mt5.account_info()
                if acc_info is not None:
                    g_ok, g_msg = cfg.check_account_guard(acc_info)
                    guard_label = f"{'مجاز' if g_ok else 'هشدار'}: {g_msg}"

                positions = mt5.positions_get()
                if positions is None:
                    err = mt5.last_error()
                    if err[0] != 1:
                        error_msg = f"positions_get error: {err}"
                else:
                    for pos in positions:
                        if int(pos.magic) != magic_val:
                            continue
                        side = "BUY" if pos.type == mt5.POSITION_TYPE_BUY else "SELL"
                        tick = mt5.symbol_info_tick(pos.symbol)
                        if tick is not None:
                            cur_price = float(tick.bid if side == "BUY" else tick.ask)
                        else:
                            cur_price = float(pos.price_current)

                        digits = self._digits_cache.get(pos.symbol)
                        if digits is None:
                            info = mt5.symbol_info(pos.symbol)
                            digits = int(info.digits) if info is not None else 5
                            self._digits_cache[pos.symbol] = digits

                        profit_val = float(pos.profit)
                        total_profit += profit_val

                        tag = (
                            "profit_pos"
                            if profit_val > 0
                            else ("profit_neg" if profit_val < 0 else "profit_zero")
                        )
                        rows.append((
                            (
                                int(pos.ticket),
                                int(pos.magic),
                                str(pos.symbol),
                                side,
                                f"{float(pos.volume):.2f}",
                                f"{float(pos.price_open):.{digits}f}",
                                f"{cur_price:.{digits}f}",
                                f"{float(pos.sl):.{digits}f}",
                                f"{profit_val:+.2f}",
                            ),
                            tag,
                        ))

        self._refresh_inflight = False
        if not self._closing:
            self.root.after(
                0,
                self._apply_positions_ui,
                magic_val,
                rows,
                total_profit,
                error_msg,
                guard_label,
            )

    def _apply_positions_ui(
        self,
        magic_val: int,
        rows: list[tuple],
        total_profit: float,
        error_msg: str | None,
        guard_label: str,
    ):
        if self._closing:
            return
        self.lbl_guard_status.config(text=guard_label)
        self.lbl_pos_magic.config(text=f"Magic: {magic_val}")
        for item in self.pos_tree.get_children():
            self.pos_tree.delete(item)

        for vals, tag in rows:
            self.pos_tree.insert("", "end", values=vals, tags=(tag,))

        if error_msg:
            self.lbl_pos_summary.config(text=f"تعداد: {len(rows)} | {error_msg}")
        else:
            self.lbl_pos_summary.config(
                text=f"تعداد: {len(rows)} | سود لحظه‌ای کل: ${total_profit:+.2f}"
            )

    def _schedule_positions_poll(self):
        if self._closing:
            return
        self.refresh_positions_now()
        self.root.after(4000, self._schedule_positions_poll)

    def _show_log_menu(self, event):
        try:
            self.log_menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.log_menu.grab_release()

    def copy_all_logs(self):
        content = self.txt_log.get("1.0", "end-1c")
        self.root.clipboard_clear()
        self.root.clipboard_append(content)
        self.root.update()
        self.lbl_status.config(text="وضعیت: کل لاگ کپی شد")

    def copy_selected_logs(self):
        try:
            selected = self.txt_log.get("sel.first", "sel.last")
            self.root.clipboard_clear()
            self.root.clipboard_append(selected)
            self.root.update()
            self.lbl_status.config(text="وضعیت: متن انتخابی کپی شد")
        except tk.TclError:
            pass

    def clear_logs(self):
        self.txt_log.delete("1.0", "end")
        self.lbl_status.config(text="وضعیت: لاگ پاک شد")

    def _populate_from_data(self):
        d = self.data
        self.var_live.set(bool(d.get("live_trading_enabled", True)))
        self.var_recover.set(bool(d.get("recover_open_positions_on_start", True)))
        self.var_trailing.set(bool(d.get("trailing_enabled", True)))
        self.var_multi_pos.set(bool(d.get("allow_multiple_positions_per_symbol", False)))

        self.var_risk_pct.set(str(d.get("max_risk_percent_per_trade", 2.0)))
        self.var_balance.set(str(d.get("default_account_balance", 500.0)))
        self.var_min_hit.set(str(d.get("min_hit_rate", 55.0)))
        self.var_trail_steps.set(str(d.get("max_trail_steps", 10)))
        self.var_magic.set(str(d.get("order_magic", 20261126)))
        self.var_extra_min_hit.set(
            str(d.get("extra_symbols_min_hit_rate", EXTRA_MIN_HIT_RATE_DEFAULT))
        )

        rm = d.get("risk_management") if isinstance(d.get("risk_management"), dict) else {}
        targets = rm.get("targets") if isinstance(rm.get("targets"), dict) else {}
        sl_cfg = rm.get("stop_loss") if isinstance(rm.get("stop_loss"), dict) else {}
        be_cfg = rm.get("break_even") if isinstance(rm.get("break_even"), dict) else {}
        init_trail = (
            rm.get("initial_trailing_stop")
            if isinstance(rm.get("initial_trailing_stop"), dict)
            else {}
        )
        ladder_cfg = (
            rm.get("ladder_trailing_stop")
            if isinstance(rm.get("ladder_trailing_stop"), dict)
            else {}
        )

        self.var_atr_calc_enabled.set(bool(rm.get("atr_based_enabled", True)))
        self.var_sl_atr.set(
            str(sl_cfg.get("sl_atr_mult", DEFAULT_RISK_MANAGEMENT["stop_loss"]["sl_atr_mult"]))
        )

        self.var_tp1_enabled.set(bool(targets.get("tp1_enabled", True)))
        self.var_tp1_atr.set(
            str(targets.get("tp1_atr_mult", DEFAULT_RISK_MANAGEMENT["targets"]["tp1_atr_mult"]))
        )
        self.var_tp1_exit_pct.set(str(targets.get("tp1_exit_pct", 40.0)))

        self.var_tp2_enabled.set(bool(targets.get("tp2_enabled", True)))
        self.var_tp2_atr.set(
            str(targets.get("tp2_atr_mult", DEFAULT_RISK_MANAGEMENT["targets"]["tp2_atr_mult"]))
        )
        self.var_tp2_exit_pct.set(str(targets.get("tp2_exit_pct", 35.0)))

        self.var_tp3_enabled.set(bool(targets.get("tp3_enabled", True)))
        self.var_tp3_atr.set(
            str(targets.get("tp3_atr_mult", DEFAULT_RISK_MANAGEMENT["targets"]["tp3_atr_mult"]))
        )
        self.var_tp3_exit_pct.set(str(targets.get("tp3_exit_pct", 25.0)))

        self.var_be_enabled.set(
            bool(be_cfg.get("enabled", DEFAULT_RISK_MANAGEMENT["break_even"]["enabled"]))
        )
        self.var_be_trigger_atr.set(str(be_cfg.get("trigger_atr_mult", 0.75)))
        self.var_be_offset_atr.set(str(be_cfg.get("offset_atr_mult", 0.05)))

        self.var_init_trail_enabled.set(
            bool(
                init_trail.get(
                    "enabled", DEFAULT_RISK_MANAGEMENT["initial_trailing_stop"]["enabled"]
                )
            )
        )
        self.var_init_trail_start_atr.set(str(init_trail.get("start_atr_mult", 1.0)))
        self.var_init_trail_step_atr.set(str(init_trail.get("step_atr_mult", 0.25)))

        self.var_ladder_enabled.set(
            bool(ladder_cfg.get("enabled", self.var_trailing.get()))
        )
        raw_steps = ladder_cfg.get("steps")
        for idx, row_widgets in enumerate(self.ladder_rows):
            default_step = DEFAULT_LADDER_STEPS[idx]
            step_data = (
                raw_steps[idx]
                if isinstance(raw_steps, list)
                and idx < len(raw_steps)
                and isinstance(raw_steps[idx], dict)
                else default_step
            )
            trig_val = _safe_float(step_data.get("trigger_atr"), default_step["trigger_atr"])
            lock_val = _safe_float(step_data.get("lock_atr"), default_step["lock_atr"])

            # اگر پله‌های ۴ به بعد در فایل قدیمی 0.0 بودند، مقدار پلکانی ATR جایگزین می‌شود
            if idx >= 3 and trig_val == 0.0 and lock_val == 0.0:
                trig_val = default_step["trigger_atr"]
                lock_val = default_step["lock_atr"]

            row_widgets["enabled"].set(bool(step_data.get("enabled", default_step["enabled"])))
            row_widgets["trigger_atr"].set(str(trig_val))
            row_widgets["lock_atr"].set(str(lock_val))

        extra_list = d.get("extra_scan_symbols")
        if isinstance(extra_list, list) and extra_list:
            self.var_extra_majors.set(
                ", ".join(str(x).strip() for x in extra_list if str(x).strip())
            )
        else:
            self.var_extra_majors.set(", ".join(EXTRA_MAJORS_DISPLAY))

        tf_map = d.get("extra_symbol_timeframes", {})
        if not isinstance(tf_map, dict):
            tf_map = {}
        for sym, widgets in self.extra_symbol_rows.items():
            chosen_tf = str(tf_map.get(sym, "AUTO")).strip().upper()
            if chosen_tf not in EXTRA_TF_CHOICES:
                chosen_tf = "AUTO"
            widgets["tf_var"].set(chosen_tf)

        guard = d.get("account_guard", {})
        self.var_guard_en.set(bool(guard.get("enabled", True)))
        self.var_demo_only.set(bool(guard.get("demo_only", True)))
        self.var_strict_stop.set(bool(guard.get("strict_stop_on_mismatch", True)))
        logins = guard.get("allowed_logins", [])
        servers = guard.get("allowed_servers", [])
        self.var_allowed_logins.set(
            ", ".join(str(x) for x in logins) if isinstance(logins, list) else ""
        )
        self.var_allowed_servers.set(
            ", ".join(str(x) for x in servers) if isinstance(servers, list) else ""
        )

        g_time = d.get("global_trading_hours", {})
        self.var_global_time_en.set(bool(g_time.get("enabled", False)))
        gs_12, gs_ampm = _split_24h_to_12h(str(g_time.get("start", "00:00")))
        ge_12, ge_ampm = _split_24h_to_12h(str(g_time.get("end", "23:59")))
        self.var_g_start.set(gs_12)
        self.var_g_start_ampm.set(gs_ampm)
        self.var_g_end.set(ge_12)
        self.var_g_end_ampm.set(ge_ampm)

        s_filters = d.get("symbol_filters", {})
        for sym, widgets in self.symbol_vars.items():
            sc = s_filters.get(sym, {})
            widgets["enabled"].set(bool(sc.get("enabled", True)))
            widgets["max_spread"].set(str(sc.get("max_spread", 35.0)))
            widgets["max_bars"].set(str(_safe_int(sc.get("max_bars"), 640)))
            widgets["time_enabled"].set(bool(sc.get("time_enabled", False)))
            st_12, st_ampm = _split_24h_to_12h(str(sc.get("start", "00:00")))
            nd_12, nd_ampm = _split_24h_to_12h(str(sc.get("end", "23:59")))
            widgets["start"].set(st_12)
            widgets["start_ampm"].set(st_ampm)
            widgets["end"].set(nd_12)
            widgets["end_ampm"].set(nd_ampm)

    def save_config(self):
        try:
            parsed_logins = [
                int(x.strip())
                for x in self.var_allowed_logins.get().split(",")
                if x.strip().isdigit()
            ]
            parsed_servers = [
                s.strip()
                for s in self.var_allowed_servers.get().split(",")
                if s.strip()
            ]
            parsed_extra = [
                s.strip()
                for s in self.var_extra_majors.get().split(",")
                if s.strip()
            ] or list(EXTRA_MAJORS_DISPLAY)

            extra_hr_val = float(self.var_extra_min_hit.get())
            extra_tf_payload = {
                sym: str(widgets["tf_var"].get() or "AUTO").strip().upper()
                for sym, widgets in self.extra_symbol_rows.items()
            }

            sl_val = float(self.var_sl_atr.get())
            tp1_val = float(self.var_tp1_atr.get())
            tp2_val = float(self.var_tp2_atr.get())
            tp3_val = float(self.var_tp3_atr.get())

            tp1_exit = float(self.var_tp1_exit_pct.get())
            tp2_exit = float(self.var_tp2_exit_pct.get())
            tp3_exit = float(self.var_tp3_exit_pct.get())

            be_trig_atr = float(self.var_be_trigger_atr.get())
            be_off_atr = float(self.var_be_offset_atr.get())

            init_start_atr = float(self.var_init_trail_start_atr.get())
            init_step_atr = float(self.var_init_trail_step_atr.get())

            ladder_steps_payload = []
            for idx, row_widgets in enumerate(self.ladder_rows):
                ladder_steps_payload.append({
                    "step": idx + 1,
                    "enabled": bool(row_widgets["enabled"].get()),
                    "trigger_atr": float(row_widgets["trigger_atr"].get()),
                    "lock_atr": float(row_widgets["lock_atr"].get()),
                })

            risk_mgmt_payload = {
                "atr_based_enabled": bool(self.var_atr_calc_enabled.get()),
                "targets": {
                    "tp1_enabled": bool(self.var_tp1_enabled.get()),
                    "tp1_atr_mult": tp1_val,
                    "tp1_exit_pct": tp1_exit,
                    "tp2_enabled": bool(self.var_tp2_enabled.get()),
                    "tp2_atr_mult": tp2_val,
                    "tp2_exit_pct": tp2_exit,
                    "tp3_enabled": bool(self.var_tp3_enabled.get()),
                    "tp3_atr_mult": tp3_val,
                    "tp3_exit_pct": tp3_exit,
                },
                "stop_loss": {
                    "sl_atr_mult": sl_val,
                },
                "break_even": {
                    "enabled": bool(self.var_be_enabled.get()),
                    "trigger_atr_mult": be_trig_atr,
                    "offset_atr_mult": be_off_atr,
                },
                "initial_trailing_stop": {
                    "enabled": bool(self.var_init_trail_enabled.get()),
                    "start_atr_mult": init_start_atr,
                    "step_atr_mult": init_step_atr,
                },
                "ladder_trailing_stop": {
                    "enabled": bool(self.var_ladder_enabled.get()),
                    "steps": ladder_steps_payload,
                },
            }

            g_start_24 = _combine_12h_to_24h(self.var_g_start.get(), self.var_g_start_ampm.get())
            g_end_24 = _combine_12h_to_24h(self.var_g_end.get(), self.var_g_end_ampm.get())

            payload = {
                **self.data,
                "dark_mode": bool(self.dark_mode),
                "live_trading_enabled": bool(self.var_live.get()),
                "recover_open_positions_on_start": bool(self.var_recover.get()),
                "trailing_enabled": bool(self.var_ladder_enabled.get()),
                "allow_multiple_positions_per_symbol": bool(self.var_multi_pos.get()),
                "max_trail_steps": int(self.var_trail_steps.get()),
                "max_risk_percent_per_trade": float(self.var_risk_pct.get()),
                "default_account_balance": float(self.var_balance.get()),
                "min_hit_rate": float(self.var_min_hit.get()),
                "scan_interval_sec": float(self.data.get("scan_interval_sec", 2.0)),
                "eval_interval_sec": float(self.data.get("eval_interval_sec", 15.0)),
                "order_magic": int(self.var_magic.get()),
                "risk_management": risk_mgmt_payload,
                "extra_scan_symbols": parsed_extra,
                "extra_symbols_min_hit_rate": extra_hr_val,
                "extra_symbols_min_signals": int(self.data.get("extra_symbols_min_signals", 5)),
                "extra_symbol_timeframes": extra_tf_payload,
                "account_guard": {
                    "enabled": bool(self.var_guard_en.get()),
                    "allowed_logins": parsed_logins,
                    "allowed_servers": parsed_servers,
                    "demo_only": bool(self.var_demo_only.get()),
                    "strict_stop_on_mismatch": bool(self.var_strict_stop.get()),
                },
                "global_trading_hours": {
                    "enabled": bool(self.var_global_time_en.get()),
                    "start": g_start_24,
                    "end": g_end_24,
                },
                "symbol_filters": {},
            }
            for sym, widgets in self.symbol_vars.items():
                st_24 = _combine_12h_to_24h(widgets["start"].get(), widgets["start_ampm"].get())
                nd_24 = _combine_12h_to_24h(widgets["end"].get(), widgets["end_ampm"].get())
                max_bars_val = max(50, _safe_int(widgets["max_bars"].get(), 640))
                payload["symbol_filters"][sym] = {
                    "enabled": bool(widgets["enabled"].get()),
                    "max_spread": float(widgets["max_spread"].get()),
                    "max_bars": max_bars_val,
                    "time_enabled": bool(widgets["time_enabled"].get()),
                    "start": st_24,
                    "end": nd_24,
                }

            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2, ensure_ascii=False)
            self.data = payload
            self._append_log(
                f"[GUI] تنظیمات ریسک و تریل (ATR) ذخیره شد | SL={sl_val} ATR | TP={tp1_val}/{tp2_val}/{tp3_val} ATR"
            )
            self.refresh_positions_now()
        except Exception as exc:
            messagebox.showerror("خطا در ذخیره تنظیمات", str(exc))

    def _append_log(self, line: str):
        self.txt_log.insert("end", line + "\n")
        self.txt_log.see("end")

    def start_bot(self):
        if self.process is not None and self.process.poll() is None:
            return
        self.save_config()
        child_env = os.environ.copy()
        child_env["PYTHONUTF8"] = "1"
        child_env["PYTHONIOENCODING"] = "utf-8"
        self.process = subprocess.Popen(
            [sys.executable, "-u", os.path.join(BASE_DIR, "DarkPoint_Engine.py"), "--worker"],
            cwd=BASE_DIR,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=child_env,
        )
        self.btn_start.config(state="disabled")
        self.btn_stop.config(state="normal")
        self.lbl_status.config(text="وضعیت: در حال اجرا")
        threading.Thread(target=self._read_process_output, daemon=True).start()

    def _read_process_output(self):
        assert self.process is not None and self.process.stdout is not None
        for raw_line in self.process.stdout:
            clean = raw_line.rstrip("\r\n")
            if not self._closing:
                self.root.after(0, self._append_log, clean)
        if not self._closing:
            self.root.after(0, self._on_process_ended)

    def _on_process_ended(self):
        self.process = None
        self.btn_start.config(state="normal")
        self.btn_stop.config(state="disabled")
        self.lbl_status.config(text="وضعیت: متوقف")

    def stop_bot(self):
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()

    def _on_close(self):
        self._closing = True
        self.stop_bot()
        self.root.destroy()


def run_gui_main():
    root = tk.Tk()
    app = DarkPointGuiApp(root)
    root.mainloop()


if __name__ == "__main__":
    if "--worker" in sys.argv:
        run_scanner_main()
    else:
        run_gui_main()
