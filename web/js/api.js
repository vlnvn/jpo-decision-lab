const request = async function request(path, method = 'GET', payload) {
    const res = await fetch('/api' + path, {
        method, cache: method === 'GET' ? 'no-store' : undefined,
        headers: payload ? { 'Content-Type': 'application/json' } : undefined,
        body: payload ? JSON.stringify(payload) : undefined
    }).catch(() => { throw new Error('API tidak dapat dihubungi. Jalankan server lokal sebelum membuka aplikasi.'); });
    const data = await res.json().catch(() => ({ detail: `HTTP ${res.status}` }));
    if (!res.ok) {
        const detail = data?.detail;
        if (typeof detail === 'string') throw new Error(detail);
        if (Array.isArray(detail)) throw new Error(detail.map(d => d?.msg || String(d)).join('; '));
        if (detail && typeof detail === 'object') throw new Error(detail.message || Object.values(detail).join('; '));
        throw new Error(`Permintaan gagal (HTTP ${res.status}).`);
    }
    return data;
}
// Tidak ada optimistic update: ganti snapshot dan render hanya setelah API berhasil, sehingga data gagal simpan tidak tampil sebagai tersimpan.
const mutate = async function mutate(path, method, payload, notice) {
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
const head = function head(title, desc, actions = '') {
    return `<div class="head"><div><h1>${safe(title)}</h1><p class="subheading">${safe(desc)}</p></div>${actions ? `<div class="head-actions">${actions}</div>` : ''}</div>`;
}
const button = function button(action, label, kind = 'secondary', attrs = '') { return `<button type="button" class="btn ${kind}" data-action="${safe(action)}" ${attrs}>${safe(label)}</button>`; }
// Tampilkan provenance dataset dan keterbatasan penyimpanan; status simulasi tidak berarti hasil survei nyata.
const banner = function banner() {
    let text = mode() === 'synthetic' ? 'Nilai lokasi dan bobot pakar dibuat untuk menguji aplikasi, bukan hasil survei Jatinangor.' :
        mode() === 'field' ? 'Input berasal dari pengguna; kelayakan teknis dan verifikasi oleh ahli belum dilakukan.' :
            'Belum ada pengukuran. Buat skenario uji atau mulai mengisi data lapangan.';
    if(state.storage==='ephemeral')text+=' Penyimpanan demo sementara; data dapat hilang saat instance diganti. Unduh ekspor sebelum menutup sesi.';
    return `<div class="mode-banner ${mode() === 'field' ? 'field' : mode() === 'empty' ? 'empty' : ''}" role="note"><div><b>${mode() === 'synthetic' ? 'Skenario pengujian aktif' : mode() === 'field' ? 'Data penelitian aktif' : 'Data belum diisi'}</b><span>${text}</span></div></div>`;
}
const recentRun = function recentRun() { return state.runs[0] || null; }
// Pin landmark dan koordinat crossing terverifikasi adalah dua konsep berbeda; status berasal dari field verifikasi kandidat.
const registerRows = function registerRows() {
    return state.candidates.map(c => {
        const confirmed = Boolean(c.coordinate_verified && Number.isFinite(c.latitude) && Number.isFinite(c.longitude));
        const selected = c.id === selectedCandidate;
        const status = confirmed ? 'Titik JPO terverifikasi' : referenceFor(c.id) ? 'Referensi kawasan · belum disurvei' : 'Belum ada koordinat';
        return `<div class="register-row${selected ? ' selected' : ''}" data-candidate-row="${safe(c.id)}"><button type="button" class="candidate-select" data-action="inspect-candidate" data-id="${safe(c.id)}" aria-label="Pilih kandidat ${safe(c.label)}"><span class="location-code" aria-hidden="true">${safe(c.id)}</span><span class="location-details"><span class="location-name">${safe(c.label)}</span><span class="location-meta"><i class="candidate-state${confirmed ? ' confirmed' : ''}"></i>${status}</span></span></button><button type="button" class="location-action" data-action="edit-candidate" data-id="${safe(c.id)}" aria-label="Sunting ${safe(c.label)}" title="Sunting data kandidat">✎</button></div>`;
    }).join('');
}
const workflow = function workflow() {
    const steps = [['measurements', '01', 'Lengkapi data', `${state.candidates.length} lokasi × ${state.criteria.length} indikator`], ['weights', '02', 'Bobot pakar', 'Perbandingan Fuzzy AHP'], ['ranking', '03', 'Prioritas kajian', 'Hasil TOPSIS'], ['observations', '04', 'Validasi lapangan', 'Agregat observasi'], ['audit', '05', 'Jejak keputusan', 'Data & perhitungan']];
    return `<div class="workflow-heading"><h2>Alur kerja</h2></div><div class="workflow-steps">${steps.map(([id, code, title, detail]) => `<button type="button" class="workflow-step" data-screen="${id}"><span class="step-num">${Number(code)}</span><span><b>${title}</b><small>${detail}</small></span></button>`).join('')}</div>`;
}
