<script setup lang="ts">
/** Standart matni: sarlavhalar va raqamli qadamlar (bitta qator bo'lsa — oddiy matn). */
import { computed } from 'vue'
import { toBlocks } from './steps'

const props = defineProps<{ body?: string | null }>()
const blocks = computed(() => toBlocks(props.body))
</script>

<template>
  <p v-if="!blocks.length" class="sb-p mut">Matn yozilmagan</p>
  <p v-else-if="blocks.length === 1 && !blocks[0].h" class="sb-p">{{ blocks[0].text }}</p>
  <div v-else class="sb">
    <template v-for="(b, i) in blocks" :key="i">
      <h4 v-if="b.h">{{ b.text }}</h4>
      <div v-else class="st"><span>{{ b.n }}</span><p>{{ b.text }}</p></div>
    </template>
  </div>
</template>

<style scoped>
.sb { display: flex; flex-direction: column; gap: 8px; }
.sb h4 { margin: 10px 0 0; font-size: var(--fs-m); font-weight: 800; letter-spacing: -.01em; color: var(--ink); }
.sb h4:first-child { margin-top: 0; }
.st { display: flex; gap: 12px; align-items: flex-start; padding: 12px 14px; border-radius: 14px; background: var(--surface-2); border: 1px solid var(--line-2); }
.st span { flex-shrink: 0; width: 2.1em; height: 2.1em; border-radius: 9px; display: grid; place-items: center; font-weight: 800; font-size: var(--fs-m); color: #fff; background: var(--grad); }
.st p { margin: .2em 0 0; line-height: 1.5; color: var(--ink); font-size: var(--fs-b); min-width: 0; overflow-wrap: anywhere; }
.sb-p { margin: 0; line-height: 1.6; white-space: pre-line; overflow-wrap: anywhere; }
.mut { color: var(--muted); }
</style>
