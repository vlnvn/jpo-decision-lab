/* JPO Decision Lab client. State is fetched from the API, never inferred from local hardcoded observations. */
(() => {
    'use strict';
    const view = document.getElementById('content');
    const modal = document.getElementById('modal');
    const flashEl = document.getElementById('flash');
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
    let boundaryLayer = null;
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
    function toast(message, err = false) { flashEl.textContent = message; flashEl.classList.toggle('error', err); flashEl.hidden = false; clearTimeout(toast.timer); toast.timer = setTimeout(() => { flashEl.hidden = true; }, 5200); }
    // Satu jalur komunikasi JSON same-origin; backend menentukan hasil validasi dan status HTTP. GET tidak memakai cache.
    async function request(path, method = 'GET', payload) {
        let res;
        try {
            res = await fetch('/api' + path, { method, cache: method === 'GET' ? 'no-store' : undefined, headers: payload ? { 'Content-Type': 'application/json' } : undefined, body: payload ? JSON.stringify(payload) : undefined });
        }
        catch (err) {
            throw new Error('API tidak dapat dihubungi. Jalankan server lokal sebelum membuka aplikasi.');
        }
        let data;
        try {
            data = await res.json();
        }
        catch {
            data = { detail: `HTTP ${res.status}` };
        }
        if (!res.ok) {
            const detail = data?.detail;
            let message = `Permintaan gagal (HTTP ${res.status}).`;
            if (typeof detail === 'string') message = detail;
            else if (Array.isArray(detail)) message = detail.map(d => d?.msg || String(d)).join('; ');
            else if (detail && typeof detail === 'object') message = detail.message || Object.values(detail).join('; ');
            throw new Error(message);
        }
        return data;
    }
    // Tidak ada optimistic update: ganti snapshot dan render hanya setelah API berhasil, sehingga data gagal simpan tidak tampil sebagai tersimpan.
    async function mutate(path, method, payload, notice) {
        try {
            const result = await request(path, method, payload);
            state = result;
            render();
            if (notice)
                toast(notice);
            return true;
        }
        catch (err) {
            toast(err.message, true);
            return false;
        }
    }
    function head(title, desc, actions = '') {
        return `<div class="head"><div><h1>${safe(title)}</h1><p class="subheading">${safe(desc)}</p></div>${actions ? `<div class="head-actions">${actions}</div>` : ''}</div>`;
    }
    function button(action, label, kind = 'secondary', attrs = '') { return `<button type="button" class="btn ${kind}" data-action="${safe(action)}" ${attrs}>${safe(label)}</button>`; }
    // Tampilkan provenance dataset dan keterbatasan penyimpanan; status simulasi tidak berarti hasil survei nyata.
    function banner() {
        let text = mode() === 'synthetic' ? 'Nilai lokasi dan bobot pakar dibuat untuk menguji aplikasi, bukan hasil survei Jatinangor.' :
            mode() === 'field' ? 'Input berasal dari pengguna; kelayakan teknis dan verifikasi oleh ahli belum dilakukan.' :
                'Belum ada pengukuran. Buat skenario uji atau mulai mengisi data lapangan.';
        if(state.storage==='ephemeral')text+=' Penyimpanan demo sementara; data dapat hilang saat instance diganti. Unduh ekspor sebelum menutup sesi.';
        return `<div class="mode-banner ${mode() === 'field' ? 'field' : mode() === 'empty' ? 'empty' : ''}" role="note"><div><b>${mode() === 'synthetic' ? 'Skenario pengujian aktif' : mode() === 'field' ? 'Data penelitian aktif' : 'Data belum diisi'}</b><span>${text}</span></div></div>`;
    }
    function metrics() {
        const r = state.readiness;
        return `<div class="metrics"><div class="metric"><b class="value">${state.candidates.length}</b><span class="label">Kandidat awal</span></div><div class="metric"><b class="value">${state.criteria.length}</b><span class="label">Subkriteria paper</span></div><div class="metric"><b class="value">${r.measured}<span class="muted"> / ${r.expected}</span></b><span class="label">Nilai diperiksa</span></div><div class="metric"><b class="value">${r.coordinates_verified}<span class="muted"> / ${state.candidates.length}</span></b><span class="label">Koordinat terverifikasi</span></div></div>`;
    }
    function recentRun() { return state.runs[0] || null; }
    // Pin landmark dan koordinat crossing terverifikasi adalah dua konsep berbeda; status berasal dari field verifikasi kandidat.
    function registerRows() {
        return state.candidates.map(c => {
            const confirmed = Boolean(c.coordinate_verified && Number.isFinite(c.latitude) && Number.isFinite(c.longitude));
            const selected = c.id === selectedCandidate;
            const status = confirmed ? 'Titik JPO terverifikasi' : referenceFor(c.id) ? 'Referensi kawasan · belum disurvei' : 'Belum ada koordinat';
            return `<div class="register-row${selected ? ' selected' : ''}" data-candidate-row="${safe(c.id)}"><button type="button" class="candidate-select" data-action="inspect-candidate" data-id="${safe(c.id)}" aria-label="Pilih kandidat ${safe(c.label)}"><span class="location-code" aria-hidden="true">${safe(c.id)}</span><span class="location-details"><span class="location-name">${safe(c.label)}</span><span class="location-meta"><i class="candidate-state${confirmed ? ' confirmed' : ''}"></i>${status}</span></span></button><button type="button" class="location-action" data-action="edit-candidate" data-id="${safe(c.id)}" aria-label="Sunting ${safe(c.label)}" title="Sunting data kandidat">✎</button></div>`;
        }).join('');
    }
    function workflow() {
        const steps = [['measurements', '01', 'Lengkapi data', `${state.candidates.length} lokasi × ${state.criteria.length} indikator`], ['weights', '02', 'Bobot pakar', 'Perbandingan Fuzzy AHP'], ['ranking', '03', 'Prioritas kajian', 'Hasil TOPSIS'], ['observations', '04', 'Validasi lapangan', 'Agregat observasi'], ['audit', '05', 'Jejak keputusan', 'Data & perhitungan']];
        return `<div class="workflow-heading"><h2>Alur kerja</h2></div><div class="workflow-steps">${steps.map(([id, code, title, detail]) => `<button type="button" class="workflow-step" data-screen="${id}"><span class="step-num">${Number(code)}</span><span><b>${title}</b><small>${detail}</small></span></button>`).join('')}</div>`;
    }
    function overview() {
        const actions = button('open-demo','Mulai simulasi','primary') + button('export-csv','Unduh CSV pengukuran','secondary') + button('clear','Kosongkan data','ghost');
        const count = state.readiness;
        return `<section class="studio-intro"><div class="studio-intro-copy"><h1>Kajian lokasi JPO Jatinangor</h1><p>Bandingkan kandidat berdasarkan data lokasi dan penilaian pakar.</p></div><div class="head-actions">${actions}</div></section>` +
            banner() +
            `<div class="study-strip" aria-label="Kondisi data penelitian"><div class="strip-cell"><span>Kandidat</span><strong>${state.candidates.length} lokasi</strong></div><div class="strip-cell"><span>Penilai</span><strong>${count.experts} orang</strong>${mode() === 'synthetic' ? '<small>Panel simulasi</small>' : ''}</div><div class="strip-cell"><span>Nilai diperiksa</span><strong>${count.measured} <em>/ ${count.expected}</em></strong></div><div class="strip-cell"><span>Titik terverifikasi</span><strong>${count.coordinates_verified} <em>/ ${state.candidates.length}</em></strong></div></div>` +
            `<section class="studio-map" aria-labelledby="map-heading"><div class="map-topline"><div class="map-title"><h2 id="map-heading">Wilayah dan kandidat</h2><p>Pin referensi menunjukkan kawasan, bukan titik pembangunan JPO.</p></div><div class="map-controls"><div class="layer-toggle" role="group" aria-label="Gaya peta"><button type="button" data-action="map-style" data-style="vector" aria-pressed="${mapStyle==='vector'}">Minimal</button><button type="button" data-action="map-style" data-style="streets" aria-pressed="${mapStyle==='streets'}">Jalan</button></div><button type="button" class="map-control" data-action="toggle-mask" id="toggle-mask" aria-pressed="${mapMasked}">${mapMasked ? 'Redupkan luar' : 'Tampilkan luar'}</button><button type="button" class="map-control focus" data-action="focus-region">Fokus wilayah <span aria-hidden="true">⌖</span></button></div></div>
            <div class="map-body"><div class="map-stage" id="map-stage"><div class="map-underlay" id="map-underlay" aria-hidden="true"></div><div id="map" class="map" aria-label="Peta interaktif Kecamatan Jatinangor; klik lokasi hanya ketika mode pemilihan titik aktif"></div><div class="map-legend"><span><i class="legend-swatch in"></i> Jatinangor</span><span><i class="legend-swatch out"></i> Di luar studi</span><span><i class="legend-point"></i> Pin referensi</span></div><div class="map-floating-caption"><strong>Jatinangor</strong><span class="map-caption-note">Batas untuk visualisasi</span></div><div class="basemap-status" id="basemap-status" role="status">Menghubungkan peta jalan…</div></div>
            <aside class="candidate-surface" aria-label="Panel kandidat lokasi"><div class="candidate-head"><h2>Kandidat lokasi <span class="candidate-count">${state.candidates.length} alternatif</span></h2><p>Pilih kandidat untuk melihat sumber dan status lokasinya. ${button('manage-candidates','Kelola kandidat','ghost small')}</p></div><div class="candidate-list">${registerRows()}</div><div class="candidate-bottom"><div class="candidate-progress-head"><span>Titik terverifikasi</span><b>${count.coordinates_verified} / ${state.candidates.length}</b></div><div class="candidate-progress" role="progressbar" aria-valuemin="0" aria-valuemax="${state.candidates.length}" aria-valuenow="${count.coordinates_verified}"><i style="width:${state.candidates.length ? (100 * count.coordinates_verified / state.candidates.length) : 0}%"></i></div><div class="candidate-warning"><strong>Catatan A4:</strong> nama lokasinya berbeda antara Bagian IV dan kesimpulan paper.</div></div></aside></div>
            <div class="map-footnote"><span>Batas kecamatan: HDX/BPS 2020, disederhanakan untuk tampilan; bukan batas hukum terkini.</span><span>Basemap: OpenFreeMap / OpenStreetMap · © kontributor OSM</span></div></section>
            ${workflow()}`;
    }
    // Render dari katalog aktif dan record yang tersedia; data hilang ditampilkan sebagai tanda kosong, bukan angka nol.
    function measurements() {
        const cand = cById(selectedCandidate) || state.candidates[0];
        const records = dataMap();
        const rows = state.criteria.map(r => {
            const v = records.get(cand.id + '|' + r.code);
            return `<tr><td class="metadata">${safe(r.code)}</td><td><b>${safe(r.label)}</b><div class="note">${safe(state.groups[r.group_index])} · ${safe(r.direction)}</div></td><td class="num" data-label="Nilai">${v ? num(v.value, Number.isInteger(v.value) ? 0 : 2) : '—'}</td><td class="measurement-unit">${safe(r.unit)}</td><td>${v ? `<span class="pill ${v.origin === 'synthetic' ? 'synthetic' : ''}">${v.origin === 'synthetic' ? 'Simulasi' : v.checked ? 'Diperiksa' : 'Draft'}</span>` : `<span class="pill missing">Belum ada</span>`}</td><td>${button('edit-measurement', v ? 'Lihat' : 'Isi', 'secondary small', `data-code="${safe(r.code)}" data-id="${safe(cand.id)}"`)}</td></tr>`;
        }).join('');
        return head('Data setiap lokasi', `Periksa ${state.criteria.length} indikator per kandidat: nilai, satuan, waktu pengamatan, dan sumber.`) + banner() +
            `<div class="split"><aside class="side-select" aria-label="Pilih kandidat">${state.candidates.map(c => `<button type="button" data-action="select-candidate" data-id="${safe(c.id)}" class="${cand.id === c.id ? 'chosen' : ''}"><b>${safe(c.id)}</b>${safe(c.label)}</button>`).join('')}</aside><section class="panel"><div class="panel pad"><div class="panel-title"><h2>${safe(cand.label)}</h2><span>${state.criteria.filter(r => records.get(cand.id + '|' + r.code)?.checked).length} / ${state.criteria.length} nilai diperiksa</span></div><p class="note">Nilai nol berbeda dari data yang belum tersedia. Kriteria aktif mengikuti konfigurasi penelitian. ${button('export-csv','Unduh CSV','secondary small')} ${button('import-csv','Impor CSV','secondary small')} ${button('manage-criteria','Kelola kriteria','secondary small')}</p></div><div class="table-scroll measurement-table-scroll" tabindex="0" role="region" aria-label="Tabel indikator kandidat"><table class="data-table"><thead><tr><th>Kode</th><th>Indikator</th><th>Nilai</th><th>Unit</th><th>Status</th><th>Aksi</th></tr></thead><tbody>${rows}</tbody></table></div></section></div>`;
    }
    function selectOptions(items, current, allowBlank = false) { return (allowBlank ? '<option value="">Pilih…</option>' : '') + items.map(([value, label]) => `<option value="${safe(value)}" ${String(value) === String(current) ? 'selected' : ''}>${safe(label)}</option>`).join(''); }
    // Urutan kriteria harus sama dengan backend karena indeks pasangan pakar mengacu pada posisi kolom.
    function levelCriteria() {
        if (selectedLevel === 'main')
            return state.groups;
        const idx = Number(selectedLevel.slice(-1));
        return state.criteria.filter(r => r.group_index === idx).map(r => `${r.code} ${r.label}`);
    }
    const pct = (v, d = 1) => `${num(v * 100, d)}%`;
    const statusFor = id => (state.judgment_status || []).find(s => s.expert_id === id);
    function levelCell(st) {
        if (!st) return '<span class="matrix-state missing">—</span>';
        if (!st.complete) return `<span class="matrix-state missing" title="${st.filled} dari ${st.total} perbandingan terisi">${st.filled}/${st.total}</span>`;
        return st.consistent ? `<span class="matrix-state ok" title="Lengkap dan konsisten">✓ CR ${pct(st.cr)}</span>` : `<span class="matrix-state bad" title="CR melebihi batas 10%">CR ${pct(st.cr)}</span>`;
    }
    function judgmentOverview() {
        if (!state.experts.length)
            return `<div class="empty-panel"><b>Belum ada penilai</b><p>Klik Tambah penilai, lalu isi keenam matriks perbandingan. Setiap matriks harus lengkap dengan CR ≤ 10%.</p></div>`;
        const levels = Object.keys(levelNames);
        const rows = state.experts.map(e => {
            const st = statusFor(e.id);
            const cells = levels.map(lev => `<td><button type="button" class="matrix-link${Number(selectedExpert) === e.id && selectedLevel === lev ? ' current' : ''}" data-action="pick-matrix" data-expert="${e.id}" data-level="${lev}" aria-label="Buka matriks ${safe(levelNames[lev])} untuk ${safe(e.name)}">${levelCell(st?.levels.find(l => l.level === lev))}</button></td>`).join('');
            const remove = mode() === 'synthetic' ? '' : button('remove-expert', 'Hapus', 'ghost small', `data-id="${e.id}" aria-label="Hapus penilai ${safe(e.name)}"`);
            return `<tr><td><b>${safe(e.name)}</b><div class="note">${st?.complete && st?.consistent ? 'Siap dihitung' : 'Belum lengkap'}</div></td>${cells}<td>${remove}</td></tr>`;
        }).join('');
        return `<div class="panel"><div class="table-scroll" tabindex="0" role="region" aria-label="Status matriks setiap penilai"><table class="status-table"><thead><tr><th>Penilai</th>${levels.map(l => `<th>${safe(levelNames[l])}</th>`).join('')}<th></th></tr></thead><tbody>${rows}</tbody></table></div></div>`;
    }
    // Hanya pasangan segitiga atas yang diisi. Pilihan negatif adalah arah preferensi B; resiprokal dihitung di server.
    function weights() {
        if (!state.experts.length)
            selectedExpert = null;
        else if (!state.experts.some(e => e.id === Number(selectedExpert)))
            selectedExpert = state.experts[0].id;
        const expert = state.experts.find(e => e.id === Number(selectedExpert));
        const crit = levelCriteria();
        const existing = new Map(state.judgments.filter(j => j.expert_id === Number(selectedExpert) && j.level === selectedLevel).map(j => [`${j.pair_i}-${j.pair_j}`, j.intensity]));
        const locked = !expert || mode() === 'synthetic';
        const opts = [['', 'Belum diisi'], ...Array.from({ length: 8 }, (_, k) => [-(9 - k), `1/${9 - k} — B lebih penting`]), [1, '1 — sama penting'], ...[2, 3, 4, 5, 6, 7, 8, 9].map(n => [n, `${n} — A lebih penting`])];
        let rows = '';
        for (let i = 0; i < crit.length; i++)
            for (let j = i + 1; j < crit.length; j++)
                rows += `<tr><td>${safe(crit[i])}</td><td>${safe(crit[j])}</td><td><select class="pair-select" data-pair-i="${i}" data-pair-j="${j}" aria-label="${safe(crit[i])} dibanding ${safe(crit[j])}" ${locked ? 'disabled' : ''}>${selectOptions(opts, existing.get(`${i}-${j}`), false)}</select></td></tr>`;
        const current = statusFor(Number(selectedExpert))?.levels.find(l => l.level === selectedLevel);
        const levelNote = current ? (current.complete ? (current.consistent ? `Lengkap · CR ${pct(current.cr)} (≤ 10%)` : `CR ${pct(current.cr)} melebihi 10% — tinjau ulang`) : `${current.filled} dari ${current.total} terisi`) : '';
        return head('Penilaian kriteria', 'Bandingkan tingkat kepentingan kriteria. Bobot dihitung setelah semua matriks setiap penilai lengkap dan konsisten.') + banner() +
            `<div class="section-heading"><h2>Status penilai</h2><span>${state.experts.length} penilai · ${Object.keys(levelNames).length} matriks</span></div>${judgmentOverview()}
     <div class="panel pad"><div class="form-inline"><div class="field"><label for="expert">Penilai</label><select id="expert">${selectOptions(state.experts.map(e => [e.id, e.name]), selectedExpert, true)}</select></div><div class="field"><label for="level">Matriks penilaian</label><select id="level">${selectOptions(Object.entries(levelNames), selectedLevel)}</select></div><button type="button" class="btn secondary" data-action="add-expert" ${mode() === 'synthetic' ? 'disabled title="Kosongkan data simulasi untuk menambah penilai asli"' : ''}>Tambah penilai</button></div></div>
     <div class="section-heading"><h2>${safe(levelNames[selectedLevel])}</h2><span>${rows.match(/<tr>/g)?.length || 0} perbandingan${levelNote ? ' · ' + safe(levelNote) : ''}</span></div><div class="panel"><div class="table-scroll" tabindex="0" role="region" aria-label="Matriks perbandingan pakar"><table class="pairs-table"><thead><tr><th>Indikator A</th><th>Indikator B</th><th>Skala Saaty</th></tr></thead><tbody>${rows || '<tr><td colspan="3">Belum ada kriteria</td></tr>'}</tbody></table></div><div class="panel pad"><div class="section-actions">${button('save-judgments', 'Simpan matriks', 'primary', locked ? 'disabled' : '')}${mode() === 'synthetic' ? '<span class="note">Bobot simulasi dibuat oleh generator; untuk penilaian asli, kosongkan workspace.</span>' : !expert ? '<span class="note">Tambahkan penilai terlebih dahulu.</span>' : '<span class="note">Pilihan "Belum diisi" menghapus perbandingan yang tersimpan.</span>'}</div></div></div><p class="footnote">Konvensi numerik Buckley geometric mean, skala triangular dan ambang CR crisp ≤0,10 adalah keputusan implementasi; naskah penelitian belum mengunci varian Fuzzy AHP. Penilaian 1 berarti sama penting, 2–9 berarti A lebih penting, kebalikan berarti B lebih penting.</p>`;
    }
    const labelOf = id => cById(id)?.label || recentRun()?.result?.candidate_snapshot?.find(c => c.id === id)?.label || id;
    // Checklist menjelaskan kesiapan data; server tetap otoritatif dan memvalidasi ulang setiap permintaan ranking.
    function readinessChecklist() {
        const r = state.readiness, n = state.candidates.length;
        const items = [
            [r.mode !== 'empty', 'Data workspace', r.mode === 'empty' ? 'Mulai simulasi atau isi data penelitian.' : modeLabel(), 'overview'],
            [r.complete, 'Matriks keputusan', `${r.measured} / ${r.expected} nilai diperiksa`, 'measurements'],
            [r.judgments_complete, 'Penilaian pakar', r.experts ? (r.judgments_complete ? `${r.experts} penilai, semua matriks lengkap dan konsisten` : 'Ada matriks yang belum lengkap atau CR > 10%') : 'Belum ada penilai', 'weights'],
        ];
        if (r.identities_required) items.push([r.identities_verified === n, 'Identitas kandidat', `${r.identities_verified} / ${n} dikonfirmasi tim`, 'overview']);
        const ready = items.every(i => i[0]);
        return { ready, html: `<div class="panel pad readiness"><div class="panel-title"><h2>Kesiapan perhitungan</h2><span>${ready ? 'SIAP DIHITUNG' : 'BELUM SIAP'}</span></div><ul class="readiness-list">${items.map(([ok, title, detail, target]) => `<li class="${ok ? 'ok' : 'todo'}"><span class="readiness-mark" aria-hidden="true">${ok ? '✓' : '•'}</span><span><b>${safe(title)}</b><small>${safe(detail)}</small></span>${ok ? '' : `<button type="button" class="btn ghost small" data-screen="${target}">Lengkapi</button>`}</li>`).join('')}</ul></div>` };
    }
    // Spearman dan perubahan rank berasal dari snapshot hasil server. null berarti korelasi tidak terdefinisi, bukan nol.
    function comparisonPanel(cmp, run) {
        if (!cmp) return `<div class="panel pad"><h2>Validasi: sebelum vs sesudah</h2><p class="note">Ini perhitungan pertama pada workspace ini, sehingga belum ada peringkat pembanding. Setelah observasi lapangan diterapkan, jalankan perhitungan lagi untuk membandingkan peringkat awal dan peringkat yang diperbarui.</p></div>`;
        const verdict = cmp.stable ? '<span class="pill ok">Relatif stabil</span>' : '<span class="pill warn">Perlu ditinjau</span>';
        return `<div class="panel pad comparison-panel"><div class="panel-title"><h2>Validasi: sebelum vs sesudah</h2>${verdict}</div><p class="note">Dibandingkan dengan perhitungan #${cmp.previous_run_id}. Spearman ρ = ${cmp.spearman == null ? 'tidak terdefinisi' : num(cmp.spearman, 2)} · peringkat teratas ${cmp.leader_changed ? '<b>berubah</b>' : 'tetap'} · pergeseran terbesar ${cmp.max_rank_shift} posisi.</p><div class="table-scroll" tabindex="0" role="region" aria-label="Perbandingan peringkat sebelum dan sesudah"><table class="table-small comparison-table"><thead><tr><th>Kandidat</th><th>Sebelum</th><th>Sesudah</th><th>Perubahan</th><th>Δ skor</th></tr></thead><tbody>${cmp.rows.map(x => `<tr><td>${safe(labelOf(x.candidate_id))}</td><td class="num">${x.previous_rank}</td><td class="num">${x.rank}</td><td class="num ${x.rank_change > 0 ? 'up' : x.rank_change < 0 ? 'down' : ''}">${x.rank_change > 0 ? '▲ ' + x.rank_change : x.rank_change < 0 ? '▼ ' + Math.abs(x.rank_change) : '='}</td><td class="num">${x.score_change >= 0 ? '+' : ''}${num(x.score_change, 4)}</td></tr>`).join('')}</tbody></table></div><p class="footnote">Kriteria implementasi: "relatif stabil" bila peringkat teratas tidak berubah dan tidak ada kandidat bergeser lebih dari satu posisi. Perubahan besar menjadi alasan meninjau data awal, definisi kriteria, atau bobot (Bagian IV.E paper).</p></div>`;
    }
    // Pisahkan perubahan bobot, penghapusan kandidat, dan pembanding AHP; skenario undefined tidak boleh disebut stabil.
    function robustnessPanel(r) {
        const groups = state.groups;
        const sens = r.sensitivity || [];
        const changed = sens.filter(s => s.leader_changed).length;
        const sensRows = sens.map(s => `<tr><td>${safe(groups[s.group])}</td><td>${s.factor > 1 ? '+10%' : '−10%'}</td><td>${(s.leader_ids || [s.leader_id || state.candidates[s.leader_index]?.id]).map(id=>safe(labelOf(id))).join(' · ')}</td><td>${s.leader_changed ? '<span class="pill warn">Berubah</span>' : 'Tetap'}</td></tr>`).join('');
        const loo = r.leave_one_out || [];
        const looRows = loo.map(x => `<li><b>Tanpa ${safe(x.removed_id)}:</b> ${x.status === 'undefined' ? 'Tidak terdefinisi — ' + safe(x.reason) : `${x.order_ids.map(safe).join(' · ')} — ${x.reversal_ids.length ? `<span class="pill warn">pembalikan ${x.reversal_ids.map(([a, b]) => `${safe(a)}↔${safe(b)}`).join(', ')}</span>` : 'urutan relatif tetap'}`}</li>`).join('');
        const ahp = r.ahp_comparison?.ranked || [];
        const fuzzyRanks = new Map((r.topsis?.ranked || []).map(x => [x.candidate_id,x.rank]));
        const sameOrder = ahp.length === fuzzyRanks.size && ahp.every(x => fuzzyRanks.get(x.candidate_id)===x.rank);
        return `<div class="panel pad"><h2>Ketahanan hasil</h2><h3>Sensitivitas bobot kelompok ±10%</h3><p class="note">${changed} dari ${sens.length} skenario mengubah peringkat teratas.</p>${sensRows ? `<div class="table-scroll" tabindex="0" role="region" aria-label="Skenario sensitivitas"><table class="table-small"><thead><tr><th>Kelompok</th><th>Perubahan</th><th>Peringkat teratas</th><th>Status</th></tr></thead><tbody>${sensRows}</tbody></table></div>` : ''}
            ${loo.length ? `<hr class="rule"><h3>Penghapusan kandidat (rank reversal)</h3><p class="note">Setiap kandidat dikeluarkan bergantian, lalu TOPSIS dihitung ulang untuk kandidat yang tersisa.</p><ul class="analysis-list">${looRows}</ul>` : ''}
            <hr class="rule"><h3>AHP konvensional vs Fuzzy AHP</h3><p class="note">${sameOrder ? 'Urutan sama dengan Fuzzy AHP–TOPSIS.' : '<b>Urutan berbeda</b> dari Fuzzy AHP–TOPSIS.'}</p><p class="note">${ahp.map(x => `${safe(labelOf(x.candidate_id))} (${num(x.score, 4)})`).join(' · ')}</p>
            <hr class="rule"><h3>Diagnostik konsistensi</h3>${(r.weights?.diagnostics || []).map(x => `<p class="metadata">${safe(x.expert)} · ${safe(levelNames[x.level])}: CR ${num(x.cr * 100, 2)}%</p>`).join('')}</div>`;
    }
    // Gunakan snapshot kriteria dari run bila tersedia agar bobot historis tetap selaras dengan definisinya.
    function weightsPanel(r) {
        const gw = r.weights?.group_weights || [];
        return `<div class="panel pad"><div class="panel-title"><h2>Bobot Fuzzy AHP</h2><span>Jumlah = 1</span></div>${gw.length ? `<h3>Bobot kelompok</h3><div class="table-scroll"><table class="table-small"><thead><tr><th>Kelompok</th><th>Fuzzy AHP</th><th>AHP</th></tr></thead><tbody>${state.groups.map((g, i) => `<tr><td>${safe(g)}</td><td class="num">${pct(gw[i], 2)}</td><td class="num">${r.weights.crisp_group_weights ? pct(r.weights.crisp_group_weights[i], 2) : '—'}</td></tr>`).join('')}</tbody></table></div><h3>Bobot global subkriteria</h3>` : ''}<div class="table-scroll"><table><thead><tr><th>Kode</th><th>Indikator</th><th>Arah</th><th>Bobot</th></tr></thead><tbody>${(r.criteria_snapshot || state.criteria).map((c, i) => `<tr><td class="metadata">${safe(c.code)}</td><td>${safe(c.label)}</td><td>${safe(c.direction)}</td><td class="num">${num(r.weights.weights[i] * 100, 2)}%</td></tr>`).join('')}</tbody></table></div></div>`;
    }
    // Hasil TOPSIS adalah snapshot historis, bukan hitung ulang client. Stale berarti fingerprint input sudah berubah.
    function ranking() {
        const run = recentRun(), r = run?.result;
        const records = r?.topsis?.ranked || [];
        const leader = records[0];
        const flags = new Map((r?.feasibility_flags || []).map(f => [f.candidate_id, f.reasons]));
        const check = readinessChecklist();
        const leadHtml = leader ? `<div class="ranking-lead${run?.stale ? ' is-stale' : ''}"><div><span class="ranking-label">${run?.stale ? 'Hasil sebelumnya · perlu hitung ulang' : 'Prioritas kajian tertinggi'}</span><h2>${records.filter(x=>x.rank===1).map(x=>safe(labelOf(x.candidate_id))).join(' · ')}</h2><p>Urutan dihitung dari bobot dan nilai kandidat; keputusan pembangunan tetap memerlukan kajian teknis.</p></div><div class="ranking-lead-score"><span>Skor TOPSIS</span><b>${num(leader.score,4)}</b><small>Nilai relatif, bukan peluang</small></div></div>` : '';
        const flagHtml = flags.size ? `<div class="mode-banner flag-banner"><div><b>Kandidat ditandai untuk kajian teknis</b><span>${[...flags].map(([id, reasons]) => `${safe(id)}: ${reasons.map(safe).join('; ')}`).join(' · ')}. Kandidat tetap diperingkat, tetapi skor tinggi tidak boleh menutupi syarat kelayakan dasar.</span></div></div>` : '';
        let output = !run ? `<div class="empty-panel"><b>Belum ada hasil perhitungan</b><p>Lengkapi seluruh nilai dan penilaian pakar, lalu jalankan TOPSIS. Sistem tidak membuat nilai hasil otomatis.</p></div>` :
            `${run.stale ? '<div class="stale-note" role="status"><strong>Hasil tidak mutakhir</strong><span>Input berubah setelah perhitungan terakhir. Klik Jalankan perhitungan untuk memperbarui urutan.</span></div>' : ''}${leadHtml}<div class="panel pad" style="margin-bottom:17px"><div class="panel-title"><h2>Urutan prioritas kajian</h2><span class="pill ${run.mode === 'synthetic' ? 'synthetic' : ''}">${safe(run.mode === 'synthetic' ? 'Simulasi' : 'Input pengguna')} · #${run.id} · ${safe(inWIB(run.created_at))}</span></div>${r.data_quality?.period_warnings?.length ? `<div class="mode-banner"><div><b>Peringatan: periode tidak seragam pada ${r.data_quality.period_warnings.length} indikator (${r.data_quality.period_warnings.map(w => safe(w.criterion)).join(', ')}).</b><span>Hasil masih bersifat eksploratif. Samakan jendela observasi antarlokasi sebelum membuat kesimpulan lapangan.</span></div></div>` : ''}${flagHtml}<div class="table-scroll" tabindex="0" role="region" aria-label="Hasil pemeringkatan"><table class="rank-table"><thead><tr><th>Rank</th><th>Kandidat</th><th>Skor C*</th><th>D⁺ / D⁻</th><th>Perbandingan skor</th></tr></thead><tbody>${records.map(rec => `<tr><td class="rank-no">${rec.rank.toString().padStart(2, '0')}</td><td>${safe(labelOf(rec.candidate_id))}${flags.has(rec.candidate_id) ? ' <span class="pill warn" title="' + safe(flags.get(rec.candidate_id).join('; ')) + '">Perlu kajian teknis</span>' : ''}</td><td class="rank-score">${num(rec.score, 4)}</td><td class="metadata">${num(rec.d_plus, 4)} / ${num(rec.d_minus, 4)}</td><td><div class="score-track"><span style="width:${Math.max(0, Math.min(100, rec.score * 100))}%"></span></div></td></tr>`).join('')}</tbody></table></div><p class="footnote">C* = D⁻ / (D⁺ + D⁻). Koefisien TOPSIS ini adalah prioritas kajian menurut data dan bobot yang diberikan, bukan probabilitas kecelakaan atau rekomendasi konstruksi.</p></div>
     ${comparisonPanel(r.comparison_with_previous, run)}
     <div class="run-grid">${weightsPanel(r)}${robustnessPanel(r)}</div>`;
        const showChecklist = !check.ready || !run;
        return head('Pemeringkatan kandidat', 'Bandingkan kandidat menggunakan nilai pengukuran dan bobot hasil penilaian.', button('run-ranking', 'Jalankan perhitungan', 'primary')) + banner() + (showChecklist ? check.html : '') + output;
    }
    // Form mencatat agregat manual. Tombol Terapkan mengubah indikator melalui API, bukan mengaktifkan kamera.
    function observations() {
        const obs = state.observations;
        const options = state.candidates.map(c => [c.id, `${c.id} — ${c.label}`]);
        const notReady = !state.readiness.has_baseline;
        return head('Observasi lanjutan', 'Catat pengamatan baru, terapkan pada indikator yang sesuai, lalu hitung ulang prioritas.') + banner() +
            `<div class="run-grid"><section class="panel pad"><div class="panel-title"><h2>Catat observasi</h2><span>C1.3 · C2.1 · C2.2</span></div><form id="observation-form" class="grid-form"><div class="field wide"><label for="o-location">Lokasi</label><select id="o-location" name="candidate_id">${selectOptions(options, selectedCandidate)}</select></div><div class="field"><label for="o-ped">Penyeberang / jam</label><input type="number" id="o-ped" name="pedestrians_hour" min="0" step="1" required></div><div class="field"><label for="o-peak">Puncak / 15 menit</label><input type="number" id="o-peak" name="peak_15min" min="0" step="1" required></div><div class="field"><label for="o-vehicles">Kendaraan / jam</label><input type="number" id="o-vehicles" name="vehicles_hour" min="0" step="1" required></div><div class="field"><label for="o-speed">Kecepatan km/jam (opsional)</label><input type="number" id="o-speed" name="speed_kmh" min="0" max="250" step="0.1"></div><div class="field wide"><label class="check"><input type="checkbox" name="calibrated"><span>Kecepatan telah diukur dengan alat terkalibrasi (C1.2)</span></label></div><div class="field wide"><label for="o-source">Asal data / instrumen</label><input id="o-source" name="source" placeholder="Contoh: survei manual; lokasi dan tanggal" required minlength="4"></div><div class="field wide"><label for="o-period">Periode pengamatan</label><input id="o-period" name="period" placeholder="Tanggal dan jam, zona waktu" required minlength="3"></div><div class="form-actions field wide"><button type="submit" class="btn" ${notReady ? 'disabled' : ''}>Simpan observasi</button></div></form>${notReady ? '<p class="note">Hitung peringkat awal lebih dahulu agar validasi punya baseline yang jelas.</p>' : state.observations.some(o => !o.applied) ? '<p class="note">Ada observasi yang belum diterapkan. Terapkan, lalu jalankan perhitungan ulang untuk melihat perbandingan sebelum vs sesudah.</p>' : ''}</section>
      <aside class="panel pad"><h2>Aturan pembaruan</h2><ul class="analysis-list"><li>Jumlah kendaraan memperbarui C1.3.</li><li>Jumlah penyeberang dan puncak 15 menit memperbarui C2.1 dan C2.2.</li><li>Kecepatan hanya memperbarui C1.2 jika sumber terkalibrasi.</li><li>Pembaharuan dibuat eksplisit dan dicatat di audit.</li><li>Setelah observasi diterapkan, jalankan TOPSIS lagi untuk menilai perubahan.</li></ul><hr class="rule"><p class="note">Penggunaan data sintetis tetap diberi label simulasi meskipun penghitungan ulang berjalan. Tidak ada klaim bahwa kamera sedang aktif.</p></aside></div>
      <div class="section-heading"><h2>Riwayat observasi</h2><span>${obs.length} CATATAN</span></div><div class="panel table-scroll observation-table-scroll" tabindex="0" role="region" aria-label="Riwayat observasi"><table class="observation-history-table"><thead><tr><th>Waktu (WIB)</th><th>Lokasi</th><th>Penyeberang/jam</th><th>Puncak/15 mnt</th><th>Kendaraan/jam</th><th>Kecepatan</th><th>Periode</th><th>Asal</th><th>Status</th></tr></thead><tbody>${obs.length ? obs.map(o => `<tr><td class="metadata" data-label="Waktu">${safe(inWIB(o.created_at))}</td><td data-label="Lokasi">${safe(o.candidate_id)}</td><td data-label="Penyeberang/jam">${cl(o.pedestrians_hour)}</td><td data-label="Puncak/15 mnt">${cl(o.peak_15min)}</td><td data-label="Kendaraan/jam">${cl(o.vehicles_hour)}</td><td data-label="Kecepatan">${o.speed_kmh === null ? '—' : cl(o.speed_kmh) + (o.calibrated ? ' km/jam ✓' : ' km/jam (tidak dipakai)')}</td><td data-label="Periode">${safe(o.period)}</td><td data-label="Asal">${o.origin === 'synthetic' ? 'Simulasi' : 'Input pengguna'}</td><td data-label="Status">${o.applied ? '<span class="pill">Diterapkan</span>' : button('apply-observation', 'Terapkan', 'secondary small', `data-id="${o.id}"`)}</td></tr>`).join('') : '<tr><td colspan="9" class="empty-panel">Belum ada catatan observasi.</td></tr>'}</tbody></table></div>`;
    }
    const auditActionLabels = {
        workspace_cleared:'Workspace dikosongkan', scenario_generated:'Skenario dibuat',
        coordinate_verification_revoked:'Status verifikasi koordinat ditinjau ulang', candidate_added:'Kandidat ditambahkan', candidate_removed:'Kandidat dihapus', criteria_configured:'Kriteria dikonfigurasi', measurements_imported:'Pengukuran CSV diimpor', candidate_changed:'Kandidat diperbarui', measurement_changed:'Nilai pengukuran diperbarui',
        expert_added:'Penilai ditambahkan', expert_removed:'Penilai dihapus', judgments_updated:'Perbandingan pakar disimpan',
        ranking_computed:'Pemeringkatan dihitung', observation_recorded:'Observasi dicatat',
        observation_applied:'Observasi diterapkan'
    };
    // Server menyimpan UTC; format Asia/Jakarta hanya untuk tampilan, tanpa mengubah timestamp sumber.
    const inWIB = input => {
        const d=new Date(input);if(!Number.isFinite(d.getTime()))return String(input);
        return new Intl.DateTimeFormat('id-ID',{timeZone:'Asia/Jakarta',day:'2-digit',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit',hour12:false}).format(d);
    };
    function audit() {
        return head('Riwayat dan sumber', 'Periksa perubahan data, waktu perhitungan, serta rujukan yang digunakan.', button('export', 'Unduh JSON', 'secondary')) + banner() +
            `<div class="section-heading"><h2>Aktivitas penelitian</h2><span>${state.audit.length} entri terbaru</span></div><div class="panel table-scroll audit-table-scroll" tabindex="0" role="region" aria-label="Riwayat aktivitas penelitian"><table class="table-small"><thead><tr><th>Waktu (WIB)</th><th>Aktivitas</th><th>Rincian</th></tr></thead><tbody>${state.audit.length ? state.audit.map(a => `<tr><td class="metadata no-wrap">${safe(inWIB(a.created_at))}</td><td class="audit-action">${safe(auditActionLabels[a.action] || a.action)}</td><td class="source-cell"><details class="audit-details"><summary>Lihat rincian</summary><pre>${safe(a.payload)}</pre></details></td></tr>`).join('') : '<tr><td colspan="3" class="empty-panel">Belum ada aktivitas.</td></tr>'}</tbody></table></div><div class="section-heading"><h2>Referensi data & metode</h2><span>Sumber referensi</span></div><div class="ref-list">${state.references.map(ref => `<article class="ref-item"><h3>${safe(ref.label)}</h3><p>${safe(ref.role)}</p>${ref.url ? `<a target="_blank" rel="noreferrer" href="${safe(ref.url)}">Lihat sumber</a>` : '<span class="metadata">Manuskrip kelompok yang mendasari model</span>'}</article>`).join('')}</div><div class="section-heading"><h2>Batas penggunaan</h2></div><div class="notice">Biaya pembangunan dalam skenario sintetis mengambil kisaran ilustratif dari skala anggaran proyek publik di wilayah lain—tanpa mengasumsikan biaya Jatinangor sama. Nilai volume pejalan kaki, kendaraan, hambatan, dan luas lahan adalah asumsi eksplisit, bukan hasil observasi atau estimasi statistik populasi.</div>`;
    }
    // Render ulang halaman dari state yang sama. Bersihkan instance peta, event, dan timer sebelum mengganti DOM.
    function render() {
        if (!state)
            return;
        if (!cById(selectedCandidate)) selectedCandidate=state.candidates[0]?.id;
        if (mapInstance) {
            try {
                // Stop running pan/zoom animations first; removing a map mid-animation
                // makes Leaflet throw "_leaflet_pos" from its pending animation frame.
                mapInstance.stop();
                mapInstance.off();
                mapInstance.remove();
            }
            catch { }
            mapInstance = null;
            activeBasemap = null;
            vectorAttribution = false;
            if(mapLoadTimer){clearTimeout(mapLoadTimer);mapLoadTimer=null;}
        }
        document.title = `${TITLES[screen]} — JPO Decision Lab`;
        document.querySelectorAll('[data-screen]').forEach(el => el.classList.toggle('active', el.dataset.screen === screen));
        document.querySelectorAll('.sidebar nav [data-screen]').forEach(el => {
            if(el.dataset.screen===screen)el.setAttribute('aria-current','page');
            else el.removeAttribute('aria-current');
        });
        document.getElementById('api-status').textContent = 'Server tersambung';
        document.getElementById('api-status').className = 'connection online';
        const routes = { overview, measurements, weights, ranking, observations, audit };
        view.innerHTML = routes[screen]();
        if (screen === 'overview')
            requestAnimationFrame(initMap);
        if (screen === 'weights') {
            document.getElementById('expert')?.addEventListener('change', e => { selectedExpert = e.target.value === '' ? null : Number(e.target.value); render(); });
            document.getElementById('level')?.addEventListener('change', e => { selectedLevel = e.target.value; render(); });
        }
        document.getElementById('observation-form')?.addEventListener('submit', saveObservation);
    }
    // Ambil ring luar kecamatan dari GeoJSON sumber; bukan koordinat hasil survei JPO.
    function districtRing() {
        const f = geography?.features?.find(x => x.properties?.code === '32.11.15');
        const ring = f?.geometry?.type === 'Polygon' ? f.geometry.coordinates?.[0] : null;
        return Array.isArray(ring) && ring.length >= 4 ? ring : null;
    }
    // Ray casting di client untuk respons cepat ketika memilih titik; verifikasi otoritatif tetap pada server/geography.py.
    function insideDistrict(lat, lng) {
        const pts = districtRing();
        if (!pts) return false;
        let inside = false;
        for (let i = 0, j = pts.length - 1; i < pts.length; j = i++) {
            const [xi, yi] = pts[i], [xj, yj] = pts[j];
            if ((yi > lat) !== (yj > lat) && lng < (xj - xi) * (lat - yi) / (yj - yi) + xi) inside = !inside;
        }
        return inside;
    }
    // Fallback SVG memakai geometri dan landmark bersumber, bukan menggambar jaringan jalan fiktif.
    function renderBoundaryIllustration() {
        const el=document.getElementById('map-underlay');
        if(!el)return;
        const pts=districtRing();
        if(!pts){el.innerHTML='<div class="map-no-geometry">Batas administratif tidak tersedia.</div>';return;}
        const width=Math.max(280,el.clientWidth||1050), height=Math.max(280,el.clientHeight||650);
        const wide=window.innerWidth>1020;
        const usable=wide?Math.max(340,width-385):width;
        const xs=pts.map(p=>p[0]), ys=pts.map(p=>p[1]);
        const minX=Math.min(...xs),maxX=Math.max(...xs),minY=Math.min(...ys),maxY=Math.max(...ys);
        const midX=(minX+maxX)/2, midY=(minY+maxY)/2;
        // Koreksi skala bujur dengan cos(lintang tengah) untuk pratinjau lokal; bukan proyeksi GIS untuk mengukur jarak.
        const latScale=Math.cos(midY*Math.PI/180);
        const scale=Math.min(usable*.71/((maxX-minX)*latScale),height*.79/(maxY-minY));
        const cx=wide?usable*.52:width*.5,cy=height*.52;
        const project=([lon,lat])=>[cx+(lon-midX)*latScale*scale,cy-(lat-midY)*scale];
        const path=pts.map((p,i)=>(i?'L':'M')+project(p).map(v=>v.toFixed(2)).join(' ')).join(' ')+' Z';
        const offsets={A1:[41,-25],A2:[54,44],A3:[-35,-39],A4:[-48,29]};
        const labels=areaReferences().map(ref=>{
            const [x,y]=project([ref.longitude,ref.latitude]);
            const [dx,dy]=offsets[ref.candidate_id]||[0,-26];
            const active=ref.candidate_id===selectedCandidate;
            const left=dx<0;
            return `<g class="reference-fallback ${active?'active':''}" transform="translate(${x.toFixed(2)} ${y.toFixed(2)})" aria-label="Referensi area ${safe(ref.candidate_id)}: ${safe(ref.label)}">
                <circle r="3.6" fill="#2d5386" stroke="white" stroke-width="1.6"/>
                <line x1="0" y1="0" x2="${dx}" y2="${dy}" stroke="#5c708e" stroke-width="1.4"/>
                <g transform="translate(${dx},${dy})"><circle r="20" class="fallback-halo"/><circle r="14" class="fallback-dot"/><text y="4" text-anchor="middle" class="fallback-number">${safe(ref.candidate_id)}</text>
                <text x="${left?-23:23}" y="4" text-anchor="${left?'end':'start'}" class="fallback-label">${safe(ref.label)}</text></g>
            </g>`;
        }).join('');
        el.innerHTML=`<svg class="district-illustration" viewBox="0 0 ${width} ${height}" preserveAspectRatio="xMidYMid meet" role="img" aria-label="Batas rinci Jatinangor dan titik referensi landmark dari sumber publik. Jalan dan bangunan tidak digambar dalam mode offline.">
            <rect width="${width}" height="${height}" fill="#eef1f5"/>
            <path d="${path}" fill="#edf2ff" stroke="#fff" stroke-width="8" stroke-linejoin="round"/>
            <path d="${path}" fill="none" stroke="#2d5bd3" stroke-width="2.2" stroke-linejoin="round"/>
            <g transform="translate(${cx} ${cy-76})" text-anchor="middle"><text class="district-fallback-name">JATINANGOR</text><text class="district-fallback-subtitle" y="19">12 DESA · KABUPATEN SUMEDANG</text></g>
            ${labels}
        </svg>`;
    }
    // Konversi GeoJSON [lon,lat] menjadi Leaflet [lat,lon]; padding desktop menyediakan ruang bagi panel kandidat.
    function focusDistrict() {
        const ring=districtRing();
        if (!mapInstance || !ring || !window.L) return;
        const bounds=window.L.latLngBounds(ring.map(([lon,lat])=>[lat,lon]));
        const isDesktop=window.innerWidth>=1080;
        mapInstance.fitBounds(bounds.pad(.12),{animate:true,maxZoom:14,paddingTopLeft:isDesktop?[40,32]:[22,24],paddingBottomRight:isDesktop?[390,32]:[22,24]});
    }
    function addDistrictMask() {
        if (!mapInstance || !window.L || !districtRing()) return;
        const L=window.L, ring=districtRing().map(([lon,lat])=>[lat,lon]);
        // Leaflet polygon: the second ring is a hole, preserving full color INSIDE Jatinangor.
        const outer=[[-20,90],[-20,135],[12,135],[12,90]];
        boundaryMask=L.polygon([outer,ring],{stroke:false,fillColor:'#566577',fillOpacity:mapMasked ? .43 : .08,interactive:false,fillRule:'evenodd',pane:'overlayPane'}).addTo(mapInstance);
        L.polyline(ring,{color:'#ffffff',weight:8,opacity:.98,interactive:false}).addTo(mapInstance);
        boundaryLayer=L.polygon(ring,{color:'#275bdf',weight:3,opacity:1,fillColor:'#4b7be5',fillOpacity:.09,interactive:false}).addTo(mapInstance);
        focusDistrict();
    }
    function basemapStatus(message, level = '') {
        const el=document.getElementById('basemap-status');
        if (el) { el.textContent=message;el.dataset.level=level; }
    }
    function activateBasemap() {
        const stage=document.getElementById('map-stage');
        if(stage)stage.classList.add('has-basemap');
        basemapStatus('Peta jalan tersambung', 'online');
    }
    // Urutan degradasi: vector OpenFreeMap, raster OSM, kemudian outline lokal jika tile tidak tersedia.
    function addBasemap() {
        if(!mapInstance || !window.L)return;
        const L=window.L;
        const useVector=mapStyle==='vector' && typeof L.maplibreGL==='function';
        if(mapLoadTimer){clearTimeout(mapLoadTimer);mapLoadTimer=null;}
        if(activeBasemap){try{mapInstance.removeLayer(activeBasemap);}catch{}activeBasemap=null;}
        if(vectorAttribution){mapInstance.attributionControl.removeAttribution('&copy; OpenFreeMap / OpenMapTiles / OpenStreetMap contributors');vectorAttribution=false;}
        document.getElementById('map-stage')?.classList.remove('has-basemap');
        basemapStatus('Memuat detail jalan…');
        if(useVector){
            let loaded=false;
            try{
                const vector=L.maplibreGL({style:'https://tiles.openfreemap.org/styles/positron'});
                activeBasemap=vector.addTo(mapInstance);
                mapInstance.attributionControl.addAttribution('&copy; OpenFreeMap / OpenMapTiles / OpenStreetMap contributors');
                vectorAttribution=true;
                const gl=vector.getMaplibreMap();
                if(gl){
                    gl.on('load',()=>{if(activeBasemap===vector){loaded=true;activateBasemap();}});
                    gl.on('error',()=>{if(activeBasemap===vector&&!loaded)fallbackToStreets('Layanan peta minimal tidak tersedia. Menggunakan peta jalan.');});
                }
                // Timeout dan pemeriksaan activeBasemap mencegah callback layer lama mengganti layer yang baru dipilih.
                mapLoadTimer=setTimeout(()=>{if(activeBasemap===vector&&!loaded)fallbackToStreets('Peta minimal lambat merespons. Beralih ke peta jalan.');},9000);
            }catch(e){fallbackToStreets('Peta minimal tidak dapat dijalankan. Menggunakan peta jalan.');}
        }else{
            fallbackToStreets(mapStyle==='vector' ? 'Mode minimal memerlukan WebGL. Menggunakan peta jalan.' : 'Memuat peta jalan OpenStreetMap.');
        }
    }
    // Jika tile raster juga gagal, pertahankan ilustrasi batas lokal dan tampilkan status offline.
    function fallbackToStreets(reason) {
        if(!mapInstance || !window.L)return;
        if(mapLoadTimer){clearTimeout(mapLoadTimer);mapLoadTimer=null;}
        if(activeBasemap){try{mapInstance.removeLayer(activeBasemap);}catch{}activeBasemap=null;}
        if(vectorAttribution){mapInstance.attributionControl.removeAttribution('&copy; OpenFreeMap / OpenMapTiles / OpenStreetMap contributors');vectorAttribution=false;}
        basemapStatus(reason);
        const L=window.L;
        const raster=L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{
            maxZoom:19,crossOrigin:true,
            attribution:'&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap contributors</a>'
        });
        activeBasemap=raster;
        let total=0,errors=0,loaded=false;
        raster.on('tileload',()=>{if(activeBasemap===raster&&!loaded){loaded=true;activateBasemap();}});
        raster.on('tileerror',()=>{if(activeBasemap!==raster||loaded)return;errors++;if(errors>=3)basemapStatus('Peta jalan tidak dapat dimuat. Tersedia pratinjau batas wilayah.', 'offline');});
        raster.addTo(mapInstance);
        mapLoadTimer=setTimeout(()=>{if(activeBasemap===raster&&!loaded)basemapStatus('Peta jalan belum tersambung. Periksa koneksi internet.', 'offline');},8000);
    }
    function initMap() {
        const target=document.getElementById('map');
        if(!target) return;
        renderBoundaryIllustration();
        document.getElementById('map-stage')?.classList.toggle('map-bright', !mapMasked);
        if(!districtRing()) {basemapStatus('Geometri wilayah tidak tersedia.', 'offline');return;}
        if(!window.L) {
            target.setAttribute('aria-label','Pratinjau batas wilayah; layanan peta jalan tidak tersedia.');
            target.style.pointerEvents='none';
            basemapStatus('Peta jalan membutuhkan koneksi internet; batas kecamatan tetap tersedia.', 'offline');
            return;
        }
        const L=window.L;
        mapInstance=L.map(target,{scrollWheelZoom:false,zoomControl:false,attributionControl:true,preferCanvas:false,minZoom:10}).setView([-6.929,107.774],13);
        L.control.zoom({position:'bottomleft'}).addTo(mapInstance);
        addBasemap();
        addDistrictMask();
        // Reference-area markers are public landmarks and are never stored as surveyed JPO points.
        areaReferences().forEach(ref=>{
            if(!Number.isFinite(ref.latitude)||!Number.isFinite(ref.longitude)||!insideDistrict(ref.latitude,ref.longitude))return;
            const offsets={A1:[27,-25],A2:[34,27],A3:[-25,-24],A4:[-28,25]};
            const [dx,dy]=offsets[ref.candidate_id]||[0,0];
            const markerHTML=`<span class="reference-origin"></span><svg aria-hidden="true" class="reference-tether" viewBox="0 0 104 104"><line x1="52" y1="52" x2="${52+dx}" y2="${52+dy}"/></svg><span class="reference-marker ${ref.candidate_id===selectedCandidate?'selected':''}" style="left:${34+dx}px;top:${34+dy}px">${safe(ref.candidate_id)}</span>`;
            const marker=L.marker([ref.latitude,ref.longitude],{
                icon:L.divIcon({className:'reference-marker-wrap',html:markerHTML,iconSize:[104,104],iconAnchor:[52,52]}),
                zIndexOffset:100
            }).addTo(mapInstance);
            const source=`<a href="${safe(ref.source)}" target="_blank" rel="noopener noreferrer">Lihat sumber koordinat landmark</a>`;
            marker.bindPopup(`<div class="landmark-popup"><strong>${safe(ref.candidate_id)} · ${safe(ref.label)}</strong><p>${safe(ref.precision)}. ${safe(ref.method)}</p>${source}</div>`);
            marker.on('click',()=>{
                selectedCandidate=ref.candidate_id;
                document.querySelectorAll('[data-candidate-row]').forEach(el=>el.classList.toggle('selected',el.dataset.candidateRow===ref.candidate_id));
                document.querySelectorAll('.reference-marker').forEach(el=>el.classList.toggle('selected',el.textContent===ref.candidate_id));
            });
        });
        // Marker crossing hanya dibuat dari koordinat yang ditandai terverifikasi di database, terpisah dari landmark.
        const verified=state.candidates.filter(c=>c.coordinate_verified&&Number.isFinite(c.latitude)&&Number.isFinite(c.longitude));
        verified.forEach(c=>{
            const marker=L.marker([c.latitude,c.longitude],{icon:L.divIcon({className:'map-marker-wrap',html:`<span class="map-pin" data-label="${safe(c.id)}"></span>`,iconSize:[45,43],iconAnchor:[22,42]})}).addTo(mapInstance);
            marker.bindPopup(`<div class="map-popup-title">${safe(c.label)}</div><div class="map-popup-source">${safe(c.coordinate_source)}</div>`);
            marker.on('click',()=>{activePinCandidate=null;selectedCandidate=c.id;});
        });
        mapInstance.on('click', e=>{
            if(!activePinCandidate) return;
            if(!insideDistrict(e.latlng.lat,e.latlng.lng)){
                toast('Titik berada di luar batas visual Jatinangor. Pilih area di dalam kecamatan, atau verifikasi geometri terlebih dahulu.',true);
                return;
            }
            const candidate=activePinCandidate;activePinCandidate=null;
            document.getElementById('map-stage')?.classList.remove('map-picking');
            openCandidate(candidate,e.latlng.lat,e.latlng.lng);
        });
    }
    function openGuide() {
        const steps=[
            ['Buat skenario', `Gunakan seed 202611 dan katalog asli paper. Workspace akan diisi ${state.readiness.expected} nilai dan penilaian pakar berlabel simulasi. Data lama tergantikan.`],
            ['Baca data dan bobot', 'Buka Data penelitian untuk melihat setiap satuan, lalu Penilaian pakar untuk melihat matriks perbandingan.'],
            ['Hitung ranking awal', 'Buka Pemeringkatan, klik Jalankan perhitungan. Hasilnya hanya prioritas kajian berdasarkan skenario.'],
            ['Uji perubahan observasi', 'Pada Observasi, buat catatan agregat simulasi untuk salah satu kandidat, simpan lalu Terapkan. Hasil ranking sebelumnya menjadi tidak mutakhir.'],
            ['Hitung ulang dan audit', 'Jalankan TOPSIS lagi, bandingkan perubahan dan unduh data di Riwayat & sumber.']
        ];
        open(`<div class="guide-eyebrow">Panduan penggunaan</div><h2>Mencoba DSS dari awal sampai selesai</h2><p>Alur ini memeragakan fungsi software tanpa menyatakan bahwa pengukuran Jatinangor telah dilakukan.</p><ol class="guide-list">${steps.map(([title,desc])=>`<li><b>${title}</b><span>${desc}</span></li>`).join('')}</ol><div class="guide-warning">Peta menunjukkan pin referensi landmark; bukan koordinat titik JPO. Setelah survei, titik crossing yang diverifikasi ditampilkan sebagai kategori berbeda.</div><div class="form-actions guide-actions"><button type="button" class="btn secondary" data-action="close-modal">Tutup</button><button type="button" class="btn primary" data-action="go-demo">Mulai dari skenario uji</button></div>`);
    }
    function open(html) {
        const body = document.getElementById('modal-content');
        body.innerHTML = `<div class="modal-inner">${html}</div>`;
        // Modal fields are generated dynamically; connect each visible label to
        // its input for screen-reader and click-to-focus support.
        body.querySelectorAll('.field').forEach((field, index) => {
            const label=field.querySelector(':scope > label:not(.check)');
            const control=field.querySelector(':scope > input, :scope > select, :scope > textarea');
            if(label && control && !label.htmlFor) {
                if(!control.id)control.id=`dialog-field-${index}`;
                label.htmlFor=control.id;
            }
        });
        if (!modal.open) modal.showModal();
    }
    function close() { modal.close(); }
    // Kandidat dapat berubah tanpa mengubah struktur navigasi; penghapusan data dependen dikonfirmasi sebelum API dipanggil.
    function openCandidateManager() {
        const locked=mode()==='synthetic';
        const rows=state.candidates.map(c=>`<li><b>${safe(c.id)} · ${safe(c.label)}</b> ${button('delete-candidate','Hapus','ghost small',`data-id="${safe(c.id)}" ${locked || state.candidates.length<=2 ? 'disabled' : ''}`)}</li>`).join('');
        open(`<h2>Kelola kandidat</h2><p>Minimal dua alternatif untuk TOPSIS. Penghapusan kandidat juga menghapus pengukuran dan observasinya; riwayat perhitungan sebelumnya dipertahankan.</p><ul class="analysis-list">${rows}</ul><form id="candidate-create-form"><div class="field"><label>Nama titik baru</label><input name="label" minlength="3" maxlength="110" required ${locked?'disabled':''}></div><div class="form-actions">${button('close-modal','Tutup')}<button class="btn" type="submit" ${locked?'disabled':''}>Tambah kandidat</button></div></form>${locked?'<p class="note">Kosongkan data sintetis sebelum mengubah kandidat.</p>':''}`);
        document.getElementById('candidate-create-form').addEventListener('submit',async e=>{
            e.preventDefault();
            const label=new FormData(e.currentTarget).get('label');
            if(await mutate('/candidates','POST',{label},'Kandidat ditambahkan.'))openCandidateManager();
        });
    }
    async function saveCriteria(criteria) {
        if(await mutate('/criteria','PUT',{criteria,confirm:'REPLACE_CRITERIA'},'Konfigurasi kriteria disimpan.'))openCriteriaManager();
    }
    // Perubahan katalog terkunci setelah data penelitian ada; backend juga memeriksa kondisi tersebut dan batas RI.
    function openCriteriaManager() {
        const locked=mode()!=='empty';
        const rows=state.criteria.map(c=>`<li><b>${safe(c.code)} · ${safe(c.label)}</b> ${button('delete-criterion','Hapus','ghost small',`data-code="${safe(c.code)}" ${locked?'disabled':''}`)}</li>`).join('');
        const groups=state.groups.map((g,i)=>[i,g]);
        open(`<h2>Kelola kriteria</h2><p>Lima kelompok paper tetap digunakan. Setiap kelompok memerlukan 1–9 subkriteria. Ekspor dan kosongkan data sebelum mengubah konfigurasi; kode asli paper tidak dapat didefinisikan ulang.</p><ul class="analysis-list">${rows}</ul><form id="criterion-create-form" class="grid-form"><div class="field wide"><label>Kelompok</label><select name="group_index" ${locked?'disabled':''}>${selectOptions(groups,0)}</select></div><div class="field wide"><label>Nama indikator baru</label><input name="label" minlength="3" maxlength="160" required ${locked?'disabled':''}></div><div class="field"><label>Satuan</label><input name="unit" maxlength="60" required ${locked?'disabled':''}></div><div class="field"><label>Arah prioritas</label><select name="direction" ${locked?'disabled':''}>${selectOptions([['Benefit','Benefit'],['Cost','Cost']],'Benefit')}</select></div><div class="field wide"><label>Definisi dan metode pengukuran</label><textarea name="definition" minlength="8" maxlength="1000" required ${locked?'disabled':''}></textarea></div><div class="field wide form-actions">${button('restore-criteria','Pulihkan katalog paper','secondary',locked?'disabled':'')}${button('close-modal','Tutup')}<button class="btn" type="submit" ${locked?'disabled':''}>Tambah indikator</button></div></form>`);
        document.getElementById('criterion-create-form').addEventListener('submit',async e=>{
            e.preventDefault();
            const f=new FormData(e.currentTarget),group_index=Number(f.get('group_index'));
            // Jangan gunakan ulang kode asli paper untuk definisi baru, termasuk kode bawaan yang sedang tidak aktif.
            const reserved=new Set([...state.criteria,...(state.paper_criteria||[])].map(c=>c.code));
            let n=1;while(reserved.has(`C${group_index+1}.${n}`)&&n<100)n++;
            if(n===100){toast('Kode indikator tidak tersedia.',true);return;}
            await saveCriteria([...state.criteria,{code:`C${group_index+1}.${n}`,group_index,label:f.get('label'),unit:f.get('unit'),direction:f.get('direction'),definition:f.get('definition')}]);
        });
    }
    // Baca file UTF-8 di browser lalu kirim teks ke API. Validasi baris dan transaksi ada di backend, bukan hanya accept='.csv'.
    function openCSVImport() {
        open(`<h2>Impor pengukuran CSV</h2><p>Gunakan header dari CSV pengukuran. Hanya baris berlabel field yang diterima. Seluruh impor dibatalkan jika ada baris salah; nilai masuk sebagai draft dan perlu diperiksa kembali. Pasangan kandidat dan kriteria yang sudah ada akan diperbarui.</p><form id="csv-import-form"><div class="field"><label>File CSV UTF-8</label><input name="file" type="file" accept=".csv,text/csv" required></div><div class="form-actions">${button('close-modal','Batal')}<button class="btn" type="submit">Impor sebagai draft</button></div></form>`);
        document.getElementById('csv-import-form').addEventListener('submit',async e=>{
            e.preventDefault();
            const file=new FormData(e.currentTarget).get('file');
            if(!file?.size||file.size>2000000){toast('File CSV kosong atau melebihi 2 MB.',true);return;}
            if(!window.confirm('Impor CSV dan perbarui pengukuran yang memiliki pasangan kandidat/kriteria sama?'))return;
            if(await mutate('/import/measurements.csv','POST',{csv_text:await file.text(),confirm:'IMPORT_FIELD_MEASUREMENTS'},'CSV diimpor sebagai draft.'))close();
        });
    }
    // Pemilihan titik dari peta mengisi draft form; menyimpan form dan status verifikasi tetap tindakan eksplisit.
    function openCandidate(id, latitude, longitude) {
        const c = cById(id);
        if (!c)
            return;
        open(`<h2>${safe(c.id)} · Detail kandidat</h2><p>Masukkan titik penyeberangan yang sudah diperiksa. Pin referensi di peta bukan koordinat survei.</p><form id="candidate-form" class="grid-form"><input type="hidden" name="candidate_id" value="${safe(id)}"><div class="field wide"><label>Nama titik / ruas</label><input name="label" value="${safe(c.label)}" required minlength="3"></div><div class="field"><label>Lintang</label><input name="latitude" type="number" step="any" min="-90" max="90" value="${latitude ?? c.latitude ?? ''}"></div><div class="field"><label>Bujur</label><input name="longitude" type="number" step="any" min="-180" max="180" value="${longitude ?? c.longitude ?? ''}"></div><div class="field wide"><label>Sumber koordinat (wajib jika diverifikasi)</label><input name="coordinate_source" maxlength="500" placeholder="Survei GPS / tautan OpenStreetMap / catatan lapangan" value="${safe(c.coordinate_source || '')}"></div><div class="field wide"><label>Catatan lokasi (opsional)</label><textarea name="note" maxlength="700">${safe(c.note || '')}</textarea></div><div class="field wide verification-group"><span class="field-heading">Status verifikasi</span><label class="check"><input type="checkbox" name="identity_verified" ${c.identity_verified ? 'checked' : ''}><span>Nama dan definisi titik sudah dikonfirmasi tim</span></label><label class="check"><input type="checkbox" name="coordinate_verified" ${c.coordinate_verified ? 'checked' : ''}><span>Saya telah memeriksa titik dan sumber koordinatnya</span></label></div><div class="field wide form-actions candidate-form-actions"><button type="button" class="btn secondary" data-action="close-modal">Batal</button><button type="button" class="btn secondary" data-action="start-pick" data-id="${safe(id)}">Pilih titik di peta</button><button type="submit" class="btn">Simpan kandidat</button></div></form>`);
        document.getElementById('candidate-form').addEventListener('submit', async (e) => {
            e.preventDefault();
            const x = new FormData(e.currentTarget);
            const lat = x.get('latitude'), lon = x.get('longitude');
            const data = { label: x.get('label'), latitude: lat !== '' ? Number(lat) : null, longitude: lon !== '' ? Number(lon) : null, coordinate_source: x.get('coordinate_source') || null, note: x.get('note'), identity_verified: x.has('identity_verified'), coordinate_verified: x.has('coordinate_verified') };
            if (await mutate(`/candidates/${encodeURIComponent(id)}`, 'PUT', data, 'Kandidat diperbarui.'))
                close();
        });
    }
    // Batas input HTML membantu UX, tetapi server memeriksa satuan/domain dan hubungan C2.1-C2.2 sebelum menyimpan.
    function openMeasurement(id, code) {
        const c = cById(id);
        const crit = state.criteria.find(x => x.code === code), r = dataMap().get(id + '|' + code);
        const ordinal = code === 'C4.2' || code === 'C4.3';
        const integer = ordinal || ['C1.1', 'C1.3', 'C1.4', 'C2.1', 'C2.2'].includes(code);
        open(`<h2>${safe(code)} · ${safe(crit.label)}</h2><p>${safe(c.label)} · ${safe(crit.definition)}</p><form id="measurement-form" class="grid-form"><div class="field"><label>Nilai (${safe(crit.unit)})</label><input type="number" name="value" min="${code === 'C1.4' || ordinal ? 1 : 0}" ${ordinal ? 'max="5"' : ''} step="${integer ? 1 : 'any'}" value="${r?.value ?? ''}" required ${mode() === 'synthetic' ? 'disabled' : ''}></div><div class="field"><label>Arah prioritas</label><input value="${safe(crit.direction)}" disabled></div><div class="field wide"><label>Asal data / instrumen</label><textarea name="source" required maxlength="1000" ${mode() === 'synthetic' ? 'disabled' : ''}>${safe(r?.source || '')}</textarea></div><div class="field wide"><label>Periode, cakupan atau metode</label><input name="period" maxlength="200" value="${safe(r?.period || '')}" required ${mode() === 'synthetic' ? 'disabled' : ''}></div><div class="field wide"><label class="check"><input type="checkbox" name="checked" ${r?.checked ? 'checked' : ''} ${mode() === 'synthetic' ? 'disabled' : ''}><span>Satuan, periode, dan sumber sudah ditinjau</span></label></div><div class="field wide form-actions"><button type="button" class="btn secondary" data-action="close-modal">Tutup</button>${mode() !== 'synthetic' ? '<button type="submit" class="btn">Simpan data</button>' : ''}</div></form>`);
        document.getElementById('measurement-form').addEventListener('submit', async (e) => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            if (await mutate('/measurements', 'PUT', { candidate_id: id, code, value: Number(f.get('value')), source: f.get('source'), period: f.get('period'), checked: f.has('checked') }, 'Data di basis data diperbarui.'))
                close();
        });
    }
    // Seed dapat direproduksi. Konfirmasi ini mengganti pengukuran, judgment, observasi dan hasil workspace.
    function openDemo() {
        open(`<h2>Skenario demonstrasi</h2><p>Mengganti seluruh data, bobot, dan hasil sebelumnya. Angka dibuat dengan seed deterministik dan seluruhnya ditandai sebagai sintetis. Tidak merepresentasikan lokasi nyata.</p><form id="demo-form"><div class="field"><label>Seed simulasi (untuk reproduksi)</label><input name="seed" type="number" min="1" max="999999" value="202611" required></div><div class="form-actions"><button class="btn secondary" type="button" data-action="close-modal">Batal</button><button class="btn" type="submit">Buat dataset sintetis</button></div></form>`);
        document.getElementById('demo-form').addEventListener('submit', async (e) => { e.preventDefault(); const seed = Number(new FormData(e.currentTarget).get('seed')); if (await mutate('/workspace/demo', 'POST', { seed, confirm: 'REPLACE_WORKSPACE_WITH_SYNTHETIC' }, 'Dataset sintetis dimuat dari generator terulang.'))
            close(); });
    }
    async function saveObservation(e) {
        e.preventDefault();
        const f = new FormData(e.currentTarget);
        const v = f.get('speed_kmh');
        const input = { candidate_id: f.get('candidate_id'), pedestrians_hour: Number(f.get('pedestrians_hour')), peak_15min: Number(f.get('peak_15min')), vehicles_hour: Number(f.get('vehicles_hour')), speed_kmh: v !== '' ? Number(v) : null, calibrated: f.has('calibrated'), source: f.get('source'), period: f.get('period') };
        await mutate('/observations', 'POST', input, 'Observasi tercatat. Klik Terapkan untuk pembaruan nilai.');
    }
    // Kirim pasangan beserta level dan indeks, termasuk null untuk menghapus judgment. CR dihitung oleh server.
    async function saveJudgments() {
        if (!selectedExpert) {
            toast('Tambahkan penilai dahulu.', true);
            return;
        }
        const selects = [...view.querySelectorAll('[data-pair-i]')];
        const pairs = selects.map(x => ({ level: selectedLevel, i: Number(x.dataset.pairI), j: Number(x.dataset.pairJ), intensity: x.value === '' ? null : Number(x.value) }));
        if (!await mutate('/judgments', 'PUT', { expert_id: Number(selectedExpert), pairs }))
            return;
        const st = statusFor(Number(selectedExpert))?.levels.find(l => l.level === selectedLevel);
        if (!st || !st.complete) toast(`Penilaian disimpan (${st ? st.filled : 0} dari ${st ? st.total : pairs.length} terisi).`);
        else if (st.consistent) toast(`Matriks ${levelNames[selectedLevel]} lengkap dan konsisten (CR ${pct(st.cr)}).`);
        else toast(`Matriks disimpan, tetapi CR ${pct(st.cr)} melebihi 10%. Tinjau ulang perbandingan sebelum menghitung.`, true);
    }
    async function openAddExpert() {
        open('<h2>Tambahkan penilai</h2><p>Gunakan identitas penilai yang sebenarnya, bukan nilai simulasi. Penilaian tidak otomatis lengkap.</p><form id="expert-form"><div class="field"><label>Nama atau kode penilai</label><input name="name" minlength="3" maxlength="90" required></div><div class="form-actions"><button class="btn secondary" type="button" data-action="close-modal">Batal</button><button type="submit" class="btn">Tambahkan</button></div></form>');
        document.getElementById('expert-form').addEventListener('submit', async (e) => { e.preventDefault(); const name = new FormData(e.currentTarget).get('name'); if (await mutate('/experts', 'POST', { name }, 'Penilai ditambahkan.')) {
            selectedExpert = state.experts.at(-1).id;
            close();
            render();
        } });
    }
    function download() { window.location.href = '/api/export'; }
    function downloadCSV() { window.location.href = '/api/export/measurements.csv'; }
    // Event delegation menjaga tombol hasil render dinamis tetap berfungsi tanpa memasang listener klik per tombol.
    async function onAction(event) {
        const target = event.target.closest('[data-action], [data-screen]');
        if (!target)
            return;
        if (target.dataset.screen) {
            screen = target.dataset.screen;
            render();
            window.scrollTo(0, 0);
            return;
        }
        const action = target.dataset.action;
        if(action==='manage-candidates')openCandidateManager();
        else if(action==='manage-criteria')openCriteriaManager();
        else if(action==='import-csv')openCSVImport();
        else if(action==='delete-candidate'){
            if(window.confirm('Hapus kandidat beserta pengukuran dan observasinya?') && await mutate(`/candidates/${encodeURIComponent(target.dataset.id)}`,'DELETE',null,'Kandidat dihapus.'))openCandidateManager();
        }
        else if(action==='delete-criterion'){
            if(window.confirm('Hapus indikator ini dari konfigurasi aktif?'))await saveCriteria(state.criteria.filter(c=>c.code!==target.dataset.code));
        }
        else if(action==='restore-criteria'){
            if(state.paper_criteria && window.confirm('Pulihkan seluruh definisi asli paper?'))await saveCriteria(state.paper_criteria);
        }
        else if (action === 'edit-candidate')
            openCandidate(target.dataset.id);
        else if (action === 'edit-measurement')
            openMeasurement(target.dataset.id, target.dataset.code);
        else if (action === 'select-candidate') {
            selectedCandidate = target.dataset.id;
            render();
        }
        else if(action === 'go-demo') { close();openDemo(); }
        else if(action === 'start-pick') {
            if(!window.L || !districtRing()) { toast('Pemilihan lewat peta memerlukan Leaflet dan geometri kecamatan. Isi koordinat manual setelah verifikasi sumber.',true);return; }
            const id=target.dataset.id;
            if(!cById(id)) return;
            close();screen='overview';activePinCandidate=id;render();
            document.getElementById('map-stage')?.classList.add('map-picking');
            toast('Pilih titik penyeberangan di dalam Jatinangor. Hasilnya masih draf sampai sumber koordinat dikonfirmasi.');
        }
        else if (action === 'inspect-candidate') {
            const c=cById(target.dataset.id);
            if(!c)return;
            selectedCandidate=c.id;
            document.querySelectorAll('[data-candidate-row]').forEach(el=>el.classList.toggle('selected',el.dataset.candidateRow===c.id));
            const ref=referenceFor(c.id);
            document.querySelectorAll('.reference-marker').forEach(el=>el.classList.toggle('selected',el.textContent===c.id));
            renderBoundaryIllustration();
            if(mapInstance&&c.coordinate_verified&&Number.isFinite(c.latitude)&&Number.isFinite(c.longitude))mapInstance.flyTo([c.latitude,c.longitude],Math.max(mapInstance.getZoom(),15),{duration:0.7});
            else if(mapInstance&&ref)mapInstance.flyTo([ref.latitude,ref.longitude],Math.max(mapInstance.getZoom(),15),{duration:0.7});
            else toast('Koordinat belum tersedia. Referensi landmark bukan titik penyeberangan.');
        }
        else if (action === 'map-style') {
            mapStyle=target.dataset.style==='streets'?'streets':'vector';
            document.querySelectorAll('[data-action="map-style"]').forEach(el=>el.setAttribute('aria-pressed',String(el.dataset.style===mapStyle)));
            addBasemap();
        }
        else if (action === 'focus-region') {
            focusDistrict();
        }
        else if (action === 'toggle-mask') {
            mapMasked = !mapMasked;
            if (boundaryMask) boundaryMask.setStyle({fillOpacity:mapMasked ? .43 : .08});
            const el=document.getElementById('toggle-mask');
            if(el){el.textContent=mapMasked?'Redupkan luar':'Tampilkan luar';el.setAttribute('aria-pressed',String(mapMasked));}
            document.getElementById('map-stage')?.classList.toggle('map-bright', !mapMasked);
        }
        else if (action === 'open-demo')
            openDemo();
        else if (action === 'close-modal')
            close();
        else if (action === 'clear') {
            if (window.confirm('Hapus semua pengukuran, bobot, observasi, dan hasil dalam workspace lokal ini? Unduh JSON lebih dahulu bila diperlukan.'))
                await mutate('/workspace/clear', 'POST', { confirm: 'CLEAR_ALL_RESEARCH_DATA' }, 'Workspace dikosongkan.');
        }
        else if (action === 'add-expert')
            openAddExpert();
        else if (action === 'pick-matrix') {
            selectedExpert = Number(target.dataset.expert);
            selectedLevel = target.dataset.level;
            render();
        }
        else if (action === 'remove-expert') {
            const e = state.experts.find(x => x.id === Number(target.dataset.id));
            if (e && window.confirm(`Hapus penilai "${e.name}" beserta seluruh perbandingannya? Tindakan ini tercatat di riwayat.`))
                await mutate(`/experts/${e.id}`, 'DELETE', null, 'Penilai dihapus.');
        }
        else if (action === 'save-judgments')
            saveJudgments();
        else if (action === 'run-ranking')
            await mutate('/rankings', 'POST', {}, 'Perhitungan dan snapshot disimpan.');
        else if (action === 'apply-observation')
            await mutate(`/observations/${target.dataset.id}/apply`, 'POST', {}, 'Nilai diperbarui; jalankan TOPSIS kembali untuk membandingkan.');
        else if (action === 'export')
            download();
        else if (action === 'export-csv')
            downloadCSV();
    }
    document.addEventListener('click', onAction);
    modal.addEventListener('click', event => { if (event.target === modal)
        close(); });
    document.getElementById('export-global').addEventListener('click', download);
    document.getElementById('help-guide').addEventListener('click', openGuide);
    // Workspace dan geometri diminta paralel. Workspace wajib berhasil; kegagalan peta tidak menghalangi analisis data.
    async function start() {
        try {
            const result = await Promise.allSettled([request('/workspace'),request('/geography/jatinangor')]);
            if(result[0].status !== 'fulfilled') throw result[0].reason;
            state=result[0].value;
            geography=result[1].status === 'fulfilled' ? result[1].value : null;
            render();
        }
        catch (err) {
            view.innerHTML = `<div class="head"><div><h1>Layanan belum berjalan</h1><p class="subheading">${safe(err.message)}</p><p class="note">Mulai dengan <code>python -m uvicorn server.app:app --host 127.0.0.1 --port 8000</code>, kemudian buka http://127.0.0.1:8000.</p></div></div>`;
            document.getElementById('api-status').className = 'connection offline';
            document.getElementById('api-status').textContent = 'API tidak tersambung';
        }
    }
    start();
})();
