from collections.abc import AsyncIterator

from fastapi import HTTPException, Request
from kiln_ai.tools.retrieval_guard import rag_search_guard

from kiln_server.access.eval_access import SubjectAccessFactory
from kiln_server.access.roles import NO_ROLE, ROLES
from kiln_server.utils.agent_checks.roles import route_roles

ROLE_HEADER = "X-Kiln-Role"


async def role_guard(request: Request) -> AsyncIterator[None]:
    values = request.headers.getlist(ROLE_HEADER)
    if not values:
        request.state.role = NO_ROLE
        yield
        return
    if len(values) != 1 or values[0] not in ROLES:
        raise HTTPException(
            400, f'Unknown role "{", ".join(values)}" in the {ROLE_HEADER} header.'
        )
    role = ROLES[values[0]]
    route = request.scope["route"]
    if role.name not in (route_roles(route.openapi_extra) or ()):
        raise HTTPException(
            403,
            f'The endpoint {request.method} {route.path} is not in the role "{role.name}" of this connection. '
            "Do not retry it and do not look for another way to call it. If a user needs this, they can do it in the Kiln app.",
        )
    request.state.role = role
    if not role.protect_subject_evidence:
        yield
        return
    cache = getattr(request.app.state, "retrieval_cache", None)
    factory = (
        SubjectAccessFactory(role, cache=cache)
        if cache is not None
        else SubjectAccessFactory(role)
    )
    token = rag_search_guard.set(factory)
    try:
        yield
    finally:
        rag_search_guard.reset(token)
