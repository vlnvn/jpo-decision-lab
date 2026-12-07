'use strict';
const measurements = function measurements() {
    const cand = cById(selectedCandidate) || state.candidates[0];
    const records = dataMap();
    const rows = state.criteria.map(r => {
        const v = records.get(cand.id + '|' + r.code);
        return `<tr><td class="metadata">${safe(r.code)}</td><td><b>${safe(r.label)}</b><div class="note">${safe(state.groups[r.group_index])} · ${safe(r.direction)}</div></td><td class="num" data-label="Nilai">${v ? num(v.value, Number.isInteger(v.value) ? 0 : 2) : '—'}</td><td class="measurement-unit">${safe(r.unit)}</td><td>${v ? `<span class="pill ${v.origin === 'synthetic' ? 'synthetic' : ''}">${v.origin === 'synthetic' ? 'Simulasi' : v.checked ? 'Diperiksa' : 'Draft'}</span>` : `<span class="pill missing">Belum ada</span>`}</td><td>${button('edit-measurement', v ? 'Lihat' : 'Isi', 'secondary small', `data-code="${safe(r.code)}" data-id="${safe(cand.id)}"`)}</td></tr>`;
    }).join('');
    return head('Data setiap lokasi', `Periksa ${state.criteria.length} indikator per kandidat: nilai, satuan, waktu pengamatan, dan sumber.`) + banner() +
        `<div class="split"><aside class="side-select" aria-label="Pilih kandidat">${state.candidates.map(c => `<button type="button" data-action="select-candidate" data-id="${safe(c.id)}" class="${cand.id === c.id ? 'chosen' : ''}"><b>${safe(c.id)}</b>${safe(c.label)}</button>`).join('')}</aside><section class="panel"><div class="panel pad"><div class="panel-title"><h2>${safe(cand.label)}</h2><span>${state.criteria.filter(r => records.get(cand.id + '|' + r.code)?.checked).length} / ${state.criteria.length} nilai diperiksa</span></div><p class="note">Nilai nol berbeda dari data yang belum tersedia. Kriteria aktif mengikuti konfigurasi penelitian. ${button('export-csv','Unduh CSV','secondary small')} ${button('import-csv','Impor CSV','secondary small')} ${button('manage-criteria','Kelola kriteria','secondary small')}</p></div>${table(['Kode','Indikator','Nilai','Unit','Status','Aksi'],rows,{label:'Tabel indikator kandidat',classes:'data-table',wrapper:'table-scroll measurement-table-scroll'})}</section></div>`;
}
