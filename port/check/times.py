"""Used by the other scripts here: the results of two checks can be compared only without the times in them."""
import re


def untimed(s):
    """Without the measured times and what the report concludes from them."""
    s = re.sub(r'("(?:original|port)": )\[[\d.,\se-]+\]', r"\1TIMES", s)
    s = re.sub(r"original [\d.]+ ms, port [\d.]+ ms", "TIMES", s)
    s = re.sub(r"-with-g?libc[\d.]*", "", s)  # Python also names the C library on Linux
    s = re.sub(r"(Linux-\S+)-(x86_64|aarch64) \2", r"\1 \2", s)  # and the processor twice
    return re.sub(r"The port was (quicker|slower)\.|The difference is within .* quicker\.", "VERDICT", s)
