import os
import sys
from collections.abc import Sequence
from logging import Logger

# Serial doesn't use relative imports, so need this to vendor it I guess
lib = os.path.join(os.path.dirname(__file__), "lib")
sys.path.append(lib)
from serial.tools.list_ports import comports

from worlds.LauncherComponents import get_exe
from Utils import is_frozen, is_windows, local_path


def find_calc_port(logger: Logger) -> str | None:
    ports = comports()

    if not ports:
        logger.info("Did not find any serial ports to connect to. Is the calculator ready to connect?")
        return None

    # Try to find using pid and vid first (matching CDC ACM ids)
    calc_ports = [p for p in ports if p.vid == 5824 and p.pid == 1505]
    if len(calc_ports) > 1:
        port_devs = [p.device for p in calc_ports]
        logger.info("Found multiple serial ports with matching descriptors, "
                    f"specify which to connect to: {', '.join(port_devs)}")
        return None
    if len(calc_ports) == 1:
        return calc_ports[0].device

    if len(ports) > 1:
        port_devs = [p.device for p in ports]
        logger.info("No serial ports with matching descriptors found. "
                    f"Other ports found, specify which to connect to: {', '.join(port_devs)}")
        return None
    return ports[0].device


def get_launcher_exe() -> Sequence[str]:
    # Needs to have output, so can't use normal launcher on Windows frozen
    if is_frozen() and is_windows:
        launcher = [local_path("ArchipelagoLauncherDebug.exe")]
    else:
        launcher = get_exe("Launcher")
        if launcher is None:
            raise RuntimeError("Cannot find launcher exe")
    return launcher
