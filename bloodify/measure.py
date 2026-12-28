"""Speed and size of the original and the port, for the report."""
import os
import platform
import statistics
import time

from .compare import HOST, Side, WorkerError

RUNS = 20  # of each program
LEAST = 5  # fewer say too little
SECONDS = 10  # no new run is started after this


def speed(original, port_worker, port_cmd, cases):
    """Seconds of each run of both programs, one run at a time and in turns, or None if there were too few."""
    sides, times = [], ([], [])
    try:
        for name, argv, cmd in (("original", HOST, original), ("port", port_worker, port_cmd)):
            sides.append(Side(name, argv, cmd, jobs=1, time=True))
            sides[-1].run(cases[:1])  # not counted: the first run also reads the program from disk
        end = time.monotonic() + SECONDS
        for i in range(RUNS):
            if time.monotonic() > end:
                break
            for side, spent in zip(sides, times):
                spent.append(side.run([cases[i % len(cases)]])[0]["seconds"])
    except WorkerError:
        return None
    finally:
        for side in sides:
            side.close()
    if len(times[0]) < LEAST:
        return None
    return {"original": times[0], "port": times[1], "cases": min(len(cases), len(times[0])),
            "machine": f"{platform.platform(terse=True)} {platform.machine()}", "docker": port_worker != HOST}


def size(project, port):
    """Bytes of the port, and of the original's files inside the project that its command names."""
    files = {f for f in project.original() if os.path.isfile(f) and f.startswith(project.root + os.sep)}
    return {"original": sum(map(os.path.getsize, files)), "port": os.path.getsize(port)}


def milliseconds(times):
    return f"{1000 * statistics.median(times):.1f} ms"


def verdict(original, port):
    """Which is quicker, only if the middle halves of the two sets of runs do not touch."""
    (low, _, high), (port_low, _, port_high) = statistics.quantiles(original), statistics.quantiles(port)
    if port_high < low:
        return "The port was quicker."
    if port_low > high:
        return "The port was slower."
    return "The difference is within the noise of these runs, so neither is quicker."


def describe(check):
    """Lines for the report about what was measured."""
    s, z, lines = check.get("speed"), check.get("size"), []
    if s:
        lines.append(f"- Time per run, start of the program included: original {milliseconds(s['original'])}, "
                     f"port {milliseconds(s['port'])}. Median of {len(s['port'])} runs of each, one at a time, "
                     f"on {s['cases']} recorded case(s).")
        lines.append(f"- The original ran on this computer ({s['machine']}) and the port in a Linux container on it, "
                     "so these two times cannot be compared with each other." if s["docker"] else
                     f"- Both ran on this computer ({s['machine']}). {verdict(s['original'], s['port'])}")
    if z:
        lines.append(f"- Size: the port is one file of {z['port'] / 1000:,.1f} kB. " + (
            f"The original's files named in its command are {z['original'] / 1000:,.1f} kB. " if z["original"] else "")
            + "Anything else either needs to run, such as a language runtime or shared libraries, is not counted.")
    return lines
