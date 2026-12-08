# Documents library, extraction and Search Tools (RAG)

## Overview

The Documents & Search area holds a project's document library (uploaded files), the extractors that turn files into text, and RAG configs ("Search Tools") that chunk, embed and index that text so a task can search it via a tool. Data model: `Document`, `Extraction`, `ExtractorConfig`, `FileInfo` (`libs/core/kiln_ai/datamodel/extraction.py`); `ChunkerConfig`, `ChunkedDocument`, `Chunk` (`datamodel/chunk.py`); `EmbeddingConfig`, `ChunkEmbeddings` (`datamodel/embedding.py`); `VectorStoreConfig` (`datamodel/vector_store.py`); `RerankerConfig` (`datamodel/reranker.py`); `RagConfig` (`datamodel/rag.py`). On disk everything sits under the project folder: `documents/<id> - <name>/document.kiln` (plus the original file as an attachment), with `extractions/…/extraction.kiln` (and the output text file) under each document, `chunked_documents/…` under each extraction, and `chunk_embeddings/…` under each chunked document. The configs live in `extractor_configs/`, `chunker_configs/`, `embedding_configs/`, `vector_store_configs/`, `reranker_configs/` and `rag_configs/` (relationship names from `datamodel/project.py`). The LanceDB search index is stored outside the project, at `~/.kiln_ai/rag_indexes/lancedb/<rag_config_id>` (`adapters/vector_store/lancedb_adapter.py:321`). The runners are in `libs/core/kiln_ai/adapters/{extractors,chunkers,embedding,vector_store,rerankers,rag}` and the API is `libs/server/kiln_server/document_api.py`.

## UI surface

| Page route | Purpose |
|-|-|
| `/docs/[project_id]` | Docs & Search home. Two cards: "Manage Documents" goes to the library and "Manage Search Tools" goes to the RAG configs page. No API calls. |
| `/docs/library/[project_id]` | Document library. Table that sorts, filters by tag and pages on the client. Select mode for bulk add tags, remove tags and delete. "Add Documents" opens the upload dialog (`upload_file_dialog.svelte`). |
| `/docs/library/[project_id]/[document_id]` | Document detail: properties, the Tags editor, a table of extractions (view output, download, delete), Edit (name and description), Download the original, Open the folder, Delete. |
| `/docs/extractors/[project_id]` | Extractor list with each extractor's progress status and a Run, Retry or View Progress control. This page is not linked from the docs home. You reach it from a document's extraction link or from "View Extractor" on a RAG config, through the "Extractors" breadcrumb. |
| `/docs/extractors/[project_id]/create_extractor` | Create an extractor (`create_extractor_form.svelte`). |
| `/docs/extractors/[project_id]/[extractor_id]/extractor` | Extractor detail: prompts and parameters, Archive or Unarchive. It has no Run button and no Edit. |
| `/docs/rag_configs/[project_id]` | Search Tools list. Active configs come first, then archived ones, each with a progress badge and a run control that opens `run_rag_dialog.svelte`. Buttons: "Evaluate Search Tools" (a link) and "Add Search Tool". |
| `/docs/rag_configs/[project_id]/add_search_tool` | Template picker: 5 suggested templates plus "Create Custom". It checks API keys first. |
| `/docs/rag_configs/[project_id]/create_rag_config[?template_id=…]` | Create a search tool: from a template (a summary view plus "Customize"), or fully custom with five sub-config selectors that can each create a new sub-config in a dialog. |
| `/docs/rag_configs/[project_id]/[rag_config_id]/rag_config` | RAG config detail: the "Test Search Tool" box, properties of every sub-config, Edit (reference name and description), Clone, Archive or Unarchive. |
| `/docs/rag_configs/[project_id]/[rag_config_id]/rag_config/clone` | The create form pre-filled from an existing config, with the name "Copy of …". |

## Actions

### List documents in the library
- **UI:** `/docs/library/[project_id]`. The table loads on page load. Clicking a column header sorts it on the client (`sort`/`order` URL params). The pager has 1000 per page (`page`). Clicking a row opens the detail page. Clicking a row in select mode toggles it, and Shift-click selects a range.
- **API:** `GET /api/projects/{project_id}/documents` (`kiln_server.document_api`). MCP: chat ✓ (also tuner_build and tuner_plan). Assistant: allow.
- **Inputs:** optional query `tags`, a comma-separated string. The API returns documents that have **any** of the tags (OR).
- **Effects:** read-only. It returns `Document[]` with `id`, `name`, `name_override`, `friendly_name` (computed), `description`, `kind` (document/image/video/audio), `tags`, `original_file{filename,size,mime_type,attachment}`, `created_at` and `created_by`.
- **Agent notes:** the UI calls the endpoint without `tags`. Sorting, filtering and paging all run in the browser. The list has no extraction status; use the extraction endpoints for that.
- **Skill coverage:** `references/knowledge/rag.md` ("Checking RAG State"), `references/knowledge/api_docs/get_api_projects_project_id_documents.md`.

### Filter documents by tag
- **UI:** library page, the filter icon. `FilterTagsDialog` adds or removes filter tags (`tags` URL params, repeatable) and offers the tags that remain on the filtered set, with counts.
- **API:** none. The UI filters the list it already loaded (`library/[project_id]/+page.svelte:161-168`).
- **Inputs:** a set of tags.
- **Effects:** view only.
- **Agent notes:** the UI filter is an **AND** (`filter_tags.every(tag => document.tags.includes(tag))`). `GET /documents?tags=a,b` is an **OR**. To get the UI's result, fetch everything or fetch with one tag, then intersect on the client.
- **Skill coverage:** `references/docs/documents-and-search-rag.md` (Tagging Documents) describes tags but not how the filter combines them.

### Upload documents (Add Documents)
- **UI:** library page, "Add Documents" (or "Add Documents" in the empty state). In the dialog: a drop zone or file picker, a per-file trash icon to remove a file before upload, an optional Tags picker, then "Add" or "Add N Files".
- **API:** `POST /api/projects/{project_id}/documents/bulk` (`kiln_server.document_api`), multipart/form-data. MCP: chat ✓ by roles, **but it cannot be used over `call_kiln_api`**, which only sends JSON bodies (`Content-Type: application/json` is set in `libs/core/kiln_ai/tools/built_in_tools/kiln_api_call_tool.py:232`, and `prepare_api_request` serializes JSON). Assistant: allow.
  - Then, as side effects: `GET /api/projects/{project_id}/documents/tag_counts` (it refreshes the tag cache), then `GET /api/projects/{project_id}/rag_configs`, then `GET /api/projects/{project_id}/rag_configs/{rag_config_id}/run` (SSE) for every RAG config that is not archived. See "Re-index all search tools after a document change".
- **Inputs:** form fields `files` (repeated `UploadFile`, required, at least 1); `names` (repeated str, optional; if given, there must be exactly one per file, and the UI always sends `file.name`); `tags` (repeated str, optional, applied to every file; no spaces and no empty strings, which the `Document` validator enforces). Supported types: the UI allows the extensions `.pdf .txt .md .html .jpg .jpeg .png .mp4 .mov .mp3 .wav .ogg` (`upload_file_dialog.svelte:52`) and drops the rest, counting them as "skipped". The backend takes the MIME type from the **filename extension** (`kiln_ai/utils/mime_type.py`; the browser's content type is ignored) and accepts only `SUPPORTED_MIME_TYPES` (`extraction.py:58`): pdf, text/plain, text/markdown, text/html, text/md, png, jpeg, mp4, quicktime, wav, mpeg, ogg. There is no file size limit on either side: the server reads the whole file into memory. The UI drops files with the same name and size as one already selected. `max_files` is an optional cap that only the Data Guide uploader uses.
- **Effects:** for each file it creates a `Document` (`name` = `string_to_valid_name(name)`, truncated; `name_override` = the given name; `description` = ""; `kind` taken from the MIME type) and copies the file into the document folder as an attachment. The request is synchronous. A partial success returns 200 with `{created_documents, failed_files[]}`. If every file fails, it returns 422 with `{failed_files, error}`. The upload itself calls no model. The UI's automatic re-index that follows does call paid extraction and embedding models.
- **Preconditions:** a project.
- **Agent notes:** over MCP an agent **cannot upload a file from disk**. No route takes a local path or a URL, and the only upload route is multipart. Today's options are: have the user upload in the UI; send multipart to the REST API directly (for example with curl to `http://localhost:8757`) if the agent has network access to the server; or (not supported) write a `Document` folder by hand. After uploading by any means, an agent must start indexing itself (`GET …/rag_configs/{rag_config_id}/run` for each RAG config that should include the files) to match the UI.
- **Skill coverage:** `references/docs/documents-and-search-rag.md` ("Adding Documents", "Supported File Types"); `references/knowledge/rag.md` notes that `call_kiln_api` cannot send files; `references/knowledge/api_docs/post_api_projects_project_id_documents_bulk.md`.

### Bulk add tags to documents
- **UI:** library page, Select, check the rows, the tag icon, "Add Tags". A dialog with a `TagPicker`, then the "Add Tags" button.
- **API:** `POST /api/projects/{project_id}/documents/edit_tags` (`kiln_server.document_api`). MCP: chat ✓. Assistant: allow. Then `GET …/rag_configs` and `GET …/rag_configs/{rag_config_id}/run` for each RAG config that is not archived (the automatic re-index).
- **Inputs:** a JSON object `{document_ids: string[] (required), add_tags?: string[], remove_tags?: string[]}`. The UI sends `remove_tags: []` when adding. Tags must not contain spaces or be empty; the `Document` validator rejects them on save.
- **Effects:** rewrites `document.kiln` for each document that changed (in batches of 500). If any id is missing it returns **500** `{failed_documents, error:"Documents not found"}`, after the documents it did find have already been updated.
- **Agent notes:** a tag change can change which documents a tag-scoped RAG config covers. The UI then re-runs every RAG config; an agent must do the same, or the index keeps the old set. Untagged documents are removed from the index on the next run (`delete_nodes_not_in_set`).
- **Skill coverage:** `references/docs/documents-and-search-rag.md` (Tagging Documents, "Many documents"); `references/knowledge/api_docs/post_api_projects_project_id_documents_edit_tags.md`.

### Bulk remove tags from documents
- **UI:** library page, Select, the tag icon, "Remove Tags". The dialog lists the tags on the selected documents with counts; click a tag to queue it, then "Remove Tags".
- **API:** `POST /api/projects/{project_id}/documents/edit_tags` with `add_tags: []` and `remove_tags: [...]`. MCP: chat ✓. Assistant: allow. Then the automatic re-index (as above).
- **Inputs:** as above. The UI computes the removable tags from the selection on the client.
- **Effects:** as above.
- **Agent notes:** the same re-index requirement.
- **Skill coverage:** the same as bulk add.

### Bulk delete documents
- **UI:** library page, Select, the trash icon. A confirm dialog ("This cannot be undone."), then Delete.
- **API:** `POST /api/projects/{project_id}/documents/delete` (`kiln_server.document_api`). MCP: chat ✓. Assistant: deny.
- **Inputs:** the body is a **bare JSON array** of document ids: `["id1","id2"]`.
- **Effects:** permanently deletes each document folder, with its extractions, chunks and embeddings. It works through the ids in order and stops with 404 at the first id it cannot find, so a partial delete is possible. It cannot be undone and there is no archive for documents. **The UI does not re-index after a bulk delete**, unlike the single delete. The deleted documents' chunks stay in the LanceDB index until the next RAG run removes them.
- **Agent notes:** after deleting, run each affected RAG config so the index drops the documents.
- **Skill coverage:** `references/knowledge/api_docs/post_api_projects_project_id_documents_delete.md` only.

### List document tags and tag counts
- **UI:** used by `TagPicker`/`tag_dropdown` (upload dialog, Add Tags dialog, document detail), which reads the counts, and by the tag selector in the RAG create form, which reads the list.
- **API:** `GET /api/projects/{project_id}/documents/tag_counts` gives `{tag: count}`. `GET /api/projects/{project_id}/documents/tags` gives a sorted `string[]`. Both are in `kiln_server.document_api`. MCP: chat ✓ for both. Assistant: allow for both.
- **Effects:** read-only.
- **Skill coverage:** `references/knowledge/api_docs/get_api_projects_project_id_documents_tag_counts.md` and `…_documents_tags.md`.

### View a document
- **UI:** `/docs/library/[project_id]/[document_id]`, the Properties panel (ID, Name, Size, Kind, MIME, Created, Description).
- **API:** `GET /api/projects/{project_id}/documents/{document_id}`. MCP: chat ✓. Assistant: allow.
- **Skill coverage:** `references/knowledge/api_docs/get_api_projects_project_id_documents_document_id.md`.

### View a document's extractions
- **UI:** document detail, the "Document Extractions" table (ID, Source = "Model Output"/"Unprocessed (Original)", the Extractor link, an output preview). Clicking the output opens the "Extraction Output" dialog.
- **API:** `GET /api/projects/{project_id}/documents/{document_id}/extractions`. MCP: chat ✓. Assistant: allow. To fetch one: `GET /api/projects/{project_id}/documents/{document_id}/extractions/{extraction_id}` (no UI). MCP: chat ✓. Assistant: allow.
- **Effects:** read-only. It returns `ExtractionSummary{id, created_at, created_by, source: processed|passthrough, output_content, output_content_truncated, extractor{id,name,description,output_format,passthrough_mimetypes,extractor_type}}`. `output_content` is cut at 100,000 characters. Extractions whose extractor config no longer exists are left out of the list.
- **Agent notes:** to read the full text of a long extraction, use the download route (below) with `save_to_tmpfile`.
- **Skill coverage:** `references/knowledge/api_docs/get_api_projects_project_id_documents_document_id_extractions.md` (and `…_extraction_id.md`); `references/docs/documents-and-search-rag.md` ("Inspect Extractions").

### Download extraction output
- **UI:** the Extraction Output dialog, "Download" (opens a new tab).
- **API:** `GET /api/projects/{project_id}/documents/{document_id}/download_extraction/{extraction_id}`. MCP: chat ✓. Assistant: deny.
- **Effects:** returns the full output file through `FileResponse`.
- **Agent notes:** over MCP, use `save_to_tmpfile: true` to get the full text without the body limit.
- **Skill coverage:** `references/knowledge/api_docs/get_api_projects_project_id_documents_document_id_download_extraction_extraction_id.md`.

### Download the original file
- **UI:** document detail, the download icon (a plain `href` link).
- **API:** `GET /api/projects/{project_id}/documents/{document_id}/download`. MCP: ✗ (not exposed; roles empty). Assistant: deny.
- **Effects:** returns the original file bytes.
- **Agent notes:** this is not reachable over MCP. A local agent can read the attachment next to `document.kiln` in the document folder (the path comes from `original_file.attachment`).
- **Skill coverage:** none.

### Open the document's folder
- **UI:** document detail, the folder icon.
- **API:** `POST /api/projects/{project_id}/documents/{document_id}/open_enclosing_folder`. MCP: ✗ (not exposed). Assistant: deny.
- **Effects:** opens the OS file browser on the machine that runs Kiln and returns `{path}`.
- **Skill coverage:** none.

### Edit a document's name and description
- **UI:** document detail, "Edit". `EditDialog` with Name (optional) and Description (optional), then Save.
- **API:** `PATCH /api/projects/{project_id}/documents/{document_id}`. MCP: chat ✓. Assistant: approval("Allow agent to edit document? Ensure you backup your project before allowing agentic edits.").
- **Inputs:** `{name_override?: str, description?: str, tags?: str[]}`, with at least one field. The UI always sends both `name_override` and `description` (empty strings are allowed). `name_override: ""` **resets the name to the original filename**. `description: ""` clears it. `name_override` is free text and is not checked as a filename. The stored `name` never changes.
- **Effects:** rewrites `document.kiln`. Synchronous.
- **Skill coverage:** `references/knowledge/api_docs/patch_api_projects_project_id_documents_document_id.md`.

### Edit one document's tags
- **UI:** document detail, the "Tags" `TagPicker` in the sidebar. Each add or remove saves at once.
- **API:** `PATCH /api/projects/{project_id}/documents/{document_id}` with `{tags: [...]}`, the full replacement list. MCP: chat ✓. Assistant: approval (as above).
- **Inputs:** tags with no spaces and no empty strings (enforced by `PatchDocumentRequest.validate_tags`).
- **Effects:** rewrites `document.kiln`. **The UI does not re-index after this edit** (only the bulk tag edit does).
- **Agent notes:** to edit tags on several documents, prefer `POST …/documents/edit_tags`, which adds or removes tags without replacing the list. Re-run the affected RAG configs afterwards.
- **Skill coverage:** `references/docs/documents-and-search-rag.md` (Tagging, "Single document").

### Delete one document
- **UI:** document detail, the trash icon (shortcut Backspace/Delete), then `DeleteDialog`.
- **API:** `DELETE /api/projects/{project_id}/documents/{document_id}`. MCP: chat ✓. Assistant: deny. Then the automatic re-index of every RAG config that is not archived, and a redirect to the library.
- **Effects:** permanently deletes the document folder and everything under it. It cannot be undone.
- **Agent notes:** re-index the RAG configs afterwards to drop the document's chunks from the index.
- **Skill coverage:** `references/knowledge/api_docs/delete_api_projects_project_id_documents_document_id.md`.

### Delete an extraction
- **UI:** document detail, the extraction row's action menu, "Delete Extraction", then `DeleteDialog`.
- **API:** `DELETE /api/projects/{project_id}/documents/{document_id}/extractions/{extraction_id}`. MCP: chat ✓. Assistant: deny.
- **Effects:** deletes the extraction folder, with its chunks and embeddings, then clears the extractor's temporary file cache for that file so the next run extracts it again from scratch. It cannot be undone. No re-index is triggered.
- **Skill coverage:** `references/knowledge/api_docs/delete_api_projects_project_id_documents_document_id_extractions_extraction_id.md`.

### Re-extract a document
- **UI:** no dedicated control. The only UI path is: Delete Extraction (above), then run the extractor from the extractor list (Run/Retry) or run a RAG config that uses it. Both runners skip documents that already have an extraction for that extractor config (`ExtractorRunner.collect_jobs`, `extractors/extractor_runner.py:42-53`).
- **API:** `DELETE …/extractions/{extraction_id}`, then **either** `POST /api/projects/{project_id}/documents/{document_id}/extract` (no UI; SSE; MCP: chat ✓; Assistant: approval("Run document extraction? This processes the document and may take time.")) **or** `GET …/extractor_configs/{id}/run_extractor_config?document_ids=<id>`.
- **Inputs:** `POST …/extract` takes as its body a bare JSON array of extractor config ids, or no body / `null` for "every extractor config that is not archived". It does **not** check `is_archived` on ids you pass explicitly.
- **Effects:** calls the paid extraction model (unless the MIME type is in `passthrough_mimetypes`). Progress comes as SSE `data: {"progress","total","errors"}` and then `data: complete`.
- **Agent notes:** `POST …/extract` without deleting the old extraction first does nothing for configs that already extracted the document.
- **Skill coverage:** none for the flow; endpoint doc `post_api_projects_project_id_documents_document_id_extract.md`.

### List extractors with their status
- **UI:** `/docs/extractors/[project_id]`. A table (Name, Model, Output Format, Created, Status badge: Archived, Errors, Running, Complete, Incomplete (%), Not Started). Clicking a row opens the detail page.
- **API:** `GET /api/projects/{project_id}/extractor_configs`, then for each config `GET /api/projects/{project_id}/extractor_configs/{extractor_config_id}/progress`. MCP: chat ✓ for both. Assistant: allow for both.
- **Effects:** read-only. Progress returns `{document_count_total, document_count_successful, extractor_config}` and counts **all** project documents, whatever their tags.
- **Agent notes:** the status is computed in the browser (`lib/stores/extractor_progress_store.ts`): complete when successful = total, not_started when successful = 0, otherwise incomplete. Running and errors exist only in the browser while an SSE stream is open.
- **Skill coverage:** endpoint docs only (`get_api_projects_project_id_extractor_configs.md`, `…_progress.md`).

### Create an extractor config
- **UI:** `/docs/extractors/[project_id]/create_extractor` ("Add Extractor"), or the "New Extractor Configuration" option in the RAG create form (`create_extractor_dialog.svelte` reuses the same form). Fields: Extraction Model (`AvailableModelsDropdown` filtered to `supports_doc_extraction`), Output Format (Markdown (default) or Plain Text). Under "Advanced Options": Document, Image, Video and Audio prompts (pre-filled), Name, Description.
- **API:** `POST /api/projects/{project_id}/create_extractor_config`. MCP: chat ✓. Assistant: allow. To pick a model: `GET /api/available_models` (MCP chat ✓, allow), then filter to `supports_doc_extraction`.
- **Inputs:** `model_provider_name` (ModelProviderName, required), `model_name` (required; it must exist in the built-in list for that provider and have `supports_doc_extraction`, else 404/422), `output_format` (`text/markdown`|`text/plain`, required), `properties` (required: `{extractor_type:"litellm", prompt_document, prompt_image, prompt_video, prompt_audio}`, **all four non-empty**), `passthrough_mimetypes` (OutputFormat[], default `[]`), `name` (FilenameString; when absent a memorable name is generated; no `/ \ ? % * : | " < > . , ; =`), `description`, `provenance`. **The UI injects:** the four default prompts from `create_extractor/default_extractor_prompts.ts`, built from the chosen output format (`Transcribe the document into ${output_format}.` …), and `passthrough_mimetypes: ["text/plain","text/markdown"]`. The UI shows "Leave blank to use the default" for the prompts, but blank prompts are sent as `""` and the backend rejects them.
- **Effects:** writes `extractor_configs/<id - name>/extractor_config.kiln`. Synchronous. No model call.
- **Agent notes:** copy the default prompt text and the passthrough list, or `.txt`/`.md` files will be sent to the model instead of passed through. The extractor's provider must be connected for runs to work, but create does not check this.
- **Skill coverage:** `references/knowledge/rag.md` (step 2, briefly); `references/docs/documents-and-search-rag.md` (custom prompts); `post_api_projects_project_id_create_extractor_config.md`. The default prompts are not in any skill.

### Run an extractor over the library
- **UI:** extractor list, the row control. "Run" (when not started) opens the "Extract All Documents?" dialog, then "Extract All". "Retry" (when incomplete) runs at once. "Running" / "View Progress" opens a progress dialog, which has "Re-run" when the run is incomplete or ended with errors. The control is disabled when the extractor is archived or complete.
- **API:** `GET /api/projects/{project_id}/extractor_configs/{extractor_config_id}/run_extractor_config` (SSE, opened by the browser's `EventSource`). MCP: chat ✓. Assistant: approval("Run document extractor? This processes all documents and may take significant time.").
- **Inputs:** optional query `tags` (comma-separated, OR) and `document_ids` (comma-separated, ANDed with `tags`). The extractor list UI sends neither. The Data Guide `ExtractorPicker` sends them.
- **Effects:** extracts every matching document that has no extraction for this config yet, and writes `Extraction` children. It calls the paid extraction model. Stream: `data: {"progress":n,"total":n,"errors":n}` … `data: complete`. Archived config: 422. Closing the client connection cancels the run (`CancellableStreamingResponse`). Work saved so far is kept, so re-running resumes it.
- **Agent notes:** over MCP, `call_kiln_api` drains the stream and returns only `{event_count, message}`. Afterwards check `GET …/progress` to see whether it completed. The read timeout is 900 s idle per event.
- **Skill coverage:** endpoint doc `get_api_projects_project_id_extractor_configs_extractor_config_id_run_extractor_config.md` only.

### View an extractor
- **UI:** `/docs/extractors/[project_id]/[extractor_id]/extractor`: the four prompts, ID, Name, Type, Provider, Model, Output Format, Created, Description.
- **API:** `GET /api/projects/{project_id}/extractor_configs/{extractor_config_id}`. MCP: chat ✓. Assistant: allow.
- **Skill coverage:** `get_api_projects_project_id_extractor_configs_extractor_config_id.md`.

### Archive or unarchive an extractor
- **UI:** extractor detail, "Archive" / "Unarchive".
- **API:** `PATCH /api/projects/{project_id}/extractor_configs/{extractor_config_id}`. MCP: chat ✓. Assistant: approval("Allow agent to edit extractor config? Ensure you backup your project before allowing agentic edits.").
- **Inputs:** `{is_archived: bool}`. The same route also accepts `name` (FilenameString) and `description`, which have no UI. At least one field is required.
- **Effects:** rewrites the config. Reversible. An archived extractor is hidden from the RAG create form's extractor options and is refused by `run_extractor_config` (422). It is still used by `POST …/extract` when its id is passed explicitly, and by RAG configs that already reference it (the RAG run does not check it).
- **Skill coverage:** `patch_api_projects_project_id_extractor_configs_extractor_config_id.md` only.

### List search tools (RAG configs) with their progress
- **UI:** `/docs/rag_configs/[project_id]`. Each row shows Details (name, description, extractor/chunker/embedding/vector store/reranker summary), Tool Name, and Processing Status (badge and %, plus the run control).
- **API:** `GET /api/projects/{project_id}/rag_configs` (MCP: chat ✓, tuner_build, tuner_plan; allow) and `POST /api/projects/{project_id}/rag_configs/progress` with body `{}` (MCP: chat ✓; allow). The UI also loads `/api/available_models`, `/api/available_embedding_models` and `/api/available_reranker_models` for display names.
- **Inputs:** progress body `{rag_config_ids?: string[]}`. Absent or empty means all; unknown ids are skipped.
- **Effects:** read-only. The list returns `RagConfigWithSubConfigs` (sub-configs inlined). Progress returns `{rag_config_id: RagProgress}` with the `total_document_*` and `total_chunk_*` counts and error counts.
- **Agent notes:** if any RAG config points to a sub-config that is missing, the **whole** list fails (`dangling_reference_error`). The status labels (not_started, incomplete, complete, completed_with_errors) come from `calculateStatus` in `lib/stores/rag_progress_store.ts`. The overall % uses the weights 0.75 extraction, 0.1 chunking, 0.1 embedding, 0.05 indexing.
- **Skill coverage:** `references/knowledge/rag.md`, `references/levers/rag.md`, `get_api_projects_project_id_rag_configs.md`, `post_api_projects_project_id_rag_configs_progress.md`.

### Run (index) a search tool
- **UI:** RAG list row, "Run" / "View Progress" / "View Errors" / "View Status", opens the "Processing Status" dialog (Extraction, Chunking, Embedding and Indexing bars, plus logs), then "Run RAG" / "Retry". The button is hidden when 100% is done.
- **API:** `GET /api/projects/{project_id}/rag_configs/{rag_config_id}/run` (SSE). MCP: chat ✓. Assistant: approval("Run RAG config indexing? This re-indexes documents and may take time.").
- **Inputs:** none.
- **Effects:** for documents that match `rag_config.tags` (or all documents), it runs extraction (concurrency 5, or 1 for Ollama), chunking, embedding and indexing into LanceDB, and removes index entries for documents no longer in the set. It skips work already done for the same extractor, chunker and embedding. It calls paid extraction and embedding models (and, for a semantic chunker, the embedding model during chunking). SSE payload: the full progress counts plus `logs[{message, level}]`, then `data: complete`. Per-step locks wait up to 1 h; a lock timeout produces an error log. An archived config returns 422. Disconnecting cancels the run.
- **Agent notes:** over MCP only `event_count` comes back. Afterwards call `POST …/rag_configs/progress` and compare the `completed` and `error` counts (the UI also treats "stream ended but counts are short" as completed_with_errors). The UI throttles runs to 2 at once per browser (`MAX_CONCURRENT_RAG_CONFIGS`).
- **Skill coverage:** `references/knowledge/rag.md` ("Running / re-indexing a RAG config"), `references/levers/rag.md`, `get_api_projects_project_id_rag_configs_rag_config_id_run.md`.

### Re-index all search tools after a document change (automatic)
- **UI:** an implicit side effect of Upload, Bulk Add/Remove Tags and single Delete Document (`ragProgressStore.run_all_rag_configs`). A global progress toast links to `/docs/rag_configs/{project_id}`.
- **API:** `GET /api/projects/{project_id}/rag_configs`, then `GET …/rag_configs/{rag_config_id}/run` for each config that is not archived, at most 2 at a time.
- **Effects:** paid extraction and embedding of the new documents for **every** active RAG config.
- **Agent notes:** the API does not do this by itself. An agent that changes documents must start the runs it wants. It is not triggered by bulk delete, single-document tag edits, or extraction deletes.
- **Skill coverage:** none.

### Choose a search tool template
- **UI:** `/docs/rag_configs/[project_id]/add_search_tool`, a carousel of 5 templates (`add_search_tool/rag_config_templates.ts`):
  - `best_quality`: extractor `gemini_api/gemini_3_1_pro_preview`.
  - `cost_optimized`: extractor `gemini_api/gemini_3_5_flash_lite`.
  - `vector_only`: Flash Lite extractor plus a vector store `lancedb_vector`.
  - `openai_based`: extractor `openai/gpt_5_4`, embedding `openai/openai_text_embedding_3_large`.
  - `local_qwen` ("All Local"): extractor `ollama/qwen_3_vl_8b`, embedding `ollama/qwen_3_embedding_0p6b`.
  - Defaults shared by the templates: fixed_window chunker 512/64; embedding `gemini_api/gemini_embedding_002`; vector store `lancedb_hybrid` with top_k 10; no reranker.
  - Selecting a template checks the keys: `GET /api/settings`. It needs `gemini_api_key` or `open_router_api_key` (or `open_ai_api_key` / `open_router_api_key`). If one is missing, the "Missing Required API Keys" dialog offers "Add API Key", which goes to `/settings/providers?required_providers=…`. Ollama templates always show the "Requires Ollama" dialog (`ollama pull qwen3-vl:8b`, `ollama pull qwen3-embedding:0.6b`), then "I've installed the required models". Afterwards the UI goes to `create_rag_config?template_id=<id>`. "Create Custom" goes to `create_rag_config` with no template.
- **API:** `GET /api/settings` (MCP: chat ✓; Assistant: deny). Nothing is created at this step.
- **Agent notes:** **no API lists the templates.** They exist only in the UI code. To check providers, an agent can use `GET /api/available_models` / `GET /api/available_embedding_models` instead of reading settings.
- **Skill coverage:** `references/docs/documents-and-search-rag.md` ("Suggested Search Configurations") is **out of date**: it says Gemini 2.5 Pro, 2.5 Flash and GPT-4o and does not list "All Local".

### Create a search tool from a template
- **UI:** `create_rag_config?template_id=…`. Part 1: Search Tool Name (required), Search Tool Description (required, at most 128), and Tags (`tag_selector.svelte`, optional). Part 2: a read-only summary of the template, then "Create Search Tool".
- **API (in order, `build_rag_config_sub_configs` + `save_template` in `rag_config_templates.ts` / `edit_rag_config_form.svelte:553`):**
  1. `GET /api/settings` (to choose the provider).
  2. Reuse a sub-config whose **name matches exactly** (and, for the extractor and embedding, whose provider matches); otherwise create it:
     - `POST …/create_extractor_config`: the template `config_name` (for example "Gemini 3p5 Flash Lite w Default Prompts"), markdown output, the default prompts, passthrough `["text/plain","text/markdown"]`.
     - `POST …/create_chunker_config`: "Size 512 - Overlap 64", fixed_window 512/64.
     - `POST …/create_embedding_config`: the template name (for example "Gemini Embedding 002 (3072 dimensions)"), `properties: {}`.
     - `POST …/create_vector_store_config`: the template name (for example "Hybrid Search - Vector and Full-Text"), `{similarity_top_k: 10}`.
  3. `POST /api/projects/{project_id}/rag_configs/create_rag_config` with `name: template.rag_config_name`, `tool_name`, `tool_description`, the four ids, no reranker, `tags` (or `null` when empty), and `provenance: {origin:"human"}`.
  - Routes: all `kiln_server.document_api`. MCP: chat ✓ for every create. Assistant: allow.
- **Inputs:** provider fallback (`providerOrOpenRouter`): when `gemini_api_key` (or `open_ai_api_key`) is not set, the extractor and embedding use `openrouter` with the **same model id**. Ollama is never substituted. Tool name rules (both the UI and `kiln_ai/utils/validation.py:56`): `^[a-z0-9_]+$`, starts with a letter, no leading, trailing or double `_`, at most 64 characters, not `skill`. The description must not be empty and is at most 128 characters (`datamodel/rag.py`). `tags` must be `null` or a non-empty list of non-empty tags with no spaces.
- **Effects:** creates up to 4 sub-config files and the `rag_config.kiln`. Nothing is indexed and **no run starts after create.** Status stays Not Started until the user clicks Run (or a later document change triggers the automatic re-index).
- **Preconditions:** the template's provider is connected (Gemini, OpenAI, OpenRouter, or Ollama with the models pulled).
- **Agent notes:** an agent must reproduce the template constants, the name-matching reuse and the provider fallback itself. Then call `…/run`.
- **Skill coverage:** `references/knowledge/rag.md` ("Setting up RAG through the API", generic) and `references/levers/rag.md`. The template values are not covered.

### Customize a template
- **UI:** the template summary, the "Customize" button (`template_property_overview.svelte`).
- **API:** the same as step 1-2 of the template flow (it creates or reuses the 4 sub-configs **at once**), then it reloads every `GET …/{extractor,chunker,embedding,vector_store,reranker}_configs`. The form switches to custom mode with those ids pre-selected. Submitting then follows the custom create (below).
- **Effects:** sub-configs are saved even if the user never submits.
- **Skill coverage:** none.

### Create a custom search tool (RAG config)
- **UI:** `create_rag_config` (Create Custom), or Clone. Part 1 as above. Part 2: selectors for Extractor (archived ones hidden), Chunker, Embedding Model, Search Index and Reranker (optional, "None"). Each selector has a "New … Configuration" option that opens a create dialog. Under "Advanced Options": Reference Name and Reference Description.
- **API:** `GET …/extractor_configs`, `GET …/chunker_configs`, `GET …/embedding_configs`, `GET …/vector_store_configs`, `GET …/reranker_configs` (all MCP chat ✓, allow), then `POST /api/projects/{project_id}/rag_configs/create_rag_config`. MCP: chat ✓. Assistant: allow.
- **Inputs:** `tool_name` (required, rules above), `tool_description` (required, at most 128), `extractor_config_id`, `chunker_config_id`, `embedding_config_id`, `vector_store_config_id` (all required and must exist, else 404), `reranker_config_id` (optional), `tags` (`null` = all documents; else a non-empty list), `name` (FilenameString, optional, a generated memorable name by default), `description`, `provenance`. **The UI injects** `provenance: {origin:"human"}`, or `{origin:"human", derived_from_ids:[source_id]}` when cloning, and sends `tags: null` when none are chosen. The backend does **not** check that the tool name is unique across RAG configs, does not check that the extractor is not archived, and does not check that a semantic chunker's embedding matches the RAG embedding.
- **Effects:** writes `rag_configs/<id - name>/rag_config.kiln`. It immediately appears as a search tool (`kiln_tool::rag::<id>`) in `GET /api/projects/{project_id}/available_tools` and `GET /api/projects/{project_id}/search_tools`. The UI clears its tools cache. No index is built until `…/run`.
- **Agent notes:** the sub-config choices **cannot be changed later**. Changing them means a new RAG config (by clone or create). Run it after creating.
- **Skill coverage:** `references/knowledge/rag.md`, `references/levers/rag.md`, `references/docs/documents-and-search-rag.md` ("Custom Search Configurations"), `post_api_projects_project_id_rag_configs_create_rag_config.md`.

### Create a chunker config
- **UI:** the RAG create form, Chunker, "New Chunker Configuration" (`create_chunker_form.svelte`). Chunker Type: Fixed Window (default) or Semantic. Fixed: Chunk Size (default 512, integer ≥ 1) and Chunk Overlap (default 64, integer ≥ 0). Semantic: Embedding Model (pick an existing one or create a new one inline), Buffer Size (default 3, ≥ 1) and Breakpoint Percentile (default 95, 0–100). Under Advanced: Name and Description.
- **API:** `POST /api/projects/{project_id}/create_chunker_config`. MCP: chat ✓. Assistant: allow. Semantic loads `GET …/embedding_configs`.
- **Inputs:** `chunker_type` (`fixed_window`|`semantic`) and `properties` discriminated by `properties.chunker_type` (it must repeat the type). Fixed: `{chunker_type, chunk_size:int, chunk_overlap:int}`, with overlap < size (`datamodel/chunk.py:64`). Semantic: `{chunker_type, embedding_config_id (must exist, else 404), buffer_size ≥ 1, breakpoint_percentile_threshold 0–100}`. The backend forces `include_metadata=false` and `include_prev_next_rel=false`. Also `name`, `description`, `provenance`.
- **Effects:** writes `chunker_configs/…`. No model call at create time. A semantic chunker calls the embedding model when it runs.
- **Skill coverage:** `references/levers/rag.md` (types and fields), `post_api_projects_project_id_create_chunker_config.md`.

### Create an embedding config
- **UI:** the RAG create form, Embedding Model, "New Embedding Configuration" (also reachable from the semantic chunker form). Embedding Model is a fancy-select grouped by provider, with deprecated models hidden and "Recommended" badges. "Custom Embedding Dimensions" appears only when the model `supports_custom_dimensions` (integer 1..n_dimensions). Also Name and Description.
- **API:** `GET /api/available_embedding_models` (MCP chat ✓, allow; only connected providers), then `POST /api/projects/{project_id}/create_embedding_config` (MCP chat ✓, allow).
- **Inputs:** `model_provider_name`, `model_name` (it must exist in the built-in embedding list for that provider, else 404), `properties` (`{}` or `{dimensions:int}`; dimensions must not exceed the model's `n_dimensions`, else 422), `name`, `description`, `provenance`. The UI sends `dimensions` only when it is set and supported.
- **Effects:** writes `embedding_configs/…`.
- **Skill coverage:** `references/levers/rag.md`, `post_api_projects_project_id_create_embedding_config.md`, `get_api_available_embedding_models.md`.

### Create a vector store (search index) config
- **UI:** the RAG create form, Search Index, "New Search Index Configuration". Search Type (required): Full Text Search `lancedb_fts`, Vector Search `lancedb_vector` or Hybrid Search `lancedb_hybrid`. Top K (default **5** in this form; the templates use 10; ≥ 1). Also Name and Description.
- **API:** `POST /api/projects/{project_id}/create_vector_store_config`. MCP: chat ✓. Assistant: allow.
- **Inputs:** `store_type` (required), `properties: {similarity_top_k: int}` (a positive int, enforced by the datamodel), `name`, `description`, `provenance`. The backend fills in the hidden properties: `overfetch_factor=1`, `vector_column_name="vector"`, `text_key="text"`, `doc_id_key="doc_id"`, and `nprobes=20` (vector and hybrid).
- **Effects:** writes `vector_store_configs/…`.
- **Skill coverage:** `references/levers/rag.md`, `post_api_projects_project_id_create_vector_store_config.md`.

### Create a reranker config
- **UI:** the RAG create form, Reranker, "New Reranker Configuration" (`create_reranker_form.svelte`). Model (from `GET /api/available_reranker_models`), Top N (default 5, ≥ 1), Name, Description.
- **API:** `GET /api/available_reranker_models` (MCP chat ✓, allow), then `POST /api/projects/{project_id}/create_reranker_config` (MCP chat ✓, allow).
- **Inputs:** `top_n` (positive int, required), `model_provider_name`, `model_name` (must be in the built-in reranker list, else 404), `properties` (default `{type:"cohere_compatible"}`, the only type; the UI sends it explicitly), `name`, `description`, `provenance`.
- **Effects:** writes `reranker_configs/…`. The reranker model is called (paid) on every search.
- **Skill coverage:** `references/levers/rag.md`, `references/improving_agents/techniques/add-a-reranker.md`, `post_api_projects_project_id_create_reranker_config.md`.

### View a search tool's configuration
- **UI:** `/docs/rag_configs/[project_id]/[rag_config_id]/rag_config`, the sidebar: Properties (ID, Tool Name, Tool Description, Reference Name and Description, Created), Extractor ("View Extractor" link, supported file types), Chunker, Embedding Model, Vector Store (type, Top K), Reranker and Documents (tag scope).
- **API:** `GET /api/projects/{project_id}/rag_configs/{rag_config_id}` (MCP chat ✓, tuner_build, tuner_plan; allow). A semantic chunker also calls `GET /api/projects/{project_id}/embedding_configs/{embedding_config_id}` (MCP chat ✓; allow).
- **Agent notes:** the supported file types are worked out on the client from the extractor model's `multimodal_mime_types` in `GET /api/available_models`.
- **Skill coverage:** `get_api_projects_project_id_rag_configs_rag_config_id.md`.

### Test search on a search tool
- **UI:** RAG config detail, the "Test Search Tool" query box, then Search. Results show the document link, the chunk number, the score and the chunk text. Disabled when the config is archived.
- **API:** `POST /api/projects/{project_id}/rag_configs/{rag_config_id}/search`. MCP: chat ✓ (also tuner_build, tuner_plan). Assistant: allow. `eval_data: rag`.
- **Inputs:** `{query: str}`. The UI trims it. A blank query returns `{results: []}`.
- **Effects:** runs the same `RagTool.search` a task would: it embeds the query (paid, except for FTS-only), queries LanceDB with `similarity_top_k`, and reranks with the reranker if one is set (paid, keeps `top_n`). Returns `{results:[{document_id, chunk_idx, chunk_text, similarity|null}]}`. Archived: 422.
- **Agent notes:** **split protection on chat MCP**: the `chat` role withholds the items of the `val` and `test` splits. `require_safe_retrieval` refuses the search (403) when the index cannot be checked (for example, a corpus over 80 MB) or could contain an input of a withheld eval item of any task in the project. `require_retrieved_chunks` refuses results that hold such text (`kiln_server/access/eval_access.py:314-345`, `access/retrieval.py`). The `open` role has no restriction. An index that was never built makes the search fail with a 500.
- **Skill coverage:** `references/knowledge/rag.md` (step 5), `references/levers/rag.md`, `references/docs/documents-and-search-rag.md` ("Testing Your Search Tool"), `post_api_projects_project_id_rag_configs_rag_config_id_search.md`. Split refusal: none in the RAG docs.

### Edit a search tool's reference name and description
- **UI:** RAG config detail, "Edit" (hidden when archived). `EditDialog` with Reference Name (required) and Reference Description (optional). The subtitle says the tool name and description cannot be edited.
- **API:** `PATCH /api/projects/{project_id}/rag_configs/{rag_config_id}`. MCP: chat ✓. Assistant: approval("Allow agent to edit RAG config? Ensure you backup your project before allowing agentic edits.").
- **Inputs:** `{name?: FilenameString, description?: str, is_archived?: bool}`. No field is required: an empty body is a no-op save. `tool_name`, `tool_description`, tags and sub-configs **cannot be changed** through any route.
- **Effects:** rewrites `rag_config.kiln`. The UI clears its tools cache. The index is not affected.
- **Skill coverage:** `patch_api_projects_project_id_rag_configs_rag_config_id.md`.

### Archive or unarchive a search tool
- **UI:** RAG config detail, "Archive" / "Unarchive".
- **API:** `PATCH /api/projects/{project_id}/rag_configs/{rag_config_id}` with `{is_archived: bool}`. MCP: chat ✓. Assistant: approval (as above).
- **Effects:** reversible. When archived, the config leaves `available_tools` and `search_tools` (so it cannot be attached to new run configs), and run and search return 422. Its index files are not deleted. **No delete route exists for a RAG config.**
- **Skill coverage:** `references/levers/rag.md` mentions that the tuner archives configs it created. No how-to otherwise.

### Clone a search tool
- **UI:** RAG config detail, "Clone", then `/clone`. The full create form pre-filled with all ids, tags, tool name and description, and the name `Copy of <name>`. Submit with "Create Search Tool".
- **API:** `GET …/rag_configs/{rag_config_id}`, the five sub-config lists, then `POST …/rag_configs/create_rag_config` with `provenance: {origin:"human", derived_from_ids:[source_id]}`. MCP: chat ✓. Assistant: allow.
- **Agent notes:** there is no clone endpoint. Clone is a client-side copy, and the user can change any field before submitting. A clone whose extractor, chunker and embedding are unchanged reuses the existing chunks and embeddings, so only indexing is new.
- **Skill coverage:** `references/levers/rag.md` ("A part can be shared"). The UI clone itself is not covered.

### Get the search tool id to attach to a run config
- **UI:** not on the docs pages. Tasks attach a search tool from the Run page Tools dropdown (Run/run-config area). The Tools page `/tools/[project_id]` lists the search tools.
- **API:** `GET /api/projects/{project_id}/search_tools` (`app.desktop.studio_server.tool_api`; MCP chat ✓; allow) returns `{id: rag_config_id, tool_name, name, description}` for configs that are not archived. `GET /api/projects/{project_id}/available_tools` (MCP chat ✓, tuner roles; allow) returns the tool set "Search Tools (RAG)" with `id = "kiln_tool::rag::<rag_config_id>"` (`RAG_TOOL_ID_PREFIX`, `datamodel/tool_id.py:41`) and `function_name = tool_name`.
- **Agent notes:** to attach the tool, put `kiln_tool::rag::<rag_config_id>` in a new run config's `tools_config.tools`. The model calls the tool by `tool_name` with a single `query` argument.
- **Skill coverage:** `references/levers/rag.md`, `references/knowledge/rag.md` (step 5 / `tools_config`), `get_api_projects_project_id_search_tools.md`.

### Open "Evaluate Search Tools"
- **UI:** RAG list, "Evaluate Search Tools". This only navigates, to `/specs/{project_id}/{current_task_id}/spec_builder?type=reference_answer_accuracy`. It is disabled when no task is selected.
- **API:** none here (Evals/Specs area).
- **Skill coverage:** n/a (see the evals area).

## API routes with no UI

| Route | What it does | MCP |
|-|-|-|
| `POST /api/projects/{project_id}/documents/{document_id}/extract` | Extracts one document with the given extractor config ids (or every active one), SSE. It skips configs that already extracted the document. | chat ✓ (approval) |
| `GET /api/projects/{project_id}/documents/{document_id}/extractions/{extraction_id}` | Gets one extraction (output cut at 100k characters). | chat ✓ |
| `PATCH /api/projects/{project_id}/extractor_configs/{extractor_config_id}` with `name`/`description` | Renames an extractor or sets its description. The UI only uses `is_archived`. | chat ✓ (approval) |
| `GET /api/projects/{project_id}/extractor_configs/{extractor_config_id}/extractions` | Maps document id to its `ExtractionSummary[]` for one extractor. Used only by the QnA generator (`generate/…/qna/qna_ui_store.ts`), not by the docs pages. | chat ✓ |
| `POST /api/projects/{project_id}/extractor_configs/{extractor_config_id}/documents/{document_id}/ephemeral_split` | Fixed-window split of the latest extraction without saving anything (`chunk_size` null gives one chunk). Used only by the QnA generator. | chat ✓ (approval) |
| `GET /api/projects/{project_id}/check_library_state` | `{is_empty}`. Used only by the QnA "select documents" dialog. | chat ✓ |
| `GET /api/projects/{project_id}/documents?tags=` | The server-side tag filter (OR). The library filters on the client instead. | chat ✓ |
| `GET /api/projects/{project_id}/extractor_configs/{extractor_config_id}/run_extractor_config` with `?tags=` / `?document_ids=` | Scoped extraction runs. The docs pages never send these query params. Only the Data Guide `ExtractorPicker` (`lib/components/extractor_picker.svelte`) uses them. | chat ✓ (approval) |
| `POST /api/projects/{project_id}/rag_configs/{rag_config_id}/run_checked` | Indexes only a frozen, hash-checked set of extractions (`CheckedIndexInputs`). Internal to Harness Tuner (`app/harness-tuner/…/native_levers.py`). Not in the schema. | ✗ (roles empty; deny) |
| `GET /api/providers/embedding_models` | The full built-in embedding model list (id → name). | chat ✓ |
| `GET /api/providers/reranker_models` | The full built-in reranker model list (id → name). | chat ✓ |

## Gaps for agent parity

- [NOT-MCP] **File upload.** `POST …/documents/bulk` is multipart, while `call_kiln_api` only sends JSON (`kiln_api_call_tool.py:232`). No route takes a local file path or URL. An agent on the default `/mcp` connection cannot add documents, even though the route's roles include `chat`. A path-based or base64 JSON upload route would close this.
- [NOT-MCP] `GET …/documents/{document_id}/download` (the original file) and `POST …/open_enclosing_folder` have empty roles. An agent cannot fetch original bytes over MCP. Extraction text is reachable through `download_extraction`.
- [HUMAN-ONLY?] `open_enclosing_folder` opens a desktop file browser and is probably meant for humans only. The deletes (`POST …/documents/delete`, `DELETE …/documents/{id}`, `DELETE …/extractions/{id}`) and `download_extraction` are `deny` for the in-app Assistant but reachable on chat MCP.
- [UI-LOGIC] **Automatic re-index.** After an upload, a bulk tag add or remove, or a single document delete, the UI re-runs **every** RAG config that is not archived (`ragProgressStore.run_all_rag_configs`, 2 at a time). The API does nothing on its own, so an agent must start `…/rag_configs/{rag_config_id}/run` itself. The UI is also inconsistent here: bulk delete and single-document tag edits do **not** re-index, so the deleted or untagged chunks stay searchable until the next run.
- [UI-LOGIC] **Template orchestration.** All 5 templates, their sub-config names and values, the name-matching reuse of existing sub-configs, and the provider fallback to `openrouter` (decided from whether `gemini_api_key`/`open_ai_api_key` is set in `GET /api/settings`) exist only in `add_search_tool/rag_config_templates.ts`. No API lists or applies templates.
- [UI-LOGIC] **Extractor defaults.** The four default extraction prompts (`default_extractor_prompts.ts`, built from the output format) and `passthrough_mimetypes: ["text/plain","text/markdown"]` are injected on the client. The API requires all four prompts to be non-empty and defaults passthrough to `[]`. So an agent that omits the passthrough list sends `.txt`/`.md` files to the model.
- [UI-LOGIC] **Provenance.** `provenance {origin:"human"[, derived_from_ids:[source]]}` is stamped on the client for RAG creates and clones. An agent should set its own origin.
- [UI-LOGIC] **Tag filter semantics.** The library filter is AND on the client, but `GET /documents?tags=` is OR.
- [UI-LOGIC] **Progress over MCP.** SSE run routes return only `{event_count, message}` through `call_kiln_api`. The UI's status labels (`calculateStatus`, the "stream ended but counts are short" rule, the extractor complete/incomplete rule) are computed on the client. An agent must poll `POST …/rag_configs/progress` / `GET …/extractor_configs/{id}/progress` and apply the same rules. Disconnecting cancels the run (`CancellableStreamingResponse`).
- [UI-LOGIC] **Customize template** creates and saves the 4 sub-configs before the user submits. Archived extractors are hidden from the RAG form only on the client; the backend accepts them.
- [UI-LOGIC] **The "Re-extract" flow** is delete-then-run. Runners skip documents that already have an extraction. `POST …/documents/{id}/extract` exists but has no UI.
- [NO-API] (and no UI) There is no delete for RAG configs, and no get-by-id/patch/archive/delete for chunker, vector store or reranker configs (embedding has get-by-id only). A RAG config's `tool_name`, `tool_description`, `tags` and sub-config ids cannot be edited (by design, according to the Edit dialog text). The LanceDB index folder `~/.kiln_ai/rag_indexes/lancedb/<id>` is never removed through the API.
- [NO-API] **The template catalog** (see UI-LOGIC above) has no API.
- [NO-SKILL] Templates: `references/docs/documents-and-search-rag.md` names old models (Gemini 2.5 Pro/Flash, GPT-4o) and leaves out "All Local". No skill gives the template constants or the provider fallback.
- [NO-SKILL] `references/knowledge/rag.md` says extraction runs for `.docx`/Office files, but those types are not supported (`SUPPORTED_MIME_TYPES`). It says extraction is skipped for `.txt`/`.md`, which is only true when `passthrough_mimetypes` includes them (a default injected by the UI, not by the API).
- [NO-SKILL] No skill covers: the default extractor prompts and passthrough list; the delete-then-run re-extract flow; the automatic re-index requirement after document or tag changes; tag filter OR versus AND; archiving and unarchiving extractors or RAG configs; Clone; the `name_override: ""` reset; the chat-role split refusal (403) on `…/search`; the bare-array bodies of `documents/delete` and `documents/{id}/extract`.
- [NOT-MCP] `run_checked` is tuner-internal (roles empty). There is no way to run a scoped or partial RAG index over chat MCP. `…/run` always covers the whole tag scope.
