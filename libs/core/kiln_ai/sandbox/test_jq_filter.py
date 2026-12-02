import json
import os

import jq
import pytest

from kiln_ai.sandbox.jq_filter import run_job_jq

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX job grants")


@pytest.mark.parametrize(
    "expression",
    [
        'if type == "object" then (.items // .rows // []) | length else length end',
        '[.. | objects | select(has("id")) | {id}] | sort_by(.id) | reverse',
        "reduce .rows[] as $r (0; . + $r.id)",
        ".rows[] | .id",
        "empty",
    ],
)
def test_job_uses_same_jq_language_and_output_as_kiln(expression):
    body = {"rows": [{"id": 1}, {"id": 2}]}
    assert (
        run_job_jq(expression, json.dumps(body))
        == jq.compile(expression).input_value(body).text()
    )


def test_job_jq_sees_only_supplied_input(monkeypatch, tmp_path):
    monkeypatch.setenv("KILN_FILTER_TEST", "fixture")
    assert json.loads(
        run_job_jq("[env.KILN_FILTER_TEST, $ENV.KILN_FILTER_TEST, .id]", '{"id":"row"}')
    ) == [None, None, "row"]
    module = tmp_path / "helpers.jq"
    module.write_text("def double: . * 2;")
    expression = (
        'import "helpers" as h {search: ' + json.dumps(str(tmp_path)) + "}; h::double"
    )
    assert jq.compile(expression).input_value(3).first() == 6
    with pytest.raises(ValueError, match="jq filter error"):
        run_job_jq(expression, "3")
