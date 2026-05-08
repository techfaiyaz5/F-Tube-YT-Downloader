import os
import uuid
import threading
import time
from flask import Flask, request, jsonify, render_template, send_file
import yt_dlp

app = Flask(__name__)
DOWNLOAD_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'downloads')
os.makedirs(DOWNLOAD_FOLDER, exist_ok=True)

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

        return jsonify({
            'title': info.get('title', 'Unknown Title'),
            'thumbnail': info.get('thumbnail', ''),
            'duration': info.get('duration', 0),
            'channel': info.get('uploader', ''),
            'view_count': info.get('view_count', 0),
            'audio_presets': AUDIO_PRESETS,
            'video_presets': VIDEO_PRESETS,
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/download', methods=['POST'])
def download():
    data = request.json
    url = data.get('url', '').strip()
    preset_id = data.get('preset_id', '').strip()

    if not url or not preset_id:
        return jsonify({'error': 'URL and preset_id are required'}), 400

    # Find preset
    preset = None
    for p in AUDIO_PRESETS + VIDEO_PRESETS:
        if p['id'] == preset_id:
            preset = p
            break

    if not preset:
        return jsonify({'error': 'Invalid preset ID'}), 400

    file_id = str(uuid.uuid4())[:8]
    output_template = os.path.join(DOWNLOAD_FOLDER, f'{file_id}_%(title)s.%(ext)s')

    ydl_opts = {
        'format': preset['format'],
        'outtmpl': output_template,
        'quiet': True,
        'no_warnings': True,
        'merge_output_format': 'mp4',
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])

        # Find the downloaded file
        downloaded_file = None
        for f in os.listdir(DOWNLOAD_FOLDER):
            if f.startswith(file_id):
                downloaded_file = os.path.join(DOWNLOAD_FOLDER, f)
                break

        if downloaded_file and os.path.exists(downloaded_file):
            return jsonify({
                'success': True,
                'download_url': f'/download_file/{os.path.basename(downloaded_file)}'
            })
        else:
            return jsonify({'error': 'Download failed. For 1080p/1440p, FFmpeg may be required.'}), 500

    except Exception as e:
        err = str(e)
        if 'ffmpeg' in err.lower() or 'postprocessor' in err.lower():
            return jsonify({'error': 'This quality requires FFmpeg to merge streams. Please install FFmpeg or choose a lower quality.'}), 500
        return jsonify({'error': err}), 500


@app.route('/download_file/<filename>')
def download_file(filename):
    file_path = os.path.join(DOWNLOAD_FOLDER, filename)
    if os.path.exists(file_path):
        return send_file(file_path, as_attachment=True)
    return "File not found or expired", 404


if __name__ == '__main__':
    app.run(debug=True, port=5001)
