"""run_cases.py CMD...  Reads a JSON list of cases on stdin, runs CMD + args for each in a fresh folder, writes results as JSON.
Used unchanged for the original and for a port."""
import base64, concurrent.futures, json, os, pathlib, subprocess, sys, tempfile

ENV = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LANG": "en_US.UTF-8", "HOME": "/tmp"}
if sys.platform == "linux":
    ENV["LANG"] = "C.UTF-8"


def run(case):
    with tempfile.TemporaryDirectory() as d:
        for name, text in case.get("files", {}).items():
            pathlib.Path(d, name).write_bytes(text.encode())
        data = base64.b64decode(case["b64"]) if "b64" in case else case.get("stdin", "").encode()
        try:
            p = subprocess.run(CMD + case["args"], input=data, capture_output=True, cwd=d, env=ENV, timeout=20)
            code, out, err = p.returncode, p.stdout, p.stderr
        except subprocess.TimeoutExpired:
            code, out, err = "timeout", b"", b""
        files = {str(f.relative_to(d)): base64.b64encode(f.read_bytes()).decode()
                 for f in sorted(pathlib.Path(d).rglob("*")) if f.is_file()}
        same = {k: base64.b64encode(v.encode()).decode() for k, v in case.get("files", {}).items()}
        return {"code": code, "out": out.decode("utf-8", "backslashreplace"), "err": err.decode("utf-8", "backslashreplace"),
                "files": {k: v for k, v in files.items() if same.get(k) != v}, "gone": sorted(set(same) - set(files))}


CMD = sys.argv[1:]
cases = json.load(sys.stdin)
with concurrent.futures.ThreadPoolExecutor(os.cpu_count()) as pool:
    json.dump(list(pool.map(run, cases)), sys.stdout)
