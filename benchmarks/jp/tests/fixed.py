"""The fixed cases, second half: functions, their errors, syntax errors and --ast. CASES holds both halves."""
from fixed_expressions import CASES, NUM, PEOPLE, TEXT, add, many

many("functions", PEOPLE, r'''
keys(people[0])
values(people[0].addr)
keys(empty)
values(by_id)
length(people)
length(by_id)
length(s)
length(e)
type(s)
type(none)
type(zero)
type(people)
type(by_id)
type(people[0].ok)
type(people[0].score)
[*].type(@)
to_array(s)
to_array(people[0].tags)
to_array(none)
to_array(by_id)
to_string(people)
to_string(none)
to_string(`true`)
to_string(`1.0`)
to_number(`"12"`)
to_number(`true`)
to_number(`[]`)
to_number(none)
to_number(`2.50`)
not_null(none, missing, s)
not_null(none)
not_null(zero, s)
merge(by_id, `{"9": 1, "new": 2}`)
merge(by_id)
merge(`{"a":1}`, `{"b":2}`, `{"a":3}`)
reverse(people[].name)
reverse(s)
reverse(`[]`)
contains(people[0].tags, 'a')
contains(`[1, 2]`, `2.0`)
contains(`[true]`, `1`)
contains(`[null]`, none)
contains(`[[1]]`, `[1]`)
map(&name, people)
map(&addr.zip, people)
map(&[name, age], people)
map(&@, `[]`)
map(&length(@), people[].tags)
sort_by(people, &age)[].name
sort_by(people, &name)[].name
sort_by(people, &score)[].name
sort_by(`[]`, &x)
sort_by(people, &length(tags))[].name
max_by(people, &age).name
min_by(people, &age).name
max_by(people, &name).name
min_by(people, &name).name
max_by(`[]`, &a)
min_by(`[]`, &a)
max_by(people, &score).name
people[*].tags.length(@)
people[*].length(name)
people[].{n: name, l: length(tags), m: max(tags)}
sort(people[].name)
sort(people[].age)
join(' ', sort(people[].name))
people[].tags | [] | sort(@)
length(keys(@))
sort(keys(@))
people[*].addr.keys(@)
reverse(sort_by(people, &age))[0].name
sum(people[].age)
avg(people[*].age)
people[*].to_string(tags)
map(&map(&@, tags), people)''')
many("function errors", PEOPLE, r'''
nope(@)
nope()
length()
length(@, @)
length(zero)
length(none)
abs(s)
abs(`true`)
abs()
abs(none)
abs(people[0])
abs(people[0].tags)
abs(`[1.0, "it's", null, true]`)
abs(`{"a": {"b": [1e16, "x\n\"'"]}}`)
abs(`"é\u0001\u00a0\u200b😀"`)
avg(s)
avg(people)
avg(people[].name)
avg(`[1, null]`)
avg(`[1, true]`)
sum(`["a"]`)
max(people)
max(`[1, "a"]`)
max(`["a", 1]`)
max(`[true]`)
max(`[null]`)
min(`{"a":1}`)
sort(`[1, "a"]`)
sort(`[[1]]`)
sort(s)
sort_by(people, &city)
sort_by(people, &addr)
sort_by(people, &missing)
sort_by(people, name)
sort_by(s, &a)
sort_by(people)
max_by(people, &city)
max_by(people, &ok)
min_by(people, &tags)
max_by(`[{"a":1},{"a":"x"}]`, &a)
sort_by(`[{"a":1},{"a":"x"}]`, &a)
join(s, s)
join(zero, people[].name)
join(',', people[].age)
join(',')
contains(zero, `1`)
contains(s, zero)
contains()
starts_with(s, zero)
ends_with(zero, s)
starts_with(s)
keys(people)
keys(s)
values(none)
map(name, people)
map(&name, by_id)
merge()
merge(s)
merge(by_id, s)
merge(by_id, none)
not_null()
to_array()
to_number()
to_string(@, @)
type()
reverse(zero)
reverse(by_id)
ceil(s)
floor(none)
people[*].length(age)
people[?length(age) == `1`]''')
many("syntax errors", PEOPLE, r'''
.
a.
.a
a..b
a.b.
a b
a 'b'
a,b
a]
a[
a[]b
a[b]
a[*
a[*.b
a.[b
a.{b
a.1
a.`1`
a.'b'
a.(b)
a.@
a.&b
a.!b
&
a &
a & b
&a
a |
| a
a ||
|| a
a &&
a &&& b
a ==
== a
a = b
a =
=
a == b == c
a !
!
a!=b
a<b>c
<
(
()
(a
(a))
)
a)
a(
a(b
a(b,
a(b,)
a(b c)
a(,b)
"a"(b)
a.b(c)
@(a)
(a)(b)
a[0](b)
'a'(b)
a**
*a
**
a.**
a*
{
}
{a
{a:b,c}
a:b
:
[:
[::]
[0
[-1
[a,b
-
-a
a-b
a - b
a[-]
#
a#b
a.b$
$
%
a + b
a / b
;
~
é
aé
a.é
日本語
a.日本
😀
people[?name=='x'
people[?name='x']
people.name.[a, b].c.
foo.bar[0].baz ? qux
\
a\b''')

# --- --ast: the same grammar, printed as Python's pprint does
AST = r'''
a
"x y"
@
a.b
a.b.c.d
a[0]
a[-1][2]
a[1:2]
a[::-1].b
a[*]
a[*].b.c
a[]
a[][0]
*.b
a.*
a.*.b
[*]
[]
a[?b == `1`]
a[?b > c && d || !e].f
a || b && c
a | b | c
a == b
a <= 'x'
!a
(a.b).c
[a, b]
{a: b, "c d": e}
a.[b, c]
a.{b: c}
f(a, &b, `[1, 2.0]`)
f()
sort_by(people, &age)[-1].name
`null`
`true`
`{"b": [1, 2, {"c": null}], "a": "x"}`
`{}`
`[]`
`1e16`
`1e-7`
`123456789012345678901234567890`
'it\'s'
'say "hi" it\'s'
'é😀'
'tab	and nl'
`"\u0001\u007f\u00a0\u200b"`
'one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen'
a[?contains(name, 'one two three four five six seven eight nine ten eleven twelve thirteen')]
'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'
`[1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35]`
`["alpha beta gamma delta", "epsilon zeta eta theta iota kappa", "lambda mu nu xi omicron pi rho"]`
people[?age > `30`].{n: name, t: tags[0:2]} | sort_by(@, &n)[0]
abcdefghijklmnopqrstuvwxyz.abcdefghijklmnopqrstuvwxyz.abcdefghijklmnopqrstuvwxyz
'line one\nline two'
`"line one\nline two\n\nline four with quite a few more words to push it well over the width"`
unknown_function(a)
a.
a[
"a\q"
`x y`
a b
'''
many("ast", '', AST, "--ast")
for n in range(66, 76, 2):
    add("ast", "--ast", "a" * n, stdin="")
