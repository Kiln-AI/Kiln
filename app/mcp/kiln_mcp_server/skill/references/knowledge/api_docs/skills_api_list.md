# Skills API

Create and manage agent skills within projects.

|Endpoint|Method|Name|Description|Details File|
|-|-|-|-|-|
|`/api/projects/{project_id}/skills`|GET|Get Skills|List the project's skills.|get_api_projects_project_id_skills.md|
|`/api/projects/{project_id}/skills`|POST|Create Skill|Create a skill in the project from a name, description and SKILL.md body.|post_api_projects_project_id_skills.md|
|`/api/projects/{project_id}/skills/{skill_id}`|GET|Get Skill|Get one skill's name, description and archived flag.|get_api_projects_project_id_skills_skill_id.md|
|`/api/projects/{project_id}/skills/{skill_id}`|PATCH|Update Skill|Archive or unarchive a skill. A skill can't be edited: create a new skill instead.|patch_api_projects_project_id_skills_skill_id.md|
|`/api/projects/{project_id}/skills/{skill_id}/content`|GET|Get Skill Content|Get a skill's SKILL.md: the full file and its body.|get_api_projects_project_id_skills_skill_id_content.md|
|`/api/projects/{project_id}/skills/from_folder`|POST|Create Skill From Folder|Create a skill from a folder on the machine that runs Kiln, with its reference and asset files.  Sup...|post_api_projects_project_id_skills_from_folder.md|
|`/api/projects/{project_id}/skills/from_bundle`|POST|Create Skill From Bundle|Create a project skill from supplied UTF-8 text files. Include SKILL.md with a name, description and...|post_api_projects_project_id_skills_from_bundle.md|
|`/api/projects/{project_id}/skills/{skill_id}/files`|GET|List Skill Files|List the files of a skill, with the size of each.|get_api_projects_project_id_skills_skill_id_files.md|
|`/api/projects/{project_id}/skills/{skill_id}/files/{path}`|GET|Get Skill File|Get one file of a skill as plain text.|get_api_projects_project_id_skills_skill_id_files_path.md|
