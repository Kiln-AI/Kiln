import { experiment_lineage_link } from "$lib/utils/link_builder"
import { redirect_moved_page } from "$lib/utils/moved_page"
import type { PageLoad } from "./$types"

export const prerender = false

export const load: PageLoad = ({ params, url }) =>
  redirect_moved_page(
    experiment_lineage_link(params.project_id, params.task_id),
    url,
  )
