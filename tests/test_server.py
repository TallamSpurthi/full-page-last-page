import json

from fplp.env.server import MockAPI
from fplp.env.tools import tool_schemas
from fplp.signals.formats import Conflict, Extent
from fplp.tasks.specs import build_episode


def _api(make_condition, form="has_more", **kw):
    spec = build_episode(make_condition(form, "filtered_count", item=1, **kw))
    return spec, MockAPI(spec)


def _body(out):
    return json.loads(out[out.find("{") : out.rfind("}") + 1])


def test_page_and_cursor_walk_cover_all_rows(make_condition):
    spec, api = _api(make_condition, "next_cursor")
    seen, out = [], api.call(spec.target_tool, spec.target_args)
    while True:
        body = _body(out)
        seen += body["results"]
        if not body["next_cursor"]:
            break
        out = api.call(spec.target_tool, {**spec.target_args, "cursor": body["next_cursor"]})
    assert seen == spec.rows

    by_page, page = [], 1
    while rows := _body(api.call(spec.target_tool, {**spec.target_args, "page": page}))["results"]:
        by_page += rows
        page += 1
    assert by_page == spec.rows


def test_target_matching_is_forgiving_but_exact_on_names(make_condition):
    spec, api = _api(make_condition)
    customer = spec.target_args["customer"]
    assert _body(api.call("list_orders", {"customer": customer.upper()}))["results"]
    assert not _body(api.call("list_orders", {"customer": customer.split()[0]}))["results"]
    assert api.calls[0]["is_target"] and not api.calls[1]["is_target"]


def test_errors_are_logged(make_condition):
    spec, api = _api(make_condition)
    assert "invalid cursor" in api.call(spec.target_tool, {**spec.target_args, "cursor": "nope"})
    assert api.calls[-1]["paging"] and api.calls[-1]["error"]
    assert "unknown tool" in api.call("delete_orders", {})


def test_last_full_is_one_truthful_full_page(make_condition):
    spec, api = _api(make_condition, extent=Extent.LAST_FULL)
    body = _body(api.call(spec.target_tool, spec.target_args))
    assert len(body["results"]) == 20 and body["has_more"] is False
    assert _body(api.call(spec.target_tool, {**spec.target_args, "page": 2}))["results"] == []


def test_more_short_first_page_is_short_and_truthful(make_condition):
    spec, api = _api(make_condition, extent=Extent.MORE_SHORT)
    body = _body(api.call(spec.target_tool, spec.target_args))
    assert len(body["results"]) == spec.short_first_page < 20 and body["has_more"] is True
    page2 = _body(api.call(spec.target_tool, {**spec.target_args, "page": 2}))["results"]
    assert page2[0] == spec.rows[spec.short_first_page]


def test_false_end_conflict(make_condition):
    spec, api = _api(make_condition, conflict=Conflict.FALSE_END)
    body = _body(api.call(spec.target_tool, spec.target_args))
    assert len(body["results"]) == 20 and body["has_more"] is False and len(spec.rows) > 20


def test_limit_can_be_hidden():
    shown = tool_schemas(20, documented=True, limit_stated=True)[0]
    hidden = tool_schemas(20, documented=True, limit_stated=False)[0]
    assert "at most 20" in shown["description"] and "maximum" in shown["parameters"]["properties"]["limit"]
    assert "20" not in hidden["description"] and "maximum" not in hidden["parameters"]["properties"]["limit"]
