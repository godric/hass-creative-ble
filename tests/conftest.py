"""Load the modules without importing the package's __init__, which would pull in Home
Assistant's Bluetooth stack."""

import importlib.util
import sys
import types
from pathlib import Path

PACKAGE = Path(__file__).parents[1] / "custom_components" / "creative_ble"

package = types.ModuleType("creative_ble")
package.__path__ = [str(PACKAGE)]
sys.modules["creative_ble"] = package


def _load(name: str, alias: str) -> None:
    spec = importlib.util.spec_from_file_location(f"creative_ble.{name}", PACKAGE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = sys.modules[alias] = module
    spec.loader.exec_module(module)


_load("protocol", "creative_protocol")
_load("device", "creative_device")
_load("const", "creative_const")
_load("coordinator", "creative_coordinator")
