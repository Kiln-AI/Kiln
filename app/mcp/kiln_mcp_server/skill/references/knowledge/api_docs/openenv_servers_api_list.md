# OpenEnv Servers API

Manage OpenEnv servers: Kiln's saved pointers to running OpenEnv environments that play an agent's tool set, and the tools they serve.

|Endpoint|Method|Name|Description|Details File|
|-|-|-|-|-|
|`/api/projects/{project_id}/openenv_servers`|GET|List OpenEnv Servers|List the project's OpenEnv servers.|get_api_projects_project_id_openenv_servers.md|
|`/api/projects/{project_id}/openenv_servers`|POST|Create OpenEnv Server|Add an OpenEnv server to the project: a running environment whose tools agents can use.|post_api_projects_project_id_openenv_servers.md|
|`/api/projects/{project_id}/openenv_servers/{openenv_server_id}`|GET|Get OpenEnv Server|Get one OpenEnv server.|get_api_projects_project_id_openenv_servers_openenv_server_id.md|
|`/api/projects/{project_id}/openenv_servers/{openenv_server_id}`|PATCH|Update OpenEnv Server|Change an OpenEnv server. A new url is saved only if an OpenEnv server answers at it; other changes ...|patch_api_projects_project_id_openenv_servers_openenv_server_id.md|
|`/api/projects/{project_id}/openenv_servers/{openenv_server_id}`|DELETE|Delete OpenEnv Server|Delete an OpenEnv server, if no saved eval input still resets into it.  409 when one does. An eval i...|delete_api_projects_project_id_openenv_servers_openenv_server_id.md|
|`/api/projects/{project_id}/openenv_servers/{openenv_server_id}/archive`|POST|Archive OpenEnv Server|Archive or unarchive an OpenEnv server. An archived server's tools aren't offered in tool pickers; r...|post_api_projects_project_id_openenv_servers_openenv_server_id_archive.md|
|`/api/projects/{project_id}/openenv_servers/{openenv_server_id}/tools`|GET|List OpenEnv Server Tools|The tools the OpenEnv server's environment serves, read fresh from the running server at url.|get_api_projects_project_id_openenv_servers_openenv_server_id_tools.md|
|`/api/projects/{project_id}/openenv_servers/{openenv_server_id}/reset_schema`|GET|Get OpenEnv Server Reset Schema|The JSON schema the OpenEnv server publishes for its reset arguments. Read fresh from the running se...|get_api_projects_project_id_openenv_servers_openenv_server_id_reset_schema.md|
|`/api/projects/{project_id}/openenv_servers/{openenv_server_id}/reset_arguments_brief`|GET|Get OpenEnv Server Reset Arguments Brief|The OpenEnv server's reset arguments as guidance for planning eval cases. Lists each argument with i...|get_api_projects_project_id_openenv_servers_openenv_server_id_reset_arguments_brief.md|
|`/api/projects/{project_id}/openenv_servers/{openenv_server_id}/version`|GET|Get Environment Version|The name@version the environment's OpenEnv server reports. Read fresh from the running server at url...|get_api_projects_project_id_openenv_servers_openenv_server_id_version.md|
|`/api/projects/{project_id}/tasks/{task_id}/run_openenv_server`|POST|Get Run Environment|The environment a run with these tools would use, found from tool ids alone. Contacts no server, and...|post_api_projects_project_id_tasks_task_id_run_openenv_server.md|
