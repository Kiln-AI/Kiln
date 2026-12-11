"""The tuner reads model facts from the running Kiln instance."""

import httpx
import pytest

from kiln_harness_tuner.kiln import KilnClient
from kiln_harness_tuner.model_catalog import Catalog, Source
from kiln_harness_tuner.model_facts import read_model_facts
from kiln_harness_tuner.restrictions import RestrictionError, Restrictions


def test_unavailable_has_both_sources_unavailable_with_the_reason():
    catalog = Catalog.unavailable("turned off")
    assert (
        catalog.kiln
        == catalog.models_dev
        == Source(state="unavailable", reason="turned off")
    )
    assert catalog.models == [] and catalog.model("x") is None


@pytest.mark.parametrize("second", ["next", "empty", "duplicate", "bad", "unavailable"])
async def test_native_facts_page_all_models_for_restrictions(second):
    sources = {
        "kiln_model_list": {"origin": "built_in"},
        "models_dev": {"state": "stale", "detail": "refresh failed"},
    }
    offsets = []

    def serve(request):
        if request.url.path.endswith("/providers"):
            return httpx.Response(
                200, json={"providers": [{"provider": "vendor", "name": "Vendor"}]}
            )
        assert request.url.params["include_not_available"] == "true"
        assert request.url.params["include_deprecated"] == "true"
        offset = int(request.url.params["offset"])
        offsets.append(offset)
        model = {
            "model": "a",
            "display_name": "A",
            "providers": [{"provider": "vendor"}],
            "family": "family",
            "open_weights": True,
            "release_date": "2026-01-10",
        }
        rows = [model]
        if offset:
            if second == "unavailable":
                return httpx.Response(404)
            rows = {
                "next": [{**model, "model": "b", "open_weights": False}],
                "empty": [],
                "duplicate": [model],
                "bad": [{}],
            }[second]
        return httpx.Response(
            200, json={"total": 2, "models": rows, "sources": sources}
        )

    async with KilnClient(
        "http://kiln", client=httpx.AsyncClient(transport=httpx.MockTransport(serve))
    ) as kiln:
        facts = await read_model_facts(kiln)
    assert offsets == [0, 1]
    restrictions = Restrictions(model_weights="open")
    if second != "next":
        assert not facts.models
        with pytest.raises(RestrictionError, match="not available"):
            restrictions.model_restrictions(facts)
        return
    assert facts.model("a").release_date == "2026-01-10"
    assert facts.model("b").entries[0].provider == "vendor"
    assert facts.provider("vendor").name == "Vendor"
    (rule,) = restrictions.model_restrictions(facts)
    assert [r.model for r in rule.allow] == ["a"]
    assert [r.model for r in rule.deny] == ["b"]
