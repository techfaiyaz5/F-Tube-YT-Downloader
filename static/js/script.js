document.addEventListener('DOMContentLoaded', () => {
    const fetchForm     = document.getElementById('fetch-form');
    const urlInput      = document.getElementById('url-input');
    const fetchBtn      = document.getElementById('fetch-btn');
    const fetchText     = document.getElementById('fetch-text');
    const fetchSpinner  = document.getElementById('fetch-spinner');
    const errorMsg      = document.getElementById('error-msg');
    const results       = document.getElementById('results');
    const dlOverlay     = document.getElementById('dl-overlay');

    // Video meta elements
    const vThumb    = document.getElementById('v-thumbnail');
    const vTitle    = document.getElementById('v-title');
    const vChannel  = document.getElementById('v-channel');
    const vDuration = document.getElementById('v-duration-badge');
    const vViews    = document.getElementById('v-views');
    const audioGrid = document.getElementById('audio-grid');
    const videoGrid = document.getElementById('video-grid');

    let currentUrl = '';

    function formatDuration(seconds) {
        if (!seconds) return '';
        const h = Math.floor(seconds / 3600);
        const m = Math.floor((seconds % 3600) / 60);
        const s = seconds % 60;
        const pad = n => String(n).padStart(2, '0');
        return h > 0 ? `${h}:${pad(m)}:${pad(s)}` : `${m}:${pad(s)}`;
    }

    function formatViews(n) {
        if (!n) return '';
        if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M views`;
        if (n >= 1_000) return `${(n / 1_000).toFixed(1)}K views`;
        return `${n} views`;
    }

    // ===== FETCH VIDEO INFO =====
    fetchForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        const url = urlInput.value.trim();
        if (!url) return;

        currentUrl = url;
        setLoading(true);
        errorMsg.classList.add('hidden');
        results.classList.add('hidden');

        try {
            const res = await fetch('/api/info', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ url })
            });
            const data = await res.json();

            if (!res.ok) throw new Error(data.error || 'Failed to fetch video info.');

            // Populate meta
            vThumb.src = data.thumbnail || '';
            vTitle.textContent = data.title || 'Unknown Title';
            vChannel.textContent = data.channel || '';
            vDuration.textContent = formatDuration(data.duration);
            vViews.textContent = formatViews(data.view_count);
            vViews.style.display = data.view_count ? '' : 'none';

            // Build quality grids
            buildAudioGrid(data.audio_presets);
            buildVideoGrid(data.video_presets);

            results.classList.remove('hidden');

        } catch (err) {
            showError(err.message);
        } finally {
            setLoading(false);
        }
    });

    // ===== BUILD AUDIO QUALITY GRID =====
    function buildAudioGrid(presets) {
        audioGrid.innerHTML = '';
        presets.forEach(preset => {
            const btn = createQualityBtn(preset, 'audio');
            audioGrid.appendChild(btn);
        });
    }

    // ===== BUILD VIDEO QUALITY GRID =====
    function buildVideoGrid(presets) {
        videoGrid.innerHTML = '';
        presets.forEach(preset => {
            const btn = createQualityBtn(preset, 'video');
            videoGrid.appendChild(btn);
        });
    }

    // ===== CREATE QUALITY BUTTON =====
    function createQualityBtn(preset, type) {
        const btn = document.createElement('button');
        btn.className = 'quality-btn';
        btn.dataset.presetId = preset.id;

        const dlIconSvg = `
            <svg class="q-dl-icon" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5">
                <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>
                <polyline points="7 10 12 15 17 10"/>
                <line x1="12" y1="15" x2="12" y2="3"/>
            </svg>`;

        const sizeHtml = preset.size
            ? `<span class="q-size">~${preset.size}</span>`
            : '';

        btn.innerHTML = `
            <span class="q-label">${preset.label}</span>
            <span class="q-desc">${preset.description}</span>
            ${sizeHtml}
            ${dlIconSvg}
        `;

        btn.addEventListener('click', () => initiateDownload(preset.id, btn));
        return btn;
    }

    // ===== INITIATE DOWNLOAD =====
    async function initiateDownload(presetId, btn) {
        if (!currentUrl) return;

        // Show per-button loading
        btn.classList.add('loading');
        dlOverlay.classList.remove('hidden');

        try {
            const res = await fetch('/api/download', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ url: currentUrl, preset_id: presetId })
            });
            const data = await res.json();

            if (!res.ok) throw new Error(data.error || 'Download failed.');

            if (data.success && data.download_url) {
                // Use anchor with download attribute for proper filename
                const a = document.createElement('a');
                a.href = data.download_url;
                a.setAttribute('download', data.friendly_name || '');
                a.style.display = 'none';
                document.body.appendChild(a);
                a.click();
                // Remove after short delay
                setTimeout(() => document.body.removeChild(a), 2000);
            } else {
                throw new Error('Server did not return a valid download link.');
            }

        } catch (err) {
            // Show error below search box
            errorMsg.textContent = '\u26A0\uFE0F ' + err.message;
            errorMsg.classList.remove('hidden');
            // Also scroll to top so user sees it
            errorMsg.scrollIntoView({ behavior: 'smooth', block: 'center' });
        } finally {
            btn.classList.remove('loading');
            dlOverlay.classList.add('hidden');
        }
    }

    // ===== HELPERS =====
    function setLoading(on) {
        fetchBtn.disabled = on;
        fetchText.classList.toggle('hidden', on);
        fetchSpinner.classList.toggle('hidden', !on);
    }

    function showError(msg) {
        errorMsg.textContent = '⚠️ ' + msg;
        errorMsg.classList.remove('hidden');
    }
});
