"""Trusted reads of model and provider facts from the running Kiln app."""

from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from kiln_harness_tuner.analysis import KilnApi
from kiln_harness_tuner.kiln import KilnError
from kiln_harness_tuner.model_catalog.schema import (
    Catalog,
    CatalogEntry,
    CatalogModel,
    CatalogProvider,
    Source,
)


class _KilnSource(BaseModel):
    origin: Literal["remote_config", "built_in"]
    loaded_at: str | None = None


class _ModelsDevSource(BaseModel):
    state: Literal["ok", "stale", "unavailable"]
    loaded_at: str | None = None
    detail: str | None = None


class _Sources(BaseModel):
    kiln_model_list: _KilnSource
    models_dev: _ModelsDevSource


class _Model(CatalogModel):
    entries: list[CatalogEntry] = Field(validation_alias="providers")


class _ModelPage(BaseModel):
    total: int = Field(ge=0)
    models: list[_Model]
    sources: _Sources


class _Providers(BaseModel):
    providers: list[CatalogProvider]


async def read_model_facts(kiln: KilnApi) -> Catalog:
    """Read every model, including unavailable pairs, for run-wide restrictions."""
    query = dict(include_not_available=True, include_deprecated=True, limit=200)

    async def model_page(offset: int) -> _ModelPage:
        response = await kiln.call(
            "GET", "/api/model_info/models", {**query, "offset": offset}
        )
        return _ModelPage.model_validate(response)

    models: dict[str, CatalogModel] = {}
    try:
        page = await model_page(0)
        total, sources = page.total, page.sources
        while True:
            if page.total != total or page.sources != sources:
                return Catalog.unavailable(
                    "Kiln model information changed while paging"
                )
            start = len(models)
            models.update((model.model, model) for model in page.models)
            if len(models) != start + len(page.models) or len(models) > total:
                return Catalog.unavailable("Kiln returned inconsistent model pages")
            if len(models) == total:
                break
            if not page.models:
                return Catalog.unavailable("Kiln returned an incomplete model list")
            page = await model_page(len(models))
        providers = _Providers.model_validate(
            await kiln.call("GET", "/api/model_info/providers")
        )
    except (KilnError, ValidationError) as exc:
        return Catalog.unavailable(f"could not read Kiln model information: {exc}")
    enrichment = sources.models_dev
    return Catalog(
        models=list(models.values()),
        providers=providers.providers,
        kiln=Source(state="ok"),
        models_dev=Source(
            state="unavailable" if enrichment.state == "unavailable" else "ok",
            reason=enrichment.detail or "",
        ),
    )
