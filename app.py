import os
import re
import uuid
import shutil
import threading
import time
from flask import Flask, request, jsonify, render_template, send_file, abort
import yt_dlp

app = Flask(__name__)
DOWNLOAD_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'downloads')
os.makedirs(DOWNLOAD_FOLDER, exist_ok=True)

# --- FFmpeg location (winget install path, fallback to PATH) ---
_FFMPEG_WINGET = (
    r"C:\Users\faiya\AppData\Local\Microsoft\WinGet\Packages"
    r"\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe"
    r"\ffmpeg-8.1.1-full_build\bin"
)
FFMPEG_BIN = _FFMPEG_WINGET if os.path.isdir(_FFMPEG_WINGET) else (
    os.path.dirname(shutil.which('ffmpeg')) if shutil.which('ffmpeg') else None
)
print(f'[F-Tube] FFmpeg dir: {FFMPEG_BIN}')

# --- Quality Presets ---
AUDIO_PRESETS = [
    {
        'id': 'audio_128',
        'label': '128 kbps',
        'format': 'bestaudio[abr<=135][ext=m4a]/bestaudio[abr<=135]/worstaudio',
        'ext': 'm4a',
        'description': 'Standard Quality'
    },
    {
        'id': 'audio_192',
        'label': '192 kbps',
        'format': 'bestaudio[abr<=200][ext=m4a]/bestaudio[abr<=200]/bestaudio',
        'ext': 'm4a',
        'description': 'Good Quality'
    },
    {
        'id': 'audio_256',
        'label': '256 kbps',
        'format': 'bestaudio[abr<=265][ext=m4a]/bestaudio[abr<=265]/bestaudio',
        'ext': 'm4a',
        'description': 'High Quality'
    },
    {
        'id': 'audio_320',
        'label': '320 kbps',
        'format': 'bestaudio[ext=m4a]/bestaudio',
        'ext': 'm4a',
        'description': 'Best Quality'
    },
]

VIDEO_PRESETS = [
    {
        'id': 'video_360',
        'label': '360p',
        'format': 'best[height<=360][ext=mp4]/best[height<=360]/bestvideo[height<=360]+bestaudio',
        'ext': 'mp4',
        'description': 'SD Quality'
    },
    {
        'id': 'video_480',
        'label': '480p',
        'format': 'best[height<=480][ext=mp4]/best[height<=480]/bestvideo[height<=480]+bestaudio',
        'ext': 'mp4',
        'description': 'SD+ Quality'
    },
    {
        'id': 'video_720',
        'label': '720p',
        'format': 'best[height<=720][ext=mp4]/best[height<=720]/bestvideo[height<=720]+bestaudio',
        'ext': 'mp4',
        'description': 'HD Quality'
    },
    {
        'id': 'video_1080',
        'label': '1080p',
        'format': 'bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[height<=1080][ext=mp4]/best[height<=1080]',
        'ext': 'mp4',
        'description': 'Full HD'
    },
    {
        'id': 'video_1440',
        'label': '1440p',
        'format': 'bestvideo[height<=1440][ext=mp4]+bestaudio[ext=m4a]/best[height<=1440]/bestvideo[height<=1440]+bestaudio',
        'ext': 'mp4',
        'description': '2K Quality'
    },
    {
        'id': 'video_best',
        'label': 'Best',
        'format': 'bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best',
        'ext': 'mp4',
        'description': 'Max Available'
    },
]

# --- Auto-cleanup old files (older than 1 hour) ---
def cleanup_old_files():
    while True:
        now = time.time()
        for filename in os.listdir(DOWNLOAD_FOLDER):
            file_path = os.path.join(DOWNLOAD_FOLDER, filename)
            if os.path.isfile(file_path) and os.stat(file_path).st_mtime < now - 3600:
                try:
                    os.remove(file_path)
                except Exception as e:
                    print(f"Cleanup error: {e}")
        time.sleep(1800)

threading.Thread(target=cleanup_old_files, daemon=True).start()


@app.route('/')
def index():
    return render_template('index.html')


def format_size(b):
    if not b or b <= 0:
        return None
    for unit in ['B', 'KB', 'MB', 'GB']:
        if b < 1024:
            return f"{b:.1f} {unit}"
        b /= 1024
    return f"{b:.1f} GB"


def estimate_sizes(formats):
    """Return accurate size estimates per preset. Each quality gets unique size."""
    sizes = {}

    # Separate stream types
    audio_only = [f for f in formats
                  if f.get('vcodec') == 'none' and f.get('acodec') not in (None, 'none')]
    video_only = [f for f in formats
                  if f.get('vcodec') not in (None, 'none') and f.get('acodec') in (None, 'none')]
    progressive = [f for f in formats
                   if f.get('vcodec') not in (None, 'none') and f.get('acodec') not in (None, 'none')]

    # --- AUDIO: pick the highest-abr stream that does NOT exceed target ---
    for preset in AUDIO_PRESETS:
        target_abr = int(preset['label'].replace(' kbps', ''))
        # Sort descending by abr, pick first one <= target
        candidates = sorted(audio_only, key=lambda x: x.get('abr', 0) or 0, reverse=True)
        match = next((f for f in candidates if (f.get('abr', 0) or 0) <= target_abr), None)
        if not match and candidates:
            match = candidates[-1]  # lowest available as last resort
        if match:
            sz = match.get('filesize') or match.get('filesize_approx')
            sizes[preset['id']] = format_size(sz)

    # --- VIDEO: use video-only size + best audio size for accurate per-resolution estimate ---
    # Best audio size for combined stream estimate
    best_audio_sz = 0
    if audio_only:
        best_a = max(audio_only, key=lambda x: x.get('abr', 0) or 0)
        best_audio_sz = best_a.get('filesize') or best_a.get('filesize_approx') or 0

    height_map = {
        'video_360': 360, 'video_480': 480, 'video_720': 720,
        'video_1080': 1080, 'video_1440': 1440, 'video_best': 9999,
    }

    for preset in VIDEO_PRESETS:
        max_h = height_map.get(preset['id'], 9999)

        # 1st priority: video-only stream at EXACT height <= max_h (gives unique sizes)
        vid_match = None
        for f in sorted(video_only, key=lambda x: x.get('height', 0) or 0, reverse=True):
            h = f.get('height', 0) or 0
            if h and h <= max_h:
                vid_match = f
                break

        if vid_match:
            vid_sz = vid_match.get('filesize') or vid_match.get('filesize_approx') or 0
            total = vid_sz + best_audio_sz if vid_sz else None
            sizes[preset['id']] = format_size(total)
            continue

        # 2nd priority: progressive stream
        prog_match = None
        for f in sorted(progressive, key=lambda x: x.get('height', 0) or 0, reverse=True):
            h = f.get('height', 0) or 0
            if h and h <= max_h:
                prog_match = f
                break
        if prog_match:
            sz = prog_match.get('filesize') or prog_match.get('filesize_approx')
            sizes[preset['id']] = format_size(sz)

    return sizes


@app.route('/api/info', methods=['POST'])
def get_info():
    data = request.json
    url = data.get('url', '').strip()
    if not url:
        return jsonify({'error': 'URL is required'}), 400

    ydl_opts = {'quiet': True, 'no_warnings': True, 'skip_download': True}

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)

        formats = info.get('formats', [])
        sizes = estimate_sizes(formats)

        # Inject sizes into presets
        audio_presets = [{**p, 'size': sizes.get(p['id'])} for p in AUDIO_PRESETS]
        video_presets = [{**p, 'size': sizes.get(p['id'])} for p in VIDEO_PRESETS]

        return jsonify({
            'title': info.get('title', 'Unknown Title'),
            'thumbnail': info.get('thumbnail', ''),
            'duration': info.get('duration', 0),
            'channel': info.get('uploader', ''),
            'view_count': info.get('view_count', 0),
            'audio_presets': audio_presets,
            'video_presets': video_presets,
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500



def sanitize_filename(name):
    """Remove characters that are unsafe for filenames/URLs."""
    name = re.sub(r'[\\/:*?"<>|]', '_', name)
    name = re.sub(r'\s+', '_', name)
    return name[:120]  # limit length


@app.route('/api/download', methods=['POST'])
def download():
    data = request.json
    url = data.get('url', '').strip()
    preset_id = data.get('preset_id', '').strip()

    if not url or not preset_id:
        return jsonify({'error': 'URL and preset_id are required'}), 400

    preset = next((p for p in AUDIO_PRESETS + VIDEO_PRESETS if p['id'] == preset_id), None)
    if not preset:
        return jsonify({'error': 'Invalid preset ID'}), 400

    file_id = str(uuid.uuid4())[:8]
    # Output template: only file_id prefix, no title (avoids special char issues)
    output_template = os.path.join(DOWNLOAD_FOLDER, f'{file_id}.%(ext)s')

    ydl_opts = {
        'format': preset['format'],
        'outtmpl': output_template,
        'quiet': False,
        'no_warnings': False,
        'merge_output_format': 'mp4',
        'noplaylist': True,
    }
    # Tell yt-dlp exactly where FFmpeg is (bypasses PATH issues)
    if FFMPEG_BIN:
        ydl_opts['ffmpeg_location'] = FFMPEG_BIN


    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)

        # Scan folder AFTER download fully completes (post-processing done)
        # Skip .part temp files, find the final file with our file_id prefix
        downloaded_file = None
        for fname in os.listdir(DOWNLOAD_FOLDER):
            fpath = os.path.join(DOWNLOAD_FOLDER, fname)
            if (fname.startswith(file_id)
                    and not fname.endswith('.part')
                    and not fname.endswith('.ytdl')
                    and os.path.isfile(fpath)):
                downloaded_file = fname
                break

        if not downloaded_file:
            return jsonify({'error': 'File not found after download. For 1080p/1440p, FFmpeg is required.'}), 500

        # Build a friendly display name (used by browser as download filename)
        title = sanitize_filename(info.get('title', 'download') if info else 'download')
        ext = os.path.splitext(downloaded_file)[1]  # e.g. .mp4
        friendly_name = f'{title}{ext}'

        return jsonify({
            'success': True,
            'download_url': f'/download_file/{downloaded_file}',
            'friendly_name': friendly_name
        })

    except Exception as e:
        err = str(e)
        print(f'[F-Tube] Download error: {err}')
        if any(x in err.lower() for x in ['ffmpeg', 'postprocessor', 'merger', 'muxer']):
            return jsonify({'error': 'This quality requires FFmpeg to merge audio+video. Install FFmpeg or choose 360p / 480p / 720p.'}), 500
        return jsonify({'error': err}), 500


@app.route('/download_file/<path:filename>')
def download_file(filename):
    # Security: only serve files from DOWNLOAD_FOLDER
    file_path = os.path.abspath(os.path.join(DOWNLOAD_FOLDER, filename))
    if not file_path.startswith(os.path.abspath(DOWNLOAD_FOLDER)):
        abort(403)
    if not os.path.exists(file_path):
        return "File not found or expired", 404
    return send_file(
        file_path,
        as_attachment=True,
        download_name=os.path.basename(file_path)
    )


if __name__ == '__main__':
    app.run(debug=True, port=5001)
