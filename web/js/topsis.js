'use strict';
const recentRun = function recentRun() { return state.runs[0] || null; }
const labelOf = id => cById(id)?.label || recentRun()?.result?.candidate_snapshot?.find(c => c.id === id)?.label || id;
// Checklist menjelaskan kesiapan data; server tetap otoritatif dan memvalidasi ulang setiap permintaan ranking.
// Readiness dan analisis hasil: status input, pembanding AHP, sensitivitas.
const readinessChecklist = function readinessChecklist() {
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
const comparisonPanel = function comparisonPanel(cmp, run) {
    if (!cmp) return `<div class="panel pad"><h2>Validasi: sebelum vs sesudah</h2><p class="note">Ini perhitungan pertama pada workspace ini, sehingga belum ada peringkat pembanding. Setelah observasi lapangan diterapkan, jalankan perhitungan lagi untuk membandingkan peringkat awal dan peringkat yang diperbarui.</p></div>`;
    const verdict = cmp.stable ? '<span class="pill ok">Relatif stabil</span>' : '<span class="pill warn">Perlu ditinjau</span>';
    return `<div class="panel pad comparison-panel"><div class="panel-title"><h2>Validasi: sebelum vs sesudah</h2>${verdict}</div><p class="note">Dibandingkan dengan perhitungan #${cmp.previous_run_id}. Spearman ρ = ${cmp.spearman == null ? 'tidak terdefinisi' : num(cmp.spearman, 2)} · peringkat teratas ${cmp.leader_changed ? '<b>berubah</b>' : 'tetap'} · pergeseran terbesar ${cmp.max_rank_shift} posisi.</p><div class="table-scroll" tabindex="0" role="region" aria-label="Perbandingan peringkat sebelum dan sesudah"><table class="table-small comparison-table"><thead><tr><th>Kandidat</th><th>Sebelum</th><th>Sesudah</th><th>Perubahan</th><th>Δ skor</th></tr></thead><tbody>${cmp.rows.map(x => `<tr><td>${safe(labelOf(x.candidate_id))}</td><td class="num">${x.previous_rank}</td><td class="num">${x.rank}</td><td class="num ${x.rank_change > 0 ? 'up' : x.rank_change < 0 ? 'down' : ''}">${x.rank_change > 0 ? '▲ ' + x.rank_change : x.rank_change < 0 ? '▼ ' + Math.abs(x.rank_change) : '='}</td><td class="num">${x.score_change >= 0 ? '+' : ''}${num(x.score_change, 4)}</td></tr>`).join('')}</tbody></table></div><p class="footnote">Kriteria implementasi: "relatif stabil" bila peringkat teratas tidak berubah dan tidak ada kandidat bergeser lebih dari satu posisi. Perubahan besar menjadi alasan meninjau data awal, definisi kriteria, atau bobot (Bagian IV.E paper).</p></div>`;
}
// Pisahkan perubahan bobot, penghapusan kandidat, dan pembanding AHP; skenario undefined tidak boleh disebut stabil.
const robustnessPanel = function robustnessPanel(r) {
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
const weightsPanel = function weightsPanel(r) {
    const gw = r.weights?.group_weights || [];
    return `<div class="panel pad"><div class="panel-title"><h2>Bobot Fuzzy AHP</h2><span>Jumlah = 1</span></div>${gw.length ? `<h3>Bobot kelompok</h3><div class="table-scroll"><table class="table-small"><thead><tr><th>Kelompok</th><th>Fuzzy AHP</th><th>AHP</th></tr></thead><tbody>${state.groups.map((g, i) => `<tr><td>${safe(g)}</td><td class="num">${pct(gw[i], 2)}</td><td class="num">${r.weights.crisp_group_weights ? pct(r.weights.crisp_group_weights[i], 2) : '—'}</td></tr>`).join('')}</tbody></table></div><h3>Bobot global subkriteria</h3>` : ''}<div class="table-scroll"><table><thead><tr><th>Kode</th><th>Indikator</th><th>Arah</th><th>Bobot</th></tr></thead><tbody>${(r.criteria_snapshot || state.criteria).map((c, i) => `<tr><td class="metadata">${safe(c.code)}</td><td>${safe(c.label)}</td><td>${safe(c.direction)}</td><td class="num">${num(r.weights.weights[i] * 100, 2)}%</td></tr>`).join('')}</tbody></table></div></div>`;
}
// Hasil TOPSIS adalah snapshot historis, bukan hitung ulang client. Stale berarti fingerprint input sudah berubah.
const ranking = function ranking() {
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
