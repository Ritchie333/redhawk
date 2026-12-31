#!/usr/bin/python3

import sys
from skoolkit.graphics import Frame, Udg
from skoolkit.simulator import B, C, SP, Simulator, simutils
from skoolkit.skoolhtml import HtmlWriter

class RedhawkHtmlWriter(HtmlWriter):

    def print_udg(self, cwd, addr, fName, width, height, attr):
        udgs = []
        for y in range(0, height):
            line = []
            for x in range(0, width):
                yoff = y * width * 8
                ptr = addr + yoff + x
                data = []
                for i in range(0, 8):
                    data.append(self.snapshot[ptr + (i * width)])
                line.append(Udg(attr, data))
            udgs.append(line)
        frame = Frame(udgs, 2)
        return self.handle_image(frame, fName, cwd)

    def print_room(self, cwd, addr, fName, attr=None):
        memory = list(self.snapshot)
        reg = simutils.REGISTERS

        sp = 0x5FF0
        memory[sp] = 0x00
        memory[sp + 1] = 0x00

        registers = simutils.get_registers(
            {'SP': sp, 'IX': addr},
            {'im': 1, 'iff': 0, 'halted': 0, 'tstates': 0},
            as_array=False,
        )

        sim = Simulator(memory, registers={})
        sim.registers = registers
        sim.create_opcodes()

        sim.run(start=0xECB2, stop=0x0000, interrupts=False)

        # Use explicit attr if supplied; otherwise fall back to the room byte
        # that $ECB2-$ECB5 just stored at $E459 (and a non-zero default if 0).
        panel_attr = memory[0xE459] if attr is None else int(attr, 0) if isinstance(attr, str) else attr
        if panel_attr == 0:
            panel_attr = 0x38  # fallback so black-on-black doesn't hide pixels

        # Note: the original $EC9A-$ECA8 actually mirrors PAPER into INK
        # ((attr & 0x38) | ((attr & 0x38) >> 3)) rather than swapping paper/ink.
        rows = 20
        cols = 32
        row_start = 0
        col_start = 0

        udgs = []
        for row in range(row_start, row_start + rows):
            line = []
            for col in range(col_start, col_start + cols):
                base = 0x4000 + ((row & 0x18) << 8) + ((row & 0x07) << 5) + col
                data = [memory[base + (scan << 8)] for scan in range(8)]
                cell_attr = memory[0x5800 + row * 32 + col] or panel_attr
                line.append(Udg(cell_attr, data))
            udgs.append(line)

        frame = Frame(udgs, 2)
        return self.handle_image(frame, fName, cwd)

    def print_big_char(
        self,
        cwd,
        char_code,
        fName,
        origin=(0x10, 0x10),
        crop_origin=None,
        attr=0x38,
        call_panel_prep=False,
    ):
        memory = list(self.snapshot)

        # Match the window/clip globals initialised by $FCB4
        memory[0xE45C] = 0x00
        memory[0xE45D] = 0x08
        memory[0xE45E] = 0x58
        memory[0xE45F] = 0x28

        # Base position read by $EB67 from ($EB2D)
        memory[0xEB2D] = origin[0] & 0xFF
        memory[0xEB2E] = origin[1] & 0xFF

        sp = 0x5FF0
        memory[sp] = 0x00
        memory[sp + 1] = 0x00

        def run_routine(start_addr, reg_a=0):
            regs = simutils.get_registers(
                {'SP': sp, 'A': reg_a & 0xFF},
                {'im': 1, 'iff': 0, 'halted': 0, 'tstates': 0},
                as_array=False,
            )
            sim = Simulator(memory, registers={})
            sim.registers = regs
            sim.create_opcodes()
            sim.run(start=start_addr, stop=0x0000, interrupts=False)

        if call_panel_prep:
            run_routine(0xECD4, reg_a=0)

        run_routine(0xEB67, reg_a=char_code)

        # Fixed 14 cols x 5 rows
        rows, cols = 5, 14

        if crop_origin is not None:
            r0, c0 = crop_origin
        else:
            # Auto-locate the glyph inside 256x192 display RAM, clamped to fit 5x14
            found = None
            for r in range(24 - rows + 1):
                for c in range(32 - cols + 1):
                    base = 0x4000 + ((r & 0x18) << 8) + ((r & 0x07) << 5) + c
                    if any(memory[base + (s << 8)] for s in range(8)):
                        found = (r, c)
                        break
                if found:
                    break
            r0, c0 = found if found else (origin[1] >> 3, origin[0] >> 3)

        udgs = []
        for row in range(r0, r0 + rows):
            line = []
            for col in range(c0, c0 + cols):
                base = 0x4000 + ((row & 0x18) << 8) + ((row & 0x07) << 5) + col
                data = [memory[base + (scan << 8)] for scan in range(8)]
                cell_attr = memory[0x5800 + row * 32 + col] or attr
                line.append(Udg(cell_attr, data))
            udgs.append(line)

        frame = Frame(udgs, 2)
        return self.handle_image(frame, fName, cwd)
