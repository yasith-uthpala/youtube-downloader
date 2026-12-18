import os
import sys
import re
import math
import shutil
import uuid
import threading
import time
from typing import Dict, Any, List, Optional
import yt_dlp
import imageio_ffmpeg
from yt_dlp.cookies import extract_cookies_from_browser

# Determine directory paths based on whether frozen by PyInstaller or running directly
if getattr(sys, 'frozen', False):
    APP_DIR = os.path.dirname(sys.executable)
    BUNDLE_DIR = sys._MEIPASS
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))
    BUNDLE_DIR = APP_DIR

DOWNLOADS_DIR = os.path.join(APP_DIR, "downloads")
COOKIES_DIR = os.path.join(APP_DIR, "cookies")
os.makedirs(DOWNLOADS_DIR, exist_ok=True)
os.makedirs(COOKIES_DIR, exist_ok=True)

# Detect FFmpeg executable
bundled_ffmpeg = os.path.join(BUNDLE_DIR, "bin", "ffmpeg.exe")
local_ffmpeg = os.path.join(APP_DIR, "bin", "ffmpeg.exe")

if os.path.exists(bundled_ffmpeg):
    FFMPEG_PATH = bundled_ffmpeg
elif os.path.exists(local_ffmpeg):
    FFMPEG_PATH = local_ffmpeg
else:
    try:
        FFMPEG_PATH = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        FFMPEG_PATH = "ffmpeg"

NODE_PATH = r"C:\Program Files\nodejs\node.exe"
OPERA_GX_PATH = os.path.expandvars(r"%APPDATA%\Opera Software\Opera GX Stable")

class DownloadCancelledException(Exception):
    """Raised when a download is cancelled by user."""
    pass

class DownloadPausedException(Exception):
    """Raised when a download is paused by user."""
    pass

# In-memory download task tracker
tasks: Dict[str, Dict[str, Any]] = {}
tasks_lock = threading.Lock()

def get_installed_browsers_info() -> List[Dict[str, Any]]:
    """Detects browsers on the system and reports cookie availability."""
    browsers = [
        {"id": "opera_gx", "name": "Opera GX", "type": "opera", "path": OPERA_GX_PATH},
        {"id": "edge", "name": "Microsoft Edge", "type": "edge", "path": None},
        {"id": "chrome", "name": "Google Chrome", "type": "chrome", "path": None},
        {"id": "brave", "name": "Brave Browser", "type": "brave", "path": None},
        {"id": "firefox", "name": "Mozilla Firefox", "type": "firefox", "path": None},
    ]
    
    result = []
    for b in browsers:
        has_cookies = False
        yt_count = 0
        status_msg = "Not detected"
        try:
            if b['id'] == 'opera_gx':
                if os.path.exists(OPERA_GX_PATH):
                    cj = extract_cookies_from_browser('opera', profile=OPERA_GX_PATH)
                    yt_c = [c for c in cj if 'youtube.com' in c.domain]
                    has_cookies = len(yt_c) > 0
                    yt_count = len(yt_c)
                    status_msg = f"Ready ({yt_count} YouTube cookies found)"
                else:
                    status_msg = "Profile not found"
            else:
                cj = extract_cookies_from_browser(b['type'])
                yt_c = [c for c in cj if 'youtube.com' in c.domain]
                has_cookies = len(yt_c) > 0
                yt_count = len(yt_c)
                status_msg = f"Ready ({yt_count} YouTube cookies found)"
        except Exception as e:
            status_msg = f"Locked or unavailable ({type(e).__name__})"
            
        result.append({
            "id": b["id"],
            "name": b["name"],
            "has_cookies": has_cookies,
            "youtube_cookies": yt_count,
            "status": status_msg
        })
    return result

def get_base_ydl_opts(auth_config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Builds base yt-dlp options. Default is Safe Anonymous Mode."""
    opts: Dict[str, Any] = {
        'ffmpeg_location': FFMPEG_PATH,
        'remote_components': ['ejs:github'],
        'quiet': True,
        'no_warnings': True,
        'ignoreconfig': True,  # 100% isolated: never loads external configs or ambient cookies
    }
    
    if os.path.exists(NODE_PATH):
        opts['js_runtimes'] = {'node': {}}
        
    if not auth_config:
        auth_config = {'mode': 'none'}
        
    mode = auth_config.get('mode', 'none')
    
    if mode == 'browser':
        browser = auth_config.get('browser', 'auto')
        if browser == 'opera_gx' or (browser == 'auto' and os.path.exists(OPERA_GX_PATH)):
            opts['cookiesfrombrowser'] = ('opera', OPERA_GX_PATH, None, None)
        elif browser in ['chrome', 'edge', 'firefox', 'brave', 'opera']:
            opts['cookiesfrombrowser'] = (browser, None, None, None)
    elif mode == 'file':
        cookie_file = auth_config.get('file_path')
        if cookie_file and os.path.exists(cookie_file):
            opts['cookiefile'] = cookie_file
    elif mode == 'text':
        cookie_text = auth_config.get('content', '')
        if cookie_text.strip():
            tmp_cookie = os.path.join(COOKIES_DIR, "active_cookies.txt")
            with open(tmp_cookie, "w", encoding="utf-8") as f:
                f.write(cookie_text)
            opts['cookiefile'] = tmp_cookie
            
    return opts

def format_bytes(bytes_val: Optional[float]) -> str:
    if not bytes_val or bytes_val <= 0:
        return "Unknown size"
    units = ["B", "KB", "MB", "GB", "TB"]
    i = int(math.floor(math.log(bytes_val, 1024)))
    p = math.pow(1024, i)
    s = round(bytes_val / p, 1)
    return f"{s} {units[i]}"

def format_duration(seconds: Optional[Union[int, float]]) -> str:
    if not seconds:
        return "00:00"
    try:
        total_sec = int(round(float(seconds)))
    except (ValueError, TypeError):
        return "00:00"
    m, s = divmod(total_sec, 60)
    h, m = divmod(m, 60)
    if h > 0:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"

def extract_video_info(url: str, auth_config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Extracts all video details, resolutions, and fps options."""
    ydl_opts = get_base_ydl_opts(auth_config)
    
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=False)
        
    title = info.get('title', 'Unknown Title')
    duration = info.get('duration', 0)
    thumbnail = info.get('thumbnail')
    channel = info.get('uploader') or info.get('channel', 'Unknown Creator')
    view_count = info.get('view_count', 0)
    upload_date = info.get('upload_date', '')
    
    formats = info.get('formats', [])
    
    best_audio_size = 0
    best_audio_abr = 128
    audio_formats = []
    
    for f in formats:
        if f.get('vcodec') == 'none' and f.get('acodec') != 'none':
            abr = f.get('abr') or 0
            size = f.get('filesize') or f.get('filesize_approx') or 0
            if size > best_audio_size:
                best_audio_size = size
            if abr > best_audio_abr:
                best_audio_abr = abr
                
            audio_formats.append({
                'format_id': f.get('format_id'),
                'ext': f.get('ext'),
                'abr': round(abr) if abr else 'Auto',
                'filesize': size,
                'filesize_str': format_bytes(size) if size else ('Estimated ~' + format_bytes((abr * 1000 / 8) * duration) if (abr and duration) else 'Unknown'),
                'acodec': f.get('acodec')
            })
            
    if best_audio_size == 0 and duration:
        best_audio_size = (128 * 1000 / 8) * duration
        
    video_formats = []
    seen_combinations = set()
    
    for f in formats:
        height = f.get('height')
        vcodec = f.get('vcodec')
        if not height or vcodec == 'none':
            continue
            
        fps = f.get('fps') or 30
        fps_int = round(fps)
        ext = f.get('ext', 'mp4')
        format_id = f.get('format_id')
        format_note = f.get('format_note', '')
        dynamic_range = f.get('dynamic_range', 'SDR')
        
        codec_name = "H.264"
        if "vp9" in vcodec.lower() or "vp09" in vcodec.lower():
            codec_name = "VP9"
        elif "av01" in vcodec.lower() or "av1" in vcodec.lower():
            codec_name = "AV1"
        elif "avc" in vcodec.lower() or "h264" in vcodec.lower():
            codec_name = "H.264"
            
        if height >= 4320:
            res_label = "8K Ultra HD"
        elif height >= 2160:
            res_label = "4K Ultra HD"
        elif height >= 1440:
            res_label = "2K Quad HD"
        elif height >= 1080:
            res_label = "1080p Full HD"
        elif height >= 720:
            res_label = "720p HD"
        elif height >= 480:
            res_label = "480p SD"
        elif height >= 360:
            res_label = "360p"
        elif height >= 240:
            res_label = "240p"
        else:
            res_label = f"{height}p"
            
        video_size = f.get('filesize') or f.get('filesize_approx') or 0
        total_size = (video_size + best_audio_size) if video_size > 0 else 0
        
        if total_size == 0 and duration:
            vbr = f.get('vbr') or f.get('tbr') or 0
            if vbr:
                total_size = ((vbr + best_audio_abr) * 1000 / 8) * duration
                
        combo_key = (height, fps_int, codec_name)
        if combo_key in seen_combinations:
            continue
        seen_combinations.add(combo_key)
        
        video_formats.append({
            'format_id': format_id,
            'height': height,
            'width': f.get('width'),
            'fps': fps_int,
            'is_high_fps': fps_int >= 50,
            'res_label': res_label,
            'codec': codec_name,
            'raw_vcodec': vcodec,
            'ext': 'mp4',
            'container': ext,
            'format_note': format_note,
            'dynamic_range': dynamic_range,
            'filesize': total_size,
            'filesize_str': format_bytes(total_size) if total_size > 0 else "Dynamic",
            'has_audio': f.get('acodec') != 'none'
        })
        
    def sort_key(item):
        codec_prio = 3 if item['codec'] == 'H.264' else (2 if item['codec'] == 'VP9' else 1)
        return (item['height'], item['fps'], codec_prio)
        
    video_formats.sort(key=sort_key, reverse=True)
    audio_formats.sort(key=lambda x: (x.get('abr') if isinstance(x.get('abr'), (int, float)) else 0), reverse=True)
    
    best_video = video_formats[0] if video_formats else None
    
    return {
        'id': info.get('id'),
        'url': url,
        'title': title,
        'channel': channel,
        'thumbnail': thumbnail,
        'duration': duration,
        'duration_str': format_duration(duration),
        'view_count': f"{view_count:,}" if view_count else "N/A",
        'upload_date': upload_date,
        'video_formats': video_formats,
        'audio_formats': audio_formats,
        'best_video': best_video,
        'total_video_options': len(video_formats),
    }

def clean_task_files(task_id: str, folder: Optional[str] = None):
    """Deletes any partial or temporary files associated with a task_id."""
    folders_to_check = [DOWNLOADS_DIR]
    if folder and folder not in folders_to_check and os.path.isdir(folder):
        folders_to_check.append(folder)
    with tasks_lock:
        task = tasks.get(task_id, {})
        dest = task.get('destination_dir')
        if dest and dest not in folders_to_check and os.path.isdir(dest):
            folders_to_check.append(dest)
        tag = task.get('tag', '')

    for fdir in folders_to_check:
        try:
            for fname in os.listdir(fdir):
                is_match = False
                if fname.startswith(task_id):
                    is_match = True
                elif tag and tag in fname and fname.endswith(('.part', '.ytdl', '.temp')):
                    is_match = True
                if is_match:
                    file_to_del = os.path.join(fdir, fname)
                    try:
                        if os.path.isfile(file_to_del):
                            os.remove(file_to_del)
                    except Exception:
                        pass
        except Exception:
            pass

def cancel_task(task_id: str) -> bool:
    """Cancels a running or queued download task and deletes partial files."""
    with tasks_lock:
        if task_id not in tasks:
            return False
        tasks[task_id]['cancelled'] = True
        tasks[task_id]['status'] = 'cancelled'
        tasks[task_id]['message'] = 'Download cancelled by user.'
        tasks[task_id]['speed'] = '0 KB/s'
        tasks[task_id]['eta'] = '--'
        
    threading.Thread(target=clean_task_files, args=(task_id,), daemon=True).start()
    return True

def pause_task(task_id: str) -> bool:
    """Pauses a running download task gracefully without deleting partial files."""
    with tasks_lock:
        if task_id not in tasks:
            return False
        tasks[task_id]['paused'] = True
        tasks[task_id]['status'] = 'pausing'
        tasks[task_id]['message'] = 'Pausing download...'
    return True

def resume_task(task_id: str) -> bool:
    """Resumes a paused or interrupted download task from where it stopped."""
    with tasks_lock:
        if task_id not in tasks:
            return False
        task = tasks[task_id]
        if task.get('status') == 'downloading':
            return True
        task['paused'] = False
        task['cancelled'] = False
        task['error'] = None
        task['status'] = 'queued'
        task['message'] = 'Resuming download...'

    t = threading.Thread(
        target=_download_worker,
        args=(
            task_id,
            task['url'],
            task['type'],
            task['format_id'],
            task.get('audio_ext', 'mp3'),
            task.get('auth_config'),
            task.get('destination_dir'),
            task.get('quality_label', ''),
            task.get('http_headers')
        ),
        daemon=True
    )
    t.start()
    return True

def restart_task(task_id: str) -> bool:
    """Restarts a download from the beginning (removes partial files and begins at 0%)."""
    with tasks_lock:
        if task_id not in tasks:
            return False
        task = tasks[task_id]
        task['cancelled'] = True

    time.sleep(0.3)
    clean_task_files(task_id)

    with tasks_lock:
        task['paused'] = False
        task['cancelled'] = False
        task['error'] = None
        task['status'] = 'queued'
        task['progress'] = 0.0
        task['downloaded_bytes'] = 0
        task['speed'] = '0 KB/s'
        task['eta'] = '--'
        task['message'] = 'Restarting from beginning...'

    t = threading.Thread(
        target=_download_worker,
        args=(
            task_id,
            task['url'],
            task['type'],
            task['format_id'],
            task.get('audio_ext', 'mp3'),
            task.get('auth_config'),
            task.get('destination_dir'),
            task.get('quality_label', ''),
            task.get('http_headers')
        ),
        daemon=True
    )
    t.start()
    return True

def _download_worker(
    task_id: str,
    url: str,
    download_type: str,
    format_id: str,
    audio_ext: str,
    auth_config: Optional[Dict[str, Any]],
    destination_dir: Optional[str] = None,
    quality_label: str = "",
    http_headers: Optional[Dict[str, str]] = None
):
    with tasks_lock:
        tasks[task_id]['status'] = 'downloading'
        tasks[task_id]['paused'] = False
        tasks[task_id]['cancelled'] = False
        tasks[task_id]['message'] = 'Connecting and preparing download...'

    def progress_hook(d):
        with tasks_lock:
            if task_id not in tasks:
                return
            if tasks[task_id].get('cancelled'):
                raise DownloadCancelledException("Download cancelled by user.")
            if tasks[task_id].get('paused'):
                raise DownloadPausedException("Download paused by user.")
                
            status = d.get('status')
            if status == 'downloading':
                downloaded = d.get('downloaded_bytes', 0)
                total = d.get('total_bytes') or d.get('total_bytes_estimate', 0)
                
                if total > 0:
                    percent = round((downloaded / total) * 100, 1)
                else:
                    percent = tasks[task_id].get('progress', 0.0)
                    
                speed = d.get('speed')
                speed_str = format_bytes(speed) + "/s" if speed else "Calculating..."
                eta = d.get('eta')
                eta_str = f"{eta}s" if eta else "Calculating..."
                
                tasks[task_id]['progress'] = percent
                tasks[task_id]['downloaded_bytes'] = downloaded
                tasks[task_id]['total_bytes'] = total
                tasks[task_id]['speed'] = speed_str
                tasks[task_id]['eta'] = eta_str
                tasks[task_id]['message'] = f"Downloading: {percent}% at {speed_str} (ETA: {eta_str})"
                
            elif status == 'finished':
                tasks[task_id]['status'] = 'processing'
                tasks[task_id]['progress'] = 99.0
                tasks[task_id]['message'] = 'Merging video and audio with FFmpeg...'

    ydl_opts = get_base_ydl_opts(auth_config)
    ydl_opts['progress_hooks'] = [progress_hook]
    ydl_opts['quiet'] = False
    if http_headers:
        ydl_opts['http_headers'] = dict(http_headers)
        if 'Referer' in http_headers:
            ydl_opts['referer'] = http_headers['Referer']
    
    # Robust retry and resume options (handles HTTP 503, connection drops, and reconnects)
    ydl_opts['retries'] = 25
    ydl_opts['fragment_retries'] = 30
    ydl_opts['skip_unavailable_fragments'] = False
    ydl_opts['continuedl'] = True
    ydl_opts['socket_timeout'] = 30
    ydl_opts['retry_sleep_functions'] = {'http': lambda n: 3, 'fragment': lambda n: 2}

    save_folder = destination_dir if destination_dir else DOWNLOADS_DIR
    try:
        os.makedirs(save_folder, exist_ok=True)
    except Exception:
        save_folder = DOWNLOADS_DIR

    # Build unique, stable filename tag based on quality/format
    ql = quality_label or format_id or 'media'
    tag = re.sub(r'[^\w\-]', '_', ql).strip('_')[:25]
    if not tag:
        tag = 'download'
    with tasks_lock:
        tasks[task_id]['tag'] = tag

    # Stable template using title, id, and tag so retries/resumes use the EXACT same file
    outtmpl = os.path.join(save_folder, f"%(title).100s [%(id)s_{tag}].%(ext)s")
    ydl_opts['outtmpl'] = outtmpl

    if download_type == 'video':
        if not format_id or format_id == 'best':
            ydl_opts['format'] = 'bestvideo+bestaudio/best'
        elif '+' in format_id or '/' in format_id or 'bestvideo' in format_id:
            ydl_opts['format'] = format_id
        else:
            ydl_opts['format'] = f"{format_id}+bestaudio/best"
        ydl_opts['merge_output_format'] = 'mp4'
        ydl_opts['postprocessors'] = [{
            'key': 'FFmpegVideoConvertor',
            'preferedformat': 'mp4',
        }]
    elif download_type == 'original':
        ydl_opts['format'] = format_id if format_id else 'bestvideo+bestaudio/best'
    elif download_type == 'audio':
        ydl_opts['format'] = format_id if (format_id and format_id != 'best') else 'bestaudio/best'
        if audio_ext == 'mp3':
            ydl_opts['postprocessors'] = [{
                'key': 'FFmpegExtractAudio',
                'preferredcodec': 'mp3',
                'preferredquality': '320',
            }]
        elif audio_ext == 'm4a':
            ydl_opts['postprocessors'] = [{
                'key': 'FFmpegExtractAudio',
                'preferredcodec': 'm4a',
                'preferredquality': '256',
            }]
    elif download_type == 'video_only':
        ydl_opts['format'] = format_id

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)

        with tasks_lock:
            if tasks[task_id].get('cancelled'):
                clean_task_files(task_id, save_folder)
                return
            if tasks[task_id].get('paused'):
                return

        # Locate completed file
        target_file = ydl.prepare_filename(info) if info else None
        base_no_ext = os.path.splitext(target_file)[0] if target_file else None
        info_id = info.get('id', '') if isinstance(info, dict) else ''
        
        possible_files = []
        if target_file:
            possible_files.extend([
                target_file,
                base_no_ext + '.mp4',
                base_no_ext + f'.{audio_ext}',
                base_no_ext + '.mkv',
                base_no_ext + '.webm',
                base_no_ext + '.mov',
                base_no_ext + '.m4v',
                base_no_ext + '.ts',
            ])
            
        matched_file = None
        for pf in possible_files:
            if os.path.exists(pf) and not pf.endswith(('.part', '.ytdl', '.temp')):
                matched_file = pf
                break

        if not matched_file and info_id:
            for filename in os.listdir(save_folder):
                if info_id in filename and tag in filename and not filename.endswith(('.part', '.ytdl', '.temp')):
                    matched_file = os.path.join(save_folder, filename)
                    break

        if not matched_file:
            # Fallback search by tag in save_folder
            for filename in os.listdir(save_folder):
                if tag in filename and not filename.endswith(('.part', '.ytdl', '.temp')):
                    matched_file = os.path.join(save_folder, filename)
                    break

        if matched_file and os.path.exists(matched_file):
            display_name = os.path.basename(matched_file)
            file_size = os.path.getsize(matched_file)
            with tasks_lock:
                tasks[task_id]['status'] = 'completed'
                tasks[task_id]['progress'] = 100.0
                tasks[task_id]['message'] = 'Ready for download!'
                tasks[task_id]['file_path'] = matched_file
                tasks[task_id]['filename'] = display_name
                tasks[task_id]['filesize'] = file_size
                tasks[task_id]['filesize_str'] = format_bytes(file_size)
        else:
            raise Exception("Output file was not found after processing.")

    except DownloadPausedException:
        with tasks_lock:
            tasks[task_id]['status'] = 'paused'
            pct = tasks[task_id].get('progress', 0.0)
            tasks[task_id]['message'] = f"Paused at {pct}%"
            tasks[task_id]['speed'] = '0 KB/s'
            tasks[task_id]['eta'] = '--'

    except DownloadCancelledException:
        clean_task_files(task_id, save_folder)
        with tasks_lock:
            tasks[task_id]['status'] = 'cancelled'
            tasks[task_id]['message'] = 'Download cancelled by user.'

    except Exception as e:
        with tasks_lock:
            if tasks[task_id].get('cancelled'):
                clean_task_files(task_id, save_folder)
                return
            if tasks[task_id].get('paused'):
                return
        err_msg = str(e)
        if "503" in err_msg or "Service Unavailable" in err_msg:
            err_msg = "Connection interrupted (HTTP 503). Click 'Resume' to continue downloading from where it stopped."
        elif "timed out" in err_msg.lower() or "connection reset" in err_msg.lower():
            err_msg = "Network timed out. Click 'Resume' to continue."
        elif "Sign in to confirm" in err_msg or "confirm you're not a bot" in err_msg:
            err_msg = "YouTube anti-bot check triggered. You can enable Login under Settings to capture this video."

        with tasks_lock:
            tasks[task_id]['status'] = 'error'
            tasks[task_id]['message'] = err_msg
            tasks[task_id]['error'] = err_msg

def start_download_task(
    url: str,
    download_type: str = "video",
    format_id: str = "best",
    audio_ext: str = "mp3",
    auth_config: Optional[Dict[str, Any]] = None,
    quality_label: str = "",
    destination_dir: Optional[str] = None,
    title: Optional[str] = None,
    http_headers: Optional[Dict[str, str]] = None
) -> str:
    """Spawns an asynchronous download task and returns its task_id."""
    task_id = str(uuid.uuid4())[:8]
    with tasks_lock:
        tasks[task_id] = {
            'task_id': task_id,
            'url': url,
            'title': title or 'Video',
            'type': download_type,
            'format_id': format_id,
            'audio_ext': audio_ext,
            'auth_config': auth_config,
            'quality_label': quality_label,
            'destination_dir': destination_dir,
            'http_headers': http_headers,
            'status': 'queued',
            'progress': 0.0,
            'speed': '0 KB/s',
            'eta': '--',
            'message': 'Queued...',
            'error': None,
            'cancelled': False,
            'paused': False,
            'file_path': None,
            'filename': None,
            'filesize': 0,
            'filesize_str': '',
            'created_at': time.time()
        }

    t = threading.Thread(
        target=_download_worker,
        args=(task_id, url, download_type, format_id, audio_ext, auth_config, destination_dir, quality_label, http_headers),
        daemon=True
    )
    t.start()
    return task_id

def get_task_status(task_id: str) -> Optional[Dict[str, Any]]:
    with tasks_lock:
        return tasks.get(task_id)

def extract_playlist_info(url: str, auth_config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Extracts all videos from a YouTube playlist quickly with extract_flat."""
    ydl_opts = get_base_ydl_opts(auth_config)
    ydl_opts['extract_flat'] = 'in_playlist'
    ydl_opts['dump_single_json'] = True

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=False)

    title = info.get('title', 'Unknown Playlist')
    uploader = info.get('uploader') or info.get('channel', 'Unknown Creator')
    raw_entries = info.get('entries', []) or []
    
    videos = []
    for idx, e in enumerate(raw_entries):
        if not e:
            continue
        v_id = e.get('id')
        v_url = e.get('url') or (f"https://www.youtube.com/watch?v={v_id}" if v_id else "")
        dur = e.get('duration') or 0
        dur_str = format_duration(dur) if dur else "--:--"
        
        thumbs = e.get('thumbnails', [])
        thumb_url = thumbs[-1].get('url') if thumbs else (f"https://i.ytimg.com/vi/{v_id}/mqdefault.jpg" if v_id else None)
        
        videos.append({
            'index': idx + 1,
            'id': v_id,
            'url': v_url,
            'title': e.get('title', f'Video #{idx + 1}'),
            'duration': dur,
            'duration_str': dur_str,
            'uploader': e.get('uploader') or uploader,
            'thumbnail': thumb_url,
            'selected': True,
            'status': 'Ready'
        })

    return {
        'id': info.get('id'),
        'title': title,
        'uploader': uploader,
        'total_count': len(videos),
        'videos': videos,
        'url': url
    }

def unpack_paste_urls(input_url: str) -> List[str]:
    """
    Detects if the URL is a PrivateBin (e.g. paste.fitgirl-repacks.site) 
    or Pastebin paste, decrypts/fetches it, and returns the list of extracted URLs.
    """
    import urllib.parse
    # Match PrivateBin format: https://domain/?id#passphrase
    pb_match = re.search(r'(https?://[^/?#]+)/?\?([^#]+)#([A-Za-z0-9+/=_-]+)', input_url)
    if pb_match:
        try:
            from pbincli.api import PrivateBin
            from pbincli.format import Paste

            base_url = pb_match.group(1) + '/'
            paste_id = pb_match.group(2)
            passphrase = pb_match.group(3)

            api = PrivateBin({'server': base_url, 'proxy': None, 'verbose': False, 'debug': False})
            res = api.get(paste_id)
            p = Paste(debug=False)
            p.setVersion(res.get('v', 1))
            p.setHash(passphrase)
            p.loadJSON(res)
            p.decrypt()
            raw = p.getText()
            if isinstance(raw, bytes):
                raw = raw.decode('utf-8', errors='replace')
            extracted = re.findall(r'https?://[^\s<>"\'\)]+', raw)
            if extracted:
                return extracted
        except Exception:
            pass

    return [input_url]

def _direct_file_worker(task_id: str, url: str, destination_dir: str, custom_filename: Optional[str] = None):
    import urllib.request
    import urllib.parse
    
    with tasks_lock:
        tasks[task_id]['status'] = 'downloading'
        tasks[task_id]['message'] = 'Connecting to server...'

    target_path = ""
    try:
        # Determine filename
        filename = custom_filename
        if not filename:
            parsed = urllib.parse.urlparse(url)
            if parsed.fragment:
                filename = parsed.fragment
            else:
                path = parsed.path
                filename = os.path.basename(path) or f"download_{task_id}.bin"

        # Sanitize filename
        filename = re.sub(r'[\\/*?:"<>|]', "_", filename)
        os.makedirs(destination_dir, exist_ok=True)
        target_path = os.path.join(destination_dir, filename)

        req = urllib.request.Request(url, headers={
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36',
            'Accept': '*/*'
        })

        with urllib.request.urlopen(req, timeout=15) as resp:
            total_size = resp.headers.get('Content-Length')
            total_bytes = int(total_size) if total_size and total_size.isdigit() else 0
            
            with tasks_lock:
                tasks[task_id]['total_bytes'] = total_bytes
                tasks[task_id]['filename'] = filename
                tasks[task_id]['file_path'] = target_path

            downloaded = 0
            start_time = time.time()
            last_time = start_time
            last_bytes = 0

            with open(target_path, 'wb') as f:
                while True:
                    with tasks_lock:
                        if tasks[task_id].get('cancelled'):
                            raise DownloadCancelledException("Cancelled by user.")

                    chunk = resp.read(65536) # 64 KB chunk
                    if not chunk:
                        break
                    f.write(chunk)
                    downloaded += len(chunk)

                    now = time.time()
                    if now - last_time >= 0.5:
                        chunk_time = now - last_time
                        chunk_bytes = downloaded - last_bytes
                        speed = chunk_bytes / chunk_time if chunk_time > 0 else 0
                        speed_str = format_bytes(speed) + "/s"

                        if total_bytes > 0:
                            percent = round((downloaded / total_bytes) * 100, 1)
                            rem_bytes = max(0, total_bytes - downloaded)
                            eta_sec = int(rem_bytes / speed) if speed > 0 else 0
                            eta_str = f"{eta_sec}s"
                        else:
                            percent = 50.0
                            eta_str = "--"

                        with tasks_lock:
                            tasks[task_id]['progress'] = percent
                            tasks[task_id]['downloaded_bytes'] = downloaded
                            tasks[task_id]['speed'] = speed_str
                            tasks[task_id]['eta'] = eta_str
                            tasks[task_id]['message'] = f"Downloading: {percent}% at {speed_str} (ETA: {eta_str})"

                        last_time = now
                        last_bytes = downloaded

        with tasks_lock:
            tasks[task_id]['status'] = 'completed'
            tasks[task_id]['progress'] = 100.0
            tasks[task_id]['speed'] = '0 KB/s'
            tasks[task_id]['eta'] = '0s'
            tasks[task_id]['message'] = '✓ Download completed!'

    except DownloadCancelledException:
        with tasks_lock:
            tasks[task_id]['status'] = 'cancelled'
            tasks[task_id]['message'] = 'Download cancelled.'
        try:
            if target_path and os.path.exists(target_path):
                os.remove(target_path)
        except Exception:
            pass
    except Exception as e:
        err_msg = str(e)
        if "403" in err_msg:
            err_msg = "HTTP 403 (Host protection / Cloudflare challenge triggered)."
        with tasks_lock:
            tasks[task_id]['status'] = 'error'
            tasks[task_id]['error'] = err_msg
            tasks[task_id]['message'] = f"Failed: {err_msg}"

def start_direct_download_task(
    url: str,
    destination_dir: str,
    custom_filename: Optional[str] = None,
    quality_label: str = "Direct Download"
) -> str:
    """Spawns an asynchronous direct file download task and returns its task_id."""
    task_id = str(uuid.uuid4())[:8]
    with tasks_lock:
        tasks[task_id] = {
            'task_id': task_id,
            'url': url,
            'type': 'direct_file',
            'custom_filename': custom_filename,
            'quality_label': quality_label,
            'status': 'queued',
            'progress': 0.0,
            'speed': '0 KB/s',
            'eta': '--',
            'message': 'Queued...',
            'error': None,
            'cancelled': False,
            'file_path': None,
            'filename': custom_filename,
            'filesize': 0,
            'filesize_str': '',
            'created_at': time.time()
        }
    t = threading.Thread(
        target=_direct_file_worker,
        args=(task_id, url, destination_dir, custom_filename),
        daemon=True
    )
    t.start()
    return task_id

# ====================================================
# UNIVERSAL VIDEO DOWNLOADER (any site + quality picker)
# ====================================================

_DEFAULT_UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36'

def _normalize_web_url(url: str) -> str:
    url = (url or '').strip()
    if url and not re.match(r'^https?://', url, re.IGNORECASE):
        url = 'https://' + url
    return url

def _unescape_media_url(raw_url: str, base_url: str) -> str:
    import html as html_lib
    import urllib.parse
    u = html_lib.unescape(raw_url.strip())
    u = u.replace('\\/', '/').replace('\\u002F', '/').replace('\\u0026', '&')
    if u.startswith('//'):
        scheme = urllib.parse.urlparse(base_url).scheme or 'https'
        u = f"{scheme}:{u}"
    elif not re.match(r'^https?://', u, re.IGNORECASE):
        u = urllib.parse.urljoin(base_url, u)
    return u

def _infer_quality_from_url(media_url: str, hint_label: str = '') -> tuple:
    """Infers (height, label) from a URL or quality hint text."""
    text = f"{hint_label} {media_url}".lower()
    if any(k in text for k in ('2160', '4k', 'uhd')):
        return 2160, '4K Ultra HD'
    if any(k in text for k in ('1440', '2k', 'qhd')):
        return 1440, '2K Quad HD'
    if any(k in text for k in ('1080', 'fhd', 'fullhd')):
        return 1080, '1080p Full HD'
    if any(k in text for k in ('720',)):
        return 720, '720p HD'
    if any(k in text for k in ('540',)):
        return 540, '540p'
    if any(k in text for k in ('480',)):
        return 480, '480p SD'
    if any(k in text for k in ('360',)):
        return 360, '360p'
    if any(k in text for k in ('240',)):
        return 240, '240p'
    if re.search(r'(?:^|[^a-z])hd(?:[^a-z]|$)', text):
        return 720, 'HD Quality'
    if re.search(r'(?:^|[^a-z])sd(?:[^a-z]|$)', text):
        return 480, 'SD Quality'
    if 'high' in text or 'hq' in text:
        return 720, 'High Quality'
    if 'low' in text or 'lq' in text or 'mobile' in text:
        return 360, 'Low Quality'
    return 0, (hint_label.strip() if hint_label.strip() else 'Standard Quality')

def _extract_page_meta(html_text: str, page_url: str) -> Dict[str, Any]:
    import html as html_lib
    import urllib.parse
    meta: Dict[str, Any] = {'title': '', 'thumbnail': None, 'uploader': ''}

    # Title candidates
    for pat in (
        r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:title["\']',
        r'<meta[^>]+name=["\']twitter:title["\'][^>]+content=["\']([^"\']+)["\']',
        r'<title[^>]*>([^<]+)</title>',
    ):
        m = re.search(pat, html_text, re.IGNORECASE)
        if m and m.group(1).strip():
            meta['title'] = html_lib.unescape(m.group(1).strip())
            break

    # Thumbnail candidates
    for pat in (
        r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']',
        r'<meta[^>]+name=["\']twitter:image["\'][^>]+content=["\']([^"\']+)["\']',
        r'<video[^>]+poster=["\']([^"\']+)["\']',
    ):
        m = re.search(pat, html_text, re.IGNORECASE)
        if m and m.group(1).strip():
            meta['thumbnail'] = _unescape_media_url(m.group(1), page_url)
            break

    # Site / uploader
    for pat in (
        r'<meta[^>]+property=["\']og:site_name["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+name=["\']author["\'][^>]+content=["\']([^"\']+)["\']',
    ):
        m = re.search(pat, html_text, re.IGNORECASE)
        if m and m.group(1).strip():
            meta['uploader'] = html_lib.unescape(m.group(1).strip())
            break

    if not meta['uploader']:
        meta['uploader'] = urllib.parse.urlparse(page_url).netloc.replace('www.', '')
    return meta

def _fetch_html_page(url: str, referer: Optional[str] = None, timeout: int = 12) -> tuple:
    import urllib.request
    headers = {
        'User-Agent': _DEFAULT_UA,
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        'Accept-Language': 'en-US,en;q=0.9',
    }
    if referer:
        headers['Referer'] = referer
    req = urllib.request.Request(url, headers=headers)
    resp = urllib.request.urlopen(req, timeout=timeout)
    ctype = (resp.headers.get('Content-Type') or '').lower()
    if any(b in ctype for b in ('video/', 'audio/', 'application/octet-stream')):
        return '', resp.url, ctype
    html_text = resp.read(2 * 1024 * 1024).decode('utf-8', errors='ignore')
    return html_text, resp.url, ctype

def _head_media_size(media_url: str, referer: Optional[str] = None) -> int:
    import urllib.request
    headers = {'User-Agent': _DEFAULT_UA}
    if referer:
        headers['Referer'] = referer
    try:
        req = urllib.request.Request(media_url, method='HEAD', headers=headers)
        with urllib.request.urlopen(req, timeout=4) as resp:
            cl = resp.headers.get('Content-Length')
            if cl and cl.isdigit():
                return int(cl)
    except Exception:
        pass
    return 0

def _extract_candidates_from_html(html_text: str, page_url: str) -> Dict[str, Any]:
    """Extracts HLS, DASH, HTML5 <video>/<source>, JS quality sources, meta tags, and iframes."""
    normalized_html = html_text.replace('\\/', '/').replace('\\u002F', '/').replace('\\u0026', '&')

    # 1. HLS & DASH streams
    m3u8s = []
    for raw in re.findall(r'["\']([^"\'<>\s]+\.m3u8[^"\'<>\s]*)["\']', normalized_html, re.IGNORECASE):
        u = _unescape_media_url(raw, page_url)
        if u.startswith('http') and u not in m3u8s:
            m3u8s.append(u)

    mpds = []
    for raw in re.findall(r'["\']([^"\'<>\s]+\.mpd[^"\'<>\s]*)["\']', normalized_html, re.IGNORECASE):
        u = _unescape_media_url(raw, page_url)
        if u.startswith('http') and u not in mpds:
            mpds.append(u)

    # 2. Structured <source> tags (capture quality labels/res attributes)
    labeled_direct: List[Dict[str, Any]] = []
    seen_direct = set()

    for tag in re.findall(r'<source\b[^>]*>', html_text, re.IGNORECASE):
        src_m = re.search(r'(?:src|data-src)=["\']([^"\']+)["\']', tag, re.IGNORECASE)
        if not src_m:
            continue
        u = _unescape_media_url(src_m.group(1), page_url)
        if not u.startswith('http') or u in seen_direct:
            continue
        if any(bad in u.lower() for bad in ('.js', '.css', '.png', '.jpg', '.gif', '.svg', 'blank.')):
            continue
        lbl_m = re.search(r'(?:label|title|data-quality|data-res|size|res)=["\']?([^"\'\s>]+)', tag, re.IGNORECASE)
        hint = lbl_m.group(1) if lbl_m else ''
        seen_direct.add(u)
        labeled_direct.append({'url': u, 'hint': hint})

    # <video src="..."> or data-src
    for tag in re.findall(r'<video\b[^>]*>', html_text, re.IGNORECASE):
        for attr in ('src', 'data-src', 'data-hls', 'data-mp4'):
            m = re.search(rf'\b{attr}=["\']([^"\']+)["\']', tag, re.IGNORECASE)
            if m:
                u = _unescape_media_url(m.group(1), page_url)
                if u.startswith('http') and not u.startswith('blob:') and u not in seen_direct:
                    if '.m3u8' in u.lower():
                        if u not in m3u8s:
                            m3u8s.append(u)
                    elif '.mpd' in u.lower():
                        if u not in mpds:
                            mpds.append(u)
                    else:
                        seen_direct.add(u)
                        labeled_direct.append({'url': u, 'hint': ''})

    # 3. JS player objects: {"file"/"src"/"url": "...mp4|webm...", "label"/"res"/"size"/"quality": "..."}
    js_obj_pat = re.compile(
        r'\{[^{}]{0,250}?(?:file|src|url)["\']?\s*:\s*["\']([^"\']+\.(?:mp4|webm|mov|m4v|m3u8|mpd)[^"\']*)["\'][^{}]{0,250}?\}',
        re.IGNORECASE | re.DOTALL
    )
    for m in js_obj_pat.finditer(normalized_html):
        block = m.group(0)
        u = _unescape_media_url(m.group(1), page_url)
        if not u.startswith('http'):
            continue
        if '.m3u8' in u.lower():
            if u not in m3u8s:
                m3u8s.append(u)
            continue
        if '.mpd' in u.lower():
            if u not in mpds:
                mpds.append(u)
            continue
        if u not in seen_direct:
            hm = re.search(r'(?:label|res|size|quality)["\']?\s*:\s*["\']?([^"\',}\s]+)', block, re.IGNORECASE)
            hint = hm.group(1) if hm else ''
            seen_direct.add(u)
            labeled_direct.append({'url': u, 'hint': hint})

    # 4. OpenGraph / Twitter / JSON-LD meta video URLs
    meta_pats = (
        r'<meta[^>]+(?:property|name)=["\'](?:og:video(?::url|:secure_url)?|twitter:player:stream)["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\'](?:og:video(?::url|:secure_url)?|twitter:player:stream)["\']',
        r'"(?:contentUrl|embedUrl)"\s*:\s*"([^"]+)"',
    )
    meta_embeds = []
    for pat in meta_pats:
        for raw in re.findall(pat, normalized_html, re.IGNORECASE):
            u = _unescape_media_url(raw, page_url)
            if not u.startswith('http'):
                continue
            low = u.lower()
            if '.m3u8' in low:
                if u not in m3u8s:
                    m3u8s.append(u)
            elif '.mpd' in low:
                if u not in mpds:
                    mpds.append(u)
            elif any(ext in low for ext in ('.mp4', '.webm', '.mov', '.m4v')):
                if u not in seen_direct:
                    seen_direct.add(u)
                    labeled_direct.append({'url': u, 'hint': ''})
            elif u not in meta_embeds:
                meta_embeds.append(u)

    # 5. Any remaining direct mp4/webm/mov/m4v URLs in scripts/HTML
    for raw in re.findall(r'["\']([^"\'<>\s]+\.(?:mp4|webm|mov|m4v)(?:\?[^"\'<>\s]*)?)["\']', normalized_html, re.IGNORECASE):
        u = _unescape_media_url(raw, page_url)
        low = u.lower()
        if u.startswith('http') and u not in seen_direct:
            if not any(bad in low for bad in ('.js', '.css', 'blank.mp4', 'pixel.mp4', '/ads/', 'adserver')):
                seen_direct.add(u)
                labeled_direct.append({'url': u, 'hint': ''})

    # 6. Embedded iframes (src, data-src, data-lazy-src)
    skip_iframes = (
        'doubleclick', 'googlesyndication', 'advertising', 'analytics',
        'facebook.com/plugins', 'twitter.com/widgets', 'platform.twitter',
        'disqus', 'recaptcha', 'hcaptcha', 'cloudflare', 'googletagmanager'
    )
    iframes = list(meta_embeds)
    for tag in re.findall(r'<iframe\b[^>]*>', html_text, re.IGNORECASE):
        for attr in ('src', 'data-src', 'data-lazy-src', 'data-embed-src'):
            m = re.search(rf'\b{attr}=["\']([^"\']+)["\']', tag, re.IGNORECASE)
            if m:
                u = _unescape_media_url(m.group(1), page_url)
                if u.startswith('http') and not any(s in u.lower() for s in skip_iframes) and u not in iframes:
                    iframes.append(u)

    return {
        'm3u8s': m3u8s,
        'mpds': mpds,
        'direct_list': labeled_direct,
        'iframes': iframes,
    }


def _parse_universal_formats(info: Dict[str, Any], default_direct_url: str = '') -> tuple:
    """Parses yt-dlp info['formats'] into clean sorted (video_formats, audio_formats)."""
    duration = info.get('duration', 0) or 0
    formats = info.get('formats') or []

    # ---- Audio streams ----
    best_audio_size = 0
    best_audio_abr = 128
    audio_formats = []
    seen_audio_keys = set()

    # Sort audio highest bitrate first
    audio_candidates = [
        f for f in formats
        if f.get('vcodec') == 'none' and f.get('acodec') not in (None, 'none')
    ]
    audio_candidates.sort(key=lambda x: ((x.get('abr') or 0), (x.get('filesize') or x.get('filesize_approx') or 0)), reverse=True)

    for f in audio_candidates:
        abr = round(f.get('abr') or 0)
        size = f.get('filesize') or f.get('filesize_approx') or 0
        ext = f.get('ext', 'audio')
        if size > best_audio_size:
            best_audio_size = size
            best_audio_abr = abr or 128
        key = (ext, abr)
        if key not in seen_audio_keys:
            seen_audio_keys.add(key)
            audio_formats.append({
                'format_id': f.get('format_id', ''),
                'ext': ext,
                'abr': abr,
                'size': format_bytes(size) if size else ('~' + format_bytes((abr * 1000 / 8) * duration) if (abr and duration) else 'Unknown'),
                'codec': f.get('acodec', ''),
                'direct_url': f.get('_direct_url') or default_direct_url,
            })

    # ---- Video streams ----
    audio_exts = {'mp3', 'm4a', 'ogg', 'opus', 'wav', 'aac', 'flac', 'weba'}
    raw_video_candidates = []
    for f in formats:
        vcodec = f.get('vcodec')
        ext = (f.get('ext') or '').lower()
        if vcodec == 'none':
            continue
        if vcodec is None and ext in audio_exts:
            continue
        raw_video_candidates.append(f)

    # Sort candidates so best fps/codec/bitrate/audio wins per tier
    raw_video_candidates.sort(
        key=lambda f: (
            min(f.get('width') or 0, f.get('height') or 0) if (f.get('width') and f.get('height')) else (f.get('height') or f.get('width') or 0),
            round(f.get('fps') or 0),
            1 if f.get('acodec') not in (None, 'none') else 0,
            f.get('tbr') or f.get('vbr') or 0,
            f.get('filesize') or f.get('filesize_approx') or 0,
        ),
        reverse=True
    )

    video_formats = []
    seen_tiers = set()

    for f in raw_video_candidates:
        height = f.get('height') or 0
        width = f.get('width') or 0
        is_vertical = bool(width and height and height > width)
        eff_res = min(width, height) if (width and height) else (height or width)
        fps = f.get('fps') or 0
        fps_int = round(fps) if fps else 0
        fps_bucket = fps_int if fps_int >= 50 else 30
        vcodec = f.get('vcodec') or ''
        acodec = f.get('acodec')
        has_audio = acodec not in (None, 'none')
        tbr = f.get('tbr') or f.get('vbr') or 0
        fmt_note = (f.get('format_note') or '').strip()

        # Normalize codec label
        vlow = vcodec.lower()
        if 'avc' in vlow or 'h264' in vlow:
            codec_short = 'H.264'
        elif 'vp9' in vlow or 'vp09' in vlow:
            codec_short = 'VP9'
        elif 'av01' in vlow or 'av1' in vlow:
            codec_short = 'AV1'
        elif 'hevc' in vlow or 'h265' in vlow or 'hvc1' in vlow:
            codec_short = 'H.265'
        elif vcodec and vcodec != 'none':
            codec_short = vcodec.split('.')[0][:12]
        else:
            codec_short = 'MP4/Auto'

        # Keep watermark/no_watermark distinct if noted (e.g. TikTok)
        note_tag = 'nowm' if 'watermark' in fmt_note.lower() and 'no' in fmt_note.lower() else ''

        if eff_res >= 90:
            tier_key = (eff_res, fps_bucket, codec_short if codec_short != 'MP4/Auto' else '', note_tag)
        else:
            # Unknown resolution — deduplicate by bitrate bucket or format_id
            tier_key = ('tbr', int(round(tbr / 100)) if tbr else f.get('format_id', ''), fmt_note)

        if tier_key in seen_tiers:
            continue
        seen_tiers.add(tier_key)

        size_v = f.get('filesize') or f.get('filesize_approx') or 0
        total_size = (size_v + (0 if has_audio else best_audio_size)) if size_v > 0 else 0
        if total_size == 0 and duration and tbr:
            total_size = ((tbr + (0 if has_audio else best_audio_abr)) * 1000 / 8) * duration

        # Human-readable resolution label
        if eff_res >= 2160:
            res_lbl = '4K Ultra HD'
        elif eff_res >= 1440:
            res_lbl = '2K Quad HD'
        elif eff_res >= 1080:
            res_lbl = '1080p Full HD'
        elif eff_res >= 720:
            res_lbl = '720p HD'
        elif eff_res >= 540:
            res_lbl = '540p'
        elif eff_res >= 480:
            res_lbl = '480p SD'
        elif eff_res >= 360:
            res_lbl = '360p'
        elif eff_res >= 90:
            res_lbl = f'{eff_res}p'
        elif fmt_note:
            res_lbl = fmt_note[:24]
        elif tbr:
            res_lbl = f"~{int(tbr)} kbps"
        else:
            res_lbl = 'Standard Quality'

        label_parts = [res_lbl]
        if is_vertical and eff_res >= 90:
            label_parts.append("(Vertical)")
        if fps_int >= 50:
            label_parts.append(f"{fps_int}fps")
        if fmt_note and fmt_note.lower() not in res_lbl.lower() and len(fmt_note) <= 18:
            if any(w in fmt_note.lower() for w in ('watermark', 'hdr', 'source', 'hd', 'sd')):
                label_parts.append(f"[{fmt_note}]")
        label = " ".join(label_parts)

        raw_fid = str(f.get('format_id', '') or '')
        if f.get('_custom_format_id'):
            fmt_selector = f['_custom_format_id']
        elif raw_fid and has_audio:
            fmt_selector = f"{raw_fid}/best[height<={height}]/best" if height else f"{raw_fid}/best"
        elif raw_fid and acodec == 'none':
            fmt_selector = f"{raw_fid}+bestaudio/{raw_fid}/bestvideo[height<={height}]+bestaudio/best" if height else f"{raw_fid}+bestaudio/best"
        elif raw_fid:
            fmt_selector = f"{raw_fid}+bestaudio/{raw_fid}/best"
        elif height:
            fmt_selector = f"bestvideo[height<={height}]+bestaudio/best[height<={height}]"
        else:
            fmt_selector = 'bestvideo+bestaudio/best'

        video_formats.append({
            'format_id': fmt_selector,
            'raw_format_id': raw_fid,
            'height': eff_res if eff_res >= 90 else (height or 0),
            'actual_height': height,
            'width': width,
            'is_vertical': is_vertical,
            'fps': fps_int,
            'tbr': round(tbr) if tbr else 0,
            'label': label,
            'size_str': format_bytes(total_size) if total_size else 'Unknown',
            'codec': codec_short,
            'ext': f.get('ext', 'mp4') or 'mp4',
            'has_audio': has_audio,
            'direct_url': f.get('_direct_url') or default_direct_url,
        })

    video_formats.sort(key=lambda x: (x['height'], x['fps'], x['tbr']), reverse=True)

    if not video_formats and (formats or info.get('url')):
        f_size = info.get('filesize') or info.get('filesize_approx') or 0
        video_formats.append({
            'format_id': 'bestvideo+bestaudio/best',
            'raw_format_id': 'best',
            'height': 720,
            'actual_height': 720,
            'width': 0,
            'is_vertical': False,
            'fps': 30,
            'tbr': 0,
            'label': 'Best Available Quality',
            'size_str': format_bytes(f_size) if f_size else 'Unknown',
            'codec': info.get('vcodec', 'Auto') or 'Auto',
            'ext': info.get('ext', 'mp4') or 'mp4',
            'has_audio': True,
            'direct_url': default_direct_url,
        })

    return video_formats, audio_formats


def _build_universal_result(
    info: Dict[str, Any],
    original_url: str,
    resolved_via: Optional[str] = None,
    http_headers: Optional[Dict[str, str]] = None,
    page_meta: Optional[Dict[str, Any]] = None,
    resources: Optional[List[Dict[str, Any]]] = None
) -> Dict[str, Any]:
    import urllib.parse

    title = info.get('title') or info.get('fulltitle') or ''
    if title in ('master', 'Master', 'index', 'playlist', 'video', ''):
        title = (page_meta or {}).get('title') or title or 'Video'
    if not title:
        title = 'Video'

    uploader = info.get('uploader') or info.get('channel') or info.get('creator') or (page_meta or {}).get('uploader', '')
    duration = info.get('duration', 0) or 0
    thumbnail = info.get('thumbnail') or (page_meta or {}).get('thumbnail')
    extractor = info.get('extractor_key') or info.get('ie_key', 'Unknown')
    if resolved_via:
        netloc = urllib.parse.urlparse(original_url).netloc.replace('www.', '')
        extractor = netloc or extractor

    webpage_url = original_url or info.get('webpage_url', '')
    download_url = resolved_via if resolved_via else (info.get('webpage_url') or original_url)
    description = (info.get('description') or '')[:200]
    view_count = info.get('view_count', 0)
    like_count = info.get('like_count', 0)
    upload_date = info.get('upload_date', '')

    video_formats, audio_formats = _parse_universal_formats(info, default_direct_url=download_url)

    def _safe_int_str(val):
        if not val:
            return 'N/A'
        try:
            return f"{int(val):,}"
        except (ValueError, TypeError):
            return str(val)

    return {
        'title': title,
        'uploader': uploader,
        'duration': duration,
        'duration_str': format_duration(duration),
        'thumbnail': thumbnail,
        'extractor': extractor,
        'webpage_url': webpage_url,
        'download_url': download_url,
        'resolved_via': resolved_via,
        'http_headers': http_headers,
        'description': description,
        'view_count': _safe_int_str(view_count),
        'like_count': _safe_int_str(like_count),
        'upload_date': upload_date,
        'video_formats': video_formats,
        'audio_formats': audio_formats,
        'has_video': len(video_formats) > 0,
        'resources': resources or [],
    }


def _scrape_page_resources(page_url: str, base_ydl_opts: Dict[str, Any]) -> tuple:
    """
    Deep fallback scraper for any webpage:
    Finds HLS (.m3u8), DASH (.mpd), multi-quality HTML5/JS direct MP4/WebM sources,
    and embedded player iframes (up to 2 levels deep).
    Returns (list_of_built_results, page_meta).
    """
    import urllib.parse

    try:
        html_text, final_url, ctype = _fetch_html_page(page_url, timeout=12)
    except Exception:
        return [], {}

    # If the URL itself points directly to a video file
    if not html_text and any(b in ctype for b in ('video/', 'audio/')):
        try:
            with yt_dlp.YoutubeDL(base_ydl_opts) as ydl:
                info = ydl.extract_info(final_url, download=False)
            res = _build_universal_result(info, page_url, resolved_via=final_url)
            return [res], {'title': res['title']}
        except Exception:
            return [], {}

    page_meta = _extract_page_meta(html_text, final_url)
    cands = _extract_candidates_from_html(html_text, final_url)
    results: List[Dict[str, Any]] = []
    seen_targets = set()

    def _try_ydl_extract(target_url: str, referer: str) -> Optional[Dict[str, Any]]:
        if target_url in seen_targets:
            return None
        seen_targets.add(target_url)
        opts = dict(base_ydl_opts)
        hdrs = {'User-Agent': _DEFAULT_UA, 'Referer': referer}
        opts['http_headers'] = hdrs
        opts['referer'] = referer
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(target_url, download=False)
            if info and (info.get('formats') or info.get('url')):
                return _build_universal_result(
                    info,
                    original_url=page_url,
                    resolved_via=target_url,
                    http_headers=hdrs,
                    page_meta=page_meta,
                )
        except Exception:
            pass
        return None

    # 1. Try HLS (.m3u8) and DASH (.mpd) found directly on page
    for stream_url in (cands['m3u8s'][:5] + cands['mpds'][:3]):
        res = _try_ydl_extract(stream_url, final_url)
        if res and res.get('has_video'):
            results.append(res)

    # 2. Group multi-quality direct media URLs (e.g. 1080p.mp4, 720p.mp4, 480p.mp4)
    direct_list = cands['direct_list']
    if direct_list:
        synthetic_formats = []
        base_dl_url = direct_list[0]['url']
        for idx_d, d_item in enumerate(direct_list[:8]):
            d_url = d_item['url']
            if d_url in seen_targets:
                continue
            seen_targets.add(d_url)
            inferred_h, inferred_lbl = _infer_quality_from_url(d_url, d_item.get('hint', ''))
            sz = _head_media_size(d_url, referer=final_url)
            ext_m = re.search(r'\.(mp4|webm|mov|m4v)(?:\?|$)', d_url, re.IGNORECASE)
            ext = ext_m.group(1).lower() if ext_m else 'mp4'
            synthetic_formats.append({
                'format_id': f'direct_{idx_d}',
                '_custom_format_id': 'best',
                '_direct_url': d_url,
                'height': inferred_h,
                'width': 0,
                'fps': 30,
                'ext': ext,
                'vcodec': ext,
                'acodec': 'aac',
                'filesize': sz,
                'format_note': '' if inferred_h else inferred_lbl,
            })

        if synthetic_formats:
            hdrs = {'User-Agent': _DEFAULT_UA, 'Referer': final_url}
            synth_info = {
                'id': re.sub(r'\W+', '', urllib.parse.urlparse(final_url).path)[-12:] or 'webvideo',
                'title': page_meta.get('title') or 'Web Video',
                'uploader': page_meta.get('uploader', ''),
                'thumbnail': page_meta.get('thumbnail'),
                'duration': 0,
                'extractor_key': urllib.parse.urlparse(final_url).netloc.replace('www.', ''),
                'webpage_url': page_url,
                'formats': synthetic_formats,
            }
            res = _build_universal_result(
                synth_info,
                original_url=page_url,
                resolved_via=base_dl_url,
                http_headers=hdrs,
                page_meta=page_meta,
            )
            results.append(res)

    # 3. Embedded iframes (up to 6 non-ad iframes, 2 levels deep)
    for iframe_url in cands['iframes'][:6]:
        if len(results) >= 6:
            break
        # First try yt-dlp directly on the iframe
        res = _try_ydl_extract(iframe_url, final_url)
        if res and res.get('has_video'):
            results.append(res)
            continue

        # Scrape inside the iframe HTML
        try:
            html2, final2, _ = _fetch_html_page(iframe_url, referer=final_url, timeout=10)
            if not html2:
                continue
            meta2 = _extract_page_meta(html2, final2)
            merged_meta = {
                'title': page_meta.get('title') or meta2.get('title'),
                'thumbnail': page_meta.get('thumbnail') or meta2.get('thumbnail'),
                'uploader': page_meta.get('uploader') or meta2.get('uploader'),
            }
            cands2 = _extract_candidates_from_html(html2, final2)

            found_in_iframe = False
            for s2 in (cands2['m3u8s'][:4] + cands2['mpds'][:2]):
                res2 = _try_ydl_extract(s2, final2)
                if res2 and res2.get('has_video'):
                    if not res2.get('thumbnail') and merged_meta.get('thumbnail'):
                        res2['thumbnail'] = merged_meta['thumbnail']
                    results.append(res2)
                    found_in_iframe = True
                    break

            if not found_in_iframe and cands2['direct_list']:
                synth2 = []
                for idx2, d2 in enumerate(cands2['direct_list'][:8]):
                    u2 = d2['url']
                    if u2 in seen_targets:
                        continue
                    seen_targets.add(u2)
                    ih, ilbl = _infer_quality_from_url(u2, d2.get('hint', ''))
                    sz2 = _head_media_size(u2, referer=final2)
                    ext_m = re.search(r'\.(mp4|webm|mov|m4v)(?:\?|$)', u2, re.IGNORECASE)
                    ext = ext_m.group(1).lower() if ext_m else 'mp4'
                    synth2.append({
                        'format_id': f'iframe_direct_{idx2}',
                        '_custom_format_id': 'best',
                        '_direct_url': u2,
                        'height': ih,
                        'width': 0,
                        'fps': 30,
                        'ext': ext,
                        'vcodec': ext,
                        'acodec': 'aac',
                        'filesize': sz2,
                        'format_note': '' if ih else ilbl,
                    })
                if synth2:
                    hdrs2 = {'User-Agent': _DEFAULT_UA, 'Referer': final2}
                    res2 = _build_universal_result(
                        {
                            'id': 'embed_' + str(len(results) + 1),
                            'title': merged_meta.get('title') or 'Embedded Video',
                            'uploader': merged_meta.get('uploader', ''),
                            'thumbnail': merged_meta.get('thumbnail'),
                            'duration': 0,
                            'extractor_key': urllib.parse.urlparse(page_url).netloc.replace('www.', ''),
                            'webpage_url': page_url,
                            'formats': synth2,
                        },
                        original_url=page_url,
                        resolved_via=cands2['direct_list'][0]['url'],
                        http_headers=hdrs2,
                        page_meta=merged_meta,
                    )
                    results.append(res2)
                    found_in_iframe = True

            # One nested iframe hop (e.g. wrapper iframe -> player iframe)
            if not found_in_iframe:
                for sub_iframe in cands2['iframes'][:2]:
                    res_sub = _try_ydl_extract(sub_iframe, final2)
                    if res_sub and res_sub.get('has_video'):
                        results.append(res_sub)
                        break
        except Exception:
            pass

    return results, page_meta


def extract_universal_video_info(url: str, auth_config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Extracts video info and all selectable qualities from ANY website:
    1) Tries yt-dlp natively (1,750+ sites, including multi-video posts/carousels).
    2) Falls back to deep HTML/JS/iframe/HLS/DASH scraper for unsupported sites
       or pages with multiple embedded video resources.
    """
    url = _normalize_web_url(url)
    ydl_opts = get_base_ydl_opts(auth_config)

    primary_info = None
    primary_err = None

    # Strategy 1: Try yt-dlp directly
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            primary_info = ydl.extract_info(url, download=False)
    except Exception as e:
        primary_err = e

    # Handle multi-video / carousel / playlist results from Strategy 1
    if primary_info and ('entries' in primary_info or primary_info.get('_type') in ('playlist', 'multi_video')):
        raw_entries = [e for e in (primary_info.get('entries') or []) if e]
        if len(raw_entries) == 1:
            e0 = raw_entries[0]
            if e0.get('formats') or e0.get('url'):
                if not e0.get('formats') and e0.get('url'):
                    try:
                        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                            e0 = ydl.extract_info(e0['url'], download=False)
                    except Exception:
                        pass
                if e0 and e0.get('formats'):
                    return _build_universal_result(e0, url)
        elif len(raw_entries) > 1:
            resources = []
            first_built = None
            for idx, entry in enumerate(raw_entries[:15]):
                e_url = entry.get('webpage_url') or entry.get('url') or url
                e_title = entry.get('title') or f"Video #{idx + 1}"
                if entry.get('formats'):
                    built = _build_universal_result(entry, e_url)
                    if first_built is None:
                        first_built = built
                    resources.append({
                        'index': idx + 1,
                        'title': built['title'],
                        'duration_str': built.get('duration_str', '00:00'),
                        'url': e_url,
                        'extractor': built.get('extractor', ''),
                        'data': built,
                    })
                else:
                    if first_built is None:
                        try:
                            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                                full_e = ydl.extract_info(e_url, download=False)
                            first_built = _build_universal_result(full_e, e_url)
                        except Exception:
                            first_built = None
                    resources.append({
                        'index': idx + 1,
                        'title': e_title,
                        'duration_str': format_duration(entry.get('duration')),
                        'url': e_url,
                        'extractor': primary_info.get('extractor_key', ''),
                        'data': first_built if (idx == 0 and first_built) else None,
                    })
            if first_built:
                first_built['resources'] = resources
                return first_built

    # Single video result from Strategy 1
    if primary_info and (primary_info.get('formats') or primary_info.get('url')):
        built = _build_universal_result(primary_info, url)
        # If Generic extractor returned no useful formats, also check deep scraper
        ie_key = (primary_info.get('extractor_key') or '').lower()
        if built.get('has_video') and not (ie_key == 'generic' and len(built.get('video_formats', [])) <= 1 and built['video_formats'][0].get('label') == 'Best Available Quality'):
            return built
        # Otherwise try Strategy 2 to see if richer multi-quality streams exist
        scraped_results, _ = _scrape_page_resources(url, ydl_opts)
        if scraped_results:
            primary_res = scraped_results[0]
            if len(scraped_results) > 1:
                primary_res['resources'] = [
                    {
                        'index': i + 1,
                        'title': r.get('title') or f"Video Resource #{i + 1}",
                        'duration_str': r.get('duration_str', '00:00'),
                        'url': r.get('download_url', url),
                        'extractor': f"{len(r.get('video_formats', []))} qualities",
                        'data': r,
                    }
                    for i, r in enumerate(scraped_results)
                ]
            return primary_res
        if built.get('has_video'):
            return built

    # Strategy 2: Deep webpage resource scraper
    scraped_results, _ = _scrape_page_resources(url, ydl_opts)
    if scraped_results:
        primary_res = scraped_results[0]
        if len(scraped_results) > 1:
            primary_res['resources'] = [
                {
                    'index': i + 1,
                    'title': f"Resource #{i + 1}: {(r.get('title') or 'Video')[:45]}",
                    'duration_str': r.get('duration_str', '00:00'),
                    'url': r.get('download_url', url),
                    'extractor': f"{len(r.get('video_formats', []))} qualities",
                    'data': r,
                }
                for i, r in enumerate(scraped_results)
            ]
        return primary_res

    err_str = str(primary_err) if primary_err else "No video streams found on this page."
    raise Exception(
        f"Could not extract any playable video stream from this website.\n"
        f"Details: {err_str[:220]}"
    )
