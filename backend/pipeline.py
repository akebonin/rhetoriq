"""
pipeline.py - Logic Forensics Edition (Restored & Fixed)
"""

from typing import Dict, Any, List
import json
import logging
import os
import re
import math
import traceback
import time
import random

# --- IMPORTS & SETUP ---
try:
    import google.generativeai as genai
    from google.api_core import client_options 
    
    # Configure with REST to avoid gRPC timeouts
    genai.configure(
        api_key=os.environ.get("GOOGLE_API_KEY"),
        transport="rest"
    )
    GEMINI_AVAILABLE = True
except ImportError:
    GEMINI_AVAILABLE = False
    print("WARNING: google-generativeai not installed. Using stubs.")
except Exception as e:
    print(f"WARNING: Transport config failed ({e}). Trying default.")
    try:
        import google.generativeai as genai
        genai.configure(api_key=os.environ.get("GOOGLE_API_KEY"))
        GEMINI_AVAILABLE = True
    except:
        GEMINI_AVAILABLE = False

try:
    from media_processor import process_video_input, extract_frames_for_gemini, extract_audio_for_gemini
    MEDIA_PROCESSOR_AVAILABLE = True
    print("✅ Media Processor loaded successfully.")
except ImportError:
    MEDIA_PROCESSOR_AVAILABLE = False
    print("❌ CRITICAL: Could not import media_processor.")
except Exception as e:
    MEDIA_PROCESSOR_AVAILABLE = False
    print(f"❌ CRITICAL: Unexpected error loading media_processor: {e}")

# ==============================================================
# CONFIGURATION
# ==============================================================
logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

SEGMENT_SECONDS = 5
GEMINI_MODEL_NAME = "gemini-3-flash-preview"
# 🔴 MOBILE FIX: Heavy padding to force mobile networks to flush the buffer
MOBILE_PADDING = " " * 8192 

# ==============================================================
# Helpers
# ==============================================================

def clean_json(text):
    """Helper to strip markdown backticks."""
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(json)?", "", text)
        text = re.sub(r"```$", "", text)
    return text.strip()

def run_heuristic_fallback(segments):
    logger.info("⚠️ Running Heuristic Fallback")
    res = {
        "pressure": [], "audio": [], "visual": [], "linguistic": [], "logic_leaks": [],
        "target": {"primary_emotion": "Simulated Urgency", "rationale": "Fallback mode."},
        "synthesis": {"summary": "Analysis running in offline mode.", "key_moments": []}
    }
    for s in segments:
        intensity = random.uniform(0.1, 0.9)
        res["pressure"].append({"segment_id": s["id"], "pressure": round(intensity, 2)})
        res["audio"].append({"segment_id": s["id"], "techniques": ["simulated_audio"], "intensity": 0.5})
        res["visual"].append({"segment_id": s["id"], "framing": "medium_shot", "intensity": 0.5})
        res["linguistic"].append({"segment_id": s["id"], "features": [], "intensity": 0.5})
    return res

def recompute_pressure(segments, audio_signals, visual_signals, linguistic_signals, options):
    """
    Re-calculates the pressure curve based on enabled/disabled signals.
    """
    if options.get("disable_audio"):
        w_a, w_v, w_l = 0.0, 0.35, 0.25
    else:
        w_a, w_v, w_l = 0.4, 0.35, 0.25

    new_curve = []
    
    for s in segments:
        seg_id = s["id"]
        
        a_obj = next((x for x in audio_signals if x["segment_id"] == seg_id), None)
        if a_obj and "intensity" in a_obj:
            a = float(a_obj["intensity"])
        elif a_obj and "techniques" in a_obj:
            a = min(len(a_obj["techniques"]) * 0.2, 1.0)
        else:
            a = 0.0

        v_obj = next((x for x in visual_signals if x["segment_id"] == seg_id), None)
        if v_obj and "intensity" in v_obj:
            v = float(v_obj["intensity"])
        elif v_obj and "framing" in v_obj:
            v = 0.8 if "close" in v_obj["framing"] else 0.5
        else:
            v = 0.0

        l_obj = next((x for x in linguistic_signals if x["segment_id"] == seg_id), None)
        if l_obj and "intensity" in l_obj:
            l = float(l_obj["intensity"])
        elif l_obj and "features" in l_obj:
             l = min(len(l_obj["features"]) * 0.2, 1.0)
        else:
            l = 0.0

        raw_pressure = (w_a * a) + (w_v * v) + (w_l * l)
        pressure = round(raw_pressure, 3)
        new_curve.append({
            "segment_id": seg_id,
            "pressure": pressure
        })

    return new_curve

# ==============================================================
# Streaming Core Entrypoint
# ==============================================================

def analyze_video(video_path: str, options: Dict[str, Any]):
    """
    GENERATOR FUNCTION: Yields status logs, then finally yields the result.
    """
    # 🔴 FIX: Flush buffer immediately for mobile
    yield json.dumps({"log": f"[SYSTEM] Initializing pipeline for {os.path.basename(video_path)}..."}) + MOBILE_PADDING + "\n"
    
    # 1. Ingest Media
    processed_path = video_path
    duration = 60
    audio_path = None

    if MEDIA_PROCESSOR_AVAILABLE:
        yield json.dumps({"log": "[MEDIA] Inspecting input source..."}) + MOBILE_PADDING + "\n"
        is_url = options.get("is_url", False) or (isinstance(video_path, str) and video_path.startswith("http"))
        
        try:
            media_data = process_video_input(video_path, is_url=is_url)
            processed_path = media_data["video_path"]
            duration = media_data["duration"]
            
            # 🚀 10-MINUTE CAP (600 seconds)
            if duration > 600:
                yield json.dumps({"log": f"[OPTIMIZATION] Video is too long ({duration:.0f}s). Capping to 10 minutes."}) + MOBILE_PADDING + "\n"
                duration = 600

            yield json.dumps({"log": f"[MEDIA] Success. Duration: {duration:.2f}s"}) + MOBILE_PADDING + "\n"
            
            if os.path.exists(processed_path):
                yield json.dumps({"log": "[AUDIO] Extracting frequency track..."}) + MOBILE_PADDING + "\n"
                audio_path = extract_audio_for_gemini(processed_path)

        except Exception as e:
            # ✅ ERROR HANDLER: Checks for YouTube blocks
            err_msg = str(e)
            if "Sign in" in err_msg or "403" in err_msg:
                yield json.dumps({"log": "❌ [ERROR] YouTube blocked the Cloud IP."}) + MOBILE_PADDING + "\n"
                yield json.dumps({"log": "👉 TIP: Download the video locally and use 'Select File' instead."}) + MOBILE_PADDING + "\n"
            else:
                yield json.dumps({"log": f"❌ [ERROR] Download failed: {err_msg}"}) + MOBILE_PADDING + "\n"
            return 
    else:
        duration = options.get("max_duration_seconds", 60)

    # 2. Segment Timeline
    yield json.dumps({"log": f"[TIMELINE] Segmenting video into {SEGMENT_SECONDS}s chunks..."}) + MOBILE_PADDING + "\n"
    segment_count = math.ceil(duration / SEGMENT_SECONDS)
    segments = []
    for i in range(segment_count):
        start = i * SEGMENT_SECONDS
        end = min((i + 1) * SEGMENT_SECONDS, duration)
        # ✅ FIX: Calculate duration explicitly so media_processor doesn't crash
        seg_duration = end - start
        
        segments.append({
            "id": i,
            "start": start,
            "end": end,
            "duration": seg_duration
        })

    # 3. Extract Frames
    frames_map = {}
    if MEDIA_PROCESSOR_AVAILABLE and os.path.exists(processed_path):
        yield json.dumps({"log": f"[VISION] Sampling {len(segments)} keyframes..."}) + MOBILE_PADDING + "\n"
        frames_map = extract_frames_for_gemini(processed_path, segments)
    
    # 4. RUN THE AGENTS
    analysis_result = {}
    
    if GEMINI_AVAILABLE and frames_map:
        yield json.dumps({"log": f"[GEMINI] Connecting to {GEMINI_MODEL_NAME}..."}) + MOBILE_PADDING + "\n"
        
        # --- GEMINI BLOCK ---
        generation_config = {
            "temperature": 1.0, 
            "top_p": 0.95,
            "max_output_tokens": 8192,
            "response_mime_type": "application/json",
        }

        # ✅ SAFETY SETTINGS: UNBLOCK EVERYTHING
        safety_settings = [
            {"category": "HARM_CATEGORY_HARASSMENT", "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_HATE_SPEECH", "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_SEXUALLY_EXPLICIT", "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"},
        ]

        try:
            model = genai.GenerativeModel(
                model_name=GEMINI_MODEL_NAME,
                generation_config=generation_config,
                safety_settings=safety_settings
            )

            # SYSTEM PROMPT - USER DEFINED
            system_prompt = """
            You are a forensic narrative analyst with an academic background in Rhetoric, Psychology and Logic & Critical Thinking. Your job is to reverse-engineer how this video uses AUDIO (music, prosody, SFX), VISUALS (framing, imagery), and LINGUISTIC cues (rhetoric) to engineer emotional pressure.

            You must perform two distinct analyses:
            1. SIGNAL ANALYSIS: Audio, Visual, and Linguistic pressure.
            2. LOGIC FORENSICS: Detect "Reasoning Leaks" (Fallacies, Hidden Assumptions, Causal Gaps), only if there actually are any.

            I have provided both the VIDEO FRAMES and the AUDIO TRACK. 
            Use the audio track to detect music swells, voice stress, silence, or sound effects.

            INPUT DATA:
            - I am providing video frames sampled every {SEGMENT_SECONDS} seconds.
            - I am providing the full audio track.
            
            TASK:
            Analyze EVERY segment provided. Do NOT summarize or skip segments.
            1. Analyze SIGNAL PRESSURE (Audio pitch, Visual cuts, Linguistic urgency).
            2. Analyze LOGIC INTEGRITY (Fallacies, False Causality, Hidden Assumptions).

            STRICT CONSTRAINT:
            - You must return an array item for EVERY 'segment_id' provided in the input context.
            - Do not compress the timeline. Segment 0 is 0-5s. Segment 10 is 50-55s. match the events to the correct ID.
        
            Return a JSON object with:

            1. "pressure": Array of { "segment_id": int, "pressure": float (0.0-1.0) }. 
               Pressure = urgency, intensity, or cognitive load.
        
            2. "audio": Array of { "segment_id": int, "techniques": [str], "intensity": float (0.0-1.0) }. 
               Analyze the ACTUAL SOUND. (e.g., "Rising violin tempo", "Stressed vocal frequency", "Silence").
        
            3. "visual": Array of { "segment_id": int, "framing": str, "intensity": float (0.0-1.0) }.
        
            4. "linguistic": Array of { "segment_id": int, "features": [str], "intensity": float (0.0-1.0) }.

            5. "logic_leaks": Array of {
                "type": str, 
                "severity": float (0.1-1.0), 
                "description": str, 
                "segment_id": int 
            }.
        
            IMPORTANT: For "logic_leaks", strictly categorize "type" as one of:
            - "FALLACIOUS" (Ad Hominem, Strawman, Appeal to Emotion)
            - "FALSE_CAUSALITY" (Correlation implies causation)
            - "UNFOUNDED_ASSUMPTION" (The Silent "If")
            - "SELF_CONTRADICTORY" (Internal inconsistency)
            - "VISUAL_DISSONANCE" (Visuals contradict or mislead the audio)

            6. "target": { "primary_emotion": str, "rationale": str }.
        
            7. "synthesis": { "summary": str, "key_moments": [{ "segment_id": int, "description": str }] }.
            """

            prompt_parts = [system_prompt]
            
            if audio_path:
                try:
                    yield json.dumps({"log": "[UPLOAD] Uploading audio payload..."}) + MOBILE_PADDING + "\n"
                    audio_file = genai.upload_file(path=audio_path, mime_type="audio/mp3")
                    while audio_file.state.name == "PROCESSING":
                        time.sleep(1)
                        audio_file = genai.get_file(audio_file.name)
                    prompt_parts.append("AUDIO TRACK:")
                    prompt_parts.append(audio_file)
                except Exception as e:
                    logger.error(f"Failed to upload audio: {e}")

            sorted_ids = sorted(frames_map.keys())
            # For 10 min videos, don't upload ALL frames or we hit payload limits. 
            # Subsample to max 50 frames.
            step = max(1, len(sorted_ids) // 50)
            
            for seg_id in sorted_ids[::step]:
                start_t = seg_id * SEGMENT_SECONDS
                end_t = (seg_id + 1) * SEGMENT_SECONDS
                # ✅ FIX: Explicit Timestamp Injection to prevent hallucination
                prompt_parts.append(f"Segment ID {seg_id} (Time: {start_t}s - {end_t}s):")
                prompt_parts.append({ "mime_type": "image/jpeg", "data": frames_map[seg_id] })

            yield json.dumps({"log": "[GEMINI] Sending multimodal context window..."}) + MOBILE_PADDING + "\n"
            yield json.dumps({"log": "[GEMINI] 🧠 AGENT THINKING... (Please wait, while Chessmaster loading)"}) + MOBILE_PADDING + "\n"

            # ✅ CRITICAL FIX: STREAMING ENABLED + TIMEOUT EXTENSION
            response_stream = model.generate_content(
                prompt_parts, 
                stream=True, 
                request_options={"timeout": 3600} 
            )
            
            yield json.dumps({"log": "[GEMINI] Uplink established. Receiving data packets..."}) + MOBILE_PADDING + "\n"

            full_text = ""
            # Iterate through the stream to keep the connection alive
            for chunk in response_stream:
                try:
                    if chunk.text:
                        full_text += chunk.text
                        # Yielding a "keep-alive" log prevents the Load Balancer from timing out
                        yield json.dumps({"keep_alive": True}) + "\n"
                except ValueError:
                    logger.warning("Empty/Blocked chunk received. Skipping.")
                    continue
            
            text_response = clean_json(full_text)
            analysis_result = json.loads(text_response)
            
            if isinstance(analysis_result, list) and len(analysis_result) > 0:
                analysis_result = analysis_result[0]

        except Exception as e:
            logger.error(f"Gemini Analysis Failed: {e}")
            yield json.dumps({"log": f"[ERROR] Agent failed: {str(e)}. Using fallback."}) + MOBILE_PADDING + "\n"
            traceback.print_exc()
            analysis_result = run_heuristic_fallback(segments)

    else:
        yield json.dumps({"log": "[SYSTEM] Offline mode. Running heuristics."}) + MOBILE_PADDING + "\n"
        analysis_result = run_heuristic_fallback(segments)

    if audio_path and os.path.exists(audio_path):
        try: os.remove(audio_path)
        except: pass

    yield json.dumps({"log": "[SYSTEM] Finalizing forensic report..."}) + MOBILE_PADDING + "\n"
    
    final_output = {
        "segments": segments,
        "audio": analysis_result.get("audio", []),
        "visual": analysis_result.get("visual", []),
        "linguistic": analysis_result.get("linguistic", []),
        "pressure": analysis_result.get("pressure", []),
        "logic_leaks": analysis_result.get("logic_leaks", []), 
        "target": analysis_result.get("target", {}),
        "synthesis": analysis_result.get("synthesis", {}),
        "media_context": {"path": processed_path, "duration": duration}
    }
    
    yield json.dumps({"result": final_output}) + "\n"