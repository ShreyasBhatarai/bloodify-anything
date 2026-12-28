"""Turns the last check into text that says what was compared, and what was not."""
from .compare import FIELDS, differing_text, first_difference, quote_both
from .measure import describe
from .project import text

ALWAYS = ["input that is not valid UTF-8, unless a recorded case has it", "memory use",
          "file permissions and empty folders", "environment variables, the clock, the network and terminals"]


def clean(check):
    """True only if something was compared, nothing failed and the check itself worked."""
    n = check["counts"]
    return not check["error"] and not check["failures"] and n["recorded"] + n["varied"] > 0


def quoted(s, limit=600):
    return ascii(s) if len(s) <= limit else ascii(s[:limit]) + f"... ({len(s)} characters)"


def show(f):
    case, o, p = f["case"], f["original"], f["port"]
    lines = [f"### {f['id'] or 'not saved'}: {f['title']}",
             f"Seen {f['count']} time(s).", "", "```", f"args:   {ascii(case['args'])}"]
    if case["stdin"]:
        lines.append(f"stdin:  {quoted(text(case['stdin']))}")
    lines += [f"file:   {ascii(k)} = {quoted(text(v))}" for k, v in case["files"].items()]
    for name, r in (("original", o), ("port", p)):
        lines.append(f"{name}: exit {r['code']}" + (", did not finish" if r["timeout"] else ""))
        for field in ("out", "err"):
            if o[field] != p[field]:
                lines.append(f"  {'stdout' if field == 'out' else 'stderr'}: {quoted(text(r[field]))}")
        for k in sorted({*o["files"], *p["files"]}):
            if o["files"].get(k, ...) != p["files"].get(k, ...):  # "" is an empty file
                v = r["files"].get(k, "")
                lines.append(f"  file {ascii(k)}: " + ("deleted" if v is None else quoted(text(v)) if k in r["files"]
                                                        else "unchanged or not created"))
    fields = [k for k in FIELDS if o[k] != p[k]]
    if fields and o["code"] == p["code"] and not p["timeout"]:
        where, a, b = differing_text(fields, o, p)
        line, x, y, _, _ = first_difference(a or "", b or "")
        if x is not None and y is not None and max(len(a or ""), len(b or "")) > 200:  # hard to find by eye
            lines += [f"first difference, {where} line {line}:",
                      *(f"  {n}: {q}" for n, q in zip(("original", "port    "), quote_both(x, y, 200)))]
    return "\n".join(lines + ["```", ""])


def not_covered(check):
    n, codes, used, out = check["counts"], check["exit_codes"], check["used"], []
    if not n["varied"]:
        out.append("any input beyond the recorded cases")
    if 0 not in codes:
        out.append("a successful run: the original never exited with 0")
    if not any(codes):
        out.append("errors: the original never exited with anything but 0")
    out.append(f"exit codes other than {', '.join(map(str, codes)) or 'none'}")
    if not used["stdin"]:
        out.append("standard input: no case has any")
    if not used["input files"]:
        out.append("input files: no case has any")
    if not used["files written"]:
        out.append("files written, changed or deleted: the original never did that")
    if not used["stderr"]:
        out.append("messages on stderr: the original never wrote any")
    if len(check["shapes"]) == 1:
        out.append(f"other ways to call it: every case used the form `{ascii(check['shapes'][0])[1:-1]}`")
    out.append("commands, flags and options that no recorded case uses")
    out.append("speed on other inputs than the recorded cases" if check.get("speed") else "speed")
    if n["crashed"]:
        out.append(f"stderr of {n['crashed']} input(s) that crashed the original or made it print its own source path")
    if n["unfinished"]:
        out.append(f"{n['unfinished']} input(s) on which the original ran too long or printed too much")
    return out + ALWAYS


def summary(check):
    n = check["counts"]
    total, bad = n["recorded"] + n["varied"], n["recorded_failed"] + n["varied_failed"]
    if check["error"]:
        head = f"CHECK FAILED: {check['error']}"
    elif not total:
        head = "NOTHING WAS COMPARED, so nothing is known about the port."
    elif check["failures"]:
        head = f"{bad} of {total} inputs gave a different result, in {len(check['failures'])} kind(s)."
    else:
        head = f"No difference found in {total} inputs. Other inputs may still differ."
    return (f"{head}\nRecorded cases: {n['recorded'] - n['recorded_failed']} of {n['recorded']} match. "
            f"Varied inputs: {n['varied'] - n['varied_failed']} of {n['varied']} match "
            f"(seed {check['seed']}, {check['seconds']} s, {check['stopped'] or 'not finished'}).")


def render(check, warnings=()):
    lines = ["# Bloodify report", "", *[f"WARNING: {w}\n" for w in warnings], summary(check), "",
             "Compared exactly: exit code, stdout, stderr" + (" (except for crashes, see Not covered)" if check[
                 "counts"]["crashed"] else "") + ", and files created, changed or deleted.", ""]
    if check["failures"]:
        lines += ["## Failing", "", *map(show, check["failures"])]
    if check["unstable"] or check["counts"]["varied_unstable"]:
        lines += ["## Unstable (not counted as evidence)", ""]
        lines += [f"- {u['id']}: {u['why']}" for u in check["unstable"]]
        if check["counts"]["varied_unstable"]:
            lines.append(f"- {check['counts']['varied_unstable']} varied input(s): the original gave two different answers")
        lines.append("")
    if describe(check):
        lines += ["## Speed and size", "", *describe(check), ""]
    lines += ["## Not covered", "", *[f"- {x}" for x in not_covered(check)]]
    return "\n".join(lines) + "\n"
