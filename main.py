import os, sqlite3, uuid, subprocess, shutil
from pathlib import Path
from datetime import datetime
from fastapi import FastAPI, Request, UploadFile, File, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

BASE = Path(__file__).resolve().parent.parent
DATA = Path(os.getenv("DATA_DIR", BASE / "data"))
UPLOADS = DATA / "uploads"
OUTPUTS = DATA / "outputs"
for p in (DATA, UPLOADS, OUTPUTS):
    p.mkdir(parents=True, exist_ok=True)
DB = DATA / "clippo.db"

app = FastAPI(title="Clipper by Clippo")
app.mount("/static", StaticFiles(directory=str(BASE / "app" / "static")), name="static")
templates = Jinja2Templates(directory=str(BASE / "app" / "templates"))

def db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS campaigns(
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
            brief TEXT NOT NULL, created_at TEXT NOT NULL)""")
        c.execute("""CREATE TABLE IF NOT EXISTS videos(
            id INTEGER PRIMARY KEY AUTOINCREMENT, campaign_id INTEGER,
            filename TEXT NOT NULL, original_name TEXT NOT NULL,
            created_at TEXT NOT NULL)""")
        c.execute("""CREATE TABLE IF NOT EXISTS clips(
            id INTEGER PRIMARY KEY AUTOINCREMENT, video_id INTEGER NOT NULL,
            start REAL NOT NULL, duration REAL NOT NULL, title TEXT,
            output TEXT, qc_status TEXT DEFAULT 'PENDING',
            qc_notes TEXT DEFAULT '', caption TEXT DEFAULT '', hashtags TEXT DEFAULT '',
            boss_status TEXT DEFAULT 'WAITING_FOR_BOSS')""")
init_db()

def ffmpeg_available():
    return shutil.which("ffmpeg") is not None

@app.get("/health")
def health():
    return {"status": "ok", "ffmpeg_available": ffmpeg_available()}

@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    with db() as c:
        campaigns = c.execute("SELECT * FROM campaigns ORDER BY id DESC").fetchall()
        videos = c.execute("""SELECT videos.*, campaigns.name campaign_name
            FROM videos LEFT JOIN campaigns ON campaigns.id=videos.campaign_id
            ORDER BY videos.id DESC""").fetchall()
        clips = c.execute("""SELECT clips.*, videos.original_name FROM clips
            JOIN videos ON videos.id=clips.video_id ORDER BY clips.id DESC""").fetchall()
    return templates.TemplateResponse("index.html", {
        "request": request, "campaigns": campaigns, "videos": videos,
        "clips": clips, "ffmpeg": ffmpeg_available()
    })

@app.post("/campaign")
def create_campaign(name: str = Form(...), brief: str = Form(...)):
    with db() as c:
        c.execute("INSERT INTO campaigns(name,brief,created_at) VALUES(?,?,?)",
                  (name.strip(), brief.strip(), datetime.utcnow().isoformat()))
    return RedirectResponse("/", status_code=303)

@app.post("/upload")
async def upload_video(campaign_id: int = Form(...), video: UploadFile = File(...)):
    if not video.filename:
        raise HTTPException(400, "Nama file kosong")
    suffix = Path(video.filename).suffix.lower()
    if suffix not in {".mp4", ".mov", ".mkv", ".webm", ".avi"}:
        raise HTTPException(400, "Format video tidak didukung")
    safe_name = f"{uuid.uuid4().hex}{suffix}"
    dest = UPLOADS / safe_name
    size = 0
    with dest.open("wb") as out:
        while chunk := await video.read(1024 * 1024):
            size += len(chunk)
            if size > 2 * 1024 * 1024 * 1024:
                dest.unlink(missing_ok=True)
                raise HTTPException(413, "Ukuran maksimum 2 GB")
            out.write(chunk)
    with db() as c:
        c.execute("INSERT INTO videos(campaign_id,filename,original_name,created_at) VALUES(?,?,?,?)",
                  (campaign_id, safe_name, video.filename, datetime.utcnow().isoformat()))
    return RedirectResponse("/", status_code=303)

@app.post("/clip")
def add_clip(video_id: int = Form(...), start: float = Form(...),
             duration: float = Form(...), title: str = Form("")):
    if start < 0 or duration <= 0 or duration > 180:
        raise HTTPException(400, "Timestamp/durasi tidak valid (maksimum 180 detik)")
    with db() as c:
        exists = c.execute("SELECT id FROM videos WHERE id=?", (video_id,)).fetchone()
        if not exists: raise HTTPException(404, "Video tidak ditemukan")
        c.execute("INSERT INTO clips(video_id,start,duration,title) VALUES(?,?,?,?)",
                  (video_id, start, duration, title.strip()))
    return RedirectResponse("/", status_code=303)

@app.post("/render/{clip_id}")
def render_clip(clip_id: int):
    if not ffmpeg_available():
        raise HTTPException(503, "FFmpeg belum terpasang di server")
    with db() as c:
        clip = c.execute("""SELECT clips.*, videos.filename FROM clips
            JOIN videos ON videos.id=clips.video_id WHERE clips.id=?""", (clip_id,)).fetchone()
    if not clip: raise HTTPException(404, "Clip tidak ditemukan")
    source = UPLOADS / clip["filename"]
    output_name = f"clip_{clip_id}_{uuid.uuid4().hex[:8]}.mp4"
    output = OUTPUTS / output_name
    cmd = ["ffmpeg", "-y", "-ss", str(clip["start"]), "-i", str(source),
           "-t", str(clip["duration"]), "-vf",
           "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
           "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(output)]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise HTTPException(500, "Render gagal. Periksa format video sumber.")
    with db() as c:
        c.execute("UPDATE clips SET output=?, boss_status='WAITING_FOR_BOSS' WHERE id=?",
                  (output_name, clip_id))
    return RedirectResponse("/", status_code=303)

@app.post("/qc/{clip_id}")
def qc(clip_id: int, qc_status: str = Form(...), qc_notes: str = Form(""),
       caption: str = Form(""), hashtags: str = Form("")):
    if qc_status not in {"PASSED", "REVISION", "FAILED"}:
        raise HTTPException(400, "Status QC tidak valid")
    with db() as c:
        c.execute("""UPDATE clips SET qc_status=?, qc_notes=?, caption=?, hashtags=?,
            boss_status=? WHERE id=?""",
            (qc_status, qc_notes, caption, hashtags,
             "WAITING_FOR_BOSS" if qc_status == "PASSED" else "REVISION", clip_id))
    return RedirectResponse("/", status_code=303)

@app.post("/boss/{clip_id}")
def boss_review(clip_id: int, decision: str = Form(...)):
    if decision not in {"APPROVED", "REQUEST_REVISION", "REJECTED"}:
        raise HTTPException(400, "Keputusan tidak valid")
    with db() as c:
        clip = c.execute("SELECT qc_status FROM clips WHERE id=?", (clip_id,)).fetchone()
        if not clip: raise HTTPException(404, "Clip tidak ditemukan")
        if decision == "APPROVED" and clip["qc_status"] != "PASSED":
            raise HTTPException(400, "Clip harus lulus QC sebelum disetujui")
        c.execute("UPDATE clips SET boss_status=? WHERE id=?", (decision, clip_id))
    return RedirectResponse("/", status_code=303)

@app.get("/output/{filename}")
def get_output(filename: str):
    path = OUTPUTS / Path(filename).name
    if not path.exists(): raise HTTPException(404, "File tidak ditemukan")
    return FileResponse(path, media_type="video/mp4", filename=path.name)
