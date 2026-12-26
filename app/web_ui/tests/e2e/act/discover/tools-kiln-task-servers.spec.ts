import { test, expect } from "../../fixtures"

test.describe("Sub-agents and tool servers", () => {
  /* @act
  ## Goals
  The Sub-Agents page shows an empty state when there are none, including the
  title, subtitle, Add Sub-Agent button, and empty-state message.

  ## Fixtures
  - registeredUser
  - seededProjectWithTask

  ## Hints
  - Route is /sub_agents/{project_id}
  - Title is "Sub-Agents"
  - Subtitle is "Tasks that your other tasks can call to do part of the work."
  - Empty state shows "No Sub-Agents Yet" heading
  - "Add Sub-Agent" action button links to /sub_agents/{project_id}/add

  ## Assertions
  - Page heading "Sub-Agents" is visible.
  - "No Sub-Agents Yet" text is visible.
  - "Add Sub-Agent" opens the add page.
  */
  test("sub-agents list shows empty state", async ({
    page,
    registeredUser,
    seededProjectWithTask,
  }) => {
    void registeredUser
    const { project } = seededProjectWithTask

    await page.goto(`/sub_agents/${project.id}`)

    await expect(
      page.getByRole("heading", {
        name: "Sub-Agents",
        exact: true,
      }),
    ).toBeVisible()

    await expect(page.getByText("No Sub-Agents Yet")).toBeVisible()

    await page.getByRole("button", { name: "Add Sub-Agent" }).click()
    await expect(page).toHaveURL(`/sub_agents/${project.id}/add`)
  })

  /* @act
  ## Goals
  The Add Sub-Agent page loads and shows the form with the task selector and
  the submit button. The Name and When to Use It fields should appear only
  after a task is selected.

  ## Fixtures
  - registeredUser
  - seededProjectWithTask

  ## Hints
  - Route is /sub_agents/{project_id}/add
  - Page title is "Add Sub-Agent"
  - Subtitle is "Allow your tasks to call another task, as a sub-agent."
  - Form has a "Task" fancy select dropdown
  - After selecting a task, Name (#task_name) and When to Use It (#task_description) fields appear
  - Submit button label is "Add Sub-Agent"

  ## Assertions
  - Page heading "Add Sub-Agent" is visible.
  - "Add Sub-Agent" submit button is visible.
  - The Task label is visible.
  */
  test("add sub-agent page loads with form", async ({
    page,
    registeredUser,
    seededProjectWithTask,
  }) => {
    void registeredUser
    const { project } = seededProjectWithTask

    await page.goto(`/sub_agents/${project.id}/add`)

    await expect(
      page.getByRole("heading", {
        name: "Add Sub-Agent",
        exact: true,
      }),
    ).toBeVisible()

    await expect(page.getByText("Task", { exact: true })).toBeVisible()

    await expect(
      page.getByRole("button", { name: "Add Sub-Agent" }),
    ).toBeVisible()
  })

  /* @act
  ## Goals
  Submitting the Add Sub-Agent form without selecting a task shows a
  validation error message.

  ## Fixtures
  - registeredUser
  - seededProjectWithTask

  ## Hints
  - Route is /sub_agents/{project_id}/add
  - Click "Add Sub-Agent" without selecting a task
  - Error message "Please select a task." appears

  ## Assertions
  - After clicking Add Sub-Agent with no task selected, "Please select a task." error is visible.
  */
  test("add sub-agent validates required task", async ({
    page,
    registeredUser,
    seededProjectWithTask,
  }) => {
    void registeredUser
    const { project } = seededProjectWithTask

    await page.goto(`/sub_agents/${project.id}/add`)

    await expect(
      page.getByRole("button", { name: "Add Sub-Agent" }),
    ).toBeVisible()

    await page.getByRole("button", { name: "Add Sub-Agent" }).click()

    await expect(page.getByText("Please select a task.")).toBeVisible()
  })

  /* @act
  ## Goals
  The sub-agent detail page loads for an API-seeded sub-agent and shows
  tool properties (ID, Tool Name, Tool Description) and task properties.

  ## Fixtures
  - registeredUser
  - seededProjectWithTask
  - apiRequest (to seed a sub-agent via POST)

  ## Hints
  - First create a run config via POST /api/projects/{project_id}/tasks/{task_id}/run_configs
  - Then seed a sub-agent via POST /api/projects/{project_id}/kiln_task_tool
  - Route is /sub_agents/{project_id}/{tool_server_id}
  - Page title is "Kiln Task as Sub-Agent"
  - Subtitle shows "Name: {tool_name}"
  - Tool Properties section shows ID, Tool Name, Tool Description
  - Task Properties section shows task info
  - "Clone" and "Archive" action buttons are visible

  ## Assertions
  - Page heading "Kiln Task as Sub-Agent" is visible.
  - Tool name is visible in subtitle.
  - "Tool Properties" section heading is visible.
  - "Task Properties" section heading is visible.
  - "Clone" button is visible.
  - "Archive" button is visible.
  */
  test("sub-agent detail shows properties", async ({
    page,
    apiRequest,
    registeredUser,
    seededProjectWithTask,
  }) => {
    void registeredUser
    const { project, task } = seededProjectWithTask

    // Create a run config for the task
    const rcResp = await apiRequest.post(
      `/api/projects/${encodeURIComponent(project.id)}/tasks/${encodeURIComponent(task.id)}/run_configs`,
      {
        data: {
          name: "test-run-config",
          run_config_properties: {
            type: "kiln_agent",
            model_name: "gpt-4o",
            model_provider_name: "openai",
            prompt_id: "simple_prompt_builder",
            structured_output_mode: "default",
          },
        },
      },
    )
    expect(rcResp.ok()).toBeTruthy()
    const runConfig = (await rcResp.json()) as { id: string }

    // Create a sub-agent
    const toolResp = await apiRequest.post(
      `/api/projects/${encodeURIComponent(project.id)}/kiln_task_tool`,
      {
        data: {
          name: "test_tool",
          description: "A test tool description",
          task_id: task.id,
          run_config_id: runConfig.id,
          is_archived: false,
        },
      },
    )
    expect(toolResp.ok()).toBeTruthy()
    const tool = (await toolResp.json()) as { id: string }

    await page.goto(`/sub_agents/${project.id}/${tool.id}`)

    await expect(
      page.getByRole("heading", {
        name: "Kiln Task as Sub-Agent",
        exact: true,
      }),
    ).toBeVisible()

    await expect(page.getByText("Name: test_tool")).toBeVisible()

    await expect(page.getByText("Tool Properties")).toBeVisible()
    await expect(page.getByText("Task Properties")).toBeVisible()

    await expect(page.getByRole("button", { name: "Clone" })).toBeVisible()

    await expect(page.getByRole("button", { name: "Archive" })).toBeVisible()
  })

  /* @act
  ## Goals
  Archiving a sub-agent on its page shows the archived warning
  and changes the button to "Unarchive". Unarchiving removes the warning
  and restores the "Archive" button.

  ## Fixtures
  - registeredUser
  - seededProjectWithTask
  - apiRequest (to seed a sub-agent via POST)

  ## Hints
  - Seed a run config and sub-agent via API
  - Navigate to /sub_agents/{project_id}/{tool_server_id}
  - Click "Archive" button
  - Archived state shows warning "This sub-agent is archived"
  - Button becomes "Unarchive"
  - Click "Unarchive" to restore

  ## Assertions
  - After archiving, "This sub-agent is archived" warning is visible.
  - "Unarchive" button is visible after archiving.
  - After unarchiving, archived warning is not visible.
  - "Archive" button is visible after unarchiving.
  */
  test("sub-agent detail archive and unarchive", async ({
    page,
    apiRequest,
    registeredUser,
    seededProjectWithTask,
  }) => {
    void registeredUser
    const { project, task } = seededProjectWithTask

    // Create a run config for the task
    const rcResp = await apiRequest.post(
      `/api/projects/${encodeURIComponent(project.id)}/tasks/${encodeURIComponent(task.id)}/run_configs`,
      {
        data: {
          name: "archive-test-config",
          run_config_properties: {
            type: "kiln_agent",
            model_name: "gpt-4o",
            model_provider_name: "openai",
            prompt_id: "simple_prompt_builder",
            structured_output_mode: "default",
          },
        },
      },
    )
    expect(rcResp.ok()).toBeTruthy()
    const runConfig = (await rcResp.json()) as { id: string }

    // Create a sub-agent
    const toolResp = await apiRequest.post(
      `/api/projects/${encodeURIComponent(project.id)}/kiln_task_tool`,
      {
        data: {
          name: "archive_test_tool",
          description: "Tool for archive testing",
          task_id: task.id,
          run_config_id: runConfig.id,
          is_archived: false,
        },
      },
    )
    expect(toolResp.ok()).toBeTruthy()
    const tool = (await toolResp.json()) as { id: string }

    await page.goto(`/sub_agents/${project.id}/${tool.id}`)

    await expect(
      page.getByRole("heading", {
        name: "Kiln Task as Sub-Agent",
        exact: true,
      }),
    ).toBeVisible()

    await page.getByRole("button", { name: "Archive" }).click()

    await expect(page.getByText("This sub-agent is archived")).toBeVisible()

    await expect(page.getByRole("button", { name: "Unarchive" })).toBeVisible()

    await page.getByRole("button", { name: "Unarchive" }).click()

    await expect(page.getByText("This sub-agent is archived")).not.toBeVisible()

    await expect(page.getByRole("button", { name: "Archive" })).toBeVisible()
  })

  /* @act
  ## Goals
  The Sub-Agents page shows sub-agents in a table after creating one via API,
  with name, task, when to use it, and status columns.

  ## Fixtures
  - registeredUser
  - seededProjectWithTask
  - apiRequest (to seed a sub-agent)

  ## Hints
  - Seed a run config and sub-agent via API
  - Route is /sub_agents/{project_id}
  - Table has columns: Name, Task, When to Use It, Created At, Status
  - Each row shows the tool server ID under the name, since names are
    user-typed and two tools can share one
  - Active tool shows "Ready" status
  - Name in table is clickable

  ## Assertions
  - Name "list_test_tool" is visible in the table, with the name of its task.
  - The seeded tool's tool server ID is visible in its row.
  - "Ready" status indicator is visible.
  - Table column headers are visible.
  */
  test("sub-agents list shows seeded sub-agents", async ({
    page,
    apiRequest,
    registeredUser,
    seededProjectWithTask,
  }) => {
    void registeredUser
    const { project, task } = seededProjectWithTask

    // Create a run config for the task
    const rcResp = await apiRequest.post(
      `/api/projects/${encodeURIComponent(project.id)}/tasks/${encodeURIComponent(task.id)}/run_configs`,
      {
        data: {
          name: "list-test-config",
          run_config_properties: {
            type: "kiln_agent",
            model_name: "gpt-4o",
            model_provider_name: "openai",
            prompt_id: "simple_prompt_builder",
            structured_output_mode: "default",
          },
        },
      },
    )
    expect(rcResp.ok()).toBeTruthy()
    const runConfig = (await rcResp.json()) as { id: string }

    // Create a sub-agent
    const toolResp = await apiRequest.post(
      `/api/projects/${encodeURIComponent(project.id)}/kiln_task_tool`,
      {
        data: {
          name: "list_test_tool",
          description: "A tool for list testing",
          task_id: task.id,
          run_config_id: runConfig.id,
          is_archived: false,
        },
      },
    )
    expect(toolResp.ok()).toBeTruthy()
    const tool = (await toolResp.json()) as { id: string }

    await page.goto(`/sub_agents/${project.id}`)

    await expect(
      page.getByRole("heading", {
        name: "Sub-Agents",
        exact: true,
      }),
    ).toBeVisible()

    await expect(page.getByRole("columnheader", { name: "Name" })).toBeVisible()
    await expect(page.getByRole("columnheader", { name: "Task" })).toBeVisible()
    await expect(
      page.getByRole("columnheader", { name: "When to Use It" }),
    ).toBeVisible()
    await expect(
      page.getByRole("columnheader", { name: "Status" }),
    ).toBeVisible()

    await expect(
      page.getByRole("button", { name: /list_test_tool/ }),
    ).toContainText(task.name)
    // The tool server ID is what tells two same-named sub-agents apart, so every row
    // carries it.
    await expect(page.getByText(tool.id)).toBeVisible()
    await expect(page.getByText("Ready")).toBeVisible()
  })

  /* @act
  ## Goals
  The tool server detail page shows an error state when the tool server ID
  does not correspond to a valid, reachable server. The error details block
  and troubleshooting steps should be visible.

  ## Fixtures
  - registeredUser
  - seededProjectWithTask

  ## Hints
  - Route is /tools/{project_id}/tool_servers/{tool_server_id}
  - With a nonexistent tool_server_id, shows error state
  - Page title is "Tool Server"
  - Error state shows "Tool Not Found" or error loading message

  ## Assertions
  - Page heading "Tool Server" is visible.
  - An error or not-found state is displayed.
  */
  test("tool server detail shows error for invalid server", async ({
    page,
    registeredUser,
    seededProjectWithTask,
  }) => {
    void registeredUser
    const { project } = seededProjectWithTask

    await page.goto(`/tools/${project.id}/tool_servers/nonexistent-id`)

    await expect(
      page.getByRole("heading", {
        name: "Tool Server",
        exact: true,
      }),
    ).toBeVisible()

    // Should show either error loading or tool not found
    await expect(
      page
        .getByText("Error Loading Tool Server")
        .or(page.getByText("Tool Not Found")),
    ).toBeVisible()
  })
})
