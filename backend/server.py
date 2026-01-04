import os
import re
import glob
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import yt_dlp
import whisper
import google.generativeai as genai
import json

app = FastAPI()

# 🔑 SETUP API KEYS
# !!! PASTE YOUR API KEY HERE !!!
genai.configure(api_key="AIzaSyCuFz_SojwTRm6bo52GDu-4FrteiiXDx6I") 
model = genai.GenerativeModel('gemini-2.5-flash')

# 🎧 LOAD WHISPER (Runs locally for Plan B)
print("Loading Whisper model...")
whisper_model = whisper.load_model("tiny")

# 🧠 CHAT MEMORY
# Stores transcripts so you can chat with the video
video_memory = {} 

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Request Model for Chat
class ChatRequest(BaseModel):
    video_id: str
    question: str

def parse_vtt(file_path):
    """Parses .vtt subtitle files from yt-dlp"""
    captions = []
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # Regex for timestamps
    pattern = re.compile(r'((?:\d{2}:)?\d{2}:\d{2}\.\d{3}) --> ((?:\d{2}:)?\d{2}:\d{2}\.\d{3})\n(.*?)(?=\n\n|\Z)', re.DOTALL)
    matches = pattern.findall(content)

    for start_str, _, text in matches:
        # Convert to seconds
        parts = start_str.split(':')
        if len(parts) == 3: seconds = float(parts[0])*3600 + float(parts[1])*60 + float(parts[2])
        elif len(parts) == 2: seconds = float(parts[0])*60 + float(parts[1])
        else: seconds = 0.0
        
        clean_text = re.sub(r'<[^>]+>', '', text).replace('\n', ' ').strip()
        if clean_text:
            captions.append({'start': seconds, 'text': clean_text})
    return captions

def get_transcript_hybrid(video_id):
    """
    Robust fetcher: Tries Official Subs (Fast) -> then Whisper (Slow)
    """
    video_url = f"https://www.youtube.com/watch?v={video_id}"
    temp_prefix = f"temp_{video_id}"
    
    # --- PLAN A: Download Subtitles ---
    print(f"Plan A: Checking for subtitles for {video_id}...")
    ydl_opts_subs = {
        'skip_download': True, 'writesub': True, 'writeautomaticsub': True,
        'subtitleslangs': ['en.*'], 'outtmpl': temp_prefix, 'quiet': True
    }
    
    try:
        # Cleanup old files
        for f in glob.glob(f"{temp_prefix}*"): os.remove(f)

        with yt_dlp.YoutubeDL(ydl_opts_subs) as ydl:
            ydl.download([video_url])
        
        vtt_files = glob.glob(f"{temp_prefix}*.vtt")
        if vtt_files:
            print("✅ Plan A Successful: Found subtitles.")
            transcript = parse_vtt(vtt_files[0])
            for f in vtt_files: os.remove(f)
            if transcript: return transcript
    except Exception as e:
        print(f"⚠️ Plan A Error: {e}")

    # --- PLAN B: Whisper Fallback ---
    print("🎧 Plan B: Transcribing audio with Whisper...")
    audio_file = f"{temp_prefix}.mp3"
    
    try:
        ydl_opts_audio = {
            'format': 'bestaudio/best',
            'postprocessors': [{'key': 'FFmpegExtractAudio','preferredcodec': 'mp3','preferredquality': '128'}],
            'outtmpl': temp_prefix, 'quiet': True
        }
        
        with yt_dlp.YoutubeDL(ydl_opts_audio) as ydl:
            ydl.download([video_url])

        result = whisper_model.transcribe(audio_file)
        formatted = [{'text': s['text'], 'start': s['start']} for s in result['segments']]
        return formatted

    except Exception as e:
        print(f"❌ Plan B failed: {e}")
        return None
    finally:
        if os.path.exists(audio_file): os.remove(audio_file)

@app.get("/analyze")
def analyze_video(video_id: str):
    try:
        # 1. Get Transcript (Hybrid Method)
        transcript = get_transcript_hybrid(video_id)
        
        if not transcript:
            return {"status": "error", "message": "Could not extract text (Plan A and B failed)."}

        # 2. Store in Memory for Chat
        full_text = " ".join([seg['text'] for seg in transcript])[:20000]
        video_memory[video_id] = full_text

        # 3. Analyze Concepts with Dual Definitions
        print("🧠 Analyzing concepts with Gemini...")
        prompt = f"""
        Analyze the following video transcript. Identify the top 6 most important 
        technical or complex concepts.
        
        For each concept, provide:
        1. "general_def": A general textbook definition.
        2. "context_def": How it is specifically used/explained in this video.
        
        Return ONLY a JSON list of objects:
        [
            {{
                "term": "Concept Name", 
                "general_def": "Standard definition...",
                "context_def": "In this video..."
            }}
        ]
        
        Transcript:
        {full_text[:15000]}
        """

        response = model.generate_content(prompt)
        json_text = response.text.replace("```json", "").replace("```", "").strip()
        concepts = json.loads(json_text)
        
        final_timeline = []
        seen_terms = set()

        for concept in concepts:
            term = concept['term']
            for segment in transcript:
                if term.lower() in segment['text'].lower():
                    if term not in seen_terms:
                        final_timeline.append({
                            "start": segment['start'],
                            "keywords": [term],
                            "definition": {
                                "general": concept['general_def'],
                                "context": concept['context_def']
                            }
                        })
                        seen_terms.add(term)
                        break 
        
        final_timeline.sort(key=lambda x: x['start'])
        return {"status": "success", "data": final_timeline}

    except Exception as e:
        print(f"❌ Server Error: {e}")
        return {"status": "error", "message": str(e)}

@app.post("/chat")
def chat_with_video(request: ChatRequest):
    # 1. Retrieve transcript from memory
    context_text = video_memory.get(request.video_id, "")
    
    if not context_text:
        return {"answer": "Please wait for the video analysis to finish first."}

    # 2. Ask Gemini
    prompt = f"""
    You are a helpful tutor answering questions about a video.
    
    Context (Video Transcript):
    {context_text[:15000]}...

    User Question: {request.question}
    
    Answer clearly and briefly (max 3 sentences).
    """
    
    try:
        response = model.generate_content(prompt)
        return {"answer": response.text}
    except Exception as e:
        return {"answer": "Sorry, I couldn't process that question."}

# Run: uvicorn server:app --reload  