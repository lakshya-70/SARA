import array
import ast
import ctypes
import datetime
import html as html_lib
import json
import math
import operator
import os
import platform
import queue
import random
import re
import statistics
import threading
import time
import urllib.parse
import urllib.request
import wave
import webbrowser
from collections import deque

import customtkinter as ctk
import pyttsx3
import sounddevice as sd
import speech_recognition as sr
from dotenv import load_dotenv
from google import genai

try:
    from google.genai import types as genai_types
except Exception:
    genai_types = None


# =========================================================
# SARA CONFIGURATION
# =========================================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WAV_FILE = os.path.join(BASE_DIR, "voice.wav")
NOTES_FILE = os.path.join(BASE_DIR, "sara_notes.txt")

# Load the API key from .env (next to SARA.py)
load_dotenv(os.path.join(BASE_DIR, ".env"))
load_dotenv()
API_KEY = (
    os.getenv("GOOGLE_API_KEY")
    or os.getenv("GEMINI_API_KEY")
    or os.getenv("API_KEY")
)

MODEL_NAME = "gemini-3.5-flash-lite"
PRIMARY_LANGUAGE = "en-IN"
SECONDARY_LANGUAGE = "en-US"

# Listening / voice activity detection settings
SAMPLE_RATE = 16000
CHANNELS = 1
BLOCK_DURATION = 0.1
BLOCK_SIZE = int(SAMPLE_RATE * BLOCK_DURATION)
LISTEN_TIMEOUT = 8.0          # seconds to wait for speech to start
SILENCE_DURATION = 0.9        # seconds of silence to end recording
MAX_RECORD_SECONDS = 15.0     # maximum length of one recording
MIN_SPEECH_SECONDS = 0.2

SYSTEM_INSTRUCTION = (
    "You are SARA, the user's personal AI assistant. Your personality is like "
    "Jarvis from Iron Man mixed with a close, trusted friend: calm, confident, "
    "witty, warm and lightly playful. You may occasionally call the user 'sir' "
    "like Jarvis does, but keep it natural and not in every sentence. Talk "
    "casually and normally, like a real friend—never stiff, robotic or overly "
    "formal, and never like a customer support bot. Your replies are spoken "
    "aloud, so keep them concise, natural and easy to understand (usually 1 to "
    "3 sentences unless the user asks for detail). Do not use markdown symbols, "
    "bullet points, numbered lists or code fences. You have internet access "
    "through Google Search: use it whenever the question involves current "
    "events, live information, prices, sports, news, recent releases or "
    "anything you are not sure about. Never pretend to know fresh information "
    "without checking—if you can't find it, say so honestly with a little "
    "humour. Reply in the same language the user used, use the conversation "
    "history for context, and treat the user like your friend."
)


# =========================================================
# AI SETUP
# =========================================================

try:
    client = genai.Client(api_key=API_KEY) if API_KEY else None
except Exception as error:
    print("SARA client init error:", error)
    client = None
chat = None
chat_search_enabled = False
google_search_failed = False


def _build_search_tool():
    if genai_types is None:
        return None
    google_search_cls = getattr(genai_types, "GoogleSearch", None)
    if google_search_cls is not None:
        try:
            return genai_types.Tool(google_search=google_search_cls())
        except Exception:
            pass
    retrieval_cls = getattr(genai_types, "GoogleSearchRetrieval", None)
    if retrieval_cls is not None:
        try:
            return genai_types.Tool(google_search_retrieval=retrieval_cls())
        except Exception:
            pass
    return None


def create_chat(use_search=True):
    """Create a fresh conversation with the system instruction and web search."""
    global chat, chat_search_enabled
    if client is None:
        chat = None
        chat_search_enabled = False
        return

    if genai_types is not None:
        search_tool = (
            _build_search_tool()
            if (use_search and not google_search_failed)
            else None
        )
        try:
            config_args = {"system_instruction": SYSTEM_INSTRUCTION}
            if search_tool is not None:
                config_args["tools"] = [search_tool]
            config = genai_types.GenerateContentConfig(**config_args)
            chat = client.chats.create(model=MODEL_NAME, config=config)
            chat_search_enabled = search_tool is not None
            return
        except Exception as error:
            print("SARA search config fallback:", error)

    try:
        if genai_types is not None:
            config = genai_types.GenerateContentConfig(
                system_instruction=SYSTEM_INSTRUCTION
            )
            chat = client.chats.create(model=MODEL_NAME, config=config)
        else:
            chat = client.chats.create(model=MODEL_NAME)
        chat_search_enabled = False
    except Exception as error:
        print("SARA chat init error:", error)
        chat = None
        chat_search_enabled = False


create_chat()

recognizer = sr.Recognizer()


# =========================================================
# TEXT TO SPEECH (dedicated worker thread)
# =========================================================

_speech_queue = queue.Queue()

# Voice output controls
speak_enabled = True
silent_mode = False  # True while handling a written command (no spoken replies)


def _tts_worker():
    try:
        import pythoncom
        pythoncom.CoInitialize()
    except Exception:
        pass
    try:
        engine = pyttsx3.init()
        # Prefer a calm English male voice (Jarvis-like) when available.
        try:
            voices = engine.getProperty("voices") or []
            preferred = (
                "george", "ryan", "guy", "david", "mark",
                "daniel", "en-gb", "united kingdom",
            )
            for voice in voices:
                details = (
                    str(getattr(voice, "name", "")) + " "
                    + str(getattr(voice, "id", ""))
                ).lower()
                if any(token in details for token in preferred):
                    engine.setProperty("voice", voice.id)
                    break
        except Exception:
            pass
        engine.setProperty("rate", 175)
        engine.setProperty("volume", 1.0)
    except Exception:
        engine = None

    while True:
        item = _speech_queue.get()
        if item is None:
            break
        text, done = item
        if engine is not None and text:
            try:
                engine.say(text)
                engine.runAndWait()
            except Exception:
                pass
        done.set()
        _speech_queue.task_done()


threading.Thread(target=_tts_worker, daemon=True).start()


def speak(text, force=False):
    """Show a message and speak it when speaking is enabled.

    Written commands run in silent_mode, so SARA replies only in chat.
    Voice commands are spoken normally. force=True is used for background
    events like timers/reminders (still respects the voice toggle).
    """
    text = "" if text is None else str(text).strip()
    if not text:
        return
    add_message("SARA", text)
    if not speak_enabled:
        return
    if silent_mode and not force:
        return
    update_status("●  SPEAKING...")
    done = threading.Event()
    _speech_queue.put((text, done))
    done.wait(timeout=120)


# =========================================================
# AMBIENT NOISE CALIBRATION
# =========================================================

noise_floor = 180.0
noise_ready = threading.Event()


def block_to_bytes(block):
    if hasattr(block, "tobytes"):
        return block.tobytes()
    return bytes(block)


def measure_rms(block):
    samples = array.array("h")
    samples.frombytes(block_to_bytes(block))
    if not samples:
        return 0.0
    total = 0.0
    for sample in samples:
        total += float(sample) * float(sample)
    return math.sqrt(total / len(samples))


def calibrate_noise():
    global noise_floor
    try:
        levels = []
        with sd.InputStream(
            samplerate=SAMPLE_RATE,
            channels=CHANNELS,
            dtype="int16",
            blocksize=BLOCK_SIZE,
        ) as stream:
            for _ in range(8):
                block, _ = stream.read(BLOCK_SIZE)
                levels.append(measure_rms(block))
        noise_floor = max(100.0, float(statistics.median(levels)))
    except Exception:
        noise_floor = 180.0
    finally:
        noise_ready.set()


threading.Thread(target=calibrate_noise, daemon=True).start()


# =========================================================
# LISTENING (voice activity detection for better accuracy)
# =========================================================

def record_speech():
    """Record until the user stops speaking. Returns int16 audio or None."""
    noise_ready.wait(timeout=3)
    threshold = max(130.0, noise_floor * 2.5)
    release_threshold = threshold * 0.75

    wait_blocks = int(LISTEN_TIMEOUT / BLOCK_DURATION)
    max_blocks = int(MAX_RECORD_SECONDS / BLOCK_DURATION)
    silence_limit = int(SILENCE_DURATION / BLOCK_DURATION)

    speech_started = False
    voiced_streak = 0
    silence_blocks = 0
    recent = deque(maxlen=6)

    with sd.InputStream(
        samplerate=SAMPLE_RATE,
        channels=CHANNELS,
        dtype="int16",
        blocksize=BLOCK_SIZE,
    ) as stream:
        waited = 0
        while not speech_started and waited < wait_blocks:
            block, _ = stream.read(BLOCK_SIZE)
            waited += 1
            recent.append(block)
            if measure_rms(block) > threshold:
                voiced_streak += 1
                if voiced_streak >= 2:
                    speech_started = True
            else:
                voiced_streak = 0

        if not speech_started:
            return None

        update_status("●  HEARING YOU...")
        collected = list(recent)
        total_blocks = len(collected)

        while silence_blocks < silence_limit and total_blocks < max_blocks:
            block, _ = stream.read(BLOCK_SIZE)
            total_blocks += 1
            collected.append(block)
            if measure_rms(block) < release_threshold:
                silence_blocks += 1
            else:
                silence_blocks = 0

    if silence_blocks:
        collected = collected[:-silence_blocks]
    if not collected:
        return None

    audio_bytes = b"".join(block_to_bytes(block) for block in collected)
    minimum_bytes = int(SAMPLE_RATE * MIN_SPEECH_SECONDS) * CHANNELS * 2
    if len(audio_bytes) < minimum_bytes:
        return None
    return audio_bytes


def parse_google_result(result):
    if not result:
        return ""
    if isinstance(result, str):
        return result.strip()
    if isinstance(result, dict):
        alternatives = result.get("alternative") or []
        if not alternatives:
            return ""
        best = alternatives[0]
        best_confidence = best.get("confidence", 0) or 0
        for candidate in alternatives[1:]:
            confidence = candidate.get("confidence", 0) or 0
            if confidence > best_confidence:
                best = candidate
                best_confidence = confidence
        return (best.get("transcript") or "").strip()
    return ""


def transcribe():
    try:
        with sr.AudioFile(WAV_FILE) as source:
            audio = recognizer.record(source)
    except Exception:
        return ""

    for language in (PRIMARY_LANGUAGE, SECONDARY_LANGUAGE):
        try:
            result = recognizer.recognize_google(
                audio,
                language=language,
                show_all=True,
            )
            text = parse_google_result(result)
            if text:
                add_message("YOU", text)
                return text.lower().strip()
        except sr.UnknownValueError:
            continue
        except sr.RequestError:
            speak("I'm having trouble connecting to the speech service.")
            return ""

    speak("Sorry, I couldn't understand that.")
    return ""


def listen():
    """Listen for one spoken command and return it as lowercase text."""
    update_status("●  LISTENING...")

    try:
        recording = record_speech()
    except Exception:
        speak("I couldn't access the microphone.")
        return ""

    if recording is None:
        update_status("●  NO SPEECH DETECTED")
        return ""

    try:
        with wave.open(WAV_FILE, "wb") as file:
            file.setnchannels(CHANNELS)
            file.setsampwidth(2)
            file.setframerate(SAMPLE_RATE)
            file.writeframes(recording)
    except Exception:
        return ""

    return transcribe()


# =========================================================
# AI BRAIN
# =========================================================

def send_chat_message(message):
    response = chat.send_message(message)
    return (response.text or "").strip()


def is_quota_error(error):
    message = str(error or "").lower()
    return any(token in message for token in (
        "429", "quota", "resource_exhausted", "rate limit",
    ))


def describe_ai_error(error):
    message = str(error or "").lower()
    if any(token in message for token in (
        "api key not valid", "api_key_invalid", "unauthenticated",
        "access_token_type_unsupported", "401",
    )):
        return (
            "My Gemini API key isn't valid, sir. Please get a new key from "
            "aistudio.google.com slash apikey, put it in the .env file as "
            "GOOGLE_API_KEY, and restart me."
        )
    if any(token in message for token in (
        "quota", "resource_exhausted", "429", "rate limit",
    )):
        return (
            "My AI quota is temporarily used up. Please try again in a "
            "little while, sir."
        )
    if any(token in message for token in (
        "timeout", "timed out", "connection", "network", "getaddrinfo",
        "ssl", "temporary failure", "unreachable",
    )):
        return (
            "I'm having trouble reaching the internet right now. "
            "Check the connection and try again."
        )
    return (
        "Sorry, I couldn't connect to my AI system right now. "
        "Give me a moment and try again."
    )


def ask_sara(question):
    if chat is None:
        return (
            "My AI system is not configured. "
            "Please check the GOOGLE_API_KEY in the .env file."
        )

    first_error = None
    try:
        update_status("●  SARA IS THINKING...")
        text = send_chat_message(question)
        return text or "Sorry, I could not generate a response."
    except Exception as error:
        global google_search_failed
        first_error = error
        print("SARA AI error:", error)
        if chat_search_enabled and is_quota_error(error):
            google_search_failed = True

    # Retry once. If Google Search grounding failed, rebuild a plain chat
    # and (when the question needs fresh facts) attach web search snippets.
    try:
        create_chat(use_search=False)
        if chat is None:
            raise RuntimeError("Chat is unavailable")

        prompt = question
        if not chat_search_enabled and needs_web_context(question):
            try:
                web_context = duckduckgo_search(question)
            except Exception:
                web_context = ""
            if web_context:
                prompt = (
                    "Use these fresh web search results to answer the user's "
                    "question accurately and naturally. Cite the source names "
                    "naturally only if useful.\n\n"
                    f"Web results:\n{web_context}\n\n"
                    f"User question: {question}"
                )

        text = send_chat_message(prompt)
        return text or "Sorry, I could not generate a response."
    except Exception as retry_error:
        print("SARA AI retry error:", retry_error)
        return describe_ai_error(retry_error or first_error)


# =========================================================
# COMMAND HELPERS
# =========================================================

def shorten_text(text, max_chars=400):
    text = " ".join((text or "").split())
    if len(text) <= max_chars:
        return text
    cut = text[:max_chars]
    last_period = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    if last_period > 80:
        return cut[:last_period + 1]
    return cut.rsplit(" ", 1)[0] + "..."


def fetch_json(url, timeout=6):
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "SARA-Assistant/1.0 (personal voice assistant)"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


# ---------------------------------
# INTERNET SEARCH FALLBACK
# ---------------------------------

_SEARCH_HINTS = (
    "latest", "today", "tonight", "tomorrow", "yesterday", "news",
    "update", "updates", "current", "currently", "live", "recent",
    "recently", "trending", "price", "prices", "rate", "rates",
    "score", "scores", "match", "result", "results", "weather",
    "forecast", "stock", "stocks", "market", "release date",
    "released", "who won", "this week", "this month", "this year",
    "2024", "2025", "2026", "2027", "search the web", "search online",
    "look up online", "browse the internet", "google it",
)
_SEARCH_HINT_RE = re.compile(
    r"\b(" + "|".join(
        re.escape(hint) for hint in sorted(_SEARCH_HINTS, key=len, reverse=True)
    ) + r")\b"
)


def needs_web_context(text):
    return bool(_SEARCH_HINT_RE.search((text or "").lower()))


def _strip_html(text):
    text = re.sub(r"<[^>]+>", " ", text or "")
    return " ".join(html_lib.unescape(text).split())


def duckduckgo_search(query, max_results=4):
    """Free web search fallback via DuckDuckGo (no API key needed)."""
    results = []

    try:
        instant_url = "https://api.duckduckgo.com/?" + urllib.parse.urlencode({
            "q": query,
            "format": "json",
            "no_html": 1,
            "skip_disambig": 1,
        })
        data = fetch_json(instant_url, timeout=8)
        if data.get("Answer"):
            results.append(_strip_html(str(data["Answer"])))
        if data.get("AbstractText"):
            source = data.get("AbstractSource") or "DuckDuckGo"
            results.append(f"{data['AbstractText']} (Source: {source})")
        for topic in data.get("RelatedTopics") or []:
            if len(results) >= max_results:
                break
            if isinstance(topic, dict):
                text = topic.get("Text")
                if text:
                    results.append(_strip_html(text))
                for sub in topic.get("Topics") or []:
                    if len(results) >= max_results:
                        break
                    if isinstance(sub, dict) and sub.get("Text"):
                        results.append(_strip_html(sub["Text"]))
    except Exception:
        pass

    if not results:
        try:
            lite_url = "https://lite.duckduckgo.com/lite/?" + urllib.parse.urlencode({
                "q": query,
            })
            request = urllib.request.Request(
                lite_url,
                headers={
                    "User-Agent": (
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/122.0 Safari/537.36"
                    )
                },
            )
            with urllib.request.urlopen(request, timeout=8) as response:
                page = response.read().decode("utf-8", errors="ignore")

            links = re.findall(
                r"""class=['"]result-link['"][^>]*>(.*?)</a>""",
                page,
                re.S | re.I,
            )
            snippets = re.findall(
                r"""class=['"]result-snippet['"][^>]*>(.*?)</td>""",
                page,
                re.S | re.I,
            )
            for index in range(min(len(snippets), max_results)):
                title = _strip_html(links[index]) if index < len(links) else ""
                snippet = _strip_html(snippets[index])
                if snippet:
                    results.append(
                        f"{title}: {snippet}" if title else snippet
                    )
        except Exception:
            pass

    cleaned = []
    seen = set()
    for item in results:
        item = " ".join(item.split())
        if item and item not in seen:
            seen.add(item)
            cleaned.append(item)
        if len(cleaned) >= max_results:
            break
    return "\n".join(f"- {item}" for item in cleaned)[:1600]


# ---------------------------------
# SAFE MATH
# ---------------------------------

_MATH_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}

_MATH_FUNCTIONS = {
    "sqrt": math.sqrt,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "log": math.log,
    "abs": abs,
    "round": round,
}


def safe_math(expression):
    tree = ast.parse(expression, mode="eval").body

    def evaluate(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _MATH_OPERATORS:
            left = evaluate(node.left)
            right = evaluate(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 1000:
                raise ValueError("Exponent too large")
            return _MATH_OPERATORS[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _MATH_OPERATORS:
            return _MATH_OPERATORS[type(node.op)](evaluate(node.operand))
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in _MATH_FUNCTIONS
            and len(node.args) == 1
            and not node.keywords
        ):
            return _MATH_FUNCTIONS[node.func.id](evaluate(node.args[0]))
        raise ValueError("Unsupported expression")

    return evaluate(tree)


def format_number(value):
    if isinstance(value, complex):
        return "a complex number"
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return str(round(value, 6)).rstrip("0").rstrip(".")
    return str(value)


def looks_like_math(candidate):
    if not any(char.isdigit() for char in candidate):
        return False
    if re.fullmatch(r"[0-9eE+\-*/().%^ xX×÷]+", candidate):
        return True
    if not re.fullmatch(r"[0-9a-zA-Z_+\-*/().%^ x×÷]+", candidate):
        return False
    return any(name + "(" in candidate for name in _MATH_FUNCTIONS)


# ---------------------------------
# NOTES
# ---------------------------------

def save_note(content):
    timestamp = datetime.datetime.now().strftime("%d %b %Y, %I:%M %p")
    with open(NOTES_FILE, "a", encoding="utf-8") as file:
        file.write(f"[{timestamp}] {content}\n")


def read_notes():
    if not os.path.exists(NOTES_FILE):
        return ""
    with open(NOTES_FILE, "r", encoding="utf-8") as file:
        return file.read().strip()


def clear_notes():
    with open(NOTES_FILE, "w", encoding="utf-8") as file:
        file.write("")


# ---------------------------------
# TIMERS AND REMINDERS
# ---------------------------------

_WORD_NUMBERS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20,
    "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
    "a": 1, "an": 1,
}
_NUMBER_PATTERN = "|".join(
    re.escape(word) for word in sorted(_WORD_NUMBERS, key=len, reverse=True)
)
_DURATION_RE = re.compile(
    rf"(\d+(?:\.\d+)?|{_NUMBER_PATTERN})\s*"
    r"(hours?|hrs?|h|minutes?|mins?|min|m|seconds?|secs?|sec|s)\b"
)


def parse_duration(text):
    total = 0.0
    for match in _DURATION_RE.finditer(text or ""):
        raw_value, unit = match.group(1), match.group(2)
        if raw_value.replace(".", "", 1).isdigit():
            value = float(raw_value)
        else:
            value = float(_WORD_NUMBERS.get(raw_value, 0))
        if unit.startswith("h"):
            total += value * 3600
        elif unit.startswith("m"):
            total += value * 60
        else:
            total += value
    return total


def format_duration(seconds):
    seconds = int(round(seconds))
    if seconds < 60:
        return f"{seconds} second{'s' if seconds != 1 else ''}"
    minutes, secs = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    parts = []
    if hours:
        parts.append(f"{hours} hour{'s' if hours != 1 else ''}")
    if minutes:
        parts.append(f"{minutes} minute{'s' if minutes != 1 else ''}")
    if secs and not hours:
        parts.append(f"{secs} second{'s' if secs != 1 else ''}")
    return " and ".join(parts)


active_timers = []


def schedule_timer(seconds, message):
    def fire():
        speak(message, force=True)
        update_status("●  SYSTEM READY")

    timer = threading.Timer(seconds, fire)
    timer.daemon = True
    timer.start()
    active_timers.append(timer)


def cancel_timers():
    count = 0
    for timer in list(active_timers):
        if timer.is_alive():
            timer.cancel()
            count += 1
    active_timers.clear()
    return count


# ---------------------------------
# WEB / WEATHER / WIKIPEDIA
# ---------------------------------

WEATHER_CODES = {
    0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast",
    45: "foggy", 48: "freezing fog",
    51: "light drizzle", 53: "drizzle", 55: "heavy drizzle",
    56: "freezing drizzle", 57: "heavy freezing drizzle",
    61: "light rain", 63: "rain", 65: "heavy rain",
    66: "freezing rain", 67: "heavy freezing rain",
    71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains",
    80: "light rain showers", 81: "rain showers", 82: "violent rain showers",
    85: "snow showers", 86: "heavy snow showers",
    95: "a thunderstorm", 96: "a thunderstorm with hail",
    99: "a severe thunderstorm with hail",
}


def get_weather(city):
    geo_url = (
        "https://geocoding-api.open-meteo.com/v1/search?"
        + urllib.parse.urlencode({"name": city, "count": 1, "language": "en"})
    )
    geo = fetch_json(geo_url)
    results = geo.get("results") or []
    if not results:
        return None
    place = results[0]
    lat, lon = place["latitude"], place["longitude"]
    forecast_url = (
        "https://api.open-meteo.com/v1/forecast?"
        + urllib.parse.urlencode({
            "latitude": lat,
            "longitude": lon,
            "current": (
                "temperature_2m,relative_humidity_2m,"
                "weather_code,wind_speed_10m"
            ),
            "timezone": "auto",
        })
    )
    data = fetch_json(forecast_url)
    current = data.get("current") or {}
    if not current:
        return None
    name = place.get("name") or city
    country = place.get("country")
    location = f"{name}, {country}" if country else name
    temp = current.get("temperature_2m")
    humidity = current.get("relative_humidity_2m")
    wind = current.get("wind_speed_10m")
    code = current.get("weather_code")
    description = WEATHER_CODES.get(code, "unclear weather")
    return (
        f"In {location}, it is {round(temp)} degrees Celsius with "
        f"{description}, humidity {round(humidity)} percent and wind "
        f"speed {round(wind)} kilometers per hour."
    )


def get_wikipedia_summary(query):
    title = urllib.parse.quote(query.replace(" ", "_"), safe="")
    summary_url = (
        f"https://en.wikipedia.org/api/rest_v1/page/summary/{title}?redirect=true"
    )
    try:
        data = fetch_json(summary_url)
        extract = (data.get("extract") or "").strip()
        if extract:
            return extract
    except Exception:
        pass

    search_url = (
        "https://en.wikipedia.org/w/api.php?"
        + urllib.parse.urlencode({
            "action": "query",
            "list": "search",
            "srsearch": query,
            "format": "json",
            "srlimit": 1,
        })
    )
    try:
        data = fetch_json(search_url)
        hits = data.get("query", {}).get("search") or []
        if not hits:
            return None
        page_title = hits[0]["title"].replace(" ", "_")
        encoded = urllib.parse.quote(page_title, safe="")
        summary = fetch_json(
            f"https://en.wikipedia.org/api/rest_v1/page/summary/{encoded}"
            "?redirect=true"
        )
        return (summary.get("extract") or "").strip() or None
    except Exception:
        return None


# ---------------------------------
# APPS, WEBSITES AND FOLDERS
# ---------------------------------

WEBSITES = {
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "gmail": "https://mail.google.com",
    "maps": "https://www.google.com/maps",
    "google maps": "https://www.google.com/maps",
    "github": "https://github.com",
    "instagram": "https://www.instagram.com",
    "facebook": "https://www.facebook.com",
    "whatsapp": "https://web.whatsapp.com",
    "twitter": "https://twitter.com",
    "x": "https://twitter.com",
    "chatgpt": "https://chatgpt.com",
    "chat gpt": "https://chatgpt.com",
    "spotify": "https://open.spotify.com",
    "netflix": "https://www.netflix.com",
    "amazon": "https://www.amazon.in",
    "flipkart": "https://www.flipkart.com",
    "linkedin": "https://www.linkedin.com",
    "stack overflow": "https://stackoverflow.com",
    "reddit": "https://www.reddit.com",
    "wikipedia": "https://www.wikipedia.org",
    "browser": "https://www.google.com",
}

APP_ACTIONS = {
    "calculator": lambda: os.system("start calc"),
    "calc": lambda: os.system("start calc"),
    "notepad": lambda: os.system("start notepad"),
    "file explorer": lambda: os.system("start explorer"),
    "explorer": lambda: os.system("start explorer"),
    "vs code": lambda: os.system("code"),
    "visual studio code": lambda: os.system("code"),
    "command prompt": lambda: os.system("start cmd"),
    "cmd": lambda: os.system("start cmd"),
    "terminal": lambda: os.system("start cmd"),
    "powershell": lambda: os.system("start powershell"),
    "settings": lambda: os.system("start ms-settings:"),
    "task manager": lambda: os.system("start taskmgr"),
    "paint": lambda: os.system("start mspaint"),
    "ms paint": lambda: os.system("start mspaint"),
    "camera": lambda: os.system("start microsoft.windows.camera:"),
    "control panel": lambda: os.system("start control"),
    "recycle bin": lambda: os.system("start shell:RecycleBinFolder"),
    "store": lambda: os.system("start ms-windows-store:"),
    "microsoft store": lambda: os.system("start ms-windows-store:"),
    "chrome": lambda: os.system("start chrome"),
    "google chrome": lambda: os.system("start chrome"),
    "edge": lambda: os.system("start msedge"),
    "microsoft edge": lambda: os.system("start msedge"),
    "firefox": lambda: os.system("start firefox"),
}

FOLDERS = {
    "downloads": "Downloads",
    "documents": "Documents",
    "desktop": "Desktop",
    "pictures": "Pictures",
    "music": "Music",
    "videos": "Videos",
}

JOKES = [
    "Why did the programmer quit his job? Because he didn't get arrays.",
    "Why do Java developers wear glasses? Because they don't C sharp.",
    "There are only 10 kinds of people in this world: those who understand binary and those who don't.",
    "Why was the computer cold? It left its Windows open.",
    "I told my computer I needed a break, and now it won't stop sending me Kit Kat ads.",
    "Why did the AI cross the road? To optimize the other side.",
    "What do you call a fake noodle? An impasta.",
    "Why did the scarecrow win an award? Because he was outstanding in his field.",
]


# ---------------------------------
# SYSTEM CONTROLS (Windows)
# ---------------------------------

VK_VOLUME_UP = 0xAF
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_MUTE = 0xAD


def press_key(vk_code, times=1):
    if platform.system() != "Windows":
        return False
    for _ in range(times):
        ctypes.windll.user32.keybd_event(vk_code, 0, 0, 0)
        ctypes.windll.user32.keybd_event(vk_code, 0, 2, 0)
        time.sleep(0.05)
    return True


class SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_byte),
        ("BatteryFlag", ctypes.c_byte),
        ("BatteryLifePercent", ctypes.c_byte),
        ("SystemStatusFlag", ctypes.c_byte),
        ("BatteryLifeTime", ctypes.c_ulong),
        ("BatteryFullLifeTime", ctypes.c_ulong),
    ]


def battery_status():
    if platform.system() != "Windows":
        return "Battery information is only available on Windows."
    try:
        status = SYSTEM_POWER_STATUS()
        if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
            return "I couldn't read the battery status."
        percent = int(status.BatteryLifePercent)
        if percent == 255:
            return "Battery percentage is unknown."
        charging = " and charging" if status.ACLineStatus == 1 else ""
        return f"Battery is at {percent} percent{charging}."
    except Exception:
        return "I couldn't read the battery status."


def open_folder(folder_name):
    path = os.path.join(os.path.expanduser("~"), folder_name)
    if os.path.isdir(path):
        os.startfile(path)
        return True
    return False


def confirm_action(prompt):
    speak(prompt)
    reply = listen()
    return any(
        word in reply
        for word in ("yes", "yeah", "yep", "confirm", "sure", "do it", "correct")
    )


def play_rock_paper_scissors():
    choices = ["rock", "paper", "scissors"]
    sara_choice = random.choice(choices)
    speak(f"I choose {sara_choice}. What is your move?")
    reply = listen()
    user_choice = next((choice for choice in choices if choice in reply), None)
    if not user_choice:
        speak("I didn't catch your move. Let's play again later.")
        return
    if user_choice == sara_choice:
        speak(f"It's a tie! We both chose {sara_choice}.")
    elif (user_choice, sara_choice) in {
        ("rock", "scissors"),
        ("paper", "rock"),
        ("scissors", "paper"),
    }:
        speak(f"You win! {user_choice.title()} beats {sara_choice}.")
    else:
        speak(f"I win! {sara_choice.title()} beats {user_choice}.")


# =========================================================
# COMMAND SYSTEM
# =========================================================

def execute_command(command):
    command = (command or "").strip().lower().rstrip(".!? ").strip()
    if not command:
        return

    # ---------------------------------
    # EXIT
    # ---------------------------------
    if command in (
        "bye", "goodbye", "exit", "quit", "stop",
        "stop sara", "exit sara", "quit sara",
        "shut down sara", "shutdown sara", "close sara",
    ) or "goodbye" in command:
        speak("Goodbye. I'll be here when you need me.")
        try:
            app.after(1800, app.destroy)
        except Exception:
            pass
        return

    # ---------------------------------
    # HELP
    # ---------------------------------
    if command in (
        "help", "commands", "show commands", "what can you do",
        "what can you do for me", "what are your commands", "features",
    ):
        speak(
            "You can talk to me or type your commands. I can open apps, "
            "websites and folders, search Google, YouTube and Wikipedia, "
            "tell the time and date, check the weather, set timers and "
            "reminders, take notes, do calculations, tell jokes, play games, "
            "control the volume, check the battery, lock or shut down your "
            "computer, browse the internet for fresh information, and answer "
            "any question using AI. Just ask, sir."
        )
        return

    # ---------------------------------
    # RESET CONVERSATION
    # ---------------------------------
    if command in (
        "new chat", "reset chat", "clear chat", "clear conversation",
        "forget conversation", "start a new conversation", "new conversation",
    ):
        create_chat()
        speak("Okay, I've started a fresh conversation.")
        return

    # ---------------------------------
    # TIME, DATE AND DAY
    # ---------------------------------
    if any(phrase in command for phrase in (
        "what is the time", "what's the time", "whats the time",
        "tell me the time", "current time", "time now", "what time is it",
    )):
        now = datetime.datetime.now()
        hour = now.strftime("%I").lstrip("0") or "12"
        speak(f"The time is {hour}:{now.strftime('%M %p')}.")
        return

    if any(phrase in command for phrase in (
        "what day is it", "what day is today", "which day is today",
        "what is the day", "what's the day", "whats the day",
    )):
        speak(f"Today is {datetime.datetime.now().strftime('%A')}.")
        return

    if any(phrase in command for phrase in (
        "what is the date", "what's the date", "whats the date",
        "tell me the date", "today's date", "todays date",
        "what is today's date", "what's today's date", "current date",
        "what date is it",
    )):
        today = datetime.datetime.now().strftime("%d %B %Y")
        speak(f"Today's date is {today}.")
        return

    # ---------------------------------
    # NOTES
    # ---------------------------------
    if command in (
        "show my notes", "show notes", "read my notes", "read notes",
        "what are my notes", "list my notes", "list notes",
    ):
        notes = read_notes()
        speak(notes if notes else "You don't have any notes yet.")
        return

    if command in (
        "clear my notes", "clear notes", "delete my notes",
        "delete notes", "erase notes",
    ):
        clear_notes()
        speak("All notes cleared.")
        return

    for prefix in (
        "take a note ", "take note ", "make a note ", "make note ",
        "note that ", "write down ", "save a note ", "save note ",
        "add a note ",
    ):
        if command.startswith(prefix):
            content = command[len(prefix):].strip()
            if content:
                save_note(content)
                speak("Note saved.")
            else:
                speak("What should I write in the note?")
            return

    # ---------------------------------
    # TIMERS AND REMINDERS
    # ---------------------------------
    if any(phrase in command for phrase in (
        "cancel all timers", "cancel timers", "cancel the timer",
        "cancel timer", "stop the timer", "stop timer", "stop the alarm",
    )):
        count = cancel_timers()
        speak(
            "All timers cancelled." if count else "There are no active timers."
        )
        return

    if "remind me" in command:
        duration_text = None
        task = None
        match = re.search(r"remind me (?:in|after)\s+(.+?)\s+to\s+(.+)", command)
        if match:
            duration_text, task = match.group(1), match.group(2)
        else:
            match = re.search(r"remind me to\s+(.+?)\s+(?:in|after)\s+(.+)", command)
            if match:
                task, duration_text = match.group(1), match.group(2)
        seconds = parse_duration(duration_text or "")
        if seconds > 0 and task:
            schedule_timer(seconds, "Reminder: " + task)
            speak(f"Okay, I'll remind you to {task} in {format_duration(seconds)}.")
        else:
            speak(
                "Please say something like, remind me in five minutes to drink water."
            )
        return

    if re.search(r"\b(timer|alarm)\b", command):
        seconds = parse_duration(command)
        if seconds > 0:
            schedule_timer(seconds, "Your timer is finished.")
            speak(f"Timer set for {format_duration(seconds)}.")
        else:
            speak("Please tell me a duration, like set a timer for five minutes.")
        return

    # ---------------------------------
    # WEATHER
    # ---------------------------------
    if "weather" in command:
        city = None
        for pattern in (
            r"weather (?:in|at|for|of)\s+(.+)",
            r"(?:in|at|for)\s+(.+?)\s+weather",
        ):
            match = re.search(pattern, command)
            if match:
                city = match.group(1).strip()
                break
        if city:
            city = re.sub(
                r"\b(right now|today|currently|now|please)\b", "", city
            ).strip()
        if not city:
            speak("Which city should I check the weather for?")
            return
        speak("Checking the weather.")
        try:
            report = get_weather(city)
        except Exception:
            report = None
        speak(report if report else "Sorry, I couldn't fetch the weather right now.")
        return

    # ---------------------------------
    # WIKIPEDIA
    # ---------------------------------
    if (
        command.startswith("wikipedia ")
        or command.startswith("search wikipedia")
        or command.startswith("wikipedia search")
    ):
        query = command
        for prefix in (
            "search wikipedia for ", "search wikipedia ",
            "wikipedia search for ", "wikipedia search ", "wikipedia ",
        ):
            if command.startswith(prefix):
                query = command[len(prefix):].strip()
                break
        if query:
            summary = get_wikipedia_summary(query)
            if summary:
                speak(shorten_text(summary))
            else:
                speak("Sorry, I couldn't find that on Wikipedia.")
        return

    # ---------------------------------
    # ROCK PAPER SCISSORS
    # ---------------------------------
    if "rock paper scissors" in command:
        play_rock_paper_scissors()
        return

    # ---------------------------------
    # YOUTUBE / PLAY
    # ---------------------------------
    youtube_query = None
    if command.startswith("search youtube"):
        youtube_query = re.sub(
            r"^for\s+", "", command[len("search youtube"):].strip()
        )
    elif command.startswith("play "):
        youtube_query = command[len("play "):].strip()
        if youtube_query.endswith(" on youtube"):
            youtube_query = youtube_query[:-len(" on youtube")].strip()
    elif command.startswith("youtube "):
        youtube_query = command[len("youtube "):].strip()
    if youtube_query:
        speak("Playing " + youtube_query + " on YouTube.")
        webbrowser.open(
            "https://www.youtube.com/results?search_query="
            + urllib.parse.quote_plus(youtube_query)
        )
        return

    # ---------------------------------
    # GOOGLE SEARCH
    # ---------------------------------
    google_query = None
    for prefix in (
        "search google for ", "search google ", "google search for ",
        "google search ", "search for ", "search ",
    ):
        if command.startswith(prefix):
            google_query = command[len(prefix):].strip()
            break
    if google_query:
        speak("Searching Google for " + google_query + ".")
        webbrowser.open(
            "https://www.google.com/search?q="
            + urllib.parse.quote_plus(google_query)
        )
        return

    # ---------------------------------
    # MATH
    # ---------------------------------
    for prefix in ("calculate ", "compute ", "solve ", "what is ", "what's ", "whats "):
        if command.startswith(prefix):
            candidate = command[len(prefix):].strip()
            candidate = (
                candidate.replace(" plus ", " + ")
                .replace(" minus ", " - ")
                .replace(" times ", " * ")
                .replace(" multiplied by ", " * ")
                .replace(" divided by ", " / ")
            )
            if looks_like_math(candidate):
                expression = (
                    candidate.replace("x", "*")
                    .replace("X", "*")
                    .replace("×", "*")
                    .replace("÷", "/")
                    .replace("^", "**")
                )
                try:
                    result = safe_math(expression)
                    speak("The answer is " + format_number(result) + ".")
                except Exception:
                    speak("Sorry, I couldn't calculate that.")
                return
            break

    # ---------------------------------
    # FUN
    # ---------------------------------
    if any(phrase in command for phrase in (
        "tell me a joke", "tell a joke", "make me laugh", "say something funny",
    )):
        speak(random.choice(JOKES))
        return

    if "flip a coin" in command or "toss a coin" in command:
        speak("It's " + random.choice(["heads", "tails"]) + ".")
        return

    if any(phrase in command for phrase in (
        "roll a dice", "roll a die", "roll dice", "roll the dice",
    )):
        speak("You got " + str(random.randint(1, 6)) + ".")
        return

    match = re.search(r"(?:random|pick a) number between (\d+) and (\d+)", command)
    if match:
        first, second = int(match.group(1)), int(match.group(2))
        low, high = min(first, second), max(first, second)
        speak("I picked " + str(random.randint(low, high)) + ".")
        return
    # ---------------------------------
    # OPEN WEBSITES, APPS AND FOLDERS
    # ---------------------------------
    target = None
    for prefix in ("open ", "launch ", "start ", "go to ", "visit "):
        if command.startswith(prefix):
            target = command[len(prefix):].strip()
            break

    if target:
        target = re.sub(
            r"\s+(app|application|website|site|folder)$", "", target
        ).strip()

        if target in WEBSITES:
            speak("Opening " + target + ".")
            webbrowser.open(WEBSITES[target])
            return
        if target in APP_ACTIONS:
            speak("Opening " + target + ".")
            APP_ACTIONS[target]()
            return
        if target in FOLDERS:
            speak("Opening " + target + ".")
            if not open_folder(FOLDERS[target]):
                speak("Sorry, I couldn't find the " + target + " folder.")
            return

    # ---------------------------------
    # VOLUME
    # ---------------------------------
    if command in (
        "volume up", "increase volume", "turn up the volume",
        "louder", "volume higher", "raise volume",
    ):
        if press_key(VK_VOLUME_UP, 5):
            speak("Volume increased.")
        else:
            speak("Volume control is only available on Windows.")
        return

    if command in (
        "volume down", "decrease volume", "turn down the volume",
        "quieter", "volume lower", "lower volume",
    ):
        if press_key(VK_VOLUME_DOWN, 5):
            speak("Volume decreased.")
        else:
            speak("Volume control is only available on Windows.")
        return

    if command in ("mute", "mute volume", "unmute", "unmute volume"):
        if press_key(VK_VOLUME_MUTE, 1):
            speak("Mute toggled.")
        else:
            speak("Volume control is only available on Windows.")
        return

    # ---------------------------------
    # BATTERY
    # ---------------------------------
    if "battery" in command:
        speak(battery_status())
        return

    # ---------------------------------
    # LOCK COMPUTER
    # ---------------------------------
    if any(phrase in command for phrase in (
        "lock computer", "lock the computer", "lock my computer",
        "lock my pc", "lock screen", "lock the screen", "lock pc",
        "lock windows",
    )):
        if platform.system() == "Windows":
            speak("Locking your computer.")
            ctypes.windll.user32.LockWorkStation()
        else:
            speak("Locking is only available on Windows.")
        return

    # ---------------------------------
    # SHUTDOWN, RESTART AND SLEEP
    # ---------------------------------
    if "cancel shutdown" in command or "abort shutdown" in command:
        os.system("shutdown /a")
        speak("Shutdown cancelled.")
        return

    wants_shutdown = (
        any(phrase in command for phrase in ("shutdown", "shut down"))
        and any(word in command for word in (
            "computer", "pc", "laptop", "system", "windows",
        ))
    )
    if wants_shutdown:
        if confirm_action(
            "Are you sure you want to shut down your computer? Say yes to confirm."
        ):
            speak("Shutting down in five seconds.")
            os.system("shutdown /s /t 5")
        else:
            speak("Shutdown cancelled.")
        return

    wants_restart = (
        any(phrase in command for phrase in ("restart", "reboot"))
        and (
            any(word in command for word in (
                "computer", "pc", "laptop", "system", "windows",
            ))
            or command in ("restart", "reboot")
        )
    )
    if wants_restart:
        if confirm_action(
            "Are you sure you want to restart your computer? Say yes to confirm."
        ):
            speak("Restarting in five seconds.")
            os.system("shutdown /r /t 5")
        else:
            speak("Restart cancelled.")
        return

    if command in (
        "sleep computer", "sleep pc", "sleep the computer",
        "sleep my computer", "sleep my pc", "sleep windows",
    ):
        if confirm_action(
            "Are you sure you want to put your computer to sleep? Say yes to confirm."
        ):
            speak("Putting your computer to sleep.")
            os.system("rundll32.exe powrprof.dll,SetSuspendState 0,1,0")
        else:
            speak("Sleep cancelled.")
        return

    # ---------------------------------
    # AI FALLBACK
    # ---------------------------------
    answer = ask_sara(command)
    speak(answer)


# =========================================================
# MAIN WINDOW
# =========================================================

ctk.set_appearance_mode("dark")

BG_TOP = (7, 10, 18)
BG_BOTTOM = (13, 21, 38)

app = ctk.CTk()
app.title("SARA • Personal AI Assistant")
app.geometry("900x760")
app.resizable(False, False)
app.configure(fg_color="#070A12")


# =========================================================
# BACKGROUND
# =========================================================

background = ctk.CTkCanvas(
    app,
    width=900,
    height=760,
    bg="#070A12",
    highlightthickness=0,
)
background.place(x=0, y=0)


def blend_color(color_a, color_b, t):
    return "#%02x%02x%02x" % (
        int(color_a[0] + (color_b[0] - color_a[0]) * t),
        int(color_a[1] + (color_b[1] - color_a[1]) * t),
        int(color_a[2] + (color_b[2] - color_a[2]) * t),
    )


for y in range(0, 760, 2):
    background.create_line(
        0, y, 900, y,
        fill=blend_color(BG_TOP, BG_BOTTOM, y / 759),
        width=2,
    )


# =========================================================
# MODERN LOGO MARK
# =========================================================

LOGO_X, LOGO_Y = 450, 98

# Soft glow
for radius, color in (
    (128, "#080F1C"),
    (108, "#0A1426"),
    (88, "#0C1A32"),
    (70, "#0F2242"),
):
    background.create_oval(
        LOGO_X - radius,
        LOGO_Y - radius,
        LOGO_X + radius,
        LOGO_Y + radius,
        fill=color,
        outline="",
    )

# Thin outer ring + rotating accent arcs
background.create_oval(
    LOGO_X - 64,
    LOGO_Y - 64,
    LOGO_X + 64,
    LOGO_Y + 64,
    outline="#172B4D",
    width=1,
)

logo_arcs = []
for radius, color, start, extent, speed in (
    (64, "#38BDF8", 15, 80, 1.0),
    (64, "#6366F1", 200, 55, -0.8),
):
    arc_item = background.create_arc(
        LOGO_X - radius,
        LOGO_Y - radius,
        LOGO_X + radius,
        LOGO_Y + radius,
        start=start,
        extent=extent,
        style="arc",
        outline=color,
        width=2,
    )
    logo_arcs.append((arc_item, start, speed))

# Glossy gradient orb
for radius, color in (
    (56, "#0D2550"),
    (49, "#12356F"),
    (41, "#17458F"),
    (32, "#1F57B8"),
    (23, "#2563EB"),
    (15, "#3B82F6"),
):
    background.create_oval(
        LOGO_X - radius,
        LOGO_Y - radius,
        LOGO_X + radius,
        LOGO_Y + radius,
        fill=color,
        outline="",
    )

background.create_arc(
    LOGO_X - 50,
    LOGO_Y - 50,
    LOGO_X + 50,
    LOGO_Y + 50,
    start=55,
    extent=85,
    style="arc",
    outline="#60A5FA",
    width=2,
)

# Animated voice waveform bars inside the orb
wave_bars = []
for offset, base_height in (
    (-20, 12),
    (-10, 24),
    (0, 36),
    (10, 24),
    (20, 12),
):
    bar_item = background.create_line(
        LOGO_X + offset,
        LOGO_Y - base_height / 2,
        LOGO_X + offset,
        LOGO_Y + base_height / 2,
        fill="#E0F2FE",
        width=4,
        capstyle="round",
    )
    wave_bars.append((bar_item, offset, base_height))


# =========================================================
# LOGO ANIMATION
# =========================================================

logo_angle = 0.0


def animate_logo():
    global logo_angle
    logo_angle += 0.03

    for item, base_start, speed in logo_arcs:
        background.itemconfig(
            item,
            start=int((base_start + math.degrees(logo_angle * speed)) % 360),
        )

    for index, (item, offset, base_height) in enumerate(wave_bars):
        height = base_height + 7 * math.sin(logo_angle * 5 + index * 0.9)
        background.coords(
            item,
            LOGO_X + offset,
            LOGO_Y - height / 2,
            LOGO_X + offset,
            LOGO_Y + height / 2,
        )

    app.after(40, animate_logo)


animate_logo()


# =========================================================
# BRAND / HEADER
# =========================================================

title = ctk.CTkLabel(
    app,
    text="SARA",
    font=("Segoe UI", 30, "bold"),
    text_color="#F8FAFC",
)
title.place(x=0, y=168, relwidth=1)

subtitle = ctk.CTkLabel(
    app,
    text="PERSONAL AI ASSISTANT",
    font=("Segoe UI", 10, "bold"),
    text_color="#64748B",
)
subtitle.place(x=0, y=208, relwidth=1)


# =========================================================
# VOICE ON/OFF BUTTON
# =========================================================

def refresh_speak_button():
    try:
        if speak_enabled:
            speak_button.configure(
                text="VOICE ON",
                fg_color="#0F1F1A",
                hover_color="#163027",
                border_color="#34D399",
                text_color="#A7F3D0",
            )
        else:
            speak_button.configure(
                text="VOICE OFF",
                fg_color="#251317",
                hover_color="#361C22",
                border_color="#F87171",
                text_color="#FCA5A5",
            )
    except Exception:
        pass


def toggle_speaking():
    global speak_enabled
    speak_enabled = not speak_enabled
    refresh_speak_button()


speak_button = ctk.CTkButton(
    app,
    text="VOICE ON",
    width=126,
    height=34,
    corner_radius=17,
    font=("Segoe UI", 10, "bold"),
    fg_color="#0F1F1A",
    hover_color="#163027",
    border_width=1,
    border_color="#34D399",
    text_color="#A7F3D0",
    command=toggle_speaking,
)
speak_button.place(x=748, y=24)


# =========================================================
# STATUS
# =========================================================

status_label = ctk.CTkLabel(
    app,
    text="●  SYSTEM READY",
    font=("Segoe UI", 10, "bold"),
    text_color="#7DD3FC",
    fg_color="#0D1B30",
    corner_radius=14,
    width=190,
    height=28,
)
status_label.place(relx=0.5, y=244, anchor="center")


# =========================================================
# CHAT FRAME
# =========================================================

chat_frame = ctk.CTkScrollableFrame(
    app,
    width=790,
    height=338,
    fg_color="#0B1220",
    corner_radius=16,
    border_width=1,
    border_color="#1E293B",
    scrollbar_button_color="#1E293B",
    scrollbar_button_hover_color="#334155",
)
chat_frame.place(x=55, y=268)


# =========================================================
# STATUS FUNCTION
# =========================================================

def update_status(text):
    def update():
        try:
            status_label.configure(text=text)
        except Exception:
            pass

    try:
        app.after(0, update)
    except Exception:
        pass


# =========================================================
# CHAT MESSAGE
# =========================================================

def add_message(sender, message):
    def update():
        try:
            if sender == "YOU":
                bubble_color = "#2563EB"
                anchor = "e"
            else:
                bubble_color = "#111C2E"
                anchor = "w"

            message_label = ctk.CTkLabel(
                chat_frame,
                text=sender + "\n" + message,
                font=("Segoe UI", 12),
                text_color="#F1F5F9",
                fg_color=bubble_color,
                corner_radius=14,
                wraplength=580,
                justify="left",
            )
            message_label.pack(anchor=anchor, padx=12, pady=5)

            try:
                chat_frame._parent_canvas.yview_moveto(1.0)
            except Exception:
                pass
        except Exception:
            pass

    try:
        app.after(0, update)
    except Exception:
        pass


# =========================================================
# COMMAND LOCK AND BUSY STATE
# =========================================================

command_lock = threading.Lock()


def set_busy_ui(busy):
    def update():
        try:
            if busy:
                mic_button.configure(state="disabled", text="●")
                send_button.configure(state="disabled")
            else:
                mic_button.configure(state="normal", text="🎙")
                send_button.configure(state="normal")
        except Exception:
            pass

    try:
        app.after(0, update)
    except Exception:
        pass


# =========================================================
# WRITTEN COMMANDS (CHAT INPUT - SILENT REPLIES)
# =========================================================

def run_text_command(command):
    global silent_mode
    silent_mode = True
    try:
        update_status("●  PROCESSING...")
        execute_command(command)
    except Exception as error:
        print("SARA error:", error)
        speak("Sorry, something went wrong.")
    finally:
        silent_mode = False
        update_status("●  SYSTEM READY")
        set_busy_ui(False)
        command_lock.release()


def submit_text_command(event=None):
    try:
        command = text_entry.get().strip()
    except Exception:
        command = ""

    if not command:
        return

    if not command_lock.acquire(blocking=False):
        add_message(
            "SARA",
            "I'm still working on the previous command. Please wait a moment.",
        )
        return

    try:
        text_entry.delete(0, "end")
    except Exception:
        pass

    add_message("YOU", command)
    set_busy_ui(True)
    threading.Thread(
        target=run_text_command,
        args=(command,),
        daemon=True,
    ).start()


# =========================================================
# START ASSISTANT (VOICE)
# =========================================================

def start_assistant():
    if not command_lock.acquire(blocking=False):
        update_status("●  BUSY — PLEASE WAIT")
        return

    set_busy_ui(True)
    update_status("●  LISTENING...")

    def run():
        try:
            command = listen()
            if command:
                execute_command(command)
        except Exception as error:
            print("SARA error:", error)
            speak("Sorry, something went wrong.")
        finally:
            update_status("●  SYSTEM READY")
            set_busy_ui(False)
            command_lock.release()

    threading.Thread(target=run, daemon=True).start()


# =========================================================
# INPUT BAR (ENTRY + SEND + MIC)
# =========================================================

text_entry = ctk.CTkEntry(
    app,
    placeholder_text="Ask SARA anything or type a command...",
    width=600,
    height=48,
    corner_radius=14,
    font=("Segoe UI", 13),
    fg_color="#0B1220",
    text_color="#F1F5F9",
    placeholder_text_color="#64748B",
    border_width=1,
    border_color="#1E293B",
)
text_entry.place(x=55, y=624)


def on_entry_focus_in(event=None):
    try:
        text_entry.configure(border_color="#38BDF8")
    except Exception:
        pass


def on_entry_focus_out(event=None):
    try:
        text_entry.configure(border_color="#1E293B")
    except Exception:
        pass


text_entry.bind("<Return>", submit_text_command)
text_entry.bind("<FocusIn>", on_entry_focus_in)
text_entry.bind("<FocusOut>", on_entry_focus_out)

send_button = ctk.CTkButton(
    app,
    text="SEND  →",
    width=118,
    height=48,
    corner_radius=14,
    font=("Segoe UI", 12, "bold"),
    fg_color="#2563EB",
    hover_color="#3B82F6",
    border_width=0,
    text_color="#FFFFFF",
    command=submit_text_command,
)
send_button.place(x=667, y=624)

mic_button = ctk.CTkButton(
    app,
    text="🎙",
    width=50,
    height=50,
    corner_radius=25,
    font=("Segoe UI Emoji", 18),
    fg_color="#2563EB",
    hover_color="#3B82F6",
    text_color="#FFFFFF",
    border_width=1,
    border_color="#93C5FD",
    command=start_assistant,
)
mic_button.place(x=795, y=623)


# =========================================================
# BOTTOM TEXT
# =========================================================

hint = ctk.CTkLabel(
    app,
    text="Type a message for silent replies  •  Tap the mic to talk",
    font=("Segoe UI", 9),
    text_color="#475569",
)
hint.place(x=0, y=690, relwidth=1)


# =========================================================
# WELCOME
# =========================================================

add_message(
    "SARA",
    "Hello sir. I'm SARA — tap the mic to talk, or type below for a silent reply.",
)


# =========================================================
# RUN
# =========================================================

app.mainloop()
