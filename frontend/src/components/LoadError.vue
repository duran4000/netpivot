<template>
  <el-alert
    v-if="message"
    type="error"
    :closable="false"
    show-icon
    class="load-error"
  >
    <template #title>
      {{ title || '数据加载失败' }}：{{ message }}
      <el-button link type="primary" size="small" class="load-error-retry" @click="$emit('retry')">重试</el-button>
    </template>
  </el-alert>
</template>

<script setup>
defineProps({
  message: { type: String, default: '' },
  title: { type: String, default: '' },
})
defineEmits(['retry'])
</script>

<style scoped>
.load-error {
  margin-bottom: 12px;
}
.load-error-retry {
  margin-left: 8px;
}
</style>
