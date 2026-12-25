<script lang="ts">
  export let properties: Array<Record<string, unknown>> = []
  export let compact: boolean = false
  export let title: string = ""
</script>

<div
  data-testid="property-list-stub"
  data-properties={JSON.stringify(properties)}
>
  {#each properties.filter((property) => property.use_custom_slot) as property}
    <slot name="custom_value" {property} />
  {/each}
</div>
