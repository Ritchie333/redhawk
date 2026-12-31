#!/usr/bin/python3

from skoolkit.graphics import Frame, Udg
from skoolkit.simulator import B, C, SP, Simulator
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

    def print_room(self, cwd, addr, fName):
        sim = Simulator(self.snapshot)

        # 1. Initialise right-hand panel ($0216 = row 2, col 22) via $ED4C
        sim.registers[B] = 0x02
        sim.registers[C] = 0x16
        sim.registers[SP] = 0xFFF0
        sim.memory[0xFFF0] = 0x00
        sim.memory[0xFFF1] = 0x00
        sim.pc = 0xED4C
        sim.run(stop=0x0000)

        # 2. Render room graphic from $ECB2 with IX = addr until $ECD3 (RET -> $0000)
        sim.ix = addr
        sim.registers[SP] = 0xFFF0
        sim.memory[0xFFF0] = 0x00
        sim.memory[0xFFF1] = 0x00
        sim.pc = 0xECB2
        sim.run(stop=0x0000)

        # 3. Capture the 11x9 character grid (rows 2..10, cols 22..32) from Spectrum VRAM
        udgs = []
        for row in range(2, 11):
            line = []
            for col in range(22, 33):
                attr = sim.memory[0x5800 + row * 32 + col]
                base = 0x4000 + ((row & 0x18) << 8) + ((row & 0x07) << 5) + col
                data = [sim.memory[base + (scan << 8)] for scan in range(8)]
                line.append(Udg(attr, data))
            udgs.append(line)

        frame = Frame(udgs, 2)
        return self.handle_image(frame, fName, cwd)
