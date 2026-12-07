'use strict';
// Komunikasi JSON same-origin; validasi dan status HTTP ditentukan backend.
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
