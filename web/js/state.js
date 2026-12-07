'use strict';
const byId = id => document.getElementById(id);
const view = byId('content');
const modal = byId('modal');
const flashEl = byId('flash');
const TITLES = { overview: 'Ikhtisar lokasi', measurements: 'Data penelitian', weights: 'Penilaian pakar', ranking: 'Pemeringkatan', observations: 'Observasi', audit: 'Riwayat & sumber' };
// State aplikasi berasal dari snapshot API; pilihan layar, kandidat, dan layer peta hanya state presentasi.
let state = null;
let screen = 'overview';
let selectedCandidate = 'A1';
let selectedExpert = null;
let selectedLevel = 'main';
let mapInstance = null;
let geography = null; // versioned reference geometry from API; not an observed JPO coordinate
const areaReferences = () => Array.isArray(geography?.reference_areas) ? geography.reference_areas.filter(r => state?.candidates.some(c => c.id === r.candidate_id)) : [];
const referenceFor = id => areaReferences().find(r => r.candidate_id === id);
let activePinCandidate = null;
let boundaryMask = null;
let mapMasked = true;
let mapStyle = 'vector';
let activeBasemap = null;
let vectorAttribution = false;
let mapLoadTimer = null;
// Lima kelompok paper tetap; daftar indikator tiap level dibentuk dari katalog aktif yang diterima dari backend.
const levelNames = { main: 'Lima kelompok kriteria', local0: 'Keselamatan', local1: 'Kebutuhan pejalan kaki', local2: 'Aksesibilitas', local3: 'Kelayakan teknis', local4: 'Ekonomi' };
const NF = new Intl.NumberFormat('id-ID', { maximumFractionDigits: 2 });
// Escape teks dari API sebelum disisipkan ke template HTML. Ini bukan sanitizer URL atau atribut HTML mentah.
const safe = value => String(value ?? '').replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
const num = (v, d = 0) => Number(v).toLocaleString('id-ID', { minimumFractionDigits: d, maximumFractionDigits: d });
const cl = v => v === null || v === undefined ? '—' : NF.format(v);
const cById = id => state.candidates.find(c => c.id === id);
const mode = () => state?.mode || 'empty';
const modeLabel = () => ({ synthetic: 'Simulasi', field: 'Input pengguna', empty: 'Belum ada data' })[mode()];
// Indeks komposit kandidat|kode membuat lookup pengukuran per sel tanpa mencari seluruh array berulang.
const dataMap = () => new Map(state.measurements.map(r => [r.candidate_id + '|' + r.code, r]));
const toast = function toast(message, err = false) { flashEl.textContent = message; flashEl.classList.toggle('error', err); flashEl.hidden = false; clearTimeout(toast.timer); toast.timer = setTimeout(() => { flashEl.hidden = true; }, 5200); }
const selectOptions = function selectOptions(items, current, allowBlank = false) { return (allowBlank ? '<option value="">Pilih…</option>' : '') + items.map(([value, label]) => `<option value="${safe(value)}" ${String(value) === String(current) ? 'selected' : ''}>${safe(label)}</option>`).join(''); }
