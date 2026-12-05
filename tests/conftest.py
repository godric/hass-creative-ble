"""Load protocol.py on its own: importing the package would pull in Home Assistant."""

import importlib.util
import sys
from pathlib import Path

PROTOCOL = Path(__file__).parents[1] / "custom_components" / "creative_ble" / "protocol.py"

spec = importlib.util.spec_from_file_location("creative_protocol", PROTOCOL)
module = importlib.util.module_from_spec(spec)
sys.modules["creative_protocol"] = module
spec.loader.exec_module(module)
