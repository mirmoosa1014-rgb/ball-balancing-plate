"""Constants read straight from the firmware's config.h, so the two cannot drift."""

import re
from pathlib import Path
from types import SimpleNamespace

CONFIG_H = Path(__file__).resolve().parents[2] / "firmware" / "ball_balancer" / "config.h"
MODES = ("HOME", "SWEEP", "TOUCH", "PID", "CIRCLE")
MAX_LINE = 47  # serviceSerial() keeps 47 characters plus the terminator


def parse_config(text):
    """Evaluate every `constexpr` declaration in a config.h source string."""
    text = re.sub(r"//.*|/\*[\s\S]*?\*/", "", text)
    pins = {f"A{i}": 14 + i for i in range(6)}
    scope = {"__builtins__": {}, "true": True, "false": False, **pins}
    values = {}
    for body in re.findall(r"constexpr\s+(?:unsigned\s+long|\w+)\s+([^;]+);", text):
        for item in re.split(r",(?![^{]*\})", body):
            name, expr = (part.strip() for part in item.split("=", 1))
            expr = re.sub(r"((?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?)f\b", r"\1", expr)
            expr = expr.replace("{", "(").replace("}", ",)")
            name = name.replace("[]", "").strip()
            values[name] = eval(expr, scope, values)  # noqa: S307 - our own header, no builtins
    return SimpleNamespace(**values)


CFG = parse_config(CONFIG_H.read_text(encoding="utf-8"))
