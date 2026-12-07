'use strict';
// Shared field markup keeps labels, validation and button styles consistent across dialogs.
const field = (label, control, wide = false) => `<div class="field${wide?' wide':''}"><label>${label}</label>${control}</div>`;
const submit = (label, attrs = '') => `<button class="btn" type="submit" ${attrs}>${safe(label)}</button>`;
const actions = (label, cancel = 'Batal', disabled = '', wide = false, extra = '') =>
    `<div class="${wide?'field wide ':''}form-actions">${extra}${button('close-modal',cancel)}${label?submit(label,disabled):''}</div>`;
// FormData contains strings. Convert only the explicitly declared numeric and boolean fields.
const formValues = (f, numbers = [], checks = [], nullable = []) => {
    const values = Object.fromEntries(f);
    for (const key of numbers) values[key] = Number(f.get(key));
    for (const key of checks) values[key] = f.has(key);
    for (const key of nullable) values[key] = f.get(key) === '' ? null : Number(f.get(key));
    return values;
};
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
/** Dialog specifications own presentation; the shared form handler owns submission.
 * Custom validators and API actions stay explicit in the feature below.
 */
const dialog = ({id, title, description, fields, controls, grid = false, before = '', after = ''}, handler) => {
    open(`<h2>${title}</h2><p>${description}</p>${before}<form id="${id}"${grid ? ' class="grid-form"' : ''}>${fields}${controls}</form>${after}`);
    byId(id).onsubmit = event => {
        event.preventDefault();
        return handler(new FormData(event.currentTarget));
    };
};
const saveDialog = (spec, path, method, payload, message, done = close) =>
    dialog(spec, async f => { if (await mutate(path, method, payload(f), message)) done(); });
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
const openCandidateManager = () => {
    const locked = mode() === 'synthetic';
    const rows = state.candidates.map(c => `<li><b>${safe(c.id)} · ${safe(c.label)}</b> ${button('delete-candidate','Hapus','ghost small',`data-id="${safe(c.id)}" ${locked || state.candidates.length<=2 ? 'disabled' : ''}` )}</li>`).join('');
    saveDialog({
        id:'candidate-create-form', title:'Kelola kandidat',
        description:'Minimal dua alternatif untuk TOPSIS. Penghapusan kandidat juga menghapus pengukuran dan observasinya; riwayat perhitungan sebelumnya dipertahankan.',
        before:`<ul class="analysis-list">${rows}</ul>`,
        fields:field('Nama titik baru', `<input name="label" minlength="3" maxlength="110" required ${locked?'disabled':''}>`),
        controls:actions('Tambah kandidat','Tutup',locked?'disabled':''),
        after:locked?'<p class="note">Kosongkan data sintetis sebelum mengubah kandidat.</p>':''
    }, '/candidates','POST', f => ({label:f.get('label')}), 'Kandidat ditambahkan.', openCandidateManager);
};
const saveCriteria = async function saveCriteria(criteria) {
    if(await mutate('/criteria','PUT',{criteria,confirm:'REPLACE_CRITERIA'},'Konfigurasi kriteria disimpan.'))openCriteriaManager();
}
// Perubahan katalog terkunci setelah data penelitian ada; backend juga memeriksa kondisi tersebut dan batas RI.
const openCriteriaManager = () => {
    const locked = mode() !== 'empty', disabled = locked ? 'disabled' : '';
    const rows = state.criteria.map(c=>`<li><b>${safe(c.code)} · ${safe(c.label)}</b> ${button('delete-criterion','Hapus','ghost small',`data-code="${safe(c.code)}" ${disabled}`)}</li>`).join('');
    dialog({
        id:'criterion-create-form', title:'Kelola kriteria', grid:true,
        description:'Lima kelompok paper tetap digunakan. Setiap kelompok memerlukan 1–9 subkriteria. Ekspor dan kosongkan data sebelum mengubah konfigurasi; kode asli paper tidak dapat didefinisikan ulang.',
        before:`<ul class="analysis-list">${rows}</ul>`,
        fields:[
            field('Kelompok', `<select name="group_index" ${disabled}>${selectOptions(state.groups.map((g,i)=>[i,g]),0)}</select>`, true),
            field('Nama indikator baru', `<input name="label" minlength="3" maxlength="160" required ${disabled}>`, true),
            field('Satuan', `<input name="unit" maxlength="60" required ${disabled}>`),
            field('Arah prioritas', `<select name="direction" ${disabled}>${selectOptions([['Benefit','Benefit'],['Cost','Cost']],'Benefit')}</select>`),
            field('Definisi dan metode pengukuran', `<textarea name="definition" minlength="8" maxlength="1000" required ${disabled}></textarea>`, true)
        ].join(''),
        controls:actions('Tambah indikator','Tutup',disabled,true,button('restore-criteria','Pulihkan katalog paper','secondary',disabled))
    }, async f => {
        const group_index = Number(f.get('group_index'));
        const reserved = new Set([...state.criteria,...(state.paper_criteria||[])].map(c=>c.code));
        const available = Array.from({length:99}, (_,i)=>`C${group_index+1}.${i+1}`).find(code=>!reserved.has(code));
        if (!available) return toast('Kode indikator tidak tersedia.',true);
        await saveCriteria([...state.criteria,{...formValues(f,['group_index']),code:available}]);
    });
};
const openCSVImport = () => dialog({
    id:'csv-import-form', title:'Impor pengukuran CSV',
    description:'Gunakan header dari CSV pengukuran. Hanya baris berlabel field yang diterima. Seluruh impor dibatalkan jika ada baris salah; nilai masuk sebagai draft dan perlu diperiksa kembali. Pasangan kandidat dan kriteria yang sudah ada akan diperbarui.',
    fields:field('File CSV UTF-8','<input name="file" type="file" accept=".csv,text/csv" required>'),
    controls:actions('Impor sebagai draft')
}, async f => {
    const file = f.get('file');
    if (!file?.size || file.size>2000000) return toast('File CSV kosong atau melebihi 2 MB.',true);
    if (!window.confirm('Impor CSV dan perbarui pengukuran yang memiliki pasangan kandidat/kriteria sama?')) return;
    if (await mutate('/import/measurements.csv','POST',{csv_text:await file.text(),confirm:'IMPORT_FIELD_MEASUREMENTS'},'CSV diimpor sebagai draft.')) close();
});
const openCandidate = (id, latitude, longitude) => {
    const c = cById(id);
    if (!c) return;
    saveDialog({
        id:'candidate-form', title:`${safe(c.id)} · Detail kandidat`, grid:true,
        description:'Masukkan titik penyeberangan yang sudah diperiksa. Pin referensi di peta bukan koordinat survei.',
        fields:[
            `<input type="hidden" name="candidate_id" value="${safe(id)}">`,
            field('Nama titik / ruas', `<input name="label" value="${safe(c.label)}" required minlength="3">`,true),
            field('Lintang', `<input name="latitude" type="number" step="any" min="-90" max="90" value="${latitude ?? c.latitude ?? ''}">`),
            field('Bujur', `<input name="longitude" type="number" step="any" min="-180" max="180" value="${longitude ?? c.longitude ?? ''}">`),
            field('Sumber koordinat (wajib jika diverifikasi)', `<input name="coordinate_source" maxlength="500" placeholder="Survei GPS / tautan OpenStreetMap / catatan lapangan" value="${safe(c.coordinate_source || '')}">`,true),
            field('Catatan lokasi (opsional)', `<textarea name="note" maxlength="700">${safe(c.note || '')}</textarea>`,true),
            `<div class="field wide verification-group"><span class="field-heading">Status verifikasi</span><label class="check"><input type="checkbox" name="identity_verified" ${c.identity_verified ? 'checked' : ''}><span>Nama dan definisi titik sudah dikonfirmasi tim</span></label><label class="check"><input type="checkbox" name="coordinate_verified" ${c.coordinate_verified ? 'checked' : ''}><span>Saya telah memeriksa titik dan sumber koordinatnya</span></label></div>`
        ].join(''),
        controls:`<div class="field wide form-actions candidate-form-actions"><button type="button" class="btn secondary" data-action="close-modal">Batal</button><button type="button" class="btn secondary" data-action="start-pick" data-id="${safe(id)}">Pilih titik di peta</button><button type="submit" class="btn">Simpan kandidat</button></div>`
    }, `/candidates/${encodeURIComponent(id)}`, 'PUT', f => {
        const data = formValues(f, [], ['identity_verified','coordinate_verified'], ['latitude','longitude']);
        delete data.candidate_id;
        data.coordinate_source ||= null;
        return data;
    }, 'Kandidat diperbarui.');
};
const openMeasurement = (id, code) => {
    const c = cById(id), crit = state.criteria.find(x=>x.code===code), r = dataMap().get(id+'|'+code);
    const ordinal = ['C4.2','C4.3'].includes(code);
    const integer = ordinal || ['C1.1','C1.3','C1.4','C2.1','C2.2'].includes(code);
    const disabled = mode()==='synthetic' ? 'disabled' : '';
    saveDialog({
        id:'measurement-form', title:`${safe(code)} · ${safe(crit.label)}`, grid:true,
        description:`${safe(c.label)} · ${safe(crit.definition)}`,
        fields:[
            field(`Nilai (${safe(crit.unit)})`, `<input type="number" name="value" min="${code==='C1.4'||ordinal?1:0}" ${ordinal?'max="5"':''} step="${integer?1:'any'}" value="${r?.value??''}" required ${disabled}>`),
            field('Arah prioritas', `<input value="${safe(crit.direction)}" disabled>`),
            field('Asal data / instrumen', `<textarea name="source" required maxlength="1000" ${disabled}>${safe(r?.source||'')}</textarea>`,true),
            field('Periode, cakupan atau metode', `<input name="period" maxlength="200" value="${safe(r?.period||'')}" required ${disabled}>`,true),
            `<div class="field wide"><label class="check"><input type="checkbox" name="checked" ${r?.checked?'checked':''} ${disabled}><span>Satuan, periode, dan sumber sudah ditinjau</span></label></div>`
        ].join(''),
        controls:actions(disabled?'':'Simpan data','Tutup','',true)
    },'/measurements','PUT', f=>({...formValues(f,['value'],['checked']),candidate_id:id,code}), 'Data di basis data diperbarui.');
};
const openDemo = () => saveDialog({
    id:'demo-form', title:'Skenario demonstrasi',
    description:'Mengganti seluruh data, bobot, dan hasil sebelumnya. Angka dibuat dengan seed deterministik dan seluruhnya ditandai sebagai sintetis. Tidak merepresentasikan lokasi nyata.',
    fields:field('Seed simulasi (untuk reproduksi)','<input name="seed" type="number" min="1" max="999999" value="202611" required>'),
    controls:actions('Buat dataset sintetis')
}, '/workspace/demo','POST', f=>({seed:Number(f.get('seed')),confirm:'REPLACE_WORKSPACE_WITH_SYNTHETIC'}), 'Dataset sintetis dimuat dari generator terulang.');
const saveObservation = async function saveObservation(e) {
    e.preventDefault();
    const input = formValues(new FormData(e.target), ['pedestrians_hour','peak_15min','vehicles_hour'], ['calibrated'], ['speed_kmh']);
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
const openAddExpert = () => saveDialog({
    id:'expert-form', title:'Tambahkan penilai',
    description:'Gunakan identitas penilai yang sebenarnya, bukan nilai simulasi. Penilaian tidak otomatis lengkap.',
    fields:field('Nama atau kode penilai','<input name="name" minlength="3" maxlength="90" required>'),
    controls:actions('Tambahkan')
}, '/experts','POST', f=>Object.fromEntries(f), 'Penilai ditambahkan.', () => {
    selectedExpert = state.experts.at(-1).id;
    close();
    render();
});
const download = function download() { window.location.href = '/api/export'; }
const downloadCSV = function downloadCSV() { window.location.href = '/api/export/measurements.csv'; }
// Event delegation menjaga tombol hasil render dinamis tetap berfungsi tanpa memasang listener klik per tombol.
