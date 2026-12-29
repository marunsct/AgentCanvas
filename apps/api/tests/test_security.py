import time

import pytest

from agentcanvas.adapters.langchain.nodes import safe_import
from agentcanvas.expr import ExpressionError, eval_condition, render_template
from agentcanvas.ir.validate import validate


@pytest.mark.parametrize(
    "template",
    ["{{ ''.__class__ }}", "{{ state.__class__.__mro__ }}", "{{ cycler.__init__.__globals__ }}"],
)
def test_templates_cannot_reach_python_internals(template):
    with pytest.raises(ExpressionError):
        render_template(template, {"x": 1})


LOOPS = "{% set n = namespace(i=0) %}{% for a in range(100000) %}{% for b in range(1000) %}{% set n.i = n.i + 1 %}"
EMPTY_LOOPS = "{% for a in state.x %}{% for b in state.x %}{% for c in state.x %}{% endfor %}{% endfor %}{% endfor %}"
RECURSION = "{% macro f(n) %}{% if n %}{{ f(n-1) }}{{ f(n-1) }}{% endif %}{% endmacro %}{{ f(40) }}"


@pytest.mark.parametrize(
    "template",
    [
        LOOPS + "{% endfor %}{% endfor %}",
        EMPTY_LOOPS,
        RECURSION,
        "{{ 'x' * 10**10 }}",
        "{{ 'x' * 1000 * 1000 * 1000 }}",
        "{{ 9 ** (9 ** 9) }}",
        "{{ 'x'|center(10**10) }}",
        "{{ 'x'.rjust(10**10) }}",
        "{{ '%10000000000s' % 'x' }}",
        "{{ '{:>{}}'.format('x', 10**10) }}",
        "{{ range(100000)|join('x' * 1000000) }}",
        "{{ [0]|batch(10**10, 0)|list }}",
        "{% set n = namespace(s='x') %}{% for i in range(60) %}{% set n.s = n.s ~ n.s %}{% endfor %}",
        "{% for i in range(100000) %}{{ 'x' * 1000 }}{% endfor %}",
        "{{ {'a': 1}|tojson(indent=10**9) }}",
        "{{ ('x' * 1000000)|replace('', 'y' * 100) }}",
        "{% set x = [1] %}{% for i in range(60) %}{{ x.extend(x) }}{% endfor %}",
        # numbers: `10 ** precision` is computed for "ceil" and "floor"
        "{{ 5|round(-30000000) }}",
        "{{ 5|round(30000000, 'ceil') }}",
        "{{ 5|round(precision=3000000000, method='floor') }}",
        "{{ (1).to_bytes(300000000, 'big')|length }}",
        "{{ ('f' * 9000000)|int(0, 16) }}",
        # the bytes of a text are as big as the text
        "{{ ('a'.encode() * 300000000)|length }}",
        "{{ 'a'.encode().ljust(300000000)|length }}",
        "{{ ('%300000000d'.encode() % 3)|length }}",
        # filters whose work grows with the square of the text
        "{{ (' ' * 3000000 ~ 'a ')|wordwrap(5) }}",
        "{{ ('<>' * 400000)|striptags }}",
        # one text put in many times: small in memory, enormous as text
        "{{ ('a' * 10000).translate({97: 'b' * 30000})|length }}",
        "{{ ('{0}' * 1000).format('a' * 1000000)|length }}",
        "{{ ('%(a)s' * 1000 % {'a': 'b' * 1000000})|length }}",
        "{{ ('a' * 3000)|join('b' * 5000)|length }}",
        "{{ (['a' * 1000000] * 300)|tojson|length }}",
        "{{ (['a' * 1000000] * 300)|pprint|length }}",
        "{{ (['a' * 1000000] * 300)|string|length }}",
        "{{ ('' ~ ['a' * 1000000] * 300)|length }}",
        "{{ ['a' * 1000000] * 300 }}",
        "{% set n = namespace(x=[1]) %}{% for i in range(60) %}{% set n.x = [n.x, n.x] %}{% endfor %}{{ n.x }}",
    ],
)
def test_templates_cannot_run_for_long_or_build_huge_values(template, monkeypatch):
    """A template renders on the server's event loop: one that loops for hours or builds gigabytes is stopped (within
    about a second, without allocating) instead of freezing or killing the server for everyone."""
    monkeypatch.setattr("agentcanvas.expr.RENDER_SECONDS", 1.0)  # the server's own limit
    started = time.monotonic()
    with pytest.raises(ExpressionError, match=r"took longer|too big"):
        render_template(template, {"x": list(range(5000))})
    assert time.monotonic() - started < 3


@pytest.mark.parametrize(
    "made",
    [
        "'x' * 9000000 ~ i", "doc[i:]", "doc.upper()", "doc|upper", "doc + 'x'", "'{}{}'.format(doc, i)",
        "words.split()", "range(90000)|list", "nums + [i]", "nums[1:]", "nums.copy()", "twice()",
    ],
)  # fmt: skip
def test_what_a_template_keeps_is_limited_in_all(made, monkeypatch):
    """Each of these is within the limit for one value; kept in a list for a second they were gigabytes."""
    monkeypatch.setattr("agentcanvas.expr.RENDER_SECONDS", 30.0)  # not what stops it on a slow machine
    template = (
        "{% macro twice() %}{{ doc }}{{ 1 }}{% endmacro %}{% set all = [] %}{% for i in range(9000) %}"
        "{% set _ = all.append(" + made + ") %}{% endfor %}{{ all|length }}"
    )
    state = {"doc": "é" * 3_000_000, "words": "ab " * 300_000, "nums": list(range(900_000))}
    names = "".join("{% set " + k + " = state." + k + " %}" for k in state)
    with pytest.raises(ExpressionError, match="more than 200 MB of texts and lists in all"):
        render_template(names + template, state)


def test_a_template_block_kept_many_times_is_counted():
    template = "{% set all = [] %}{% for i in range(9000) %}{% set t %}{{ state.doc }}{{ i }}{% endset %}"
    template += "{% set _ = all.append(t) %}{% endfor %}"
    with pytest.raises(ExpressionError, match="more than 200 MB"):
        render_template(template, {"doc": "x" * 3_000_000})


def test_what_a_condition_builds_is_limited_in_all(monkeypatch):
    monkeypatch.setattr("agentcanvas.expr.CEL_SECONDS", 30.0)
    with pytest.raises(ExpressionError, match="more than 200 MB"):
        eval_condition(
            "state.n.map(x, state.doc + state.doc).size() > 0", {"n": list(range(5000)), "doc": "x" * 5_000_000}
        )
    assert eval_condition("state.n.map(x, state.doc + 'b')[1] == 'ab'", {"n": [1, 2], "doc": "a"})


def test_reading_long_values_many_times_builds_nothing():
    state = {"doc": "x" * 9_000_000, "items": [{"text": "word " * 200, "n": n} for n in range(3000)]}
    assert render_template("{% for i in range(500) %}{{ state.doc|length }}{% endfor %}", state)
    template = (
        "{% set ns = namespace(s='') %}{% for i in state['items'] %}{% set ns.s = ns.s ~ i.n %}{% endfor %}{{ ns.s }}"
    )
    assert render_template(template, state) == "".join(str(n) for n in range(3000))
    assert len(render_template("{% for i in state['items'] %}{{ i.text|trim|upper }}{% endfor %}", state)) == 999 * 3000


def test_bounded_templates_still_render_ordinary_ones():
    state = {"x": list(range(10)), "name": "Ann"}
    for template, out in [
        ("{% for x in state.x[:3] %}{{ loop.index }}/{{ loop.length }}:{{ x }} {% endfor %}", "1/3:0 2/3:1 3/3:2 "),
        ("{% for x in [] %}a{% else %}none{% endfor %}", "none"),
        ("{{ state.x[:3]|join(', ') }}", "0, 1, 2"),
        ("{{ '%05d' % 42 }} {{ 7 % 3 }} {{ '{:>4}'.format('a') }}", "00042 1    a"),
        ("{{ 'a' ~ 1 ~ state.name }}", "a1Ann"),
        ("{{ [[1], [2]]|sum(start=[]) }} {{ 1731000000 * 1000 }} {{ 2 ** 10 }}", "[1, 2] 1731000000000 1024"),
        ("{{ 'a-b'|replace('-', '+') }} {{ 'x'|center(3) }} {{ [1, 2, 3]|batch(2)|list }}", "a+b  x  [[1, 2], [3]]"),
        ("{% for k, v in {'a': 1}.items() %}{{ k }}={{ v }}{% endfor %}{{ 'a\\nb'|indent(2, true) }}", "a=1  a\n  b"),
        ("{{ 'x' * 100000 }}", "x" * 100000),
        ("{{ 2.567|round(2) }} {{ 1234|round(-2, 'floor') }} {{ 2.5|round|int }}", "2.57 1200.0 2"),
        ("{{ 'ff'|int(0, 16) }} {{ '12'|int }} {{ ('9' * 50000)|int(7) }}", "255 12 7"),
        ("{{ 'a b c'|wordwrap(3) }} {{ '<p>a <b>b</b></p>'|striptags }}", "a b\nc a b"),
        ("{{ '%(a)s-%(a)s' % {'a': 1} }} {{ '{}{}{x[y]}'.format(1, 2, x={'y': 3}) }}", "1-1 123"),
        ("{{ 'abc'.translate({98: 'BB', 99: none}) }} {{ ('b' ~ 1).encode().decode() }}", "aBB b1"),
        ("{{ [1, 'a', {'b': (2,)}] }} {{ [1, 'a']|tojson }}", "[1, 'a', {'b': (2,)}] [1, \"a\"]"),
        ("{{ ('word ' * 100000)|wordwrap(5)|length }}", "499999"),
    ]:
        assert render_template(template, state) == out


def test_a_field_named_like_a_dict_method_is_the_field():
    """Every list action of an app answers `{"items": [...]}`: `state.issues.items` printed Python's method."""
    data = {"items": [{"title": "a"}, {"title": "b"}], "keys": 2, "values": None, "get": "g", "copy": [], "pop": 0}
    state = {"d": data, "plain": {"a": 1}, "items": ["top"], "count": 3}
    for template, out in [
        ("{{ state.d.items | length }} {{ state.d.items[0].title }}", "2 a"),
        ("{% for i in state.d.items %}{{ i.title }}{% endfor %}", "ab"),
        ("{{ state.d.items | map(attribute='title') | join(',') }}", "a,b"),
        ("{{ state.d.keys }} {{ state.d.values }} {{ state.d.get }} {{ state.d.copy }}", "2 None g []"),
        ("{{ state.items | first }} {{ state.count }}", "top 3"),
        # called, they stay the methods: whatever the fields are called
        ("{% for k, v in state.plain.items() %}{{ k }}={{ v }}{% endfor %}", "a=1"),
        ("{{ state.d.keys() | list | length }} {{ state.d.get('nope', 'x') }} {{ state.plain.get('a') }}", "6 x 1"),
        ("{{ 'a,b'.split(',') | length }} {{ 'x'.upper() }} {{ '{:>3}'.format('a') }}", "2 X   a"),
    ]:  # fmt: skip
        assert render_template(template, state) == out
    for escape in ("{{ state.d.items.__class__ }}", "{{ state.plain.items.__self__ }}",
                   "{{ state.plain.items.__func__() }}", "{{ state.d.__class__.__mro__ }}"):  # fmt: skip
        with pytest.raises(ExpressionError):
            render_template(escape, state)


def test_cel_cannot_reach_python_internals():
    with pytest.raises(Exception):  # noqa: B017 - any evaluation error is acceptable, success is not
        eval_condition("state.x.__class__ == 1", {"x": 1})


LIST = "[" + ", ".join(str(n) for n in range(40)) + "]"


def test_conditions_are_kept_short_and_shallow_when_checked():
    """M6: a condition runs on the server's event loop too; each macro loops over a list, so nesting them multiplies
    the work (about a second at three levels over a few dozen items, forty times more per level)."""
    from agentcanvas.expr import check_condition

    check_condition(f"{LIST}.exists(a, {LIST}.exists(b, a == b))")  # a macro inside a macro is fine
    with pytest.raises(ExpressionError, match=r"nests macros .* more than 2 deep"):
        check_condition(f"{LIST}.all(a, {LIST}.all(b, {LIST}.all(c, a + b + c >= 0)))")
    with pytest.raises(ExpressionError, match="longer than 4,000 characters"):
        check_condition("state.x == 1 || " * 300 + "true")


def test_a_condition_waiting_for_the_cpu_is_not_stopped_as_too_slow(monkeypatch):
    """The limit counted the clock: a busy CI machine left a trivial condition waiting over a second for the CPU, and
    it was stopped as too slow (2026-12-29). Here its first step waits 1.2 s without working."""
    import celpy.evaluation

    monkeypatch.setattr("agentcanvas.expr.CEL_SECONDS", 1.0)  # the server's own limit
    real = celpy.evaluation.Evaluator.visit_children
    waited: list[bool] = []

    def slow_once(self, tree):
        if not waited:
            waited.append(True)
            time.sleep(1.2)
        return real(self, tree)

    monkeypatch.setattr(celpy.evaluation.Evaluator, "visit_children", slow_once)
    assert eval_condition("state.n > 3", {"n": 5}) is True and waited


def test_a_condition_that_takes_too_long_is_stopped(monkeypatch):
    """M6: and every evaluation has a time limit, a router's, an event filter's and a policy's alike."""
    from agentcanvas import expr

    monkeypatch.setattr(expr, "CEL_SECONDS", 0.2)
    state = {"items": list(range(3000))}
    started = time.monotonic()
    with pytest.raises(ExpressionError, match=r"took longer than 0\.2 s"):
        eval_condition("state.items.all(a, state.items.exists(b, b == a + 100000))", state)
    with pytest.raises(ExpressionError, match=r"took longer than 0\.2 s"):
        expr.eval_expression("event.items.all(a, event.items.exists(b, b == a + 100000))", {"event": state})
    assert time.monotonic() - started < 2
    monkeypatch.undo()  # an ordinary condition, within the real limit: a busy machine needs over 0.2 s for this one
    assert eval_condition("state.items.exists(i, i == 5) && size(state.items) == 3000", state) is True


def test_imports_outside_workspace_are_refused(triage):
    with pytest.raises(PermissionError):
        safe_import("os:system")
    triage.resources[2].config["import_path"] = "os:system"
    assert "E080" in [d.code for d in validate(triage)]


def test_examples_package_is_dev_only(triage, monkeypatch):
    """Demo code under examples.* must not be importable outside dev/test (review v0.6 V-10)."""
    monkeypatch.setenv("AGENTCANVAS_ENV", "prod")
    with pytest.raises(PermissionError):
        safe_import("examples.tools:send_reply")
    assert "E080" in [d.code for d in validate(triage)]
    monkeypatch.setenv("AGENTCANVAS_ENV", "dev")
    assert safe_import("examples.tools:send_reply").name == "send_reply"


@pytest.mark.parametrize(
    ("condition", "state", "why"),
    [
        ('state.score.tier == "hot"', {"score": "a secret text"}, "`score` is a text, so it has no field `tier`"),
        ('state.score.tier == "hot"', {"score": None}, "`score` is empty, so it has no field `tier`"),
        ('state.score.tier == "hot"', {"score": {"tiers": 1}}, "`score` has no field `tier`"),
        ('state["score"].tier == "hot"', {}, "the field `score` has not been filled"),
        ("state.n > 3", {"n": "5"}, "it does not fit the kind of its values (`n` is a text)"),
        ('state.n.contains("x")', {"n": None}, "it does not fit the kind of its values (`n` is empty)"),
        ("state.n[3] == 1", {"n": [1]}, "it does not fit the kind of its values (`n` is a list)"),
    ],
)
def test_a_condition_that_cannot_be_worked_out_says_why_in_words(condition, state, why):
    """It said `CELEvalError: ("StringType('…the whole answer…') with type: '<class …" to the person."""
    with pytest.raises(ExpressionError) as failed:
        eval_condition(condition, state)
    assert str(failed.value) == f"the condition `{condition}` cannot be worked out: {why}"


def test_explain_says_why_a_path_could_not_be_chosen(triage):
    """CEL's own error got past the check, and explaining such a run failed."""
    from agentcanvas.services.explain import _router_decision

    router = next(n for n in triage.nodes if n.type == "core.router")
    router.config["cases"][0]["when"] = 'state.urgency.level == "high"'
    got = _router_decision(triage, router.id, {"urgency": "high"})
    assert got["route"] is None and got["reason"].endswith("`urgency` is a text, so it has no field `level`")


def test_a_template_that_reads_an_unfilled_field_says_so_in_words():
    for template, state in (("Notes of {{ state.title }}", {}), ("{{ state.who.title }}", {"who": {}})):
        with pytest.raises(ExpressionError, match="the field `title` has not been filled"):
            render_template(template, state)
