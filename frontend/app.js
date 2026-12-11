import AlertMessage from "./components/AlertMessage.js";
import AdminPage from "./components/AdminPage.js";
import AuthPanel from "./components/AuthPanel.js";
import DashboardPage from "./components/DashboardPage.js";
import ExaminerPage from "./components/ExaminerPage.js";
import NavigationBar from "./components/NavigationBar.js";
import StudentPage from "./components/StudentPage.js";

const { createApp } = window.Vue;

createApp({
    components: {
        AlertMessage,
        AdminPage,
        AuthPanel,
        DashboardPage,
        ExaminerPage,
        NavigationBar,
        StudentPage,
    },
    template: `
    <div>
    <navigation-bar
        v-if="user"
        :user="user"
        :links="links"
        :page="page"
        @navigate="openPage"
        @logout="logout"
    ></navigation-bar>
    <main class="container pb-5">
        <alert-message :message="message" :type="messageType"></alert-message
        ><auth-panel
            v-if="!user"
            :auth="auth"
            :auth-mode="authMode"
            @submit="submitAuth"
            @switch-mode="switchAuthMode"
        ></auth-panel>
        <section v-else>
            <div class="d-flex flex-wrap justify-content-between align-items-center mb-3">
                <div>
                    <h1 class="h3 mb-1">{{ pageTitle }}</h1>
                    <div class="text-muted">
                        Signed in as {{ user.name }} ({{ user.role }})
                    </div>
                </div>
                <button class="btn btn-outline-secondary btn-sm" @click="loadPage">
                    Refresh
                </button>
            </div>
            <dashboard-page
                v-if="page === 'dashboard'"
                :role="user.role"
                :stats="stats"
                :dashboard-data="dashboardData"
                :dashboard-exams="dashboardExams"
                :export-status="exportStatus"
                :export-busy="exportBusy"
                :export-download="exportDownload"
                @open-page="openPage"
                @select-exam="selectExam"
                @start-export="startExport"
                @download-export="downloadExport"
            ></dashboard-page
            ><admin-page
                v-else-if="user.role === 'admin'"
                :page="page"
                :rows="rows"
                :courses="courses"
                :exams="exams"
                :form="form"
                :edit-id="editId"
                :selected-exam-id="selectedExamId"
                :evaluation-status="evaluationStatus"
                :date-fields="dateFields"
                :search="search"
                @update:search="search=$event"
                @update:selected-exam-id="selectedExamId=$event"
                @update:evaluation-status="evaluationStatus=$event"
                @action="runAction"
                @save-course="saveCourse"
                @save-exam="saveExam"
                @save-rubric="saveRubric"
                @save-examiner="saveExaminer"
                @assign-examiner="assignExaminer"
                @load-rubrics="loadRubrics"
                @load-results="loadResults"
                @publish-exam="publishExam"
            ></admin-page
            ><student-page
                v-else-if="user.role === 'student'"
                :page="page"
                :rows="rows"
                :form="form"
                :search="search"
                :filter-type="filterType"
                :selected-exam="selectedExam"
                :slots="slots"
                :slot-message="slotMessage"
                :export-status="exportStatus"
                :export-busy="exportBusy"
                :export-download="exportDownload"
                @action="runAction"
                @save-profile="saveProfile"
                @search-exams="loadPage"
                @update:search="search=$event"
                @update:filter-type="filterType=$event"
                @start-export="startExport"
                @download-export="downloadExport"
            ></student-page
            ><examiner-page
                v-else
                :page="page"
                :rows="rows"
                :examiner-exams="examinerExams"
                :selected-exam="selectedExam"
                :exam-rubrics="examRubrics"
                :form="form"
                :edit-id="editId"
                :slot-bookings="slotBookings"
                :evaluation-booking="evaluationBooking"
                :evaluation-rubrics="evaluationRubrics"
                :evaluation-scores="evaluationScores"
                :evaluation-remarks="evaluationRemarks"
                @action="runAction"
                @save-slot="saveSlot"
                @submit-evaluation="submitEvaluation"
                @update:evaluation-remarks="evaluationRemarks=$event"
            ></examiner-page>
        </section>
    </main>
</div>

    `,
    data() {
        return {
            token: localStorage.getItem("emp_token") || "",
            user: JSON.parse(localStorage.getItem("emp_user") || "null"),
            page: "dashboard",
            authMode: "login",
            auth: { name: "", email: "", password: "" },
            message: "",
            messageType: "success",
            rows: [],
            stats: [],
            dashboardData: {},
            dashboardExams: [],
            courses: [],
            exams: [],
            examinerExams: [],
            slots: [],
            selectedExam: null,
            selectedExamId: "",
            slotMessage: "",
            evaluationStatus: "submitted",
            examRubrics: [],
            evaluationRubrics: [],
            slotBookings: [],
            evaluationBooking: null,
            evaluationScores: {},
            evaluationRemarks: "",
            search: "",
            filterType: "",
            form: {},
            editId: null,
            exportJob: "",
            exportStatus: "",
            exportBusy: false,
            exportDownload: "",
            exportTimer: null,
        };
    },
    computed: {
        links() {
            if (this.user?.role === "admin")
                return [
                    { id: "dashboard", label: "Dashboard" },
                    { id: "courses", label: "Courses" },
                    { id: "exams", label: "Examinations" },
                    { id: "rubrics", label: "Rubrics" },
                    { id: "examiners", label: "Examiners" },
                    { id: "students", label: "Students" },
                    { id: "slots", label: "Slots" },
                    { id: "bookings", label: "Bookings" },
                    { id: "results", label: "Results" },
                ];
            if (this.user?.role === "examiner")
                return [
                    { id: "dashboard", label: "Dashboard" },
                    { id: "exams", label: "Assigned examinations" },
                    { id: "slots", label: "My slots" },
                    { id: "bookings", label: "Bookings" },
                ];
            return [
                { id: "dashboard", label: "Dashboard" },
                { id: "exams", label: "Examinations" },
                { id: "history", label: "History" },
                { id: "profile", label: "My profile" },
            ];
        },
        pageTitle() {
            return this.links.find((link) => link.id === this.page)?.label || "Dashboard";
        },
        dateFields() {
            return [
                { key: "slot_creation_start", label: "Slot creation starts" },
                { key: "slot_creation_end", label: "Slot creation ends" },
                { key: "slot_booking_start", label: "Booking starts" },
                { key: "slot_booking_end", label: "Booking ends" },
            ];
        },
        courseActions() {
            return ["edit", "deactivate"];
        },
        examActions() {
            return [
                "edit",
                "set_slot_creation",
                "open_booking",
                "close_booking",
                "close_examination",
                "rubrics",
                "assign_examiner",
            ];
        },
        rubricActions() {
            return ["edit", "delete"];
        },
        examinerActions() {
            return ["edit", "toggle_status"];
        },
        studentActions() {
            return ["edit", "toggle_status"];
        },
        adminSlotActions() {
            return ["reschedule", "cancel"];
        },
        bookingActions() {
            return ["reschedule", "cancel"];
        },
        resultActions() {
            return this.evaluationStatus === "submitted" ? ["publish"] : [];
        },
        studentExamActions() {
            return ["view_slots"];
        },
        slotBookActions() {
            return ["book"];
        },
        examinerExamActions() {
            return ["details", "complete"];
        },
        examinerSlotActions() {
            return ["view_bookings", "edit", "remove"];
        },
        evaluationActions() {
            return ["evaluate"];
        },
        historyActions() {
            return [];
        },
    },
    methods: {
        clearMessage() {
            this.message = "";
        },
        notify(text, type = "success") {
            this.message = text;
            this.messageType = type;
            window.scrollTo({ top: 0, behavior: "smooth" });
        },
        async api(path, options = {}) {
            const headers = {
                ...(options.body ? { "Content-Type": "application/json" } : {}),
                ...(this.token ? { Authorization: `Bearer ${this.token}` } : {}),
                ...options.headers,
            };
            const response = await fetch(path, { ...options, headers });
            if (response.status === 401) {
                this.logout();
                throw new Error("Please log in again.");
            }
            const type = response.headers.get("content-type") || "";
            const data = type.includes("application/json")
                ? await response.json()
                : await response.blob();
            if (!response.ok)
                throw new Error(data.error || data.message || "Request failed.");
            return data;
        },
        async submitAuth() {
            try {
                if (this.authMode === "register") {
                    await this.api("/api/auth/register", {
                        method: "POST",
                        body: JSON.stringify(this.auth),
                    });
                    this.authMode = "login";
                    this.notify("Student registration complete. Please log in.");
                } else {
                    const result = await this.api("/api/auth/login", {
                        method: "POST",
                        body: JSON.stringify(this.auth),
                    });
                    this.token = result.access_token;
                    this.user = result.user;
                    localStorage.setItem("emp_token", this.token);
                    localStorage.setItem("emp_user", JSON.stringify(this.user));
                    this.page = "dashboard";
                    await this.loadPage();
                    this.notify(`Welcome, ${this.user.name}.`);
                }
                this.auth.password = "";
            } catch (error) {
                this.notify(error.message, "error");
            }
        },
        switchAuthMode() {
            this.authMode = this.authMode === "login" ? "register" : "login";
            this.clearMessage();
        },
        logout() {
            localStorage.removeItem("emp_token");
            localStorage.removeItem("emp_user");
            this.token = "";
            this.user = null;
            this.page = "dashboard";
            this.rows = [];
            this.clearMessage();
        },
        async openPage(page) {
            this.page = page;
            this.form = {};
            this.editId = null;
            this.selectedExam = null;
            this.evaluationBooking = null;
            this.search = "";
            this.filterType = "";
            this.clearMessage();
            await this.loadPage();
        },
        async loadPage() {
            if (!this.user) return;
            try {
                const role = this.user.role;
                if (this.page === "dashboard") {
                    if (role === "admin") {
                        this.dashboardData = await this.api("/api/admin/dashboard");
                        this.stats = [
                            ["Courses", "total_courses"],
                            ["Examinations", "total_examinations"],
                            ["Students", "total_students"],
                            ["Examiners", "total_examiners"],
                            ["Slots", "total_slots"],
                            ["Bookings", "total_bookings"],
                        ].map(([label, key]) => ({
                            label,
                            value: this.dashboardData[key],
                        }));
                    } else if (role === "examiner") {
                        this.dashboardData = await this.api("/api/examiner/dashboard");
                        this.dashboardExams = this.dashboardData.assigned_exams || [];
                        this.stats = [
                            ["Assigned examinations", "total_exams"],
                            ["Created slots", "total_slots"],
                            ["Booked students", "total_booked_students"],
                            ["Pending evaluations", "pending_evaluations"],
                        ].map(([label, key]) => ({
                            label,
                            value: this.dashboardData[key],
                        }));
                    } else {
                        this.dashboardData = await this.api("/api/student/dashboard");
                        this.stats = [
                            {
                                label: "Available examinations",
                                value: this.dashboardData.available_exams?.length || 0,
                            },
                            {
                                label: "Available slots",
                                value: this.dashboardData.available_slots?.length || 0,
                            },
                            {
                                label: "Upcoming examinations",
                                value: this.dashboardData.upcoming_exams?.length || 0,
                            },
                            {
                                label: "Published results",
                                value: this.dashboardData.published_results?.length || 0,
                            },
                        ];
                    }
                    return;
                }
                if (role === "admin") await this.loadAdminPage();
                if (role === "examiner") await this.loadExaminerPage();
                if (role === "student") await this.loadStudentPage();
            } catch (error) {
                this.notify(error.message, "error");
            }
        },
        async loadAdminPage() {
            const get = (path) => this.api(`/api/admin${path}`);
            if (["exams", "rubrics", "examiners"].includes(this.page)) {
                const [courseData, examData] = await Promise.all([
                    get("/courses"),
                    get("/exams"),
                ]);
                this.courses = courseData.courses || [];
                this.exams = examData.examinations || [];
            }
            const params = new URLSearchParams();
            if (this.search) params.set("search", this.search);
            if (this.page === "courses")
                this.rows = (await get(`/courses?${params}`)).courses || [];
            if (this.page === "exams")
                this.rows = (await get(`/exams?${params}`)).examinations || [];
            if (this.page === "examiners") {
                this.rows = (await get("/examiners")).examiners || [];
                if (this.search)
                    this.rows = this.rows.filter((person) =>
                        `${person.name} ${person.email} ${person.department}`
                            .toLowerCase()
                            .includes(this.search.toLowerCase()),
                    );
            }
            if (this.page === "students")
                this.rows = (await get(`/students?${params}`)).students || [];
            if (this.page === "slots")
                this.rows = (await get(`/slots?${params}`)).slots || [];
            if (this.page === "bookings")
                this.rows = (await get(`/bookings?${params}`)).bookings || [];
            if (this.page === "rubrics" && this.selectedExamId) await this.loadRubrics();
            if (this.page === "results" && this.selectedExamId) await this.loadResults();
        },
        async loadExaminerPage() {
            if (["exams", "slots", "bookings"].includes(this.page)) {
                const examData = await this.api("/api/examiner/exams");
                this.examinerExams = examData.examinations || examData.exams || [];
            }
            if (this.page === "exams") this.rows = this.examinerExams;
            if (this.page === "slots")
                this.rows = (await this.api("/api/examiner/slots")).slots || [];
            if (this.page === "bookings") {
                const slotsData = await this.api("/api/examiner/slots");
                this.rows = [];
                for (const slot of slotsData.slots || []) {
                    const data = await this.api(
                        `/api/examiner/slots/${slot.id}/bookings`,
                    );
                    this.rows.push(...(data.bookings || []));
                }
            }
        },
        async loadStudentPage() {
            if (this.page === "profile")
                this.form = await this.api("/api/student/profile");
            if (this.page === "exams") {
                const params = new URLSearchParams();
                if (this.search) params.set("search", this.search);
                if (this.filterType) params.set("type", this.filterType);
                const data = await this.api(`/api/student/exams?${params}`);
                this.rows = data.examinations || [];
                if (this.selectedExam) {
                    this.selectedExam = this.rows.find((exam) => exam.id === this.selectedExam.id) || this.selectedExam;
                    await this.viewSlots(this.selectedExam);
                }
            }
            if (this.page === "history")
                this.rows = (await this.api("/api/student/history")).history || [];
        },
        async saveCourse() {
            try {
                await this.api(
                    `/api/admin/courses${this.editId ? `/${this.editId}` : ""}`,
                    {
                        method: this.editId ? "PUT" : "POST",
                        body: JSON.stringify(this.form),
                    },
                );
                this.resetForm();
                await this.loadPage();
                this.notify("Course saved.");
            } catch (error) {
                this.notify(error.message, "error");
            }
        },
        async saveExam() {
            try {
                await this.api(
                    `/api/admin/exams${this.editId ? `/${this.editId}` : ""}`,
                    {
                        method: this.editId ? "PUT" : "POST",
                        body: JSON.stringify(this.form),
                    },
                );
                this.resetForm();
                await this.loadPage();
                this.notify("Examination saved.");
            } catch (error) {
                this.notify(error.message, "error");
            }
        },
        async saveRubric() {
            try {
                await this.api(
                    this.editId
                        ? `/api/admin/rubrics/${this.editId}`
                        : `/api/admin/examinations/${this.selectedExamId}/rubrics`,
                    {
                        method: this.editId ? "PUT" : "POST",
                        body: JSON.stringify(this.form),
                    },
                );
                this.resetForm();
                await this.loadRubrics();
                this.notify("Rubric saved.");
            } catch (error) {
                this.notify(error.message, "error");
            }
        },
        async loadRubrics() {
            if (!this.selectedExamId) return;
            try {
                this.rows =
                    (
                        await this.api(
                            `/api/admin/examinations/${this.selectedExamId}/rubrics`,
                        )
                    ).rubrics || [];
            } catch (error) {
                this.notify(error.message, "error");
            }
        },
        async saveExaminer() {
            const body = {
                name: this.form.name,
                email: this.form.email,
                phone: this.form.phone,
                department: this.form.department,
                designation: this.form.designation,
            };
            if (this.form.password) body.password = this.form.password;
            try {
                await this.api(
                    `/api/admin/examiners${this.editId ? `/${this.editId}` : ""}`,
                    { method: this.editId ? "PUT" : "POST", body: JSON.stringify(body) },
                );
                this.resetForm();
                await this.loadPage();
                this.notify("Examiner saved.");
            } catch (error) {
                this.notify(error.message, "error");
            }
        },
        async assignExaminer() {
            try {
                await this.api(`/api/admin/exam/${this.form.assignment_exam}/examiners`, {
                    method: "POST",
                    body: JSON.stringify({ examiner_id: Number(this.form.examiner_id) }),
                });
                this.notify("Examiner assigned.");
            } catch (error) {
                this.notify(error.message, "error");
            }
        },
        async saveProfile() {
            try {
                await this.api("/api/student/profile", {
                    method: "PUT",
                    body: JSON.stringify(this.form),
                });
                this.form.password = "";
                this.notify("Profile updated.");
            } catch (error) {
                this.notify(error.message, "error");
            }
        },
        async saveSlot() {
            const body = {
                exam_id: Number(this.form.exam_id),
                exam_date: this.form.exam_date,
                start_time: this.form.start_time,
                end_time: this.form.end_time,
                maximum_capacity: Number(this.form.maximum_capacity),
                meeting_link: this.form.meeting_link,
            };
            try {
                await this.api(
                    `/api/examiner/slots${this.editId ? `/${this.editId}` : ""}`,
                    { method: this.editId ? "PUT" : "POST", body: JSON.stringify(body) },
                );
                this.resetForm();
                await this.loadPage();
                this.notify("Slot saved.");
            } catch (error) {
                this.notify(error.message, "error");
            }
        },
        resetForm() {
            this.form = {};
            this.editId = null;
        },
        async loadResults() {
            if (!this.selectedExamId) {
                this.rows = [];
                return;
            }
            try {
                this.rows =
                    (
                        await this.api(
                            `/api/admin/exams/${this.selectedExamId}/evaluations?status=${this.evaluationStatus}`,
                        )
                    ).evaluations || [];
            } catch (error) {
                this.notify(error.message, "error");
            }
        },
        async publishExam() {
            try {
                const result = await this.api(
                    `/api/admin/exams/${this.selectedExamId}/publish-results`,
                    { method: "PATCH" },
                );
                await this.loadResults();
                this.notify(result.message || "Results published.");
            } catch (error) {
                this.notify(error.message, "error");
            }
        },
        async selectExam(exam) {
            this.selectedExam = exam;
            this.page = "exams";
            try {
                const data = await this.api(`/api/examiner/exams/${exam.id}`);
                this.selectedExam = data.exam || data;
                this.examRubrics = data.rubrics || [];
            } catch (error) {
                this.notify(error.message, "error");
            }
        },
        async viewSlots(exam) {
            this.selectedExam = exam;
            this.slots = [];
            this.slotMessage = exam.lifecycle_message || "";
            if (exam.lifecycle_stage !== "booking_open") return;
            try {
                const result = await this.api(`/api/student/exams/${exam.id}/slots`);
                this.slots = result.slots || [];
                this.slotMessage = this.slots.length
                    ? result.message
                    : result.total_created
                      ? "No seats are currently available in the created slots."
                      : "No slots have been created yet. Please check again later.";
            } catch (error) {
                this.slots = [];
                this.slotMessage = error.message;
            }
        },
        async bookSlot(slot) {
            try {
                await this.api("/api/student/bookings", {
                    method: "POST",
                    body: JSON.stringify({ slot_id: slot.id }),
                });
                await this.viewSlots(this.selectedExam);
                this.notify("Examination slot booked.");
            } catch (error) {
                this.notify(error.message, "error");
            }
        },
        async viewSlotBookings(slot) {
            try {
                const data = await this.api(`/api/examiner/slots/${slot.id}/bookings`);
                this.slotBookings = data.bookings || [];
            } catch (error) {
                this.notify(error.message, "error");
            }
        },
        async evaluate(booking) {
            try {
                const bookingData = await this.api(
                    `/api/examiner/bookings/${booking.booking_id}`,
                );
                const data = await this.api(
                    `/api/examiner/exams/${bookingData.booking.examination_id}`,
                );
                this.evaluationBooking = booking;
                this.evaluationRubrics = data.rubrics || [];
                this.evaluationScores = Object.fromEntries(
                    this.evaluationRubrics.map((r) => [r.id, ""]),
                );
                this.evaluationRemarks = "";
                if (!this.evaluationRubrics.length)
                    this.notify("This examination has no rubric yet.", "error");
            } catch (error) {
                this.notify(error.message, "error");
            }
        },
        async submitEvaluation() {
            const scores = this.evaluationRubrics.map((r) => ({
                rubric_id: r.id,
                marks_obtained: Number(this.evaluationScores[r.id]),
            }));
            try {
                const result = await this.api("/api/examiner/evaluations", {
                    method: "POST",
                    body: JSON.stringify({
                        booking_id: this.evaluationBooking.booking_id,
                        remarks: this.evaluationRemarks,
                        scores,
                    }),
                });
                await this.api(
                    `/api/examiner/evaluations/${result.evaluation_id}/submit`,
                    { method: "PATCH", body: JSON.stringify({}) },
                );
                this.evaluationBooking = null;
                await this.loadPage();
                this.notify("Evaluation submitted.");
            } catch (error) {
                this.notify(error.message, "error");
            }
        },
        async startExport() {
            this.exportBusy = true;
            this.exportDownload = "";
            try {
                const result = await this.api("/api/student/history/export", {
                    method: "POST",
                    body: JSON.stringify({}),
                });
                this.exportJob = result.job_id;
                this.exportStatus = result.status;
                this.checkExport();
            } catch (error) {
                this.exportBusy = false;
                this.notify(error.message, "error");
            }
        },
        async checkExport() {
            if (!this.exportJob) return;
            try {
                const result = await this.api(
                    `/api/student/history/export/${this.exportJob}`,
                );
                this.exportStatus = result.status;
                if (result.download_available) {
                    this.exportDownload = `/api/student/history/export/${this.exportJob}/download`;
                    this.exportBusy = false;
                    this.notify("Your examination history CSV is ready.");
                    return;
                }
                if (result.status === "failed") {
                    this.exportBusy = false;
                    this.notify("CSV export failed. Please try again.", "error");
                    return;
                }
                this.exportTimer = setTimeout(() => this.checkExport(), 2500);
            } catch (error) {
                this.exportBusy = false;
                this.notify(error.message, "error");
            }
        },
        async downloadExport() {
            try {
                const blob = await this.api(
                    `/api/student/history/export/${this.exportJob}/download`,
                );
                const url = URL.createObjectURL(blob);
                const a = document.createElement("a");
                a.href = url;
                a.download = "examination_history.csv";
                a.click();
                URL.revokeObjectURL(url);
            } catch (error) {
                this.notify(error.message, "error");
            }
        },
        async runAction({ action, row }) {
            const ask = (label, initial = "") => window.prompt(label, initial);
            try {
                if (action === "reset") {
                    this.resetForm();
                } else if (action === "edit" && this.page === "courses") {
                    this.editId = row.id;
                    this.form = { ...row };
                } else if (action === "deactivate") {
                    await this.api(`/api/admin/courses/${row.id}`, { method: "DELETE" });
                    await this.loadPage();
                } else if (action === "edit" && this.page === "exams") {
                    this.editId = row.id;
                    this.form = {
                        course_id: String(row.course_id),
                        exam_name: row.examination_name,
                        exam_type: row.examination_type,
                        duration: row.duration,
                        maximum_marks: row.maximum_marks,
                        slot_creation_start: row.slot_creation_start,
                        slot_creation_end: row.slot_creation_end,
                        slot_booking_start: row.slot_booking_start,
                        slot_booking_end: row.slot_booking_end,
                        instructions: row.instructions || "",
                    };
                } else if (action === "set_slot_creation")
                    await this.api(`/api/admin/exams/${row.id}/status`, {
                        method: "PATCH",
                        body: JSON.stringify({ status: "slot_creation" }),
                    });
                else if (action === "open_booking")
                    await this.api(`/api/admin/exams/${row.id}/status`, {
                        method: "PATCH",
                        body: JSON.stringify({ status: "booking_open" }),
                    });
                else if (action === "close_booking")
                    await this.api(`/api/admin/exams/${row.id}/status`, {
                        method: "PATCH",
                        body: JSON.stringify({ status: "closed" }),
                    });
                else if (action === "close_examination")
                    await this.api(`/api/admin/exams/${row.id}/status`, {
                        method: "PATCH",
                        body: JSON.stringify({ status: "completed" }),
                    });
                else if (action === "rubrics") {
                    this.page = "rubrics";
                    this.selectedExamId = String(row.id);
                    await this.loadRubrics();
                } else if (action === "assign_examiner") {
                    this.page = "examiners";
                    this.form.assignment_exam = row.id;
                } else if (action === "edit" && this.page === "rubrics") {
                    this.editId = row.id;
                    this.form = {
                        criterion_name: row.criterion_name,
                        maximum_marks: row.maximum_marks,
                        weightage: row.weightage,
                        description: row.description,
                    };
                } else if (action === "delete" && confirm("Remove this rubric?")) {
                    await this.api(`/api/admin/rubrics/${row.id}`, { method: "DELETE" });
                    await this.loadRubrics();
                } else if (action === "edit" && this.page === "examiners") {
                    this.editId = row.id;
                    this.form = { ...row, password: "" };
                } else if (
                    action === "toggle_status" &&
                    ["examiners", "students"].includes(this.page)
                ) {
                    await this.api(`/api/admin/${this.page}/${row.id}/status`, {
                        method: "PATCH",
                        body: JSON.stringify({ is_active: !Boolean(row.is_active) }),
                    });
                } else if (action === "edit" && this.page === "students") {
                    const name = ask("Student name", row.name);
                    if (name === null) return;
                    const email = ask("Student email", row.email);
                    if (email === null) return;
                    const phone = ask("Phone", row.phone || "");
                    await this.api(`/api/admin/students/${row.id}`, {
                        method: "PUT",
                        body: JSON.stringify({ name, email, phone: phone || "" }),
                    });
                } else if (action === "reschedule" && this.page === "slots") {
                    const date = ask("New date (YYYY-MM-DD)", row.examination_date);
                    if (!date) return;
                    const start = ask("Start time (HH:MM)", row.start_time);
                    if (!start) return;
                    const end = ask("End time (HH:MM)", row.end_time);
                    if (!end) return;
                    const examiner = ask(
                        "Examiner ID (leave blank to keep current)",
                        row.examiner_id,
                    );
                    const cap = ask("Capacity", row.maximum_capacity);
                    await this.api(`/api/admin/slots/${row.id}`, {
                        method: "PUT",
                        body: JSON.stringify({
                            examination_date: date,
                            start_time: start,
                            end_time: end,
                            examiner_id: examiner ? Number(examiner) : undefined,
                            capacity: Number(cap),
                        }),
                    });
                } else if (
                    action === "cancel" &&
                    this.page === "slots" &&
                    confirm("Cancel this slot?")
                )
                    await this.api(`/api/admin/slots/${row.id}/cancel`, {
                        method: "PATCH",
                        body: JSON.stringify({}),
                    });
                else if (action === "reschedule" && this.page === "bookings") {
                    const slot_id = Number(ask("New slot ID for this examination"));
                    if (!slot_id) return;
                    await this.api(`/api/admin/bookings/${row.id}/reschedule`, {
                        method: "PUT",
                        body: JSON.stringify({ slot_id }),
                    });
                } else if (
                    action === "cancel" &&
                    this.page === "bookings" &&
                    confirm("Cancel this booking?")
                )
                    await this.api(`/api/admin/bookings/${row.id}/cancel`, {
                        method: "PATCH",
                        body: JSON.stringify({}),
                    });
                else if (action === "publish") {
                    await this.api(
                        `/api/admin/evaluations/${row.evaluation_id || row.id}/publish`,
                        { method: "PATCH", body: JSON.stringify({}) },
                    );
                    await this.loadResults();
                } else if (action === "view_slots") await this.viewSlots(row);
                else if (action === "book") await this.bookSlot(row);
                else if (action === "details") await this.selectExam(row);
                else if (action === "complete") {
                    await this.api(`/api/examiner/exams/${row.id}/complete`, {
                        method: "PATCH",
                        body: JSON.stringify({}),
                    });
                    await this.loadPage();
                } else if (action === "view_bookings") await this.viewSlotBookings(row);
                else if (action === "edit" && this.page === "slots") {
                    this.editId = row.id;
                    this.form = {
                        exam_id: row.examination_id,
                        exam_date: row.exam_date || row.examination_date,
                        start_time: row.start_time,
                        end_time: row.end_time,
                        maximum_capacity: row.maximum_capacity,
                        meeting_link: row.meeting_link || "",
                    };
                } else if (action === "remove" && confirm("Remove this slot?")) {
                    await this.api(`/api/examiner/slots/${row.id}`, { method: "DELETE" });
                    await this.loadPage();
                } else if (action === "evaluate") await this.evaluate(row);
                await this.loadPage();
            } catch (error) {
                this.notify(error.message, "error");
            }
        },
    },
    mounted() {
        if (this.user && this.token) this.loadPage();
    },
}).mount("#app");
