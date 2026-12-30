import asyncio
import errno
import os
import sys
from typing import Any

# Serial doesn't use relative imports, so need this to vendor it I guess
lib = os.path.join(os.path.dirname(__file__), "lib")
sys.path.append(lib)
import serial
from serial.tools.list_ports import comports

from CommonClient import ClientCommandProcessor, CommonContext, get_base_parser, server_loop, logger
from NetUtils import ClientStatus
from Utils import async_start, init_logging, gui_enabled


ITEM_CODES = [35, 36, 37, 38, 39, 40, 99]
"""APQuest item ID to code mapping, 1-indexed"""
AP_ITEM_CODE = 34
PLAYER_CODES = [18, 22, 26, 30]
"""Player sprite option value to code mapping"""
# This is probably easier than making the calc have extra chest as something other than last?
LOCATION_ORDER = {1: 3, 2: 5, 3: 0, 4: 6, 5: 1, 6: 2, 10: 4}
"""Internal ordering by id of locations on calc that it expects to receive icons in"""

HARD_MODE_SIGNAL = 0xb0
HAMMER_SIGNAL = 0xb1
EXTRA_CHEST_SIGNAL = 0xb2
CONFETTI_EXPLOSIVENESS_SIGNAL = 0xb3
SPRITE_SIGNAL = 0xb4
LOCATION_SIGNAL_OFFSET = 0xc0  # Also sent from calculator for location checks
ITEM_SEND_SIGNAL = 0xd0
IGNORE_SIGNAL = 0xf0  # Sent by calc just to check connection
COMPLETED_LOC_VALUE = 0xfe
GOAL_VALUE = b"\x42\xe0"


def find_calc_port() -> str | None:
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


class TIQuestCommandProcessor(ClientCommandProcessor):
    def _cmd_link_calc(self, port: str = "") -> bool:
        """
        Open connection to calculator ready to link. Can put in the name/path to the serial port to connect to,
        otherwise attempts to automatically connect if exactly one is found.
        """
        assert isinstance(self.ctx, TIQuestContext)
        if not port:
            if self.ctx.last_port:
                port = self.ctx.last_port
            else:
                auto_port = find_calc_port()
                if not auto_port:
                    return False
                port = auto_port

        if not self.ctx.location_icons or not self.ctx.server:
            logger.error("Haven't received location info, cannot send data to calc")
            return False

        try:
            # Try to complete initial handshake
            with serial.Serial(port, timeout=2, write_timeout=2) as connector:
                connector.write(b"APQs")
                reply = connector.read(4)
                if reply != b"APQr":
                    logger.info("Device responded with incorrect reply to handshake. Is it the correct one?")
                    logger.debug(reply)
                    return False

                # Send over slot data
                sends = [
                    (HARD_MODE_SIGNAL, self.ctx.slot_data["hard_mode"]),
                    (HAMMER_SIGNAL, self.ctx.slot_data["hammer"]),
                    (EXTRA_CHEST_SIGNAL, self.ctx.slot_data["extra_starting_chest"]),
                    (CONFETTI_EXPLOSIVENESS_SIGNAL, self.ctx.slot_data["confetti_explosiveness"]),
                    (SPRITE_SIGNAL, PLAYER_CODES[self.ctx.slot_data["player_sprite"]]),
                ]
                for signal, slot_value in sends:
                    value = (signal << 8) + slot_value
                    connector.write(value.to_bytes(2))

                # Send scouted icons
                for signal, icon in enumerate(self.ctx.location_icons, start=LOCATION_SIGNAL_OFFSET):
                    value = (signal << 8) + icon
                    connector.write(value.to_bytes(2))

                # Send items already in inventory
                for network_item in self.ctx.items_received:
                    value = (ITEM_SEND_SIGNAL << 8) + ITEM_CODES[network_item.item - 1]
                    connector.write(value.to_bytes(2))

        except serial.SerialException as e:
            if e.errno == errno.ENOENT:
                logger.info("Could not find serial port. Is the device correct?")
            elif e.errno == errno.EACCES:
                logger.info("Could not open port due to PermissionError. "
                            "The device may have disconnected or need to be given permissions for the current user.")
            else:
                logger.info("Failed to complete opening handshake with device. Is the device correct and ready to link?")
            exc_info = sys.exc_info()
            logger.debug("Handshake error", exc_info=exc_info)
            return False

        try:
            self.ctx.serial_connection = serial.Serial(port, timeout=0, write_timeout=3)
        except serial.SerialException:
            logger.info("Completed handshake, but failed to establish further connection")
            exc_info = sys.exc_info()
            logger.debug("Secondary connection error", exc_info=exc_info)
            return False

        logger.info(f"Successfully linked to calculator ({port})")
        self.ctx.last_port = port
        return True

    def _cmd_unlink(self) -> bool:
        """Disconnect from current calculator connection. Clears last port to automatically link to if client reconnects."""
        assert isinstance(self.ctx, TIQuestContext)
        if self.ctx.serial_connection:
            port = self.ctx.serial_connection.port
            self.ctx.serial_connection.close()
            self.ctx.serial_connection = None
            logger.info(f"Disconnected from calculator ({port})")
        elif self.ctx.last_port:
            logger.info(f"No current connection, cleared last port ({self.ctx.last_port})")
            self.ctx.last_port = ""
        else:
            logger.info("No current connection")
        return True


class TIQuestContext(CommonContext):
    game = "APQuest"
    items_handling = 0b111
    command_processor = TIQuestCommandProcessor
    serial_connection: serial.Serial | None = None
    last_port: str = ""
    location_icons: list[int] | None = None
    slot_data: dict[str, Any]

    async def server_auth(self, password_requested: bool = False):
        if password_requested and not self.password:
            await super(TIQuestContext, self).server_auth(password_requested)
        await self.get_username()
        await self.send_connect()

    async def disconnect(self, *args: Any, **kwargs: Any) -> None:
        self.finished_game = False
        self.location_icons = None
        if self.serial_connection:
            self.serial_connection.close()
            self.serial_connection = None
        await super().disconnect(*args, **kwargs)

    def on_package(self, cmd: str, args: dict):
        if cmd == "Connected":
            self.slot_data = args["slot_data"]
            self.location_icons = None
            async_start(self.send_msgs([{"cmd": "LocationScouts", "locations": self.server_locations}]))
        elif cmd == "ReceivedItems":
            if not self.serial_connection:
                return
            for network_item in args["items"]:
                value = (ITEM_SEND_SIGNAL << 8) + ITEM_CODES[network_item.item - 1]
                try:
                    self.serial_connection.write(value.to_bytes(2))
                except serial.SerialException:
                    logger.error("Failed to send items to calculator")
                    break
        elif cmd == "LocationInfo":
            locs = args["locations"]
            locs.sort(key=lambda l: LOCATION_ORDER[l.location])
            icons = []
            for network_item in locs:
                if network_item.location in self.checked_locations:
                    icons.append(COMPLETED_LOC_VALUE)
                elif self.slot_info[network_item.player].game == "APQuest":
                    if network_item.item == 7:
                        # Math trap, show as confetti cannon
                        icons.append(ITEM_CODES[5])
                    else:
                        icons.append(ITEM_CODES[network_item.item - 1])
                else:
                    icons.append(AP_ITEM_CODE)
            if len(icons) == 6:
                icons.append(0xff)
            if len(icons) != 7:
                logger.error("Didn't get expected location count when scouting, linking will fail")
                return
            self.location_icons = icons

            # Should be ready to connect to calculator now, auto-connect if there's a last port
            if self.last_port:
                assert issubclass(self.command_processor, TIQuestCommandProcessor)
                if not self.command_processor(self)._cmd_link_calc(self.last_port):
                    # Connection failed, clear port
                    self.last_port = ""

    def make_gui(self):
        from kvui import GameManager
        class TIManager(GameManager):
            base_title = "Archipelago TIQuest Client"

        return TIManager


async def game_watcher(ctx: TIQuestContext):
    while not ctx.exit_event.is_set():
        if ctx.serial_connection:
            try:
                # Read until hitting something besides the ignore signal
                while True:
                    value = ctx.serial_connection.read(2)
                    if not value or value[0] != IGNORE_SIGNAL:
                        break

            except serial.SerialException:
                ctx.serial_connection = None
                logger.info("Connection to calculator lost")
            else:
                if value == GOAL_VALUE:
                    await ctx.send_msgs([{"cmd": "StatusUpdate", "status": ClientStatus.CLIENT_GOAL}])
                    ctx.finished_game = True
                elif value:
                    b1, b2 = value
                    if b1 == LOCATION_SIGNAL_OFFSET:
                        await ctx.check_locations([b2])

                        assert ctx.location_icons
                        ctx.location_icons[LOCATION_ORDER[b2]] = COMPLETED_LOC_VALUE
                    else:
                        logger.debug(f"Unexpected value received: {value}")
        await asyncio.sleep(0.02)


def run_client(*args):
    async def main(args):
        ctx = TIQuestContext(args.connect, args.password)
        ctx.server_task = asyncio.create_task(server_loop(ctx), name="server loop")

        if gui_enabled:
            ctx.run_gui()
        ctx.run_cli()

        watcher_task = asyncio.create_task(game_watcher(ctx), name="GameWatcher")

        try:
            await watcher_task
        except Exception as e:
            logger.exception(e)

        await ctx.exit_event.wait()
        await ctx.shutdown()

    init_logging("TIQuestClient", exception_logger="Client")

    import colorama

    parser = get_base_parser()
    args = parser.parse_args(args)

    colorama.just_fix_windows_console()

    asyncio.run(main(args))
    colorama.deinit()


if __name__ == "__main__":
    run_client(*sys.argv[1:])
