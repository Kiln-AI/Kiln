"""The API surface of one authenticated harness-tuner job."""

import asyncio
import re
from functools import partial
from typing import Any, Literal, get_type_hints

from fastapi import FastAPI, HTTPException, Request
from kiln_ai.datamodel import Project
from kiln_ai.datamodel.provenance import VALID_ORIGINS, KilnArtifactProvenance
from kiln_ai.datamodel.run_config import KilnAgentRunConfigProperties
from kiln_ai.memory.memory_store import MemoryStore
from kiln_ai.tools.retrieval_guard import rag_search_guard
from pydantic import TypeAdapter, ValidationError

from app.desktop.studio_server.services.tuner_job_bundles import (
    ExportBundle,
    InstallBundle,
    run_bundle_action,
)
from app.desktop.studio_server.services.tuner_job_drives import (
    CheckedDrive,
    DriveExecution,
)
from app.desktop.studio_server.services.tuner_job_gateway import (
    JobEvalAccess,
    JobGateway,
)
from app.desktop.studio_server.services.tuner_job_prompts import (
    DATASET_PROMPTS,
    JobPromptExamples,
)
from kiln_harness_tuner.gateway import models, ops
from kiln_harness_tuner.gateway.hook import SKILL_INSTALLER_TOOLS
from kiln_harness_tuner.job_connection import JobRegistration
from kiln_harness_tuner.job_drives import error_text, judged_drive_row
from kiln_harness_tuner.kiln import KilnAPIError, KilnClient
from kiln_harness_tuner.skill_installer.bundle import (
    BundleError,
    ExportedBundle,
    InstalledBundle,
)

ACTION_PREFIX = "/api/harness_tuner/actions/"
_TASK = "/api/projects/{project_id}/tasks/{task_id}"
_PROJECT = "/api/projects/{project_id}"

# These calls each use one published REST resource. Request scope is checked
# before dispatch; results are projected before applying any client formatting.
NATIVE = {
    "ping": ("GET", "/ping"),
    "get_task": ("GET", _TASK),
    "list_run_configs": ("GET", _TASK + "/run_configs"),
    "list_prompts": ("GET", _TASK + "/prompts"),
    "create_prompt": ("POST", _TASK + "/prompts"),
    "get_prompt_text": ("GET", _TASK + "/gen_prompt/{id}"),
    "list_specs": ("GET", _TASK + "/specs"),
    "get_spec": ("GET", _TASK + "/specs/{id}"),
    "list_code_tools": ("GET", _PROJECT + "/code_tools"),
    "get_code_tool": ("GET", _PROJECT + "/code_tools/{id}"),
    "list_documents": ("GET", _PROJECT + "/documents"),
    "list_available_tools": ("GET", _PROJECT + "/available_tools"),
    "list_skills": ("GET", _PROJECT + "/skills"),
    "get_skill": ("GET", _PROJECT + "/skills/{id}"),
    "get_skill_content": ("GET", _PROJECT + "/skills/{id}/content"),
    "list_rag_configs": ("GET", _PROJECT + "/rag_configs"),
    "get_rag_config": ("GET", _PROJECT + "/rag_configs/{id}"),
    "compute_statistics": ("POST", "/api/statistics"),
}


UNAVAILABLE_ACTIONS = frozenset({"create_code_tool", "test_code_tool"})


def allowed_actions(job: str) -> list[str]:
    bundles = [
        name.removeprefix("mcp__skill_installer__")
        for name in SKILL_INSTALLER_TOOLS.get(job, ())
    ]
    return [
        op for op in (*ops.ROLE_OPS[job], *bundles) if op not in UNAVAILABLE_ACTIONS
    ]


def check_prompt(prompt: str, state: ops.State, *, new_task: bool = False) -> None:
    parts = prompt.split("::")
    if prompt in {"simple_prompt_builder", "simple_chain_of_thought_prompt_builder"}:
        return
    if (
        prompt in DATASET_PROMPTS
        and not new_task
        and "get_train_expected" in ops.ROLE_OPS[state.role]
    ):
        return
    if len(parts) == 2 and parts[0] == "id" and parts[1]:
        return
    if (
        len(parts) == 4
        and parts[0] in {"task_run_config", "fine_tune_prompt"}
        and parts[1:3] == [state.project_id, state.task_id]
        and parts[3]
    ):
        return
    raise ops.GatewayError(
        "Choose a saved prompt on this task or a generator that does not use dataset examples."
    )


class JobActions:
    def __init__(
        self,
        registration: JobRegistration,
        state: ops.State,
        client: KilnClient,
        profile_client: KilnClient,
        lock: asyncio.Lock,
    ) -> None:
        self.revoked = False
        self.registration = registration
        self.drive: DriveExecution | None = None
        self.client = client
        self.examples = JobPromptExamples(registration, state.train)
        self.gateway = JobGateway(
            self._trusted_call, state, registration.scope, self.examples
        )
        self.retrieval_guard = partial(JobEvalAccess, registration, self.examples)
        self.native_gateway = ops.Gateway(self._profile_call, state)
        self.profile_client = profile_client
        self.lock = lock
        self.allowed = allowed_actions(registration.job)
        self.native_paths = {
            op: (
                method,
                template.format(
                    project_id=state.project_id, task_id=state.task_id, id="{id}"
                ),
            )
            for op, (method, template) in NATIVE.items()
            if op in self.allowed
        }
        self.native_routes = {
            (
                method,
                re.compile(
                    re.escape(path).replace(
                        re.escape("{id}"), r"(?P<id>[A-Za-z0-9_.:\-]{1,200})"
                    )
                ),
            ): op
            for op, (method, path) in self.native_paths.items()
        }

    def _fork_schema(self) -> dict[str, Any]:
        # The gateway accepts an overlay and completes it from the assigned
        # parent. Desktop then validates the resulting Kiln agent configuration.
        schema = models.RunConfigCreate.model_json_schema()
        properties = KilnAgentRunConfigProperties.model_json_schema()
        schema.setdefault("$defs", {}).update(properties.pop("$defs"))
        properties["description"] = (
            "Supply the managed settings using the parent's properties as a starting point. "
            "Omitted unmanaged properties are inherited from the assigned parent. "
            "carried_properties lists them in the result."
        )
        properties["required"] = [
            name for name in properties["required"] if name in ops.MANAGED_RC_PROPS
        ]
        provenance = KilnArtifactProvenance.model_json_schema()
        provenance["required"] = ["derived_from_ids", "origin"]
        provenance["properties"]["origin"] = {
            "type": "string",
            "enum": sorted(VALID_ORIGINS),
            "description": provenance["properties"]["origin"]["description"],
        }
        parents = self.registration.scope.parents
        provenance["properties"]["derived_from_ids"].update(
            minItems=1,
            contains={"enum": parents} if parents else False,
            description="Include the assigned parent run config ID. Every run-config ID listed must belong to this job's parents.",
        )
        schema["properties"].update(
            run_config_properties=properties, provenance=provenance
        )
        schema["required"].append("provenance")
        return schema

    def _schema(self, op: str) -> dict[str, Any]:
        if op not in self.allowed:
            raise ops.GatewayError("This operation is outside the bound job grant.")
        method, path = self.native_paths.get(op, ("POST", ACTION_PREFIX + op))
        if op == "install_skill_bundle":
            request, response = InstallBundle, InstalledBundle | BundleError
        elif op == "export_skill_bundle":
            request, response = ExportBundle, ExportedBundle | BundleError
        else:
            request = ops.OPS[op].request
            # Native ping forwards the desktop response. Other operations serialize
            # the projection declared by the gateway method before the agent sees it.
            response = (
                Literal["pong"]
                if op == "ping"
                else get_type_hints(getattr(ops.Gateway, op))["return"]
            )
        schema = {
            "method": method,
            "url_path": path,
            "path_params": request.model_json_schema() if "{id}" in path else None,
            "body": request.model_json_schema() if method == "POST" else None,
            "response_body": TypeAdapter(response).json_schema(mode="serialization"),
        }
        if op == "create_run_config":
            schema["body"] = self._fork_schema()
        if op not in {
            "ping",
            "install_skill_bundle",
            "export_skill_bundle",
            "trust_code_tools",
            "get_answer_part",
        }:
            schema["continuation_body"] = models.AnswerPart.model_json_schema(
                mode="serialization"
            )
        return schema

    async def _project_prompt_rows(self, method: str, path: str, result: Any) -> None:
        if method != "GET":
            return
        parts = path.split("/")
        if len(parts) != 7 or parts[4] != "tasks":
            return
        if parts[6] == "prompts" and isinstance(result, dict):
            rows = result.get("prompts", [])
            configs = self._config_ids()
            if configs is not None:
                result["prompts"] = rows = [
                    row
                    for row in rows
                    if not str(row.get("id")).startswith("task_run_config::")
                    or row["id"].split("::")[-1] in configs
                ]
        elif parts[6] == "run_configs" and isinstance(result, list):
            rows = [
                row["prompt"] for row in result if isinstance(row.get("prompt"), dict)
            ]
        else:
            return
        if rows:
            await asyncio.to_thread(
                self.examples.filter_stored,
                rows,
                parts[5],
                configs=parts[6] == "run_configs",
            )

    async def _profile_call(self, method: str, path: str, **kwargs: Any) -> Any:
        result = await self.profile_client.call(method, path, **kwargs)
        await self._project_prompt_rows(method, path, result)
        return result

    async def _trusted_call(
        self,
        method: str,
        path: str,
        query_params: dict[str, Any] | None = None,
        body: Any = None,
        **options: Any,
    ) -> Any:
        if (
            not path.startswith("/")
            or any(c in path for c in ("%", "?", "#", "\\"))
            or any(p in {"", ".", ".."} for p in path[1:].split("/"))
        ):
            raise ops.GatewayError("Invalid resource path for this job.")
        if (
            path.startswith("/api/projects/")
            and path.split("/")[3] != self.registration.project_id
        ):
            raise ops.GatewayError("This project is outside the job assignment.")
        reservation = None
        if (
            self.registration.job == "probe"
            and method == "POST"
            and path in {self.gateway.s.base + "/run", "/api/jobs/evals/run"}
        ):
            state = self.gateway.s
            scope = self.registration.scope
            count = sum(
                kind == "probe_drive" and owner == scope.item_key
                for kind, _, owner in state.created.values()
            )
            if scope.max_drives is None or count >= scope.max_drives:
                raise ops.GatewayError("This probe has exhausted its drive budget.")
            reservation = f"probe_drive:{scope.item_key}:{count}"
            state.record(
                reservation,
                "probe_drive",
                "meta",
                scope.item_key or "",
            )
            # A lost response may follow a successful paid drive. Never issue a
            # second POST on the strength of the same reservation.
            options["retries"] = False
        try:
            result = await self.client.call(method, path, query_params, body, **options)
        except KilnAPIError as exc:
            # The API validates judge compatibility before creating a job. The driver's
            # supported fallback still has its one drive; an ambiguous reply remains charged.
            if (
                reservation
                and path == "/api/jobs/evals/run"
                and body.get("judge") is False
                and exc.status_code == 400
                and "V2 judge" in error_text(exc)
            ):
                self.gateway.s.record(reservation, "probe_drive_refused", "meta")
            raise
        await self._project_prompt_rows(method, path, result)
        if self.drive is not None and method == "POST":
            self.drive.observe(self.gateway.s, self.drive.guard, path, body, result)
        if self.drive is not None and method == "GET" and path.endswith("/results"):
            # A judged drive can reuse an old score and its task-run trace.
            row = judged_drive_row(result, self.drive.request.item_id)
            if row is not None:
                await self.gateway.require_historical_evidence(
                    self.drive.request.run_config_id, [row]
                )
        if (
            method == "GET"
            and path.startswith(self.gateway.s.base + "/runs/")
            and isinstance(result, dict)
        ):
            if str(result.get("id")) != path.rsplit("/", 1)[-1]:
                raise ops.GatewayError(
                    "The task run does not match the requested trace."
                )
            output = result.get("output")
            source = output.get("source") if isinstance(output, dict) else None
            source = source if isinstance(source, dict) else {}
            receipt = CheckedDrive.read(self.gateway.s, result)
            prompt_checked = (
                receipt is not None and receipt.prompt_fingerprints is not None
            )
            if receipt is not None and receipt.prompt_fingerprints:
                try:
                    await asyncio.to_thread(
                        self.examples.require_recorded, receipt.prompt_fingerprints
                    )
                except Exception:
                    raise ops.GatewayError(
                        "The subject used prompt examples that cannot be verified for this job."
                    ) from None
            if receipt or source.get("type") != "human" or result.get("trace"):
                await self.gateway.require_historical_evidence(
                    receipt.run_config if receipt else source.get("run_config_id"),
                    [result],
                    execution_checked=prompt_checked,
                )
        return result

    def _owned_configs(self) -> set[str]:
        return {
            key.removeprefix("run_config:")
            for key, (kind, _, owner) in self.gateway.s.created.items()
            if kind == "run_config" and owner == self.registration.scope.item_key
        }

    def _config_ids(self) -> set[str] | None:
        scope = self.registration.scope
        return (
            None
            if scope.configs is None
            else set(scope.configs) | self._owned_configs()
        )

    def _check_arguments(self, op: str, args: dict[str, Any]) -> None:
        scope = self.registration.scope
        eval_id = args.get("id") if op == "get_eval" else args.get("eval_id")
        rc_id = (
            args.get("id")
            if op in {"get_run_config", "rename_run_config"}
            else args.get("run_config_id")
        )
        configs = self._config_ids()
        if rc_id is not None and configs is not None and rc_id not in configs:
            raise ops.GatewayError("This run config is outside the job assignment.")
        if (
            eval_id is not None
            and scope.evals is not None
            and eval_id not in scope.evals
        ):
            raise ops.GatewayError("This eval is outside the job assignment.")
        if (
            op == "get_spec"
            and scope.specs is not None
            and args.get("id") not in scope.specs
        ):
            raise ops.GatewayError("This spec is outside the job assignment.")
        if (
            op in {"get_train_expected", "get_train_results", "run_task"}
            and scope.items is not None
        ):
            assigned = (
                set(scope.samples.get(eval_id, []))
                if scope.samples is not None and eval_id
                else set(scope.items)
            )
            ids = [args["item_id"]] if op == "run_task" else args.get("item_ids") or []
            if not set(ids).issubset(assigned):
                raise ops.GatewayError("These items are outside the job assignment.")
        if op in {
            "set_current_eval_config",
            "add_eval_items",
            "create_eval_config",
            "test_judge",
            "run_train_eval",
        }:
            owner = self.gateway.s.created.get(f"job_eval:{eval_id}")
            if not owner or owner[2] != scope.item_key:
                raise ops.GatewayError("This eval is outside the job assignment.")
        if op == "set_current_eval_config":
            judge = self.gateway.s.created.get(f"job_judge:{args['eval_config_id']}")
            if not judge or judge[2] != eval_id:
                raise ops.GatewayError("Choose a judge created for this eval.")
        if op == "get_task_run" and self.registration.job == "probe":
            receipt = self.gateway.s.created.get(f"job_drive:{args['id']}")
            if args["id"] not in (scope.items or []) and not (
                receipt and receipt[2] == scope.item_key
            ):
                raise ops.GatewayError(
                    "Read a train item or a drive assigned to this probe."
                )
        if op in {"test_judge", "create_eval_config"} and (
            "code" in args["properties"]
            or args.get("type") == "code_eval"
            or args["properties"].get("type") == "code_eval"
        ):
            raise ops.GatewayError(
                "Job-confined Python judges are unavailable on this Kiln server."
            )

    def _filter_rows(self, op: str, rows: list[Any]) -> list[Any]:
        scope = self.registration.scope
        resource_ids = {
            "list_run_configs": self._config_ids(),
            "list_evals": scope.evals,
            "list_specs": scope.specs,
        }.get(op)
        return (
            rows if resource_ids is None else [r for r in rows if r.id in resource_ids]
        )

    def _memory_read(self, op: str, args: dict[str, Any]) -> Any:
        state = self.gateway.s
        scope = args.get("scope") or f"task::{state.task_id}"
        if scope not in {"project", f"task::{state.task_id}"}:
            raise ops.GatewayError("This memory scope is outside the job assignment.")
        hidden = {"baseline", "val"}
        if hidden.intersection(args.get("tags", [])):
            raise ops.GatewayError("This memory tag is outside the job assignment.")
        project = Project.load_from_file(
            self.registration.project_path / "project.kiln"
        )
        if project.id != state.project_id:
            raise ops.GatewayError(
                "The registered project does not match the memory store."
            )
        store = MemoryStore(project)
        if op == "memory_summary":
            return models.project(
                models.MemorySummary,
                store.memory_summary(scope, exclude_tags=hidden).model_dump(
                    mode="json"
                ),
            ).model_dump(mode="json")
        if op == "memory_get":
            records = store.get_memories(args["ids"], exclude_tags=hidden)
            return [
                models.project(models.MemoryView, r.model_dump(mode="json")).model_dump(
                    mode="json"
                )
                for r in records
                if r.scope in {"project", f"task::{state.task_id}"}
            ]
        page = store.list_memories(**args, exclude_tags=hidden)
        return models.MemoryPage(
            listings=[
                models.project(models.MemoryView, row.model_dump(mode="json"))
                for row in page.listings
            ],
            matched=page.matched,
            remaining=page.remaining,
        ).model_dump(mode="json")

    async def call(self, method: str, path: str, body: Any) -> Any:
        async with self.lock:
            if self.revoked:
                raise ops.GatewayError("This job has ended.")
            token = rag_search_guard.set(self.retrieval_guard)
            try:
                return await self._call(method, path, body)
            finally:
                rag_search_guard.reset(token)

    async def _call(self, method: str, path: str, body: Any) -> Any:
        if (
            method == "GET"
            and path.startswith(ACTION_PREFIX)
            and path.endswith("/schema")
        ):
            return self._schema(path[len(ACTION_PREFIX) : -len("/schema")])
        for (verb, pattern), op in self.native_routes.items():
            match = pattern.fullmatch(path)
            if method != verb or not match:
                continue
            arguments = match.groupdict() if method == "GET" else body
            request = ops.OPS[op].request.model_validate(arguments)
            self._check_arguments(op, arguments)
            if op == "get_prompt_text":
                prompt_id = match["id"]
                check_prompt(prompt_id, self.gateway.s)
                if prompt_id.startswith("task_run_config::"):
                    self._check_arguments(
                        "get_run_config", {"id": prompt_id.split("::")[-1]}
                    )
            if op == "ping":
                return await self.profile_client.call(method, path, body=body)
            result = await getattr(self.native_gateway, op)(request)
            values = (
                [r.model_dump(mode="json") for r in self._filter_rows(op, result)]
                if isinstance(result, list)
                else result.model_dump(mode="json")
            )
            return self.gateway.capped(values)

        op = path.removeprefix(ACTION_PREFIX)
        if (
            method == "POST"
            and path.startswith(ACTION_PREFIX)
            and op in UNAVAILABLE_ACTIONS
            and op in ops.ROLE_OPS[self.registration.job]
        ):
            raise ops.GatewayError(
                "Job-confined Python execution is unavailable on this Kiln server."
            )
        if (
            method != "POST"
            or not path.startswith(ACTION_PREFIX)
            or op not in self.allowed
            or op in NATIVE
        ):
            raise ops.GatewayError("This operation is outside the bound job grant.")
        if not isinstance(body, dict):
            raise ValueError("Send the operation arguments as a JSON object.")
        state = self.gateway.s
        state.load_created()
        if op in {"install_skill_bundle", "export_skill_bundle"}:
            result = await asyncio.to_thread(
                run_bundle_action, op, body, self.registration
            )
            if op == "install_skill_bundle" and "skill_id" in result:
                state.record("skill:" + result["skill_id"], "skill", "meta")
            return result
        model = ops.OPS[op].request.model_validate(body)
        args = model.model_dump(exclude_none=True)
        self._check_arguments(op, args)
        scope = self.registration.scope
        if self.registration.job in {"probe", "create_experiment_rc"} and op in {
            "memory_get",
            "memory_list",
            "memory_summary",
        }:
            return self.gateway.capped(
                await asyncio.to_thread(self._memory_read, op, args)
            )
        if op in {"list_evals", "get_val_summary"}:
            response = await getattr(self.gateway, op)(model)
            if isinstance(response, list):
                return self.gateway.capped(
                    [r.model_dump(mode="json") for r in self._filter_rows(op, response)]
                )
            values = response.model_dump(mode="json")
            if scope.configs is not None:
                values["candidates"] = [
                    row for row in values["candidates"] if row["rc_id"] in scope.configs
                ]
            return self.gateway.capped(values)
        if op == "get_eval_config" and self.registration.job == "describe_eval":
            current = await self.gateway.get_eval(models.ById(id=args["eval_id"]))
            if args["eval_config_id"] != current.current_config_id:
                raise ops.GatewayError(
                    "Describe only the assigned eval's current judge."
                )
        if op == "create_run_config":
            known = await self.native_gateway.list_run_configs(models.NoArgs())
            rc_ids = {r.id for r in known}
            parents = [
                rid
                for rid in (args.get("provenance") or {}).get("derived_from_ids", [])
                if rid in rc_ids
            ]
            if not parents or not set(parents).issubset(scope.parents):
                raise ops.GatewayError(
                    "Use the parent run config assigned to this job."
                )
        resource_kind = {
            "rename_run_config": "run_config",
            "archive_code_tool": "code_tool",
            "archive_skill": "skill",
        }.get(op)
        if resource_kind and f"{resource_kind}:{body.get('id')}" not in state.created:
            raise ops.GatewayError("This run does not own the resource.")
        if op == "trust_code_tools":
            trust = await self.gateway.call("GET", state.project + "/add_code_trust")
            if not isinstance(trust, dict) or trust.get("trusted") is not True:
                raise ops.GatewayError("Only the owner can grant project code trust.")
            return {"ok": True}
        if op in {"create_run_config", "create_sub_agent"}:
            props = args["run_config_properties"]
            if op == "create_sub_agent":
                await self.gateway._rag_check(props)
            if prompt := props.get("prompt_id"):
                check_prompt(prompt, state, new_task=op == "create_sub_agent")
        if isinstance(model, models.RagConfigCreate):
            await self.gateway.require_corpus(model)
        if op == "index_rag_config":
            rid = self.gateway._own_rag_config(args["id"], "this operation indexes")
            row = await self.gateway.call("GET", f"{state.project}/rag_configs/{rid}")
            if block := await self.gateway._rag_documents_block(rid, row):
                raise ops.GatewayError(block)
        gateway = (
            self.native_gateway
            if op.startswith("memory_") or op == "rag_search"
            else self.gateway
        )
        execution_context = None
        if isinstance(model, models.RunTaskRequest):
            examples = JobPromptExamples(self.registration, self.gateway.s.train)
            guard = partial(JobEvalAccess, self.registration, examples)
            self.drive = DriveExecution(model, examples, guard)
            execution_context = rag_search_guard.set(guard)
        try:
            result = await getattr(gateway, op)(model)
        finally:
            if execution_context is not None:
                rag_search_guard.reset(execution_context)
            self.drive = None
        values = (
            [row.model_dump(mode="json") for row in result]
            if isinstance(result, list)
            else result.model_dump(mode="json")
        )
        if isinstance(values, dict) and (created_id := values.get("id")):
            if op == "create_run_config":
                state.record(
                    f"run_config:{created_id}",
                    "run_config",
                    "meta",
                    scope.item_key or "",
                )
            elif op == "create_eval":
                state.record(
                    f"job_eval:{created_id}", "eval_owner", "meta", scope.item_key or ""
                )
            elif op == "create_eval_config":
                state.record(
                    f"job_judge:{created_id}", "judge_owner", "meta", args["eval_id"]
                )
            elif op == "run_task":
                state.record(
                    f"job_drive:{created_id}",
                    "drive_owner",
                    "meta",
                    scope.item_key or "",
                )
        return self.gateway.capped(values)


def job_api(actions: JobActions) -> FastAPI:
    """A private ASGI transport. Its routes are never mounted on the public REST server."""
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)

    @app.api_route("/api/{path:path}", methods=["GET", "POST"])
    @app.get("/ping")
    async def call(request: Request) -> Any:
        try:
            if request.query_params:
                raise ValueError("This job operation has no query parameters.")
            path = request.url.path
            if "%" in request.scope["raw_path"].decode("ascii") or any(
                part in {".", ".."} for part in path.split("/")
            ):
                raise ValueError("Use a canonical Kiln API path.")
            body = await request.json() if request.method == "POST" else None
            return await actions.call(request.method, path, body)
        except ops.GatewayError as exc:
            raise HTTPException(403, str(exc)) from exc
        except (ValidationError, ValueError) as exc:
            raise HTTPException(422, str(exc)) from exc
        except KilnAPIError as exc:
            raise HTTPException(exc.status_code, exc.kiln_message) from exc

    return app
