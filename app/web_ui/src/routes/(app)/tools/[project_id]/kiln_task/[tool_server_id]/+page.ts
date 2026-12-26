import { sub_agent_link } from "$lib/utils/link_builder"
import { redirect_moved_page } from "$lib/utils/moved_page"
import type { PageLoad } from "./$types"

export const prerender = false

export const load: PageLoad = ({ params, url }) =>
  redirect_moved_page(
    sub_agent_link(params.project_id, params.tool_server_id),
    url,
  )
