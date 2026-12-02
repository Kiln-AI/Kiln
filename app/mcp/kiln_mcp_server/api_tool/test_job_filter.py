import json

import pytest
from kiln_ai.tools.built_in_tools import KilnApiResponse

from kiln_mcp_server.api_tool.job_filter import JobFilter


def response(body):
    return KilnApiResponse(
        status_code=200,
        content_type="application/json",
        is_sse=False,
        body_text=json.dumps(body),
        body=body,
        body_is_json=True,
    )


@pytest.mark.parametrize(
    "expression, expected",
    [
        (".rows[0].id", "a"),
        (".rows | length", 2),
        (".rows[1] | keys", ["id", "input"]),
        (
            ".rows | map({id, preview: .input[0:3]})",
            [{"id": "a", "preview": "fir"}, {"id": "b", "preview": "sec"}],
        ),
        (
            '[.rows[] | select(.id == "a" or .id == "b") | {id}]',
            [{"id": "a"}, {"id": "b"}],
        ),
        ('.rows | map(select(.id == "b"))', [{"id": "b", "input": "second"}]),
        (
            "{next_offset, cards:[.rows[] | {id}]}",
            {"next_offset": None, "cards": [{"id": "a"}, {"id": "b"}]},
        ),
        ("[.rows[] | .id]", ["a", "b"]),
        (".rows[] | .id", '"a"\n"b"'),
        ('.rows[] | select(.id == "other")', ""),
    ],
)
def test_project_scoped_rows(expression, expected):
    rows = [{"id": "a", "input": "first"}, {"id": "b", "input": "second"}]
    result = JobFilter(expression).apply(response({"rows": rows}))
    assert result.body == expected


@pytest.mark.parametrize(
    "expression",
    [
        "..",
        "env",
        "inputs",
        'include "module"; .',
        "map({id}) | map({id})",
        ".[] | {a: .[], b: .[]}",
        ".[] | {a: [.[]]}",
        'select(.id == "\\(1)")',
        ". " * 513,
        "{" + ",".join(f"a{i}" for i in range(17)) + "}",
    ],
)
def test_unsupported_filters_are_rejected_before_execution(expression):
    with pytest.raises(ValueError, match=r"[Jj]ob jq_filter"):
        JobFilter(expression)


@pytest.mark.parametrize("body", ["x" * (256 * 1024), [0] * 10_000])
def test_large_responses_exceed_job_filter_bounds(body):
    with pytest.raises(ValueError, match="Job jq_filter accepts at most"):
        JobFilter(".").apply(response(body))
