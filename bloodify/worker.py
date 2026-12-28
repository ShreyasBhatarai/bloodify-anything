"""Runs one program on many cases. Standalone: it is also copied into the container.

Protocol: docs/design.md. An extra key "truncated" is true when output passed CAP and the
program was stopped. The first line may hold "jobs": how many cases run at once (default 1); answers
keep the order of the cases. "time" there adds "seconds", from start to end of the program, to each answer. Anything that prevents a case from running ends the worker with a message.
"""
import base64
import json
import os
import queue
import selectors
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor

CAP = 4 * 1024 * 1024  # bytes kept per stream, and per file
HOME = None  # holds the folder of every case
RUNNING = set()
STARTING = threading.Lock()


def b64(data):
    return base64.b64encode(data).decode()


def raw(text):
    return text.encode("utf-8", "surrogateescape")


def kill_group(p):
    try:
        os.killpg(p.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):  # macOS says EPERM for a group of zombies
        pass


def execute(cmd, data, cwd, timeout):
    with STARTING:
        start = time.monotonic()
        p = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, start_new_session=True, bufsize=0)
        RUNNING.add(p)
    end = start + timeout
    got = {p.stdout: bytearray(), p.stderr: bytearray()}
    reading, sent, timed_out, truncated = set(got), 0, False, False
    os.set_blocking(p.stdin.fileno(), False)
    try:
        with selectors.PollSelector() as sel:
            sel.register(p.stdin, selectors.EVENT_WRITE)
            for s in got:
                sel.register(s, selectors.EVENT_READ)
            while reading and not truncated:
                left = end - time.monotonic()
                if left <= 0:
                    raise subprocess.TimeoutExpired(cmd, timeout)
                for key, _ in sel.select(left):
                    s = key.fileobj
                    if s is p.stdin:
                        try:
                            sent += os.write(s.fileno(), data[sent:sent + 65536])
                        except BlockingIOError:
                            continue
                        except BrokenPipeError:
                            sent = len(data)
                        if sent >= len(data):
                            sel.unregister(s)
                            s.close()
                        continue
                    chunk = os.read(s.fileno(), 65536)
                    got[s] += chunk
                    if not chunk:
                        sel.unregister(s)
                        reading.discard(s)
                    truncated = truncated or len(got[s]) > CAP
        if not truncated:
            p.wait(max(0.01, end - time.monotonic()))
    except subprocess.TimeoutExpired:
        timed_out = True
    finally:
        kill_group(p)  # also ends children the program left behind
        p.wait()
        seconds = time.monotonic() - start
        RUNNING.discard(p)
        for s in (p.stdin, p.stdout, p.stderr):
            s.close()
    return p.returncode, bytes(got[p.stdout][:CAP]), bytes(got[p.stderr][:CAP]), timed_out, truncated, seconds


def snapshot(root):
    """Contents of every file under root, and whether one was too big to keep whole."""
    found, big = {}, False
    for folder, dirs, names in os.walk(root):
        for name in names + [d for d in dirs if os.path.islink(os.path.join(folder, d))]:
            path = os.path.join(folder, name)
            if os.path.islink(path):
                data = b"symlink to " + raw(os.readlink(path))
            elif not os.path.isfile(path):
                data = b"special file"  # reading a FIFO would hang
            else:
                if not os.access(path, os.R_OK):
                    os.chmod(path, 0o600)
                with open(path, "rb") as f:
                    data = f.read(CAP + 1)
                big = big or len(data) > CAP
            found[os.path.relpath(path, root)] = data[:CAP]
    return found, big


def run_case(config, case):
    root = tempfile.mkdtemp(dir=HOME)
    try:
        before = {}
        for rel, data in case["files"].items():
            if os.path.isabs(rel) or ".." in rel.split("/") or not rel:
                raise ValueError(f"unsafe file path in case {case['id']}: {rel!r}")
            rel = os.path.normpath(rel)
            path = os.path.join(root, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            before[rel] = base64.b64decode(data)
            with open(path, "wb") as f:
                f.write(before[rel])
        code, out, err, timed_out, truncated, seconds = execute(
            [raw(a) for a in config["cmd"] + case["args"]], base64.b64decode(case["stdin"]), root, config["timeout"])
        after, big = snapshot(root)
        changed = {k: b64(v) for k, v in after.items() if before.get(k) != v}
        changed.update({k: None for k in before if k not in after})
        return {"id": case["id"], "code": code, "out": b64(out), "err": b64(err), "files": changed,
                "timeout": timed_out, "truncated": truncated or big, **({"seconds": round(seconds, 6)} if config.get("time") else {})}
    finally:
        shutil.rmtree(root, ignore_errors=True)


def leave(code, message=""):
    """End now, with everything this worker started."""
    STARTING.acquire(timeout=2)  # never released: no other program may start now
    for p in list(RUNNING):
        kill_group(p)
    for _ in range(20):  # a case that was being prepared may still write
        if not HOME or not os.path.exists(HOME):
            break
        shutil.rmtree(HOME, ignore_errors=True)
        time.sleep(0.01)
    if message:
        print(message, file=sys.stderr, flush=True)
    os._exit(code)


def answer(waiting, config):
    """Print results in the order of the cases, until None."""
    for result in iter(waiting.get, None):
        try:
            print(json.dumps(result.result()), flush=True)
        except Exception as e:
            leave(1, f"worker: cannot run {config['cmd']}: {e}")


def main():
    global HOME
    signal.signal(signal.SIGTERM, lambda *_: leave(143))
    signal.signal(signal.SIGINT, lambda *_: leave(130))
    line = sys.stdin.buffer.readline()
    if not line:  # closed without any work
        return
    config = json.loads(line)
    HOME = tempfile.mkdtemp(prefix="bloodify-")
    waiting = queue.Queue()
    printer = threading.Thread(target=answer, args=(waiting, config))
    printer.start()
    with ThreadPoolExecutor(config.get("jobs", 1)) as pool:
        for line in iter(sys.stdin.buffer.readline, b""):
            waiting.put(pool.submit(lambda x: run_case(config, json.loads(x)), line))
        waiting.put(None)
        printer.join()
    leave(0)


if __name__ == "__main__":
    main()
