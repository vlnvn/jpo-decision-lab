'use strict';
const openGuide = function openGuide() {
    const steps=[
        ['Buat skenario', `Gunakan seed 202611 dan katalog asli paper. Workspace akan diisi ${state.readiness.expected} nilai dan penilaian pakar berlabel simulasi. Data lama tergantikan.`],
        ['Baca data dan bobot', 'Buka Data penelitian untuk melihat setiap satuan, lalu Penilaian pakar untuk melihat matriks perbandingan.'],
        ['Hitung ranking awal', 'Buka Pemeringkatan, klik Jalankan perhitungan. Hasilnya hanya prioritas kajian berdasarkan skenario.'],
        ['Uji perubahan observasi', 'Pada Observasi, buat catatan agregat simulasi untuk salah satu kandidat, simpan lalu Terapkan. Hasil ranking sebelumnya menjadi tidak mutakhir.'],
        ['Hitung ulang dan audit', 'Jalankan TOPSIS lagi, bandingkan perubahan dan unduh data di Riwayat & sumber.']
    ];
    open(`<div class="guide-eyebrow">Panduan penggunaan</div><h2>Mencoba DSS dari awal sampai selesai</h2><p>Alur ini memeragakan fungsi software tanpa menyatakan bahwa pengukuran Jatinangor telah dilakukan.</p><ol class="guide-list">${steps.map(([title,desc])=>`<li><b>${title}</b><span>${desc}</span></li>`).join('')}</ol><div class="guide-warning">Peta menunjukkan pin referensi landmark; bukan koordinat titik JPO. Setelah survei, titik crossing yang diverifikasi ditampilkan sebagai kategori berbeda.</div><div class="form-actions guide-actions"><button type="button" class="btn secondary" data-action="close-modal">Tutup</button><button type="button" class="btn primary" data-action="go-demo">Mulai dari skenario uji</button></div>`);
}
const open = function open(html) {
    const body = byId('modal-content');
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
const close = function close() { modal.close(); }
const onSubmit = function onSubmit(id, handler) {
    byId(id).onsubmit = event => {
        event.preventDefault();
        return handler(new FormData(event.currentTarget));
    };
}
const saveForm = function saveForm(id, path, method, data, message, done = close) {
    onSubmit(id, async f => {
        if (await mutate(path, method, data(f), message)) done();
    });
}
// Kandidat dapat berubah tanpa mengubah struktur navigasi; penghapusan data dependen dikonfirmasi sebelum API dipanggil.
const openCandidateManager = function openCandidateManager() {
    const locked=mode()==='synthetic';
    const rows=state.candidates.map(c=>`<li><b>${safe(c.id)} · ${safe(c.label)}</b> ${button('delete-candidate','Hapus','ghost small',`data-id="${safe(c.id)}" ${locked || state.candidates.length<=2 ? 'disabled' : ''}`)}</li>`).join('');
    open(`<h2>Kelola kandidat</h2><p>Minimal dua alternatif untuk TOPSIS. Penghapusan kandidat juga menghapus pengukuran dan observasinya; riwayat perhitungan sebelumnya dipertahankan.</p><ul class="analysis-list">${rows}</ul><form id="candidate-create-form"><div class="field"><label>Nama titik baru</label><input name="label" minlength="3" maxlength="110" required ${locked?'disabled':''}></div><div class="form-actions">${button('close-modal','Tutup')}<button class="btn" type="submit" ${locked?'disabled':''}>Tambah kandidat</button></div></form>${locked?'<p class="note">Kosongkan data sintetis sebelum mengubah kandidat.</p>':''}`);
    saveForm('candidate-create-form','/candidates','POST', f => ({label:f.get('label')}), 'Kandidat ditambahkan.', openCandidateManager);
}
const saveCriteria = async function saveCriteria(criteria) {
    if(await mutate('/criteria','PUT',{criteria,confirm:'REPLACE_CRITERIA'},'Konfigurasi kriteria disimpan.'))openCriteriaManager();
}
// Perubahan katalog terkunci setelah data penelitian ada; backend juga memeriksa kondisi tersebut dan batas RI.
const openCriteriaManager = function openCriteriaManager() {
    const locked=mode()!=='empty';
    const rows=state.criteria.map(c=>`<li><b>${safe(c.code)} · ${safe(c.label)}</b> ${button('delete-criterion','Hapus','ghost small',`data-code="${safe(c.code)}" ${locked?'disabled':''}`)}</li>`).join('');
    const groups=state.groups.map((g,i)=>[i,g]);
    open(`<h2>Kelola kriteria</h2><p>Lima kelompok paper tetap digunakan. Setiap kelompok memerlukan 1–9 subkriteria. Ekspor dan kosongkan data sebelum mengubah konfigurasi; kode asli paper tidak dapat didefinisikan ulang.</p><ul class="analysis-list">${rows}</ul><form id="criterion-create-form" class="grid-form"><div class="field wide"><label>Kelompok</label><select name="group_index" ${locked?'disabled':''}>${selectOptions(groups,0)}</select></div><div class="field wide"><label>Nama indikator baru</label><input name="label" minlength="3" maxlength="160" required ${locked?'disabled':''}></div><div class="field"><label>Satuan</label><input name="unit" maxlength="60" required ${locked?'disabled':''}></div><div class="field"><label>Arah prioritas</label><select name="direction" ${locked?'disabled':''}>${selectOptions([['Benefit','Benefit'],['Cost','Cost']],'Benefit')}</select></div><div class="field wide"><label>Definisi dan metode pengukuran</label><textarea name="definition" minlength="8" maxlength="1000" required ${locked?'disabled':''}></textarea></div><div class="field wide form-actions">${button('restore-criteria','Pulihkan katalog paper','secondary',locked?'disabled':'')}${button('close-modal','Tutup')}<button class="btn" type="submit" ${locked?'disabled':''}>Tambah indikator</button></div></form>`);
    onSubmit('criterion-create-form', async f => {
        const group_index = Number(f.get('group_index'));
        // Jangan gunakan ulang kode asli paper untuk definisi baru, termasuk kode bawaan yang sedang tidak aktif.
        const reserved=new Set([...state.criteria,...(state.paper_criteria||[])].map(c=>c.code));
        let n=1;while(reserved.has(`C${group_index+1}.${n}`)&&n<100)n++;
        if(n===100){toast('Kode indikator tidak tersedia.',true);return;}
        await saveCriteria([...state.criteria,{code:`C${group_index+1}.${n}`,group_index,label:f.get('label'),unit:f.get('unit'),direction:f.get('direction'),definition:f.get('definition')}]);
    });
}
// Baca file UTF-8 di browser lalu kirim teks ke API. Validasi baris dan transaksi ada di backend, bukan hanya accept='.csv'.
const openCSVImport = function openCSVImport() {
    open(`<h2>Impor pengukuran CSV</h2><p>Gunakan header dari CSV pengukuran. Hanya baris berlabel field yang diterima. Seluruh impor dibatalkan jika ada baris salah; nilai masuk sebagai draft dan perlu diperiksa kembali. Pasangan kandidat dan kriteria yang sudah ada akan diperbarui.</p><form id="csv-import-form"><div class="field"><label>File CSV UTF-8</label><input name="file" type="file" accept=".csv,text/csv" required></div><div class="form-actions">${button('close-modal','Batal')}<button class="btn" type="submit">Impor sebagai draft</button></div></form>`);
    onSubmit('csv-import-form', async f => {
        const file = f.get('file');
        if(!file?.size||file.size>2000000){toast('File CSV kosong atau melebihi 2 MB.',true);return;}
        if(!window.confirm('Impor CSV dan perbarui pengukuran yang memiliki pasangan kandidat/kriteria sama?'))return;
        if(await mutate('/import/measurements.csv','POST',{csv_text:await file.text(),confirm:'IMPORT_FIELD_MEASUREMENTS'},'CSV diimpor sebagai draft.'))close();
    });
}
// Pemilihan titik dari peta mengisi draft form; menyimpan form dan status verifikasi tetap tindakan eksplisit.
const openCandidate = function openCandidate(id, latitude, longitude) {
    const c = cById(id);
    if (!c)
        return;
    open(`<h2>${safe(c.id)} · Detail kandidat</h2><p>Masukkan titik penyeberangan yang sudah diperiksa. Pin referensi di peta bukan koordinat survei.</p><form id="candidate-form" class="grid-form"><input type="hidden" name="candidate_id" value="${safe(id)}"><div class="field wide"><label>Nama titik / ruas</label><input name="label" value="${safe(c.label)}" required minlength="3"></div><div class="field"><label>Lintang</label><input name="latitude" type="number" step="any" min="-90" max="90" value="${latitude ?? c.latitude ?? ''}"></div><div class="field"><label>Bujur</label><input name="longitude" type="number" step="any" min="-180" max="180" value="${longitude ?? c.longitude ?? ''}"></div><div class="field wide"><label>Sumber koordinat (wajib jika diverifikasi)</label><input name="coordinate_source" maxlength="500" placeholder="Survei GPS / tautan OpenStreetMap / catatan lapangan" value="${safe(c.coordinate_source || '')}"></div><div class="field wide"><label>Catatan lokasi (opsional)</label><textarea name="note" maxlength="700">${safe(c.note || '')}</textarea></div><div class="field wide verification-group"><span class="field-heading">Status verifikasi</span><label class="check"><input type="checkbox" name="identity_verified" ${c.identity_verified ? 'checked' : ''}><span>Nama dan definisi titik sudah dikonfirmasi tim</span></label><label class="check"><input type="checkbox" name="coordinate_verified" ${c.coordinate_verified ? 'checked' : ''}><span>Saya telah memeriksa titik dan sumber koordinatnya</span></label></div><div class="field wide form-actions candidate-form-actions"><button type="button" class="btn secondary" data-action="close-modal">Batal</button><button type="button" class="btn secondary" data-action="start-pick" data-id="${safe(id)}">Pilih titik di peta</button><button type="submit" class="btn">Simpan kandidat</button></div></form>`);
    onSubmit('candidate-form', async x => {
        const lat = x.get('latitude'), lon = x.get('longitude');
        const data = { label: x.get('label'), latitude: lat !== '' ? Number(lat) : null, longitude: lon !== '' ? Number(lon) : null, coordinate_source: x.get('coordinate_source') || null, note: x.get('note'), identity_verified: x.has('identity_verified'), coordinate_verified: x.has('coordinate_verified') };
        if (await mutate(`/candidates/${encodeURIComponent(id)}`, 'PUT', data, 'Kandidat diperbarui.'))
            close();
    });
}
// Batas input HTML membantu UX, tetapi server memeriksa satuan/domain dan hubungan C2.1-C2.2 sebelum menyimpan.
const openMeasurement = function openMeasurement(id, code) {
    const c = cById(id);
    const crit = state.criteria.find(x => x.code === code), r = dataMap().get(id + '|' + code);
    const ordinal = code === 'C4.2' || code === 'C4.3';
    const integer = ordinal || ['C1.1', 'C1.3', 'C1.4', 'C2.1', 'C2.2'].includes(code);
    open(`<h2>${safe(code)} · ${safe(crit.label)}</h2><p>${safe(c.label)} · ${safe(crit.definition)}</p><form id="measurement-form" class="grid-form"><div class="field"><label>Nilai (${safe(crit.unit)})</label><input type="number" name="value" min="${code === 'C1.4' || ordinal ? 1 : 0}" ${ordinal ? 'max="5"' : ''} step="${integer ? 1 : 'any'}" value="${r?.value ?? ''}" required ${mode() === 'synthetic' ? 'disabled' : ''}></div><div class="field"><label>Arah prioritas</label><input value="${safe(crit.direction)}" disabled></div><div class="field wide"><label>Asal data / instrumen</label><textarea name="source" required maxlength="1000" ${mode() === 'synthetic' ? 'disabled' : ''}>${safe(r?.source || '')}</textarea></div><div class="field wide"><label>Periode, cakupan atau metode</label><input name="period" maxlength="200" value="${safe(r?.period || '')}" required ${mode() === 'synthetic' ? 'disabled' : ''}></div><div class="field wide"><label class="check"><input type="checkbox" name="checked" ${r?.checked ? 'checked' : ''} ${mode() === 'synthetic' ? 'disabled' : ''}><span>Satuan, periode, dan sumber sudah ditinjau</span></label></div><div class="field wide form-actions"><button type="button" class="btn secondary" data-action="close-modal">Tutup</button>${mode() !== 'synthetic' ? '<button type="submit" class="btn">Simpan data</button>' : ''}</div></form>`);
    saveForm('measurement-form','/measurements','PUT', f => ({
        candidate_id:id, code, value:Number(f.get('value')), source:f.get('source'), period:f.get('period'), checked:f.has('checked')
    }), 'Data di basis data diperbarui.');
}
// Seed dapat direproduksi. Konfirmasi ini mengganti pengukuran, judgment, observasi dan hasil workspace.
const openDemo = function openDemo() {
    open(`<h2>Skenario demonstrasi</h2><p>Mengganti seluruh data, bobot, dan hasil sebelumnya. Angka dibuat dengan seed deterministik dan seluruhnya ditandai sebagai sintetis. Tidak merepresentasikan lokasi nyata.</p><form id="demo-form"><div class="field"><label>Seed simulasi (untuk reproduksi)</label><input name="seed" type="number" min="1" max="999999" value="202611" required></div><div class="form-actions"><button class="btn secondary" type="button" data-action="close-modal">Batal</button><button class="btn" type="submit">Buat dataset sintetis</button></div></form>`);
    saveForm('demo-form','/workspace/demo','POST', f => ({seed:Number(f.get('seed')),confirm:'REPLACE_WORKSPACE_WITH_SYNTHETIC'}), 'Dataset sintetis dimuat dari generator terulang.');
}
const saveObservation = async function saveObservation(e) {
    e.preventDefault();
    const f = new FormData(e.target);
    const v = f.get('speed_kmh');
    const input = { candidate_id: f.get('candidate_id'), pedestrians_hour: Number(f.get('pedestrians_hour')), peak_15min: Number(f.get('peak_15min')), vehicles_hour: Number(f.get('vehicles_hour')), speed_kmh: v !== '' ? Number(v) : null, calibrated: f.has('calibrated'), source: f.get('source'), period: f.get('period') };
    await mutate('/observations', 'POST', input, 'Observasi tercatat. Klik Terapkan untuk pembaruan nilai.');
}
// Kirim pasangan beserta level dan indeks, termasuk null untuk menghapus judgment. CR dihitung oleh server.
const saveJudgments = async function saveJudgments() {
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
const openAddExpert = function openAddExpert() {
    open('<h2>Tambahkan penilai</h2><p>Gunakan identitas penilai yang sebenarnya, bukan nilai simulasi. Penilaian tidak otomatis lengkap.</p><form id="expert-form"><div class="field"><label>Nama atau kode penilai</label><input name="name" minlength="3" maxlength="90" required></div><div class="form-actions"><button class="btn secondary" type="button" data-action="close-modal">Batal</button><button type="submit" class="btn">Tambahkan</button></div></form>');
    onSubmit('expert-form', async f => {
        if (await mutate('/experts','POST',{name:f.get('name')},'Penilai ditambahkan.')) {
            selectedExpert = state.experts.at(-1).id;
            close();
            render();
        }
    });
}
const download = function download() { window.location.href = '/api/export'; }
const downloadCSV = function downloadCSV() { window.location.href = '/api/export/measurements.csv'; }
// Event delegation menjaga tombol hasil render dinamis tetap berfungsi tanpa memasang listener klik per tombol.
