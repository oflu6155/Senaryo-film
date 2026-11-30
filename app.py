import os
import uuid
import json
import time
import subprocess
from pathlib import Path
from typing import Optional

import edge_tts
from fastapi import FastAPI, Form, HTTPException
from fastapi.responses import HTMLResponse, FileResponse, Response
from google import genai
from google.genai import types

app = FastAPI(title="Senaryo Film PWA")

BASE_DIR = Path("/tmp/senaryo_jobs")
BASE_DIR.mkdir(parents=True, exist_ok=True)


def get_gemini_client(api_key: Optional[str] = None) -> genai.Client:
    key = (api_key or os.getenv("GEMINI_API_KEY", "")).strip()
    if not key:
        raise HTTPException(
            status_code=400,
            detail="GEMINI_API_KEY bulunamadı. Form alanına gir veya Render Environment Variables içine ekle.",
        )
    return genai.Client(api_key=key)


def build_manifest_and_sw() -> tuple[str, str]:
    manifest = """{
  "name": "Senaryo Film",
  "short_name": "SenaryoFilm",
  "start_url": "/",
  "display": "standalone",
  "background_color": "#0f172a",
  "theme_color": "#0f172a",
  "icons": []
}"""
    sw = """self.addEventListener('install', (e) => {
  self.skipWaiting();
});
self.addEventListener('activate', (e) => {
  e.waitUntil(self.clients.claim());
});"""
    return manifest, sw


@app.get("/manifest.json")
async def manifest():
    m, _ = build_manifest_and_sw()
    return Response(content=m, media_type="application/manifest+json")


@app.get("/sw.js")
async def service_worker():
    _, sw = build_manifest_and_sw()
    return Response(content=sw, media_type="application/javascript")


@app.get("/", response_class=HTMLResponse)
async def home():
    return """<!DOCTYPE html>
<html lang="tr" translate="no">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta name="google" content="notranslate" />
  <meta name="theme-color" content="#0f172a" />
  <link rel="manifest" href="/manifest.json" />
  <title>Senaryo Film</title>
  <style>
    body { font-family: system-ui, sans-serif; background: #0f172a; color: #f8fafc; margin: 0; padding: 16px; }
    .card { max-width: 680px; margin: 0 auto; background: #1e293b; padding: 20px; border-radius: 14px; }
    h1 { font-size: 1.3rem; margin-top: 0; }
    label { display: block; margin-top: 12px; font-size: 0.9rem; color: #cbd5e1; }
    textarea, input, select { width: 100%; box-sizing: border-box; margin-top: 6px; padding: 10px; border-radius: 8px; border: 1px solid #334155; background: #0f172a; color: #f8fafc; font-size: 0.95rem; }
    textarea { min-height: 170px; resize: vertical; }
    button { margin-top: 16px; width: 100%; padding: 12px; border: 0; border-radius: 10px; background: #22c55e; color: #052e16; font-weight: 700; font-size: 1rem; cursor: pointer; }
    button:disabled { opacity: 0.6; cursor: not-allowed; }
    #status { margin-top: 14px; font-size: 0.9rem; color: #93c5fd; white-space: pre-wrap; word-break: break-word; }
    video { width: 100%; margin-top: 14px; border-radius: 10px; background: #000; }
  </style>
</head>
<body>
  <div class="card">
    <h1>Senaryo Film Üretici</h1>
    <form id="filmForm" action="javascript:void(0);" method="post" novalidate>
      <label>Gemini API Anahtarı (boş bırakılırsa Render ortam değişkeni kullanılır)</label>
      <input type="password" id="apiKeyInput" name="api_key" placeholder="AIza..." autocomplete="off" />

      <label>Seslendirme Sesi (Edge-TTS)</label>
      <select id="voiceSelect" name="voice">
        <option value="tr-TR-AhmetNeural">Türkçe - Ahmet (Erkek)</option>
        <option value="tr-TR-EmelNeural">Türkçe - Emel (Kadın)</option>
      </select>

      <label>Senaryo</label>
      <textarea id="scriptInput" name="script" placeholder="Sahne 1: Karadeniz'de sisli bir sabah..."></textarea>

      <button type="submit" id="submitBtn">Videoyu Oluştur</button>
    </form>
    <div id="status"></div>
    <video id="player" controls style="display:none;"></video>
  </div>
  <script>
    if ('serviceWorker' in navigator) {
      navigator.serviceWorker.getRegistrations().then((regs) => {
        regs.forEach((r) => r.unregister());
      }).catch(() => {});
    }

    const form = document.getElementById('filmForm');
    const submitBtn = document.getElementById('submitBtn');
    const statusEl = document.getElementById('status');
    const player = document.getElementById('player');

    async function handleGenerate(e) {
      if (e) e.preventDefault();

      const scriptVal = document.getElementById('scriptInput').value.trim();
      const apiKeyVal = document.getElementById('apiKeyInput').value.trim();
      const voiceVal = document.getElementById('voiceSelect').value;

      if (!scriptVal) {
        statusEl.textContent = "Lütfen önce bir senaryo metni gir.";
        return;
      }

      submitBtn.disabled = true;
      statusEl.textContent = "Senaryo analiz ediliyor, ses ve video üretiliyor... Lütfen bekle.";
      player.style.display = "none";

      const fd = new FormData();
      fd.append("script", scriptVal);
      fd.append("voice", voiceVal);
      if (apiKeyVal) {
        fd.append("api_key", apiKeyVal);
      }

      try {
        const res = await fetch("/generate", { method: "POST", body: fd });
        const rawText = await res.text();
        let data = {};
        try {
          data = JSON.parse(rawText);
        } catch (_) {
          data = { detail: rawText || ("HTTP " + res.status) };
        }

        if (!res.ok) {
          statusEl.textContent = "Hata (" + res.status + "): " + (data.detail || "Bilinmeyen hata");
          return;
        }

        statusEl.textContent = "Tamamlandı!\n" + (data.summary || "");
        player.src = data.video_url;
        player.style.display = "block";
        player.load();
      } catch (err) {
        statusEl.textContent = "Bağlantı hatası: " + (err && err.message ? err.message : String(err));
      } finally {
        submitBtn.disabled = false;
      }
    }

    form.addEventListener('submit', handleGenerate);
    submitBtn.addEventListener('click', handleGenerate);
  </script>
</body>
</html>"""


async def generate_tts(text: str, voice: str, out_path: Path) -> None:
    communicate = edge_tts.Communicate(text=text, voice=voice)
    await communicate.save(str(out_path))


def split_scenes(client: genai.Client, script: str) -> list[dict]:
    prompt = (
        "Aşağıdaki senaryoyu kısa video sahnelerine böl. "
        "Karakter görünümünü ve atmosferi tutarlı tut. "
        "Her sahne için 3-5 cümlelik Türkçe dış ses/anlatım metni ('narration') ve "
        "İngilizce görsel/video sahne betimi ('visual_prompt') üret.\n\n"
        f"SENARYO:\n{script}"
    )
    schema = types.Schema(
        type=types.Type.ARRAY,
        items=types.Schema(
            type=types.Type.OBJECT,
            properties={
                "narration": types.Schema(type=types.Type.STRING),
                "visual_prompt": types.Schema(type=types.Type.STRING),
            },
            required=["narration", "visual_prompt"],
        ),
    )
    resp = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=schema,
        ),
    )
    scenes = json.loads(resp.text or "[]")
    if not scenes:
        return [{"narration": script[:400], "visual_prompt": "Cinematic dramatic scene, realistic lighting, steady camera"}]
    return scenes[:6]


def generate_scene_video(client: genai.Client, prompt: str, out_mp4: Path, fallback_img: Path) -> Path:
    try:
        operation = client.models.generate_videos(
            model="veo-2.0-generate-001",
            prompt=prompt,
            config=types.GenerateVideosConfig(aspect_ratio="16:9", duration_seconds=5),
        )
        while not operation.done:
            time.sleep(5)
            operation = client.operations.get(operation)

        if operation.response and operation.response.generated_videos:
            video = operation.response.generated_videos[0]
            client.files.download(file=video.video)
            video.video.save(str(out_mp4))
            if out_mp4.exists() and out_mp4.stat().st_size > 0:
                return out_mp4
    except Exception:
        pass

    img_resp = client.models.generate_content(
        model="gemini-2.5-flash-image",
        contents=prompt,
        config=types.GenerateContentConfig(response_modalities=["IMAGE"]),
    )
    for part in img_resp.candidates[0].content.parts:
        if part.inline_data and part.inline_data.data:
            fallback_img.write_bytes(part.inline_data.data)
            subprocess.run(
                [
                    "ffmpeg", "-y", "-loop", "1", "-i", str(fallback_img),
                    "-c:v", "libx264", "-t", "5", "-pix_fmt", "yuv420p",
                    "-vf", "scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2",
                    str(out_mp4),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return out_mp4

    raise HTTPException(status_code=500, detail="Sahne görseli/videosu üretilemedi.")


def merge_scene_with_audio(video_in: Path, audio_in: Path, out_clip: Path) -> None:
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-i", str(video_in),
            "-i", str(audio_in),
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k",
            "-shortest",
            str(out_clip),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def concat_clips(clips: list[Path], out_final: Path, work_dir: Path) -> None:
    list_file = work_dir / "clips.txt"
    lines = [f"file '{c.resolve()}'" for c in clips]
    list_file.write_text("\n".join(lines), encoding="utf-8")
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-f", "concat", "-safe", "0",
            "-i", str(list_file),
            "-c", "copy",
            str(out_final),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


@app.post("/generate")
async def generate_film(
    script: str = Form(...),
    voice: str = Form("tr-TR-AhmetNeural"),
    api_key: Optional[str] = Form(None),
):
    client = get_gemini_client(api_key)
    job_id = uuid.uuid4().hex[:10]
    work_dir = BASE_DIR / job_id
    work_dir.mkdir(parents=True, exist_ok=True)

    scenes = split_scenes(client, script)
    merged_clips: list[Path] = []
    summaries: list[str] = []

    for idx, sc in enumerate(scenes, start=1):
        narration = (sc.get("narration") or "").strip()
        visual_prompt = (sc.get("visual_prompt") or "").strip()

        audio_path = work_dir / f"scene_{idx}.mp3"
        raw_video_path = work_dir / f"raw_{idx}.mp4"
        fallback_img_path = work_dir / f"scene_{idx}.png"
        merged_path = work_dir / f"merged_{idx}.mp4"

        if narration:
            await generate_tts(narration, voice, audio_path)

        scene_video = generate_scene_video(client, visual_prompt, raw_video_path, fallback_img_path)

        if audio_path.exists() and audio_path.stat().st_size > 0:
            merge_scene_with_audio(scene_video, audio_path, merged_path)
            merged_clips.append(merged_path)
        else:
            merged_clips.append(scene_video)

        summaries.append(f"Sahne {idx}: {narration}")

    final_video = work_dir / "final.mp4"
    concat_clips(merged_clips, final_video, work_dir)

    return {
        "video_url": f"/video/{job_id}",
        "summary": "\n".join(summaries),
    }


@app.get("/video/{job_id}")
async def get_video(job_id: str):
    video_path = BASE_DIR / job_id / "final.mp4"
    if not video_path.exists():
        raise HTTPException(status_code=404, detail="Video bulunamadı.")
    return FileResponse(path=str(video_path), media_type="video/mp4", filename=f"senaryo_{job_id}.mp4")
