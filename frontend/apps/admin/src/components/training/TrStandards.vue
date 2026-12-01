<script setup lang="ts">
/**
 * v55: standartlar «Bilimlar bazasi» sahifasiga ko'chdi (views/KbView.vue, components/kb/).
 * Bu fayl endi ishlatilmaydi — eski havola qolgan bo'lsa, o'sha sahifaga olib boradi. Keyingi tozalashda o'chirish mumkin.
 */
import { onMounted } from 'vue'
import { useRouter } from 'vue-router'

const router = useRouter()
onMounted(() => router.replace('/kb'))
</script>

<template><span></span></template>
