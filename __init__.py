from worlds.LauncherComponents import Component, Type, components, launch

def run(*args):
    from .client import run_client
    launch(run_client, name="Archipelago TIQuest Client", args=args)

components.append(
    Component("TIQuest Client", description="Connector client for playing APQuest on a TI-84 Plus CE calculator.",
              func=run, component_type=Type.CLIENT)
)
