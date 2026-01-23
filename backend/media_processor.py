"""
media_processor.py

Handles video downloading, audio extraction, and frame sampling.
Refactored to use OpenCV only and force H.264 for compatibility.
"""

import os
import logging
import cv2
import yt_dlp
import subprocess

logger = logging.getLogger(__name__)

def process_video_input(video_path: str, is_url: bool = False) -> dict:
    """
    Downloads video if URL, calculates duration using OpenCV.
    Forces H.264 encoding to ensure OpenCV can read frames in Docker.
    """
    local_path = video_path

    # 1. Download if URL
    if is_url:
        logger.info(f"Downloading video from URL: {video_path}")
        if not os.path.exists("temp"):
            os.makedirs("temp")
            
        ydl_opts = {
            'format': 'bestvideo[vcodec^=avc]+bestaudio[ext=m4a]/best[ext=mp4]/best',
            'js_runtimes': {'node': {}},
            'postprocessors': [{
                'key': 'FFmpegVideoConvertor',
                'preferedformat': 'mp4',
            }],
            'postprocessor_args': {
                'videoconvertor': [
                    '-c:v', 'libx264',
                    '-c:a', 'aac',
                    '-movflags', '+faststart',
                    '-threads', '4',
                    '-err_detect', 'ignore_err'
                ],
            },
            'outtmpl': 'temp/%(id)s.%(ext)s',
            'quiet': True,
            'noplaylist': True,
            'force_overwrites': True,
            'socket_timeout': 300,
            'http_headers': {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
            }
        }
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(video_path, download=True)
                local_path = ydl.prepare_filename(info)
                
                base, _ = os.path.splitext(local_path)
                if not os.path.exists(local_path) and os.path.exists(base + ".mp4"):
                    local_path = base + ".mp4"

        except Exception as e:
            logger.error(f"Download failed: {e}")
            if 'info' in locals() and info:
                try:
                    partial = ydl.prepare_filename(info)
                    if os.path.exists(partial) and os.path.getsize(partial) == 0:
                        os.remove(partial)
                except:
                    pass
            raise e

    # 2. Get Duration using OpenCV
    duration = 0
    try:
        cap = cv2.VideoCapture(local_path)
        if cap.isOpened():
            fps = cap.get(cv2.CAP_PROP_FPS)
            frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT)
            if fps > 0:
                duration = frame_count / fps
            cap.release()
        else:
            logger.error(f"Could not open video file: {local_path}")
    except Exception as e:
        logger.error(f"Error reading video duration: {e}")

    logger.info(f"Video processed. Duration: {duration:.2f}s")

    return {
        "video_path": local_path,
        "duration": duration
    }

def extract_frames_for_gemini(video_path: str, segments: list) -> dict:
    """
    Extracts one JPEG buffer per segment to send to Gemini.
    """
    frames = {}
    cap = cv2.VideoCapture(video_path)
    
    if not cap.isOpened():
        logger.error("CV2 could not open video for frame extraction.")
        return frames

    total_frames = cap.get(cv2.CAP_PROP_FRAME_COUNT)
    fps = cap.get(cv2.CAP_PROP_FPS)
    
    if total_frames == 0 or fps == 0:
        logger.warning("Video appears empty or invalid.")
        return frames

    for seg in segments:
        # 🛡️ FAILSAFE: Calculate duration if missing to prevent KeyError
        start = seg.get('start', 0)
        end = seg.get('end', 0)
        duration = seg.get('duration', end - start)
        
        mid_sec = start + (duration / 2)
        target_frame = int(mid_sec * fps)
        
        if target_frame >= total_frames:
            break
            
        cap.set(cv2.CAP_PROP_POS_FRAMES, target_frame)
        ret, frame = cap.read()
        if ret:
            h, w = frame.shape[:2]
            scale = 640 / w
            new_dim = (640, int(h * scale))
            resized = cv2.resize(frame, new_dim)
            success, buffer = cv2.imencode(".jpg", resized)
            if success:
                frames[seg['id']] = buffer.tobytes()
    
    cap.release()
    return frames

def extract_audio_for_gemini(video_path: str) -> str:
    """
    Extracts audio from video and saves as a lightweight MP3.
    Returns the path to the MP3 file.
    """
    base, _ = os.path.splitext(video_path)
    audio_path = base + ".mp3"
    
    logger.info(f"Extracting audio track to: {audio_path}")
    
    try:
        cmd = [
            'ffmpeg', '-i', video_path,
            '-vn',              
            '-acodec', 'libmp3lame', 
            '-q:a', '4',        
            '-y',               
            audio_path
        ]
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        return audio_path
        
    except Exception as e:
        logger.error(f"Audio extraction failed: {e}")
        return None