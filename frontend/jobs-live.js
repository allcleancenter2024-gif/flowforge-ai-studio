/* Shared SSE rendering for QC and review; EventSource reconnects automatically. */
window.FlowForgeJobs = {
    render(box, jobs) {
        box.replaceChildren();
        if (!jobs.length) { box.textContent = '등록된 작업 이력이 없습니다.'; return; }
        for (const job of jobs) {
            const row = document.createElement('div');
            row.style.cssText = 'padding:.65rem 0;border-bottom:1px solid #334155;overflow-wrap:anywhere';
            const label = document.createElement('div');
            const workerTag = job.worker_id ? ` · 워커 ${job.worker_id}` : '';
            label.textContent = `${job.id} · ${job.filename} · ${job.status} (${job.progress}%)${workerTag} · 재시도 ${job.retry_count || 0}/3`;
            const bar = document.createElement('progress');
            bar.max = 100; bar.value = job.progress;
            bar.style.width = '100%';
            bar.setAttribute('aria-label', `${job.filename} 진행률`);
            row.append(label, bar); box.append(row);
        }
    },
    connect(apiBase, box, onJobs) {
        const status = document.createElement('p');
        status.setAttribute('role', 'status');
        box.before(status);
        const stream = new EventSource(`${apiBase}/api/jobs/stream`);
        stream.onopen = () => { status.textContent = '실시간 연결됨'; };
        stream.onerror = () => { status.textContent = '연결 복구 중… 자동 재연결합니다.'; };
        stream.addEventListener('jobs', event => {
            try {
                const jobs = JSON.parse(event.data).jobs || [];
                this.render(box, jobs);
                const select = document.getElementById('projSelect');
                for (const job of jobs) {
                    if (job.id.startsWith('proj_') && !Array.from(select.options).some(option => option.value === job.id)) {
                        const option = document.createElement('option');
                        option.value = job.id; option.textContent = job.id; select.append(option);
                    }
                }
                if (onJobs) onJobs(jobs);
            } catch { status.textContent = '작업 상태를 읽지 못했습니다.'; }
        });
        window.addEventListener('pagehide', () => stream.close(), {once:true});
        window.addEventListener('pageshow', event => { if (event.persisted) window.location.reload(); });
        return stream;
    }
};
