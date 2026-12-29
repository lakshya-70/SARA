# SARA — Personal AI Voice Assistant

SARA is a desktop AI assistant for Windows built with Python, CustomTkinter and Google Gemini.
She works as both a **voice assistant** (tap the microphone and speak) and a **chatbot**
(type a command and press Enter for a silent reply).

## Features

- **AI conversations** powered by Google Gemini, with Google Search grounding and a free DuckDuckGo web-search fallback
- **Voice input** with ambient-noise calibration and voice activity detection
- **Text-to-speech replies** with a Voice ON / OFF toggle
- **Open websites, apps and folders** (`open youtube`, `open notepad`, `open downloads`)
- **Search** Google, YouTube and Wikipedia
- **Live weather** for any city (Open-Meteo)
- **Timers and reminders**
- **Notes** saved to `sara_notes.txt`
- **Calculator** with a safe math evaluator
- **Fun commands**: jokes, coin flip, dice roll, random numbers, rock-paper-scissors
- **Windows system controls**: volume, battery status, lock screen, shutdown / restart / sleep (with voice confirmation)

See [operation.md](operation.md) for the complete command reference.

## Setup

1. Install Python 3.10 or newer.
2. Install the dependencies:

   ```bash
   pip install customtkinter pyttsx3 sounddevice SpeechRecognition python-dotenv google-genai
   ```

3. Create a `.env` file next to `SARA.py` with your Gemini API key
   (get one from [Google AI Studio](https://aistudio.google.com/apikey)):

   ```env
   GOOGLE_API_KEY=your_api_key_here
   ```

4. Run SARA:

   ```bash
   python SARA.py
   ```

## Usage

- **Voice**: tap the 🎙 microphone button and speak your command. SARA replies in chat and speaks aloud.
- **Written**: type in the text box and press **Enter** or **Send →**. SARA replies in chat only (silent mode).
- Use the **VOICE ON / VOICE OFF** button in the top-right corner to enable or disable speech.

## Notes

- `.env` and `voice.wav` are ignored by Git, so your API key stays private.
- Some features (volume, battery, lock, shutdown, restart, sleep, opening apps/folders) are Windows-only.
- Internet-based features need a working internet connection and a valid API key.
