#!/usr/bin/env python3
"""Talks to `bloodify mcp` over stdin and stdout, as an agent does: normal use, each error, cancelling, closing.

usage: mcp.py PROGRAM [--blood]     with --blood also the tools setup and blood, which need a finished setup
"""
import json, os, queue, shutil, signal, subprocess, sys, tempfile, threading, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
NEW = "2026-07-28"
KEY = "io.modelcontextprotocol/"
META = {KEY + "protocolVersion": NEW, KEY + "clientCapabilities": {}}
APP = """#!/usr/bin/env python3
import sys
words = sys.argv[1:]
if not words:
    sys.exit("usage: app WORD...")
print(len(words), " ".join(w.upper() for w in words))
"""
bad = 0


def ok(name, fine, seen=""):
    global bad
    bad += not fine
    print(("ok      " if fine else "WRONG   ") + name + ("" if fine else f"\n        {str(seen)[:1500]}"), flush=True)


class Server:
    def __init__(self, program, start=True):
        self.p = subprocess.Popen([program, "mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.lines, self.n = queue.Queue(), 0
        threading.Thread(target=self.read, daemon=True).start()
        if start:
            self.hello = self.ask("initialize", {"protocolVersion": "2025-11-25", "capabilities": {},
                                                 "clientInfo": {"name": "test", "version": "1"}})
            self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def read(self):
        for line in self.p.stdout:
            self.lines.put(line)
        self.lines.put(None)

    def raw(self, data):
        self.p.stdin.write(data)
        self.p.stdin.flush()

    def send(self, message):
        self.raw(json.dumps(message, ensure_ascii=False).encode() + b"\n")

    def get(self, wait=120):
        """The next message, or None at the end or if nothing comes."""
        try:
            line = self.lines.get(timeout=wait)
        except queue.Empty:
            return None
        return line and json.loads(line)

    def request(self, method, params=None):
        self.n += 1
        self.send({"jsonrpc": "2.0", "id": self.n, "method": method, **({} if params is None else {"params": params})})
        return self.n

    def ask(self, method, params=None):
        n = self.request(method, params)
        answer = self.get()
        return answer if answer and answer.get("id") == n else {"unexpected": answer}

    def call(self, tool, **arguments):
        r = self.ask("tools/call", {"name": tool, "arguments": arguments}).get("result")
        return (r["isError"], r["content"][0]["text"]) if r else (None, "no result")

    def close(self, wait=30):
        """Closes stdin. The exit code, or None if it did not end."""
        self.p.stdin.close()
        try:
            return self.p.wait(wait)
        except subprocess.TimeoutExpired:
            self.p.kill()


def below(pid):
    """The processes that this one started, and theirs."""
    parents = {}
    for line in subprocess.run(["ps", "-axo", "pid=,ppid="], capture_output=True, text=True).stdout.splitlines():
        child, parent = map(int, line.split())
        parents.setdefault(parent, []).append(child)
    found, todo = [], [pid]
    while todo:
        new = parents.get(todo.pop(), [])
        found += new
        todo += new
    return found


def alive(pids):
    rows = subprocess.run(["ps", "-axo", "pid=,stat="], capture_output=True, text=True).stdout.splitlines()
    return [int(r.split()[0]) for r in rows if int(r.split()[0]) in pids and "Z" not in r.split()[1]]


def gone(pids, wait=5):
    end = time.time() + wait
    while alive(pids) and time.time() < end:
        time.sleep(0.1)
    return not alive(pids)


def code(answer):
    return (answer or {}).get("error", {}).get("code")


def errors(program):
    s = Server(program, start=False)
    ok("a tool before initialize", code(s.ask("tools/list")) == -32602)
    ok("ping before initialize", s.ask("ping").get("result") == {})
    for asked, given in (("2024-11-05",) * 2, ("2025-06-18",) * 2, ("2025-11-25",) * 2, ("2025-03-26", "2025-11-25"),
                         ("1900-01-01", "2025-11-25"), (NEW, "2025-11-25")):
        a = s.ask("initialize", {"protocolVersion": asked, "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}})
        ok(f"initialize {asked} gives {given}", a.get("result", {}).get("protocolVersion") == given, a)
    ok("initialize without a version", code(s.ask("initialize", {})) == -32602)
    for name, data, want, has_id in (
            ("broken JSON", b'{"jsonrpc": "2.0", "id": 7, ', -32700, False),
            ("an empty line", b"", -32700, False),
            ("bytes that are not UTF-8", b'{"jsonrpc":"2.0","id":7,"method":"\xff"}', -32700, False),
            ("a list of messages", b'[{"jsonrpc":"2.0","id":7,"method":"ping"}]', -32600, False),
            ("no method", b'{"jsonrpc":"2.0","id":7}', -32600, True),
            ("a method that is a number", b'{"jsonrpc":"2.0","id":7,"method":5}', -32600, True),
            ("an id that is null", b'{"jsonrpc":"2.0","id":null,"method":"ping"}', -32600, False),
            ("an id that is a list", b'{"jsonrpc":"2.0","id":[7],"method":"ping"}', -32600, False),
            ("no jsonrpc", b'{"id":7,"method":"ping"}', -32600, True),
            ("an unknown method", b'{"jsonrpc":"2.0","id":7,"method":"resources/list"}', -32601, True),
            ("params that are a list", b'{"jsonrpc":"2.0","id":7,"method":"tools/list","params":[]}', -32602, True),
            ("an unknown cursor", b'{"jsonrpc":"2.0","id":7,"method":"tools/list","params":{"cursor":"x"}}', -32602, True),
            ("an unknown tool", b'{"jsonrpc":"2.0","id":7,"method":"tools/call","params":{"name":"rm"}}', -32602, True),
            ("a tool without a name", b'{"jsonrpc":"2.0","id":7,"method":"tools/call","params":{}}', -32602, True),
            ("arguments that are text", b'{"jsonrpc":"2.0","id":7,"method":"tools/call","params":{"name":"check","arguments":"x"}}',
             -32602, True),
            ("a message over 1 MiB", b'{"jsonrpc":"2.0","id":7,"method":"' + b"x" * (1 << 20) + b'"}', -32600, False)):
        s.raw(data + b"\n")
        a = s.get()
        ok(name, code(a) == want and (a.get("id") == 7 if has_id else "id" not in a), a)
    for quiet in ({"method": "notifications/unknown"}, {"method": "notifications/cancelled", "params": {"requestId": 99}},
                  {"method": "notifications/cancelled"}, {"id": 5, "result": {}}):
        s.send({"jsonrpc": "2.0", **quiet})
    s.send({"jsonrpc": "2.0", "id": "text é", "method": "ping"})
    a = s.get()
    ok("no answer to notifications and results; an id can be text", a == {"jsonrpc": "2.0", "id": "text é", "result": {}}, a)
    ok("closing stdin ends it with 0 and without messages", s.close() == 0 and s.p.stderr.read() == b"")


def modern(program, project):
    s = Server(program, start=False)
    a = s.ask("server/discover", {"_meta": META}).get("result", {})
    ok("server/discover", a.get("resultType") == "complete" and NEW in a.get("supportedVersions", [])
       and a["capabilities"] == {"tools": {}} and a["cacheScope"] == "public" and a["_meta"][KEY + "serverInfo"]["name"], a)
    a = s.ask("tools/list", {"_meta": META}).get("result", {})
    ok("tools/list with a version in the request", len(a.get("tools", [])) == 5 and a["resultType"] == "complete" and a["ttlMs"], a)
    a = s.ask("tools/call", {"_meta": META, "name": "report", "arguments": {"project": str(project)}}).get("result", {})
    ok("tools/call with a version in the request", a.get("resultType") == "complete" and a["isError"] is False, a)
    a = s.ask("tools/list", {"_meta": {**META, KEY + "protocolVersion": "2099-01-01"}})
    ok("an unknown version", code(a) == -32022 and NEW in a["error"]["data"]["supported"]
       and a["error"]["data"]["requested"] == "2099-01-01", a)
    ok("no capabilities", code(s.ask("tools/list", {"_meta": {KEY + "protocolVersion": NEW}})) == -32602)
    ok("ping, which that version does not have", code(s.ask("ping", {"_meta": META})) == -32601)
    ok("closing stdin", s.close() == 0)


def normal(program, project):
    s = Server(program)
    version = json.loads((HERE.parents[1] / ".claude-plugin/plugin.json").read_text())["version"]
    ok("name and version", s.hello.get("result", {}).get("serverInfo") == {"name": "bloodify", "version": version}, s.hello)
    tools = {t["name"]: t for t in s.ask("tools/list")["result"]["tools"]}
    ok("five tools", list(tools) == ["setup", "blood", "record", "check", "report"], list(tools))
    ok("each needs the project", all("project" in t["inputSchema"]["required"] for t in tools.values()))
    where = str(project)
    failed, text = s.call("report", project=where)
    ok("report before a check is an error", failed is True and text.startswith("exit code 2\n"), text)
    failed, text = s.call("record", project=where, original="python3 app.py", case="grüße 你好 🎉")
    ok("record, with non-ASCII text", failed is False and "1 case(s) recorded" in text, text)
    # Two requests without waiting. The ping is answered while the first call still runs.
    first = s.request("tools/call", {"name": "record", "arguments": {"project": where, "case": "a b"}})
    second = s.request("tools/call", {"name": "record", "arguments": {"project": where, "case": "-x --case"}})
    ping = s.request("ping")
    got = [s.get() for _ in range(3)]
    ok("two calls and a ping in a row", [g and g["id"] for g in got] == [ping, first, second]
       and all("1 case(s) recorded" in g["result"]["content"][0]["text"] for g in got[1:]), got)
    failed, text = s.call("check", project=where, port="port.py", seconds=1, seed=1)
    ok("check of a right port", failed is False and text.startswith("exit code 0\n") and "No difference found" in text, text)
    failed, text = s.call("report", project=where)
    ok("report", failed is False and "exit code 0" in text, text)
    (project / "wrong.py").write_text(APP.replace("w.upper()", "w"))
    (project / "wrong.py").chmod(0o755)
    failed, text = s.call("check", project=where, port="wrong.py", seconds=0, seed=1)
    ok("check of a wrong port: exit code 1, but no error", failed is False and text.startswith("exit code 1\n")
       and "gave a different result" in text and "GRÜSSE" in text, text)
    failed, text = s.call("report", project=where)
    ok("report on it: the same", failed is False and text.startswith("exit code 1\n"), text)
    failed, text = s.call("check", project=where, port="missing.py")
    ok("check of a missing port is an error", failed is True and "missing.py" in text, text)
    failed, text = s.call("check", project=where, port="é" * 45000)
    ok("long output is cut, and says so", failed is True and "bytes left out" in text and len(text.encode()) < 42000,
       f"{len(text)} characters: {text[:300]}")
    for name, tool, arguments, want in (
            ("an unknown field", "check", {"project": where, "sceonds": 1}, "unknown field 'sceonds'"),
            ("no project", "check", {}, "'project' is missing"),
            ("a relative project", "check", {"project": "x"}, "absolute path"),
            ("a project that does not exist", "check", {"project": where + "/none"}, "there is no folder"),
            ("a project that is a file", "check", {"project": where + "/app.py"}, "there is no folder"),
            ("a project that is a number", "check", {"project": 5}, "'project' must be text"),
            ("seconds as text", "check", {"project": where, "seconds": "5"}, "from 0 to 3600"),
            ("seconds below zero", "check", {"project": where, "seconds": -1}, "from 0 to 3600"),
            ("too many seconds", "check", {"project": where, "seconds": 10**30}, "from 0 to 3600"),
            ("files that are not a list", "record", {"project": where, "file": "a"}, "'file' must be a list"),
            ("a list with a number", "record", {"project": where, "file": ["a", 1]}, "'file' must be text"),
            ("a zero byte", "record", {"project": where, "case": "a\0b"}, "zero byte"),
            ("blood without args", "blood", {"project": where}, "'args' is missing")):
        failed, text = s.call(tool, **arguments)
        ok(f"wrong arguments: {name}", failed is True and want in text, text)
    ok("closing stdin", s.close() == 0)


def busy(s, project):
    """Starts a long check and waits until it works. Its id, and all its processes."""
    n = s.request("tools/call", {"name": "check", "arguments": {"project": str(project), "port": "port.py", "seconds": 600}})
    end, seen = time.time() + 60, []
    while len(seen) < 3 and time.time() < end:  # the check, and a worker for each side
        time.sleep(0.2)
        seen = below(s.p.pid)
    time.sleep(1)
    return n, sorted({*seen, *below(s.p.pid)})


def stopping(program, project):
    last = project / ".bloodify/last-check.json"
    before = last.read_bytes()
    s = Server(program)
    n, pids = busy(s, project)
    waiting = s.request("tools/call", {"name": "report", "arguments": {"project": str(project)}})
    for i in (waiting, n):
        s.send({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": i, "reason": "test"}})
    ok(f"cancelling ends the check ({len(pids)} processes)", len(pids) >= 3 and gone(pids, 20), alive(pids))
    ping = s.request("ping")
    a = s.get()
    ok("no answer to the cancelled calls", a and a.get("id") == ping, a)
    ok("the last result is unchanged", last.read_bytes() == before)
    failed, text = s.call("report", project=str(project))
    ok("the next call works", failed is False, text)
    _, pids = busy(s, project)
    start = time.time()
    ended = s.close()
    ok(f"closing stdin during a check ends it with 0 ({time.time() - start:.1f} s)", ended == 0, ended)
    ok(f"and leaves no process behind ({len(pids)})", len(pids) >= 3 and gone(pids, 1), alive(pids))
    ok("and no answer", s.get(1) is None)
    s = Server(program)
    _, pids = busy(s, project)
    s.p.send_signal(signal.SIGTERM)
    try:
        ended = s.p.wait(30)
    except subprocess.TimeoutExpired:
        ended = s.p.kill()
    ok("SIGTERM during a check does the same", ended == 0 and len(pids) >= 3 and gone(pids, 1), (ended, alive(pids)))


def compiler(program, project):
    s = Server(program)
    failed, text = s.call("setup", project=str(project))
    ok("setup", failed is False and "ready" in text, text)
    failed, text = s.call("blood", project=str(project), args=["new", "port"])
    ok("blood new port", failed is False, text)
    failed, text = s.call("blood", project=str(project), folder="port", args=["check"])
    ok("blood check, in the folder port", failed is False and "ok: check" in text, text)
    failed, text = s.call("blood", project=str(project), folder="port", args=["nonsense"])
    ok("a failure of the compiler is an error", failed is True, text)
    failed, text = s.call("blood", project=str(project), folder="port", args=["guide", "language"])
    ok("blood guide language", failed is False and "```blood" in text, text)
    # Cancelled while Docker is still creating the container, and once it runs. Without Docker there is none to leave.
    for pause in (0, 3):
        n = s.request("tools/call", {"name": "blood", "arguments": {"project": str(project), "folder": "port", "args": ["test"]}})
        name, end = None, time.time() + 20
        while not name and time.time() < end:
            for line in subprocess.run(["ps", "-o", "command=", "-p", ",".join(map(str, below(s.p.pid) or [0]))],
                                       capture_output=True, text=True).stdout.splitlines():
                if line.startswith("docker run ") and "--name " in line:
                    name = line.split("--name ")[1].split()[0]
        if not name:
            print("skipped cancelling the compiler in Docker: no container was started")
            s.get()
            break
        time.sleep(pause)
        s.send({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": n}})
        time.sleep(12)
        left = subprocess.run(["docker", "ps", "-aq", "--filter", "name=" + name], capture_output=True, text=True).stdout
        subprocess.run(["docker", "rm", "-f", name], capture_output=True)
        ok(f"cancelling the compiler {pause} s after `docker run` leaves no container", left == "", left)
    ok("closing stdin", s.close() == 0)


def main():
    program = str(Path(sys.argv[1]).resolve())
    folder = Path(tempfile.mkdtemp(prefix="bloodify mcp é ")).resolve()  # a name that is hard to pass on
    try:
        (folder / "app.py").write_text(APP)
        (folder / "port.py").write_text(APP)
        (folder / "port.py").chmod(0o755)
        errors(program)
        normal(program, folder)
        s = Server(program)
        s.call("check", project=str(folder), port="port.py", seconds=0)
        s.close()
        modern(program, folder)
        stopping(program, folder)
        if "--blood" in sys.argv:
            compiler(program, folder)
        extra = subprocess.run([program, "mcp", "--help"], capture_output=True, text=True)
        ok("mcp takes no options", (extra.returncode, extra.stdout, extra.stderr) == (2, "", "usage: bloodify mcp\n"), extra)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    print(f"{bad} wrong" if bad else "all fine")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
