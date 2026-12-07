'use strict';
const start = async function start() {
    try {
        const result = await Promise.allSettled([request('/workspace'),request('/geography/jatinangor')]);
        if(result[0].status !== 'fulfilled') throw result[0].reason;
        state=result[0].value;
        geography=result[1].status === 'fulfilled' ? result[1].value : null;
        render();
    }
    catch (err) {
        view.innerHTML = `<div class="head"><div><h1>Layanan belum berjalan</h1><p class="subheading">${safe(err.message)}</p><p class="note">Mulai dengan <code>python -B -m uvicorn api.index:app --host 127.0.0.1 --port 8000</code>, kemudian buka http://127.0.0.1:8000.</p></div></div>`;
        byId('api-status').className = 'connection offline';
        byId('api-status').textContent = 'API tidak tersambung';
    }
}
start();
