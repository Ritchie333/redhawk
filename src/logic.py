#!/usr/bin/env python3
from operator import lt
from skoolkit.snapshot import get_snapshot

ram = get_snapshot("redhawk.z80")

def read_byte(addr):
    return ram[addr]

# --- 1. Recursive Macro ($FE xx -> Table 09 at $8248) & Text Decoder ---
MACRO_TABLE_ADDR = 0x8248

STRING_TOKENS = {
    0x89: "{WORD0}",
    0x8A: "{WORD1}",
    0x8B: "{WORD2}",
    0x8C: "{WORD3}",
    0x8D: "{WORD4}",
    0x8E: "{WORD5}",
    0x8F: "{WORD6}",
    0x90: "{ROOM}",
    0x91: "{PLAYER}",
}

def get_macro(macro_id, depth=0):
    if depth >= 5:
        return f"[MACRO_${macro_id:02X}]"
    addr = MACRO_TABLE_ADDR
    for _ in range(macro_id):
        rec_len = read_byte(addr)
        if rec_len == 0:
            return f"[MACRO_${macro_id:02X}]"
        addr += rec_len
    rec_len = read_byte(addr)
    return decode_text(addr + 1, rec_len - 1, depth + 1)

def decode_text(addr, length, depth=0):
    out = []
    i = 0
    while lt(i, length):
        b = read_byte(addr + i)
        if b == 0xFE and lt(i + 1, length):
            out.append(get_macro(read_byte(addr + i + 1), depth))
            i += 2
        elif b == 0xFF and lt(i + 1, length):
            flag_id = read_byte(addr + i + 1)
            out.append(f"{{FLAG_${flag_id:02X}}}")
            i += 2
        elif b in STRING_TOKENS:
            out.append(STRING_TOKENS[b])
            i += 1
        elif b >= 0x80:
            out.append(f"[TOK_${b:02X}]")
            i += 1
        elif 0x20 <= b <= 0x7E:
            out.append(chr(b))
            i += 1
        else:
            out.append(f"[${b:02X}]")
            i += 1
    return "".join(out)

# --- 2. Build Global Vocabulary ($00-$FF) from $8106 ---
VOCAB = {}

def index_text_table(table_id, start_addr, end_addr, prefix=""):
    base_id = read_byte(0x8105 + table_id)
    addr = start_addr
    idx = 0
    while lt(addr, end_addr):
        rec_len = read_byte(addr)
        if rec_len == 0:
            break
        tag = read_byte(addr + 1)
        if tag >= 0x61:
            word = decode_text(addr + 1, rec_len - 1).strip().upper().replace(" ", "_")
            VOCAB[base_id + idx] = f"{prefix}{word}"
            idx += 1
        addr += rec_len

def index_entity_table(table_id, start_addr, end_addr, prefix):
    base_id = read_byte(0x8105 + table_id)
    addr = start_addr
    idx = -1
    while lt(addr, end_addr):
        rec_len = read_byte(addr)
        if rec_len == 0:
            break
        tag = read_byte(addr + 1)
        if tag in (0x4C, 0x43) or (table_id == 0x0D and tag == 0x4E):
            idx += 1
            VOCAB[base_id + idx] = f"{prefix}_{idx:02X}"
        if tag in (0x4E, 0x44) and idx >= 0:
            name = decode_text(addr + 2, rec_len - 2).strip().upper().replace(" ", "_")
            if name and "{" not in name and "[" not in name:
                VOCAB[base_id + idx] = name
        addr += rec_len

for tid, s, e, pfx in [
    (0x05, 0x8124, 0x818B, "DIR:"),
    (0x06, 0x818B, 0x81AC, "ADV:"),
    (0x07, 0x81AC, 0x81FC, "PREP:"),
    (0x08, 0x81FC, 0x8248, "FLAG:"),
    (0x0B, 0x8445, 0x8711, "VERB:"),
]:
    index_text_table(tid, s, e, pfx)

index_entity_table(0x0C, 0x8711, 0xAA5E, "ROOM")
index_entity_table(0x0D, 0xAA5E, 0xADF1, "OBJ")
index_entity_table(0x0E, 0xADF1, 0xB5FF, "CHAR")

# --- 3. Universal 1-Byte (>= $80) / 2-Byte (< $80) VM Argument Reader ---
SYS_REGS = {
    0x81: "CMD_VERB",
    0x82: "CMD_OBJ1",
    0x83: "CMD_PREP",
    0x84: "CMD_OBJ2",
    0x85: "CUR_ROOM",
    0x86: "CUR_PLAYER",
    0x87: "SYS_87",
    0x88: "SYS_88",
}

def read_vm_arg(data, pos):
    if not lt(pos, len(data)):
        return "EOF", pos
    b1 = data[pos]
    if b1 & 0x80:
        if b1 in SYS_REGS:
            return SYS_REGS[b1], pos + 1
        if lt(b1, 0x90):
            return f"REG_${b1:02X}", pos + 1
        return VOCAB.get(b1, f"ID_${b1:02X}"), pos + 1
    if not lt(pos + 1, len(data)):
        return f"RAW_${b1:02X}", pos + 1
    b2 = data[pos + 1]
    if b1 & 0x40:
        table_id = ((b1 & 0x38) >> 3) + 0x09
        if table_id == 0x09:
            table_id = 0x08
        return VOCAB.get(b2, f"TBL{table_id:02X}_${b2:02X}"), pos + 2
    return str((b1 << 8) | b2), pos + 2

CONDITIONS = {
    0xAF: ("IS_HERE", 1),
    0xB0: ("IS_CHARACTER", 1),
    0xB1: ("IS_OBJECT", 1),
    0xB2: ("IS_CARRIED", 1),
    0xB3: ("EQUALS", 2),
    0xB4: ("GREATER_THAN", 2),
    0xB5: ("HAS_STATUS_S", 1),
    0xB6: ("IS_DIRECTION", 1),
    0xB7: ("IS_ROOM", 1),
    0xB8: ("EXIT_MATCH", 1),
    0xB9: ("RANDOM_PCT", 1),
    0xBA: ("TEST_FLAG", 1),
    0xBB: ("IS_CHAR_ACTIVE", 1),
}

ACTIONS = {
    0x92: ("SCHEDULE_EVENT", 2),
    0x93: ("SCHEDULE_EVENT", 2),
    0x94: ("PRINT_PANEL_TEXT", "str"),
    0x95: ("PRINT_DIALOGUE", "str"),
    0x96: ("BLOCKING_POPUP", "str"),
    0x97: ("SPEECH_BUBBLE", "str"),
    0x98: ("PRINT_BIG_PANEL", "str"),
    0x99: ("SET_VAR", 2),
    0x9A: ("ADD_VAR", 2),
    0x9B: ("SUB_VAR", 2),
    0x9C: ("MOVE_ENTITY", 2),
    0x9D: ("TELEPORT_PLAYER_HOME", 0),
    0x9E: ("RESTART_GAME", 0),
    0x9F: ("SET_GAME_MODE_3", 0),
    0xA0: ("SET_GAME_MODE_1", 0),
    0xA1: ("SAVE_GAME", 0),
    0xA2: ("SET_GAME_MODE_7", 0),
    0xA3: ("EXAMINE_ENTITY", 1),
    0xA4: ("HARD_RESET", 0),
    0xA5: ("LIST_CONTENTS", 1),
    0xA6: ("TRIGGER_EVENT_K", 1),
    0xA7: ("CLEAR_FLAG_BIT6", 1),
    0xA8: ("SET_FLAG_BIT6", 1),
    0xA9: ("GET_CHAR_STAT", 2),
    0xAA: ("SET_CHAR_STAT", 2),
    0xAB: ("SET_FAST_TIME", 0),
    0xAC: ("SET_NORMAL_TIME", 0),
    0xAD: ("SWITCH_PLAYER", 1),
    0xAE: ("RESTORE_PREV_PLAYER", 0),
}

def decompile_rpn_condition(data):
    stack = []
    fallthrough = False
    i = 0
    while lt(i, len(data)):
        b = data[i]
        if b == 0x2C:
            i += 1
            break
        elif b == 0x2B:
            fallthrough = True
            i += 1
        elif b == 0x2D:
            if stack:
                stack.append(f"NOT ({stack.pop()})")
            i += 1
        elif b == 0x2F:
            if len(stack) >= 2:
                b_expr = stack.pop()
                a_expr = stack.pop()
                stack.append(f"({a_expr} OR {b_expr})")
            i += 1
        elif b == 0x2E:
            if len(stack) >= 2:
                b_expr = stack.pop()
                a_expr = stack.pop()
                stack.append(f"{a_expr} AND {b_expr}")
            i += 1
        elif b in CONDITIONS:
            name, argc = CONDITIONS[b]
            i += 1
            args = []
            for _ in range(argc):
                arg_str, i = read_vm_arg(data, i)
                args.append(arg_str)
            stack.append(f"{name}( {', '.join(args)} )")
        else:
            arg_str, i = read_vm_arg(data, i)
            stack.append(arg_str)
    return (stack[-1] if stack else "ALWAYS"), fallthrough, i

def decompile_trigger_slots(data):
    if not data:
        return "ANY_COMMAND"
    slots = {1: []}
    cur_slot = 1
    i = 0
    while lt(i, len(data)):
        b = data[i]
        if lt(b, 0x05):
            cur_slot = b
            slots.setdefault(cur_slot, [])
            i += 1
        else:
            tok, i = read_vm_arg(data, i)
            slots[cur_slot].append(tok)
    parts = [f"Slot{s}=[{' | '.join(vals)}]" for s, vals in sorted(slots.items()) if vals]
    return " + ".join(parts)

def emit_ctl_for_table(start_addr, end_addr, table_label):
    print(f"; === Auto-generated SkoolKit .ctl annotations for {table_label} ===")
    addr = start_addr
    while lt(addr, end_addr):
        rec_len = read_byte(addr)
        if rec_len == 0:
            break
        tag = read_byte(addr + 1)
        payload = [read_byte(addr + k) for k in range(2, rec_len)]

        if tag == 0x4C:
            print(f"b ${addr:04X} Location (Room) block header")
            print(f"T ${addr:04X},${rec_len:02X}")
        elif tag == 0x43:
            print(f"b ${addr:04X} Character block header")
            print(f"T ${addr:04X},${rec_len:02X}")
        elif tag in (0x4E, 0x44, 0x58):
            labels = {0x4E: "Noun", 0x44: "Display name", 0x58: "Examine text"}
            txt = decode_text(addr + 2, rec_len - 2)
            print(f"b ${addr:04X} {labels[tag]}: \"{txt}\"")
            print(f"T ${addr:04X},${rec_len:02X}")
        elif tag == 0x54:
            trig = decompile_trigger_slots(payload)
            print(f"b ${addr:04X} ON COMMAND: {trig}")
            print(f"B ${addr:04X},${rec_len:02X}")
        elif tag == 0x2A:
            expr, ft, _ = decompile_rpn_condition(payload)
            suffix = " (continue)" if ft else ""
            print(f"b ${addr:04X} IF {expr} THEN{suffix}")
            print(f"B ${addr:04X},${rec_len:02X}")
        elif tag in ACTIONS:
            act_name, mode = ACTIONS[tag]
            if mode == "str":
                if payload and payload[0] == 0x2A:
                    expr, _, consumed = decompile_rpn_condition(payload[1:])
                    txt_start = addr + 3 + consumed
                    txt_len = rec_len - 3 - consumed
                    txt = decode_text(txt_start, max(0, txt_len))
                    print(f"b ${addr:04X}   IF {expr} THEN {act_name}( \"{txt}\" )")
                    print(f"B ${addr:04X},${rec_len:02X}")
                else:
                    txt = decode_text(addr + 2, rec_len - 2)
                    print(f"b ${addr:04X}   {act_name}( \"{txt}\" )")
                    print(f"T ${addr:04X},${rec_len:02X}")
            else:
                args = []
                pos = 0
                for _ in range(mode):
                    a, pos = read_vm_arg(payload, pos)
                    args.append(a)
                print(f"b ${addr:04X}   {act_name}( {', '.join(args)} )")
                print(f"B ${addr:04X},${rec_len:02X}")
        else:
            ch = chr(tag) if 32 <= tag <= 126 else "?"
            print(f"b ${addr:04X} Record tag ${tag:02X} ({ch})")
            print(f"B ${addr:04X},${rec_len:02X}")

        addr += rec_len

emit_ctl_for_table(0x8711, 0xAA5E, "Table 0C - Logic for rooms")
emit_ctl_for_table(0xAA5E, 0xADF1, "Table 0D - Logic for objects")
emit_ctl_for_table(0xADF1, 0xB5FF, "Table 0E - Logic for characters")
emit_ctl_for_table(0xB5FF, 0xBD80, "Table 0F - Room specific responses")