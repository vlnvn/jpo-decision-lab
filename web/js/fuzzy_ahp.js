'use strict';
// Urutan kriteria harus sama dengan backend karena indeks pasangan pakar mengacu pada posisi kolom.
const levelCriteria = function levelCriteria() {
    if (selectedLevel === 'main')
        return state.groups;
    const idx = Number(selectedLevel.slice(-1));
    return state.criteria.filter(r => r.group_index === idx).map(r => `${r.code} ${r.label}`);
}
const pct = (v, d = 1) => `${num(v * 100, d)}%`;
const statusFor = id => (state.judgment_status || []).find(s => s.expert_id === id);
const levelCell = function levelCell(st) {
    if (!st) return '<span class="matrix-state missing">—</span>';
    if (!st.complete) return `<span class="matrix-state missing" title="${st.filled} dari ${st.total} perbandingan terisi">${st.filled}/${st.total}</span>`;
    return st.consistent ? `<span class="matrix-state ok" title="Lengkap dan konsisten">✓ CR ${pct(st.cr)}</span>` : `<span class="matrix-state bad" title="CR melebihi batas 10%">CR ${pct(st.cr)}</span>`;
}
const judgmentOverview = function judgmentOverview() {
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
const weights = function weights() {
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
