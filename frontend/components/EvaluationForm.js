export default {
  props: ['booking', 'rubrics', 'scores', 'remarks'],
  emits: ['submit', 'update:remarks'],
  template: `<div class="card mt-3"><div class="card-body"><h2 class="h5">Evaluate {{ booking.student_name }}</h2><form @submit.prevent="$emit('submit')"><div v-for="rubric in rubrics" :key="rubric.id" class="row g-2 align-items-center mb-2"><label class="col-md-5">{{ rubric.criterion_name }} (max {{ rubric.maximum_marks }})</label><div class="col-md-3"><input v-model.number="scores[rubric.id]" class="form-control" type="number" min="0" :max="rubric.maximum_marks" step="any" required></div><div class="col-md-4 text-muted">{{ rubric.description }}</div></div><div class="mb-3"><label class="form-label">Remarks</label><textarea :value="remarks" @input="$emit('update:remarks',$event.target.value)" class="form-control"></textarea></div><button class="btn btn-primary">Submit evaluation</button></form></div></div>`
};
