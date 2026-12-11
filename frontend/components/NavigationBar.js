export default {
  props: ['user', 'links', 'page'],
  emits: ['navigate', 'logout'],
  template: `<nav class="navbar navbar-expand bg-white border-bottom mb-4"><div class="container flex-wrap gap-2"><a class="navbar-brand" href="#" @click.prevent="$emit('navigate', 'dashboard')">Examination Management Portal</a><div class="d-flex flex-wrap gap-2"><button v-for="link in links" :key="link.id" class="btn btn-sm" :class="page === link.id ? 'btn-primary' : 'btn-outline-primary'" @click="$emit('navigate', link.id)">{{ link.label }}</button><button class="btn btn-sm btn-outline-secondary" @click="$emit('logout')">Log out</button></div></div></nav>`
};
