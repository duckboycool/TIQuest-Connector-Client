import os
import logging
import subprocess
import sys
from io import RawIOBase

from .util import find_calc_port, get_launcher_exe

import serial


def map_output(out: bytes) -> bytes:
    return out.replace(b"\n", b"\n\r")


def redraw_line_past(f: RawIOBase, input_buf: bytearray, cursor_pos: int, inserted: bool = False):
    f.write(b"\x1b[K" + input_buf[cursor_pos:])
    f.write(b"\x1b[" + str(cursor_pos + 1 + inserted).encode() + b"G")


def terminal_run(component: str | None = None, *comp_args: str) -> None:
    if not component:
        component = "CommonClient"
        comp_args = ("--nogui",)

    port = find_calc_port(logging)
    if not port:
        port = input("Enter port: ")

    with serial.Serial(port, timeout=0) as f:
        # Clear terminal screen
        f.write(b"\x1b[2J\x1b[H")
        launcher = get_launcher_exe()
        process = subprocess.Popen([*launcher, component, "--", *comp_args],
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        assert process.stdin
        assert process.stdout
        assert process.stderr

        history = [b""]
        history_pos = 0

        input_buf = bytearray()
        cursor_pos = 0
        try:
            os.set_blocking(process.stdout.fileno(), False)
            os.set_blocking(process.stderr.fileno(), False)
            for c in iter(lambda: process.stdout.read(256), b""):
                if not c:
                    c = process.stderr.read(256)
                if c:
                    f.write(map_output(c))
                # Input handling assumes one char or escape sequence, will drop if multiple come through at once
                inp = f.read(16)

                # Up or down pressed, go through history
                if inp == b"\x1b[A" or inp == inp == b"\x1b[B":
                    if history:
                        history_pos += 1 if inp[-1] == b"B" else -1
                        history_pos %= len(history)
                        f.write(b"\r\x1b[K" + history[history_pos])
                        input_buf = bytearray(history[history_pos])
                        cursor_pos = len(input_buf)
                # Right or left, move in line
                elif inp == b"\x1b[C":
                    if cursor_pos < len(input_buf):
                        cursor_pos += 1
                        f.write(b"\x1b[C")
                elif inp == b"\x1b[D":
                    if cursor_pos > 0:
                        cursor_pos -= 1
                        f.write(b"\x1b[D")
                # Pressed enter, send input
                elif inp == b"\n":
                    f.write(map_output(inp))
                    history_pos = 0
                    cursor_pos = 0
                    if input_buf:
                        history.append(bytes(input_buf))
                        process.stdin.write(input_buf + b"\n")
                        process.stdin.flush()
                        input_buf = bytearray()
                # Backspace, remove previous character and redraw
                elif inp == b"\b":
                    if cursor_pos > 0:
                        cursor_pos -= 1
                        input_buf.pop(cursor_pos)
                        f.write(inp)
                        redraw_line_past(f, input_buf, cursor_pos)
                # Delete, remove current character and redraw
                elif inp == b"\x1b[3~":
                    if cursor_pos < len(input_buf):
                        input_buf.pop(cursor_pos)
                        redraw_line_past(f, input_buf, cursor_pos)
                # Normal char, add to end or insert and redraw if in middle
                elif len(inp) == 1:
                    input_buf.insert(cursor_pos, int.from_bytes(inp))
                    if cursor_pos < len(input_buf):
                        redraw_line_past(f, input_buf, cursor_pos, inserted=True)
                    else:
                        f.write(inp)
                    cursor_pos += 1

            # Output remaining stderr
            f.write(map_output(process.stderr.read()))
        except Exception:
            exc_info = sys.exc_info()
            logging.debug("Exception while running", exc_info=exc_info)
            logging.info("Exiting...")
        finally:
            process.kill()


if __name__ == "__main__":
    terminal_run(*sys.argv)
