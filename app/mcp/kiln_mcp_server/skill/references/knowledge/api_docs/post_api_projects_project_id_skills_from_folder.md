# Create Skill From Folder

**POST /api/projects/{project_id}/skills/from_folder**

**Tags:** Skills

Create a skill from a folder on the machine that runs Kiln, with its reference and asset files.

Supply an absolute folder path. Its root holds a SKILL.md with name and
description in YAML front matter and a nonblank body. Optional references/
and assets/ folders can contain nested UTF-8 text files. Each file can
be up to 4 MiB and the folder up to 25 MiB. Symlinks are refused.
The tool_id in the response attaches this version to a run configuration.

## Request

### Path Parameters

|Name|Type|Required|Description|
|-|-|-|-|
|project_id|string|Yes|The unique identifier of the project.|

### Request Body

**Content Type:** `application/json`

|Field|Type|Required|Description|
|-|-|-|-|
|folder_path|string|Yes|Absolute path to the skill folder on the machine that runs Kiln. 1-4096 chars|
|provenance|one of: KilnArtifactProvenance or null|No|Why this skill exists and what it was derived from.|

## Responses

### 200 OK

Successful Response

|Field|Type|Description|
|-|-|-|
|id|one of: string or null|The unique identifier of the skill.|
|name|string|The human-readable name of the skill.|
|description|string|What the skill does.|
|is_archived|boolean|Whether the skill is archived.|
|created_by|one of: string or null|The user who created the skill.|
|created_at|one of: string or null|When the skill was created.|
|provenance|one of: KilnArtifactProvenance or null|Why this skill exists and what it was derived from, if recorded.|
|tool_id|string|The skill tool ID to attach to a run configuration.|

### 422 Validation Error

Unprocessable Content

|Field|Type|Description|
|-|-|-|
|message|string||
|error_messages|one of: array of string or null||
|source_errors|one of: array of ValidationIssue or null||

## Schemas

### KilnArtifactProvenance

Why this artifact exists and what it was derived from.

Written once at creation; immutable thereafter (enforced at the API layer).
Compile-time metadata for future agent sessions and humans — never shown to
runtime models (not part of any tool/prompt surface).

|Field|Type|Required|Description|
|-|-|-|-|
|notes|one of: string or null|No|Why this artifact exists: the problem/hypothesis it addresses, what changed vs. the derived_from_ids parents, what validation/evidence supports it (cite eval/run_config/trace IDs inline), and known limits. First line = one-sentence summary. Record observations with conditions, never universal rules. Max ~2000 chars.|
|derived_from_ids|array of one of: string or null|No|IDs of same-type sibling artifacts this one was derived from. Ordered: first = primary parent (the artifact this replaces or is a new version of); further entries = additional sources merged in. Empty = not derived. IDs resolve among siblings in the same parent scope only.|
|origin|one of: string or null|No|Whose judgment created this artifact. 'human': a person authored it directly OR an agent created it fulfilling a direct human request. 'agent': an agent created it autonomously. None: unknown/legacy. Required when this provenance is created; consumers must tolerate unknown values.|

### ValidationIssue

|Field|Type|Required|Description|
|-|-|-|-|
|type|string|Yes||
|loc|array of string|Yes||
|msg|string|Yes||
|input|string|Yes||
|ctx|object|Yes||
