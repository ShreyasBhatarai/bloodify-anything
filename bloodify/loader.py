"""Make a copy of glibc's x86-64 loader that skips its CPU level check.

Docker Desktop can hide AVX2 from containers although the CPU has it. Only the loader checks the
level, so a patched copy, mounted over the loader in our own containers, is enough. The two checks
are found from the disassembly; anything unexpected is refused.
"""
import re
import struct

MESSAGE = "CPU ISA level is lower than required"
_LINE = re.compile(r"^\s*([0-9a-f]+):\t((?:[0-9a-f]{2} )+)\s*(?:\t(\S+)\s*(.*))?$")
_JUMP = re.compile(r"^([0-9a-f]+)(?: <|$)")
_REFERENCE = re.compile(r"# ([0-9a-f]+)(?: <|$)")


class LoaderError(Exception):
    pass


def _segments(elf):
    """(file offset, address, size) of every loaded part of the file."""
    if elf[:6] != b"\x7fELF\x02\x01" or struct.unpack_from("<H", elf, 18)[0] != 62:
        raise LoaderError("the container's loader is not an x86-64 ELF file")
    table, = struct.unpack_from("<Q", elf, 32)
    size, count = struct.unpack_from("<HH", elf, 54)
    found = []
    for i in range(count):
        kind, _, offset, address, _, length = struct.unpack_from("<IIQQQQ", elf, table + i * size)
        if kind == 1:
            found.append((offset, address, length))
    return found


def _convert(value, segments, source, target):
    for segment in segments:
        if segment[source] <= value < segment[source] + segment[2]:
            return value - segment[source] + segment[target]
    raise LoaderError("address %x is outside the loader's loaded parts" % value)


def _instructions(disassembly):
    found = []
    for line in disassembly.splitlines():
        match = _LINE.match(line)
        if not match:
            continue
        address, code, name, operands = match.groups()
        if name:
            found.append((int(address, 16), bytes.fromhex(code), name, operands))
        elif found:  # objdump continues a long instruction on the next line
            last = found[-1]
            found[-1] = (last[0], last[1] + bytes.fromhex(code), last[2], last[3])
    return found


def find_sites(elf, disassembly):
    """Addresses of the two `jne` instructions that lead to the error."""
    segments = _segments(elf)
    texts = set()
    for match in re.finditer(re.escape(MESSAGE.encode()) + b"\n?\0", elf):
        start = elf.rfind(b"\0", 0, match.start()) + 1
        texts.add(_convert(start, segments, 0, 1))
    code = _instructions(disassembly)
    jumps = {}  # target -> indexes of the instructions that jump there
    for i, (_, _, name, operands) in enumerate(code):
        match = _JUMP.match(operands) if name.startswith("j") else None
        if match:
            jumps.setdefault(int(match.group(1), 16), []).append(i)

    blocks = []  # (first, last) instruction index of each block that uses the message
    for i, (_, _, name, operands) in enumerate(code):
        match = _REFERENCE.search(operands)
        if not match or int(match.group(1), 16) not in texts:
            continue
        first = i
        while code[first][0] not in jumps:
            first -= 1
            if first < 0 or i - first > 8 or code[first][2] in ("jmp", "ret"):
                raise LoaderError("nothing jumps to the code at %x that uses the message" % code[i][0])
        blocks.append((first, i))

    sites = []
    for first, _ in blocks:
        # A jump from one error block to another only picks the wording.
        sources = [j for j in jumps[code[first][0]]
                   if not any(start <= j <= end for start, end in blocks)]
        for j in sources:
            address, raw, name, _ = code[j]
            if name != "jne" or raw[:2] != b"\x0f\x85" or len(raw) != 6 or code[j - 1][2] != "test":
                raise LoaderError("unexpected instruction at %x before the error" % address)
            offset = _convert(address, segments, 1, 0)
            if elf[offset:offset + 6] != raw:
                raise LoaderError("the disassembly does not match the loader at %x" % address)
            sites.append(address)
    if len(sites) != 2 or len(set(sites)) != 2:
        raise LoaderError("expected 2 CPU level checks in the loader, found %d" % len(set(sites)))
    return sorted(sites)


def patch(elf, disassembly):
    segments = _segments(elf)
    result = bytearray(elf)
    for address in find_sites(elf, disassembly):
        offset = _convert(address, segments, 1, 0)
        result[offset:offset + 6] = b"\x90" * 6
    return bytes(result)
