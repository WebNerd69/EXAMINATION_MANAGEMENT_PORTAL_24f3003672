export default {
  props: ['message', 'type'],
  template: `<div v-if="message" class="alert" :class="type === 'error' ? 'alert-danger' : 'alert-success'" role="alert">{{ message }}</div>`
};
