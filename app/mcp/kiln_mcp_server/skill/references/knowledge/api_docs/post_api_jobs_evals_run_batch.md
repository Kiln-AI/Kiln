# Run Eval Batch

**POST /api/jobs/evals/run_batch**

**Tags:** Jobs

Start a background job for each of several evals, all on one run config.
Returns at once, with one entry in `items` for each eval. Each job runs the
eval's `split` with its default judge, the same way as
`POST /api/jobs/evals/run`: it skips the dataset items that already have a
stored run for this judge and run config. If an identical job is still
pending, running or paused, the eval gets that job instead of a new one.

Each entry has a `job_id`, or says in `not_started` why the eval has no job. An
eval that can't be started doesn't stop the others. Pass the job ids to
`POST /api/jobs/wait` to wait for all of them. A wait on a `paused` job times
out until someone resumes it with `POST /api/jobs/{id}/resume`.

The status is 201 if a job was created, and 200 if none was. A 404 means that
the task, the run config or one of the evals does not exist. A 503 means that
a project file was not readable, for example while another job wrote it: send
the request again. No job is started in either case.

A caller that cannot read a split's results can still start jobs on that split.

## Request

### Request Body

**Content Type:** `application/json`

|Field|Type|Required|Description|
|-|-|-|-|
|project_id|string|Yes|Id of the project the evals belong to.|
|task_id|string|Yes|Id of the task the evals belong to.|
|run_config_id|string|Yes|Id of the task run config whose outputs are being evaluated.|
|eval_ids|array of string|Yes|Ids of the evals to run. To run the evals with a tag, list the task's evals and send the ids of the ones whose `tags` include it.|
|split|string|Yes|Which dataset split of each eval to run: train, val, or test. Required, so a caller never runs the test split by omission. An eval without this split isn't started. One of: train, val, test|
|concurrency|one of: integer or null|No|Max dataset items each job evaluates in parallel, from 1 to 100. Leave null to use the default (25).|

## Responses

### 201 Created

Successful Response

|Field|Type|Description|
|-|-|-|
|items|array of EvalBatchItem|One entry for each eval, sorted by the eval's name.|

### 200 OK

No new job was created

|Field|Type|Description|
|-|-|-|
|items|array of EvalBatchItem|One entry for each eval, sorted by the eval's name.|

### 422 Validation Error

Validation Error

|Field|Type|Description|
|-|-|-|
|detail|array of ValidationError||

## Schemas

### EvalBatchItem

What happened to one eval of a batch: its job, or why it has none.

|Field|Type|Required|Description|
|-|-|-|-|
|eval_id|string|Yes|Id of the eval.|
|eval_name|string|Yes|Name of the eval.|
|job_id|one of: string or null|Yes|Id of the eval's job: a new job, or an existing identical job. Null when the eval wasn't started.|
|job_status|one of: string or null|Yes|The job's status. An existing identical job can be 'paused'. Null when the eval wasn't started.|
|not_started|one of: string or null|Yes|Why the eval has no job. Null when it has one. `not_active`: the eval is future, deprecated or archived. `no_default_judge`: it has no judge, or several and no default. `no_split`: it doesn't have the requested split. `empty_split`: the split has no dataset items. `cannot_run`: the run config or the judge can't run the split's items, a file the eval needs can't be read, or the job couldn't be created. `nothing_to_run`: every item of the split already has a stored run for this judge and run config.|
|detail|one of: string or null|Yes|More about `not_started`: the eval's status for `not_active`, the problem for `cannot_run`. Null for the other reasons.|

### ValidationError

|Field|Type|Required|Description|
|-|-|-|-|
|loc|array of one of: string, integer|Yes||
|msg|string|Yes||
|type|string|Yes||
|input|any|No||
|ctx|object|No||
