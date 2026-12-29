# SARA Operation Guide

SARA works as both a **voice assistant** and a **chatbot**. Every command can be used in two ways:

1. **Voice** — Tap the 🎙 microphone button and speak your command. SARA replies in chat **and speaks the answer aloud**.
2. **Written** — Type your command in the text box at the bottom and press **Enter** or click **Send ➤**. SARA replies **only in chat (silent mode)** so she doesn't disturb you.

Both inputs go through the same command system.

### Voice ON / OFF button
Use the **🔊 VOICE ON / 🔇 VOICE OFF** button in the top-right corner to enable or disable speaking completely. When it is OFF, SARA still replies in chat, just silently. Timers and reminders also respect this toggle.

You can run SARA with:

```bash
python SARA.py
```

> The AI features require `GOOGLE_API_KEY` in the `.env` file next to `SARA.py`.

---

## Conversation Control

| Command | What it does |
|---|---|
| `help` / `commands` / `show commands` / `what can you do` / `features` | Lists everything SARA can do |
| `new chat` / `reset chat` / `clear chat` / `clear conversation` / `forget conversation` / `new conversation` | Starts a fresh AI conversation (clears AI memory) |
| `bye` / `goodbye` / `exit` / `quit` / `stop` / `stop sara` / `exit sara` / `quit sara` / `close sara` / `shutdown sara` | Closes SARA |

---

## Time, Date and Day

| Example command | What it does |
|---|---|
| `what is the time` / `what's the time` / `tell me the time` / `current time` / `time now` / `what time is it` | Tells the current time |
| `what day is it` / `what day is today` / `which day is today` / `what is the day` | Tells the day of the week |
| `what is the date` / `what's the date` / `tell me the date` / `today's date` / `current date` / `what date is it` | Tells today's date |

---

## Open Websites

Use `open <name>`, `launch <name>`, `start <name>`, `go to <name>` or `visit <name>`.
You may also add `app`, `website` or `site` at the end (for example: `open YouTube website`).

Supported websites:

`youtube`, `google`, `gmail`, `maps`, `google maps`, `github`, `instagram`, `facebook`, `whatsapp`, `twitter`, `x`, `chatgpt`, `chat gpt`, `spotify`, `netflix`, `amazon`, `flipkart`, `linkedin`, `stack overflow`, `reddit`, `wikipedia`, `browser`

Examples:

- `open youtube`
- `open gmail`
- `go to github`
- `open whatsapp website`

---

## Open Apps

Use `open <app>` / `launch <app>` / `start <app>` (optional `app` at the end works too).

Supported apps:

`calculator`, `calc`, `notepad`, `file explorer`, `explorer`, `vs code`, `visual studio code`, `command prompt`, `cmd`, `terminal`, `powershell`, `settings`, `task manager`, `paint`, `ms paint`, `camera`, `control panel`, `recycle bin`, `store`, `microsoft store`, `chrome`, `google chrome`, `edge`, `microsoft edge`, `firefox`

Examples:

- `open calculator`
- `open notepad`
- `open vs code`
- `open command prompt`
- `open task manager`

---

## Open Folders

Use `open <folder>` or `open <folder> folder`.

Supported folders:

`downloads`, `documents`, `desktop`, `pictures`, `music`, `videos`

Examples:

- `open downloads`
- `open downloads folder`
- `open documents`

---

## Search

### Google Search

- `search google for <query>`
- `search google <query>`
- `google search for <query>`
- `google search <query>`
- `search for <query>`
- `search <query>`

Example: `search google for python tutorials`

### YouTube Search / Play

- `search youtube for <query>`
- `search youtube <query>`
- `play <query>`
- `play <query> on youtube`
- `youtube <query>`

Example: `play lofi music on youtube`

### Wikipedia

- `wikipedia <topic>`
- `search wikipedia for <topic>`
- `search wikipedia <topic>`
- `wikipedia search for <topic>`
- `wikipedia search <topic>`

Example: `wikipedia artificial intelligence`

---

## Weather

Format: `weather in <city>` (also works with `at`, `for`, `of`, or `<city> weather`).

Examples:

- `weather in Mumbai`
- `what is the weather in New Delhi today`
- `weather for London`

SARA reports temperature, condition, humidity and wind speed using the Open-Meteo API. Internet is required.

---

## Timers and Reminders

### Timers

Any command containing `timer` or `alarm` with a duration:

- `set a timer for 5 minutes`
- `set a timer for 30 seconds`
- `timer for 1 hour`
- `set a timer for five minutes` (number words like one to sixty, a, an are supported)
- `set a timer for 1 hour 30 minutes`

Cancel timers:

- `cancel timers`
- `cancel all timers`
- `cancel the timer`
- `cancel timer`
- `stop the timer`
- `stop timer`
- `stop the alarm`

> Timers only run while SARA is open.

### Reminders

- `remind me in 10 minutes to drink water`
- `remind me after 1 hour to call mom`
- `remind me to check email in 5 minutes`

> Reminders only run while SARA is open.

---

## Notes

Notes are saved in `sara_notes.txt` in the project folder.

### Save a note

Start with any of these prefixes:

- `take a note <text>`
- `take note <text>`
- `make a note <text>`
- `make note <text>`
- `note that <text>`
- `write down <text>`
- `save a note <text>`
- `save note <text>`
- `add a note <text>`

Example: `take a note buy groceries tomorrow`

### Read notes

- `show my notes`
- `show notes`
- `read my notes`
- `read notes`
- `what are my notes`
- `list my notes`
- `list notes`

### Clear notes

- `clear my notes`
- `clear notes`
- `delete my notes`
- `delete notes`
- `erase notes`

---

## Calculator (Math)

Start with `calculate`, `compute`, `solve`, `what is`, `what's` or `whats` followed by a math expression.

Supported:

- Numbers and decimals
- Operators: `+`, `-`, `*`, `/`, `//`, `%`, `^` (power)
- Parentheses `( )`
- Multiplication: `*`, `x`, `×`
- Division: `/`, `÷`
- Word operators: `plus`, `minus`, `times`, `multiplied by`, `divided by`
- Functions: `sqrt()`, `sin()`, `cos()`, `tan()`, `log()`, `abs()`, `round()`

Examples:

- `calculate 12 * (5 + 3)`
- `what is 2 plus 2`
- `what is 10 divided by 4`
- `calculate 2^10`
- `calculate sqrt(16)`

---

## Fun and Games

| Example command | What it does |
|---|---|
| `tell me a joke` / `tell a joke` / `make me laugh` / `say something funny` | Tells a random joke |
| `flip a coin` / `toss a coin` | Flips a coin (heads or tails) |
| `roll a dice` / `roll a die` / `roll dice` / `roll the dice` | Rolls a dice (1–6) |
| `random number between 1 and 100` / `pick a number between 10 and 20` | Picks a random number in the range |
| `rock paper scissors` | Plays rock-paper-scissors (SARA asks for your move) |

---

## System Controls (Windows)

### Volume

- `volume up` / `increase volume` / `turn up the volume` / `louder` / `volume higher` / `raise volume`
- `volume down` / `decrease volume` / `turn down the volume` / `quieter` / `volume lower` / `lower volume`
- `mute` / `mute volume` / `unmute` / `unmute volume` (toggles mute)

### Battery

Any command containing `battery`:

- `battery`
- `battery status`
- `check battery percentage`
- `how much battery is left`

### Lock Screen

- `lock computer`
- `lock the computer`
- `lock my computer`
- `lock my pc`
- `lock screen`
- `lock the screen`
- `lock pc`
- `lock windows`

### Shutdown, Restart and Sleep (with confirmation)

These commands ask **"Say yes to confirm"** using the microphone before doing anything. Say `yes` / `confirm` / `do it` to continue, or anything else to cancel.

- **Shutdown:** `shutdown computer`, `shut down my pc`, `shutdown laptop`, `shutdown windows`, etc.
- **Restart:** `restart computer`, `reboot pc`, `restart windows`, `restart`, `reboot`
- **Sleep:** `sleep computer`, `sleep pc`, `sleep the computer`, `sleep my computer`, `sleep my pc`, `sleep windows`

Cancel a pending shutdown:

- `cancel shutdown`
- `abort shutdown`

---

## AI Questions (Everything Else)

Any sentence that does not match a built-in command is sent to the Gemini AI model (`gemini-3.5-flash-lite`) with a **Jarvis-style personality mixed with a close friend** — calm, witty, warm and casual, occasionally calling you "sir" like Jarvis, but replying naturally like a friend.

SARA also **uses the internet** for answers:

- Google Search grounding is enabled for Gemini, so questions about current events, live facts, prices, sports, news and recent releases are looked up online automatically.
- If Google Search grounding is unavailable or hits its quota, SARA automatically falls back to a free DuckDuckGo web search and gives those fresh results to the AI (and remembers to skip the grounding tool for the rest of the session so replies stay fast).
- She will tell you honestly if she can't find something online.

Examples:

- `what is quantum computing`
- `what is the latest news about ISRO`
- `who won the match yesterday`
- `what is the price of the iPhone 16 in India`
- `explain photosynthesis in simple words`
- `write a short poem about the moon`
- `give me ideas for a school project`

SARA remembers the current conversation. Use `new chat` / `reset chat` to clear its memory.

> Internet-based AI answers need a working internet connection and a valid `GOOGLE_API_KEY` in `.env`.
