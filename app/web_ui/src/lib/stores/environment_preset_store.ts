import { indexedDBStore } from "./index_db_store"

// The Environment Preset last chosen on the run page, per task and OpenEnv
// server, so a new chat starts on it like the other run options. A preset
// isn't part of a saved run config: it's a named set of reset arguments kept
// on the OpenEnv server.
type EnvironmentPresetStoreState = {
  selected_preset_by_key: Record<string, string>
}

export const {
  store: environment_preset_store,
  initialized: environment_preset_store_initialized,
} = indexedDBStore<EnvironmentPresetStoreState>("environment_preset_store", {
  selected_preset_by_key: {},
})

export function environment_preset_key(
  task_id: string,
  openenv_server_id: string,
): string {
  return `${task_id}::${openenv_server_id}`
}
