# 📰 Sunday News Agent

> A voice-controlled AI news assistant that gathers headlines from multiple trusted sources, summarizes them using Generative AI, and delivers personalized news briefings through natural voice interaction.

![Python](https://img.shields.io/badge/Python-3.11+-blue)
![Flask](https://img.shields.io/badge/Flask-Web%20API-green)
![Whisper](https://img.shields.io/badge/OpenAI-Whisper-orange)
![Transformers](https://img.shields.io/badge/HuggingFace-Transformers-yellow)
![License](https://img.shields.io/badge/License-MIT-success)

---

## 📖 Overview

Sunday News Agent is an intelligent voice assistant that automatically collects the latest news from trusted RSS feeds, generates concise summaries using AI, and reads them aloud in response to natural voice commands.

Instead of browsing multiple news websites, users can simply speak to the assistant and receive quick or detailed news briefings.

The project combines RSS aggregation, speech recognition, natural language processing, AI summarization, and speech synthesis into a seamless hands-free news experience.

---

## ✨ Features

- 🎤 Voice-controlled interaction
- 📰 Aggregates news from multiple trusted RSS feeds
- 🤖 AI-powered article summarization using Hugging Face Transformers
- 🗣️ Speech recognition with OpenAI Whisper
- 🔊 Text-to-speech news delivery
- 🌍 Supports multiple news categories:
  - Local
  - World
  - Technology
  - Sports
  - Finance
  - Entertainment
  - Science
  - Health
- ⚡ Quick and detailed briefing modes
- ⏰ Scheduled daily news briefing
- 🌐 Modern web interface with live voice status
- ⚙️ Fully configurable through a JSON configuration file

---

## 🏗️ System Architecture

```
                 Voice Command
                      │
                      ▼
            Speech Recognition
               (OpenAI Whisper)
                      │
                      ▼
             Intent Detection
                      │
                      ▼
             RSS News Collection
                      │
                      ▼
           Article Cleaning & Parsing
                      │
                      ▼
          AI News Summarization
      (Hugging Face Transformers)
                      │
                      ▼
         News Brief Generation
                      │
                      ▼
            Text-to-Speech Output
                      │
                      ▼
                  User
```

---

## 🛠️ Technologies Used

| Category | Technology |
|----------|------------|
| Language | Python |
| Backend | Flask |
| Speech Recognition | OpenAI Whisper |
| AI Summarization | Hugging Face Transformers |
| RSS Parsing | Feedparser |
| Web Scraping | BeautifulSoup |
| Scheduling | APScheduler |
| Frontend | HTML, CSS, JavaScript |
| HTTP Requests | Requests |

---

## 📂 Project Structure

```
Sunday-News-Agent/
│
├── Sunday.py              # Core assistant logic
├── ui_app.py              # Flask web application
├── config.json            # Assistant configuration
├── state.json             # Runtime state
├── requirements-ui.txt
│
├── static/
│   ├── app.js
│   ├── styles.css
│   ├── icon.svg
│   └── site.webmanifest
│
├── templates/
│   └── index.html
│
└── README.md
```

---

## 📰 News Sources

The assistant retrieves news from trusted RSS feeds, including:

- BBC News
- Al Jazeera
- The New York Times
- The Verge
- Ars Technica
- TechCrunch
- ESPN
- CNBC
- Financial Times
- The Daily Star (Bangladesh)
- Dhaka Tribune
- ScienceDaily
- Medical News Today
- and more...

The news categories and feeds can be customized through the `config.json` file.

---

## 🚀 Installation

Clone the repository:

```bash
git clone https://github.com/yourusername/Sunday-News-Agent.git

cd Sunday-News-Agent
```

Create a virtual environment:

```bash
python -m venv venv
```

Activate it:

**Windows**

```bash
venv\Scripts\activate
```

**macOS / Linux**

```bash
source venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

---

## ▶️ Running the Project

Start the application:

```bash
python ui_app.py
```

or run the assistant directly:

```bash
python Sunday.py
```

Open your browser and access:

```
http://localhost:5000
```

---

## 🎙️ Voice Commands

Wake the assistant:

```
Hey Sunday
```

Supported commands:

```
News
```

Provides a quick news briefing.

```
News details
```

Provides a detailed summary of each news story.

```
Thank you
```

Stops the assistant and returns it to standby mode.

---

## ⚙️ Configuration

The assistant can be customized through `config.json`.

You can configure:

- Assistant name
- Wake phrase
- Voice settings
- Time zone
- Daily briefing schedule
- News categories
- RSS feeds
- Maximum headlines per category

No source code modification is required for these settings.

---

## 🌐 Web Interface

The browser interface includes:

- Live voice status
- Listening/speaking animations
- Speech transcript
- Assistant mode indicator
- System status
- Local clock

---

## 🔮 Future Improvements

- Personalized news recommendations
- Multiple language support
- LLM-powered conversational Q&A
- News search by topic
- User profiles
- Mobile application
- Docker deployment
- Cloud synchronization
- Voice customization
- Email or WhatsApp daily briefing

---

## 🤝 Contributing

Contributions are welcome.

1. Fork the repository.
2. Create a feature branch.

```bash
git checkout -b feature/new-feature
```

3. Commit your changes.

```bash
git commit -m "Add new feature"
```

4. Push to your branch.

```bash
git push origin feature/new-feature
```

5. Open a Pull Request.

---

## 📄 License

This project is licensed under the MIT License. See the [LICENSE](LICENSE) file for details.

---

## 👨‍💻 Author

**Bokhtier**

Software Engineering Student

If you find this project useful, consider giving it a ⭐ on GitHub.
