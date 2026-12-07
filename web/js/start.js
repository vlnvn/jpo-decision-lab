'use strict';
const start = async function start() {
    try {
        // Workspace is required; failure to fetch geography does not block research.
        [state, geography] = await Promise.all([request('/workspace'), request('/geography/jatinangor').catch(() => null)]);
        render();
    }
    catch (err) {
        view.innerHTML = `<div class="head"><div><h1>Layanan belum berjalan</h1><p class="subheading">${safe(err.message)}</p><p class="note">Mulai dengan <code>python -B -m uvicorn api.index:app --host 127.0.0.1 --port 8000</code>, kemudian buka http://127.0.0.1:8000.</p></div></div>`;
        byId('api-status').className = 'connection offline';
        byId('api-status').textContent = 'API tidak tersambung';
    }
}
start();
