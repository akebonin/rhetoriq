from fastapi import FastAPI, UploadFile, File, HTTPException, Body, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from typing import Optional, Dict, Any
import uuid
import tempfile
import shutil
import os
import copy
import json
import threading
import queue
import time
import glob

# Import pipeline
from pipeline import analyze_video, recompute_pressure

app = FastAPI(title="Pressure Curve API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Store for Completed Analysis
ANALYSIS_STORE: Dict[str, Dict[str, Any]] = {}

# Store for Uploads (Ready to be streamed)
UPLOAD_CACHE: Dict[str, Dict[str, Any]] = {}

class FinalizeRequest(BaseModel):
    upload_id: str
    filename: str

class AnalyzeOptions(BaseModel):
    disable_audio: bool = False
    max_duration_seconds: int = Field(default=120, le=300)

class RecomputeRequest(BaseModel):
    analysis_id: str
    options: AnalyzeOptions

# ==============================================================
# Helper: Save URL or Small File
# ==============================================================
def save_upload_to_temp(file: UploadFile) -> str:
    suffix = os.path.splitext(file.filename)[1]
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        shutil.copyfileobj(file.file, tmp)
        return tmp.name

# ==============================================================
# Routes: Chunked Upload Logic (Bypasses 32MB Limit)
# ==============================================================

@app.post("/upload-init")
def upload_init():
    """Start a chunked upload session."""
    upload_id = str(uuid.uuid4())
    # Create a directory for chunks in /tmp
    temp_dir = os.path.join(tempfile.gettempdir(), upload_id)
    os.makedirs(temp_dir, exist_ok=True)
    return {"upload_id": upload_id}

@app.post("/upload-chunk")
async def upload_chunk(
    upload_id: str = Form(...),
    chunk_index: int = Form(...),
    file_chunk: UploadFile = File(...)
):
    """Save a single chunk."""
    temp_dir = os.path.join(tempfile.gettempdir(), upload_id)
    if not os.path.exists(temp_dir):
        raise HTTPException(status_code=404, detail="Upload session not found")
    
    # Save chunk with index formatted to sort correctly (00001, 00002)
    chunk_path = os.path.join(temp_dir, f"{chunk_index:05d}")
    with open(chunk_path, "wb") as f:
        shutil.copyfileobj(file_chunk.file, f)
    
    return {"status": "ok", "chunk": chunk_index}

@app.post("/upload-finalize")
def upload_finalize(req: FinalizeRequest):
    """Reassemble chunks into a single file."""
    upload_id = req.upload_id
    temp_dir = os.path.join(tempfile.gettempdir(), upload_id)
    
    if not os.path.exists(temp_dir):
        raise HTTPException(status_code=404, detail="Upload session not found")

    # Find all chunks
    chunks = sorted(glob.glob(os.path.join(temp_dir, "*")))
    if not chunks:
        raise HTTPException(status_code=400, detail="No chunks found")

    # Output file
    suffix = os.path.splitext(req.filename)[1]
    output_path = os.path.join(tempfile.gettempdir(), f"{upload_id}_final{suffix}")

    # Stitch them together
    with open(output_path, "wb") as outfile:
        for chunk in chunks:
            with open(chunk, "rb") as infile:
                shutil.copyfileobj(infile, outfile)
    
    # Cleanup chunks folder
    try:
        shutil.rmtree(temp_dir)
    except:
        pass

    # Store in Cache
    token = upload_id # Use same ID for token
    UPLOAD_CACHE[token] = {
        "video_path": output_path,
        "is_file": True,
        "timestamp": time.time()
    }
    
    return {"token": token}

# ==============================================================
# Routes: Existing Logic
# ==============================================================

@app.post("/upload-stage")
def upload_stage(
    video_url: Optional[str] = Form(None),
    video_file: Optional[UploadFile] = File(None),
):
    """Legacy/URL handler."""
    if not video_url and not video_file:
        raise HTTPException(status_code=400, detail="No media provided")

    token = str(uuid.uuid4())
    video_path = None
    
    if video_file:
        video_path = save_upload_to_temp(video_file)
    else:
        video_path = video_url

    UPLOAD_CACHE[token] = {
        "video_path": video_path,
        "is_file": video_file is not None,
        "timestamp": time.time()
    }
    
    return {"token": token, "status": "ready_to_stream"}

@app.get("/stream-analysis/{token}")
def stream_analysis(token: str):
    if token not in UPLOAD_CACHE:
        raise HTTPException(status_code=404, detail="Upload token expired or not found")
    
    cached = UPLOAD_CACHE[token]
    video_path = cached["video_path"]
    del UPLOAD_CACHE[token] # One-time use

    def stream_wrapper():
        analysis_id = str(uuid.uuid4())
        q = queue.Queue(maxsize=100)
        # Padding for mobile buffer flushing
        PADDING = " " * 4096 
        
        def worker():
            try:
                for chunk in analyze_video(video_path, {}):
                    q.put(chunk)
                q.put(None)
            except Exception as e:
                err_msg = json.dumps({"log": f"❌ INTERNAL ERROR: {str(e)}"})
                q.put(err_msg)
                q.put(None)

        t = threading.Thread(target=worker, daemon=True)
        t.start()

        while True:
            try:
                chunk = q.get(timeout=1.0)
                if chunk is None:
                    break
                
                try:
                    clean_chunk = chunk.strip() 
                    if not clean_chunk: continue
                    
                    data = json.loads(clean_chunk)
                    
                    if "result" in data:
                        final_result = data["result"]
                        ANALYSIS_STORE[analysis_id] = {
                            "input": {"video_url": "cached"},
                            "result": final_result,
                            "original_pressure": copy.deepcopy(final_result["pressure"])
                        }
                        final_result["analysis_id"] = analysis_id
                        yield json.dumps({"result": final_result}) + PADDING + "\n"
                    else:
                        yield clean_chunk + PADDING + "\n"
                except:
                    yield chunk.strip() + PADDING + "\n"

            except queue.Empty:
                if t.is_alive():
                    yield json.dumps({"keep_alive": True}) + PADDING + "\n"
                else:
                    break

        # Cleanup if it was a file
        if cached["is_file"] and os.path.exists(video_path):
            try: os.remove(video_path)
            except: pass

    headers = {
        "X-Accel-Buffering": "no",
        "Cache-Control": "no-cache",
        "Connection": "keep-alive",
        "Content-Type": "application/x-ndjson"
    }

    return StreamingResponse(stream_wrapper(), headers=headers, media_type="application/x-ndjson")

@app.get("/analysis/{analysis_id}")
async def get_analysis(analysis_id: str):
    if analysis_id not in ANALYSIS_STORE:
        raise HTTPException(status_code=404, detail="Analysis not found.")
    return ANALYSIS_STORE[analysis_id]

@app.post("/recompute")
async def recompute(request: RecomputeRequest):
    analysis_id = request.analysis_id
    if analysis_id not in ANALYSIS_STORE:
        raise HTTPException(status_code=404, detail="Analysis not found.")

    stored = ANALYSIS_STORE[analysis_id]
    original_result = stored["result"]
    original_pressure = stored["original_pressure"]

    try:
        if not request.options.disable_audio:
            new_pressure = copy.deepcopy(original_pressure)
            msg = "Restored original AI analysis."
        else:
            new_pressure = recompute_pressure(
                segments=original_result["segments"],
                audio_signals=original_result["audio"],
                visual_signals=original_result["visual"],
                linguistic_signals=original_result["linguistic"],
                options=request.options.model_dump()
            )
            msg = "Calculated audio-suppressed pressure."
        
        original_result["pressure"] = new_pressure
        
        return {
            "pressure_curve": new_pressure, 
            "delta_summary": msg
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Recompute failed: {str(e)}")

@app.get("/health")
async def health():
    return {"status": "ok"}

# Static Files
app.mount("/static", StaticFiles(directory="frontend"), name="static")

@app.get("/")
async def read_root():
    return FileResponse("frontend/index.html")

@app.get("/{filename}")
async def read_frontend_file(filename: str):
    file_path = f"frontend/{filename}"
    if os.path.exists(file_path):
        return FileResponse(file_path)
    return {"error": "File not found"}, 404