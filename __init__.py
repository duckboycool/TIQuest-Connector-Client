from .util import get_launcher_exe

from Launcher import launch as launch_exe
from worlds.LauncherComponents import Component, Type, components, launch
from Utils import is_kivy_running

def run(*args):
    from .client import run_client
    launch(run_client, name="Archipelago TIQuest Client", args=args)

def run_terminal_hook(*args):
    if not is_kivy_running():
        from .terminal import terminal_run
        terminal_run(*args)
        return

    launcher = get_launcher_exe()
    launch_exe([*launcher, "Serial Terminal Hook", "--", *args], in_terminal=True)

components.append(
    Component("TIQuest Client", description="Connector client for playing APQuest on a TI-84 Plus CE calculator.",
              func=run, component_type=Type.CLIENT, game_name="APQuest", supports_uri=True)
)
components.append(
    Component("Serial Terminal Hook", description="Runs a Text Client on a terminal connected through a serial port.\n"
                                                  "Can be passed another component in CLI.",
              func=run_terminal_hook, component_type=Type.CLIENT)
)
