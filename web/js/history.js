'use strict';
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
const audit = function audit() {
    return head('Riwayat dan sumber', 'Periksa perubahan data, waktu perhitungan, serta rujukan yang digunakan.', button('export', 'Unduh JSON', 'secondary')) + banner() +
        `<div class="section-heading"><h2>Aktivitas penelitian</h2><span>${state.audit.length} entri terbaru</span></div><div class="panel table-scroll audit-table-scroll" tabindex="0" role="region" aria-label="Riwayat aktivitas penelitian"><table class="table-small"><thead><tr><th>Waktu (WIB)</th><th>Aktivitas</th><th>Rincian</th></tr></thead><tbody>${state.audit.length ? state.audit.map(a => `<tr><td class="metadata no-wrap">${safe(inWIB(a.created_at))}</td><td class="audit-action">${safe(auditActionLabels[a.action] || a.action)}</td><td class="source-cell"><details class="audit-details"><summary>Lihat rincian</summary><pre>${safe(a.payload)}</pre></details></td></tr>`).join('') : '<tr><td colspan="3" class="empty-panel">Belum ada aktivitas.</td></tr>'}</tbody></table></div><div class="section-heading"><h2>Referensi data & metode</h2><span>Sumber referensi</span></div><div class="ref-list">${state.references.map(ref => `<article class="ref-item"><h3>${safe(ref.label)}</h3><p>${safe(ref.role)}</p>${ref.url ? `<a target="_blank" rel="noreferrer" href="${safe(ref.url)}">Lihat sumber</a>` : '<span class="metadata">Manuskrip kelompok yang mendasari model</span>'}</article>`).join('')}</div><div class="section-heading"><h2>Batas penggunaan</h2></div><div class="notice">Biaya pembangunan dalam skenario sintetis mengambil kisaran ilustratif dari skala anggaran proyek publik di wilayah lain—tanpa mengasumsikan biaya Jatinangor sama. Nilai volume pejalan kaki, kendaraan, hambatan, dan luas lahan adalah asumsi eksplisit, bukan hasil observasi atau estimasi statistik populasi.</div>`;
}
