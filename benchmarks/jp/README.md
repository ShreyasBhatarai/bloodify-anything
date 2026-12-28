# One real app, converted twice

On 29 December 2026 two AI agents each converted the same Python program to Blood. One used Bloodify Anything, the other
used [QromaDigital/blood-anything](https://github.com/QromaDigital/blood-anything), a different project with the same
goal. Both ports then got the same tests, which neither agent had seen.

**The program:** `jp.py`, the command line of [jmespath.py](https://github.com/jmespath/jmespath.py) at commit
`2812594`, with its whole library: about 1,300 lines of Python code. It reads JSON and answers queries about it.

## Result: a tie

| | Bloodify Anything | blood-anything |
|---|---|---|
| Fixed tests | 710 of 710 | 710 of 710 |
| Random tests, seeds 1 to 3 | 899 of 899 | 899 of 899 |
| Random tests, seeds 4 to 13 | 3,000 of 3,000 | 3,000 of 3,000 |
| Language of the port | 100% Blood | 100% Blood |
| Lines of Blood, with tests | 2,994 | 3,781 |
| Time the agent took | 2 h 14 min | 2 h 17 min |

A test compares the exit code, stdout, stderr and files with the original, byte for byte. Where the original crashes with a
Python traceback, the text on stderr is not compared, only that there is some.

The two ports differ in speed. Median time, start-up included, on a GitHub Actions Linux machine
([the run](https://github.com/ShreyasBhatarai/bloodify-anything/actions/runs/52410189794)):

| Input | Python original | Bloodify Anything's port | blood-anything's port |
|---|---|---|---|
| Tiny JSON | 43 ms | 1 ms | 1 ms |
| 4 MB, `length(people)` | 107 ms | 103 ms | 215 ms |
| 4 MB, filter | 174 ms | 116 ms | 233 ms |
| 4 MB, sort | 148 ms | 132 ms | 337 ms |
| 4 MB, print everything | 174 ms | 193 ms | 271 ms |

Both ports start much faster than Python. On a large file most of that advantage is gone: Bloodify's port is about as fast as
Python, a little slower when it prints everything, and the other port is slower than Python. Both use more memory there: about
110 to 180 MB and 185 to 270 MB, against 40 to 60 MB. On a busy Intel Mac the two ports came out in the same order.

## Read this before you quote it

- **We made Bloodify Anything and we wrote these tests.** Everything needed to check them is in this folder.
- **It is one app and one attempt with each tool.** It does not show which tool is better in general.
- The tests reach 97.7% of the original's lines and 93.2% of its branches. An input nobody tried can still differ.
- Both agents were Claude Opus 5.6 at high effort, with the same task text apart from the tool. They ran at overlapping
  times on one small computer, so the two durations are only a rough guide.
- blood-anything was made for Blood 0.0.19 and 0.0.20. Here it ran with 0.0.25. It suggests a Rust front end, and its agent
  chose to write everything in Blood instead. It also asks for a review by a second agent, which the task did not allow.
- Versions: Bloodify Anything at commit `7eb6ffc`, before its ready-made Blood helpers existed; blood-anything 0.1.7 at
  commit `91061f5`.
- 50 of the 1,609 tests in the first two rows compare only the exit code and stdout, because the original crashes there.
- **Two tests are left out, because Python itself gives two answers.** In one of them blood-anything's port did better.
  - Input that is not UTF-8: Python stops with an error in the `en_US.UTF-8` locale and lets the bytes through in `C.UTF-8`.
    blood-anything's port does both. Bloodify's always stops, because Bloodify recorded the original on a Mac.
  - The argument `-3[:-1]`: Python 3.14 reads it as an expression, 3.13 as an unknown option. Bloodify's port follows
    3.14 and the other port follows 3.13, each the version that its tool ran.

Differences from the original that the agents reported themselves: a traceback becomes one line, a sort of 64 or more
numbers that include NaN can give another order, and the width of the help text does not follow the terminal.

## Run it yourself

You need Linux on x86-64, Python 3.13, Blood 0.0.25, clang and the static C library (`libc6-dev` on Debian).

```sh
cd benchmarks/jp
git clone https://github.com/jmespath/jmespath.py upstream
git -C upstream checkout 2812594e69d43098ef60f81f4efc404c071b0418
mkdir original && cp -R upstream/jmespath upstream/bin/jp.py original/

(cd bloodify && blood build --release -o out)
(cd blood-anything && sh build.sh)

python3 tests/score.py bloodify/out blood-anything/out
python3 tests/score.py bloodify/out blood-anything/out --seeds 4,5,6,7,8,9,10,11,12,13
python3 tests/speed.py
```

Both ports are derived from jmespath.py and keep its MIT [license](LICENSE).
