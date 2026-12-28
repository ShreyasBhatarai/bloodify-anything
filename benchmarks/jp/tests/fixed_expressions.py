"""The fixed cases, first half: the command line and expressions. fixed.py holds the rest."""
import json

PEOPLE = json.dumps({
    "people": [
        {"name": "Zoë", "age": 31, "city": "Oslo", "tags": ["a", "b"], "score": 7.5, "ok": True, "addr": {"zip": "0150", "geo": [59.9, 10.75]}},
        {"name": "bob", "age": 4, "city": None, "tags": [], "score": 7.50, "ok": False, "addr": {"zip": "", "geo": []}},
        {"name": "Ann", "age": 31, "city": "Rome", "tags": ["b", "c", "b"], "score": -0.0, "ok": True},
        {"name": "李雷", "age": 0, "city": "Oslo", "tags": ["😀"], "score": 1e21, "ok": None, "addr": {}},
    ],
    "by_id": {"10": {"v": 1}, "9": {"v": 2}, "x y": {"v": None}, "": {"w": 3}},
    "matrix": [[1, 2, [3]], [4], 5, [], None], "empty": {}, "none": None, "zero": 0, "s": "héllo", "e": "",
}, ensure_ascii=False)
NUM = ('{"i":[3,-1,2,10],"f":[0.1,0.2,0.3,1e16,-1e16],"m":[1,1.0,2.5,-2.5,0],"big":123456789012345678901234567890,"huge":1e400,'
       '"tiny":1e-7,"e16":1e16,"e15":123456789012345.0,"neg":-0.0,"z":-0,"x":1E+2,"n":[],"one":[7],"edge":9007199254740993,'
       '"lots":[9223372036854775807,1],"fl":4.35,"dbl":0.30000000000000004,"nan":NaN,"inf":-Infinity,"d":5e-324}')
TEXT = ('{"q":"it\'s","dq":"say \\"hi\\"","both":"\'\\"","nl":"a\\nb\\tc\\u0001\\u007f","esc":"\\/\\\\","u":"\\u00e9\\ud83d\\ude00",'
        '"w":["b","a","C","é","z","😀","ﬀ","B"],"sp":" 12 ","nums":["1","-2","+3","1_000","1__0","0x1f","1e3",".5","5.","inf","nan","","x","007","१२","1.50","-0","-0.0"," 7\\n"]}')

CASES = []


def add(cat, *args, stdin=PEOPLE, files=None, **kw):
    CASES.append({"cat": cat, "args": list(args), "stdin": stdin, **({"files": files} if files else {}), **kw})


def many(cat, stdin, text, *flags):
    for line in text.strip().splitlines():
        add(cat, *flags, line.strip(), stdin=stdin)


# --- the command line itself
F = {"d.json": '{"a": [1, 2]}', "bad.json": '{"a": ', "bom.json": '\ufeff{"a":1}', "crlf.json": '{"a":\r\n "x"}\r\n', "-f": '{"a":"dash"}'}
for args in (["a", "-f", "d.json"], ["-f", "d.json", "a"], ["-fd.json", "a[1]"], ["--filename", "d.json", "a"], ["--filename=d.json", "a"],
             ["--file", "d.json", "a"], ["--f=d.json", "a"], ["a", "-f", "missing.json"], ["a", "-f", "bad.json"], ["a", "-f", "bom.json"],
             ["a", "-f", "crlf.json"], ["a", "-f"], ["a", "-f", ""], ["a", "-f", "d.json", "-f", "crlf.json"], ["a", "-f", "."], ["a", "-f=d.json"]):
    add("options", *args, files=F)
for args in ([], ["-h"], ["--help"], ["--he"], ["a", "b"], ["a", "b", "c d"], ["--nope", "a"], ["-x"], ["--as", "a"], ["--ast"], ["--ast", "--ast", "a"],
             ["--ast=1", "a"], ["--", "a"], ["--", "-1"], ["-1"], ["-a"], ["- a"], [""], ["--ast", ""], [" "], ["--ast", "a", "-h"], ["-h", "--nope"],
             ["a", "--", "--ast"], ["--", "--ast"], ["--ast", "--", "a"], ["a", "--nope", "b"], ["--ast", "a", "-f", "missing.json"], ["-"]):
    add("options", *args, stdin='{"a": 1}')
for s in ("", " ", "{", "[1,]", "{'a':1}", "nul", '{"a":1} x', '{"a":1}\n\n', '[01]', '"a', '"\t"', "1.", "-", '{"a":1,"a":2}', "\ufeff{}"):
    add("bad input", "a", stdin=s)
add("bad input", "a", stdin="", b64="eyJhIjoi/yJ9")
for s in ("1", '"x"', "null", "true", "[]", "{}", "[[],{}]", "-0", "1.0", "1E5", '"\\u00e9\\u0000"', "NaN", '[{"a":[]},{"a":{}}]', '{"":{"":1}}',
          "[" * 60 + "]" * 60, '{"b":1,"a":2,"b":3}', '["\\ud83d\\ude00","😀"]', "[1.0, 100000000000000000000, 1e22, 1.7976931348623157e308]"):
    add("json output", "@", stdin=s)

# --- expressions, by kind
many("fields", PEOPLE, r'''
s
none
missing
by_id."10".v
by_id."x y"
by_id.""
"by_id"."9"
people[0].addr.geo[1]
people[0].addr.zip.nothing
"s\u0301"
"\u0073"
_x
s . missing
people[0]."name"
"''')
many("indexes and slices", PEOPLE, r'''
people[-1].name
people[4]
people[-5]
people[0:2].name
people[::-1].name
people[1:].age
people[:-1].age
people[::2].name
people[-2:].name
people[3:0:-2].name
people[10:].name
people[::0].name
people[-100:100:3].name
s[0]
s[0:2]
by_id[0]
matrix[0][2][0]
matrix[0:2][0]
people[1:2:3:4]
people[a]
people[0
people[1:a]
people[--1]
people[ 0 ].name
matrix[00]
people[99999999999999999999]
people[0:99999999999999999999].age''')
many("projections", PEOPLE, r'''
people[*].name
people[*].addr.zip
people[*].tags[]
people[*].tags[*]
people[].tags[0]
people[*].tags | [0]
people[*].tags[0]
matrix[]
matrix[][]
matrix[*][0]
matrix[] | [-1]
by_id.*
by_id.*.v
by_id.* | [1]
*.v
*
by_id.*.*
empty.*
s.*
people.*
people[*].[name, age]
people[*].{n: name, a: age}
people[*].addr | [*].geo[]
people[*].*
[*]
[]
none[*]
people[].addr[].geo[]''')
many("filters", PEOPLE, r'''
people[?age > `30`].name
people[?age >= `31` && city == 'Rome'].name
people[?ok].name
people[?!ok].name
people[?city].name
people[?tags].name
people[?addr].name
people[?age].name
people[?name == 'bob' || name == "name"].name
people[?score == `7.5`].name
people[?contains(tags, 'b')].name
people[?age < `5`] | [0].name
people[?age <= `4`].age
people[?name < 'b'].name
people[?name > age].name
people[?(age == `31`)].tags[]
people[?age == `31`][name, city]
people[?age != `31`].{n: name}
people[?@].age
by_id[?v].v
people[?addr.geo[0] > `50`].name
people[?length(name) == `3`].name
people[?ok == `true`].name
people[?ok == `null`].name
people[?age == `false`].name
people[?tags == `[]`].name
people[?addr == `{}`].name
people[?missing].name
people[?`true`] | length(@)
people[?age > `30`
people[?].name''')
many("operators", PEOPLE, r'''
none || s
e || s
zero || s
empty || `[]` || s
none && s
s && zero
zero && s
!none
!zero
!s
!!s
!empty
!`[]`
!e
s || missing(@)
none && missing(@)
s == 'héllo'
s != 'héllo'
zero == `false`
zero == `0`
zero == `0.0`
`1` == `true`
`[1]` == `[true]`
`[0]` == `[false]`
`{"a":1}` == `{"a":1.0}`
`{"a":1,"b":2}` == `{"b":2,"a":1}`
`1` < `2`
`1` < 'a'
'a' < `1`
'a' < 'b'
`1` < `null`
`true` < `2`
`1` <= `1.0`
`1` > `0` || missing
s == s && zero == zero
none == missing
none || none || none
s && s == 'x' || 'y'
!s == `true`
`2` > `1` == `true`
people[0].age > people[1].age
@.s
@ | s
s | @
(s)
(none || people)[0].name
s | length(@) | to_string(@)
people | [0] | name
people[0] | *''')
many("multi-select", PEOPLE, r'''
[s, zero, none]
{a: s, "b c": zero, a: none}
people[0].[name, tags[0], addr.geo]
people[0].{n: name, t: tags}
none.[a, b]
none.{a: b}
[none, [s, {k: e}]]
{a: {b: {c: s}}}
[@.s]
[s]
[s,]
[,s]
{a: s,}
{a s}
{a: }
{'a': s}
{}
{a: s b: zero}
{a: s
people[0].[*]
[*].x
missing.{a: `1`}
s.[length(@)]
s.{l: length(@), t: type(@)}''')
many("literals", PEOPLE, r'''
`1`
`1.10`
`"x"`
`x`
` x y`
`"a\`b"`
`[1, {"a": null}]`
`{"b": 1, "a": 2}`
`tru`
`true`
``
`"é\u00e9"`
`\u00e9`
`foo"bar`
`1e3`
`-5`
`01`
` {"a": 1} `
'raw'
'it\'s'
'a\\b'
'a\nb'
''
'`'
'é😀'
'unclosed
`unclosed
"unclosed
"bad \q escape"
"\ud83d\ude00"
"tab	in"
"nl\n"
"\u12"
'x'.y
`{"a": {"b": 3}}`.a.b
`[3,4]`[1]''')
many("numbers", NUM, r'''
@
i[?@ > `1`]
big
to_string(big)
huge
tiny
to_string(@)
e16 == `10000000000000000`
edge == `9007199254740992`
edge == `9007199254740992.0`
big > huge
nan == nan
[nan]
neg == z
f
sum(i)
sum(f)
sum(m)
sum(n)
sum(one)
sum(lots)
avg(i)
avg(f)
avg(n)
avg(lots)
max(i)
max(m)
min(m)
max(n)
min(f)
sort(i)
sort(m)
sort(f)
sort(n)
abs(neg)
abs(`-3`)
abs(big)
abs(inf)
map(&abs(@), i)
map(&ceil(@), m)
map(&floor(@), m)
ceil(neg)
ceil(`1.0001`)
floor(`-1.0001`)
ceil(e16)
ceil(`1e25`)
floor(huge)
ceil(nan)
ceil(`-0.5`)
floor(`0.5`)
[x, z, neg, d, fl, dbl, e15]
`100000000000000000000000.0`
`0.00001`
`0.0001`
`123456789.123456789`
sum([big, `1`])
sum([big, `0.5`])
avg([big, big])
sum(`[0.1, 0.2, 0.3]`)
sum(`[0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1]`)
avg(`[0.1, 0.2, 0.3, 0.4]`)
sum(`[1e308, 1e308, -1e308]`)
sum(`[1, 0.1, 0.2, 9007199254740993]`)
sum(`[]`)
!`0.0`
!`-0.0`
!`1`
[?!@]
i[?!@]
m[?!@]
ceil(`2.0`)
floor(`-2.0`)''')
many("strings", TEXT, r'''
@
to_string(@)
q
[q, dq, both, nl]
u
to_string(u)
to_string([u])
length(u)
reverse(u)
reverse(nl)
length(nl)
w | sort(@)
max(w)
min(w)
join(', ', w)
join('', w)
join(u, w)
join('-', `[]`)
starts_with(q, 'it')
starts_with(q, '')
ends_with(q, 's')
ends_with(u, '😀')
starts_with(u, 'e')
contains(q, '\'')
contains(dq, 'hi')
contains(q, '')
contains(w, 'a')
contains(w, 'A')
to_number(sp)
nums[*].to_number(@)
map(&to_number(@), nums)
nums[?to_number(@) > `2`]
sort_by(w, &length(@))
nl == 'a'
w[?@ >= 'b']''')
