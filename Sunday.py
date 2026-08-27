import os
os.environ["PATH"] = f"/opt/homebrew/bin:{os.environ.get('PATH', '')}"

import json
import time
import re
import html
import tempfile
import datetime as dt
from pathlib import Path
from zoneinfo import ZoneInfo
from typing import List, Dict, Any, Optional, Tuple
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup
from apscheduler.schedulers.background import BackgroundScheduler
import feedparser

# Local speech-to-text
import sounddevice as sd
from scipy.io.wavfile import write as wav_write
import whisper

# Local AI summarizer (offline)
from transformers import pipeline


# ----------------------------
# Paths
# ----------------------------
BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"
STATE_PATH = BASE_DIR / "state.json"


def load_config() -> Dict[str, Any]:
    if not CONFIG_PATH.exists():
        raise FileNotFoundError(f"Missing config file: {CONFIG_PATH}")
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def default_state() -> Dict[str, Any]:
    return {"last_briefing_date": None, "last_prompt_date": None, "snooze_until": None}


def load_state() -> Dict[str, Any]:
    if not STATE_PATH.exists():
        return default_state()
    try:
        with open(STATE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
            base = default_state()
            base.update(data)
            return base
    except Exception:
        return default_state()


def save_state(state: Dict[str, Any]) -> None:
    with open(STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)


def now_tz(tz_name: str) -> dt.datetime:
    return dt.datetime.now(ZoneInfo(tz_name))


def today_str(tz_name: str) -> str:
    return now_tz(tz_name).date().isoformat()


def normalize_text(s: str) -> str:
    s = s.lower().strip()
    s = re.sub(r"\s+", " ", s)
    s = re.sub(r"[^\w\s]", "", s)
    return s


def is_yes(text: str) -> bool:
    return normalize_text(text) in {"yes", "y", "yeah", "yep", "sure", "ok", "okay", "go ahead", "please do", "do it"}


def is_no(text: str) -> bool:
    return normalize_text(text) in {"no", "n", "nope", "not now", "later", "skip"}


def shell_escape_double_quotes(s: str) -> str:
    return s.replace('"', '\\"')


def day_greeting(now_local: dt.datetime) -> str:
    if now_local.hour < 12:
        return "Good morning"
    if now_local.hour < 18:
        return "Good afternoon"
    return "Good evening"


def split_sentences(text: str) -> List[str]:
    parts = re.split(r'(?<=[.!?])\s+', text.strip())
    return [p.strip() for p in parts if len(p.strip()) > 20]


def clean_html_to_text(raw_html: str) -> str:
    soup = BeautifulSoup(raw_html or "", "html.parser")
    for t in soup(["script", "style", "noscript"]):
        t.extract()
    txt = soup.get_text(" ", strip=True)
    txt = html.unescape(txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt


def canonicalize_url(url: str) -> str:
    if not url:
        return url
    url = re.sub(r'([?&])(utm_[^=&]+|fbclid|gclid|mc_cid|mc_eid)=[^&]*', '', url)
    url = re.sub(r'[?&]$', '', url)
    return url


def strip_noise(text: str) -> str:
    noise = [
        "subscribe", "sign up", "cookie", "advertisement", "all rights reserved",
        "reporting by", "editing by", "click here", "read more", "thomson reuters",
        "our standards", "acquire licensing rights"
    ]
    sents = split_sentences(text)
    kept = []
    for s in sents:
        low = s.lower()
        if any(n in low for n in noise):
            continue
        kept.append(s)
    out = " ".join(kept)
    return re.sub(r"\s+", " ", out).strip()


class Voice:
    def __init__(self, voice_name: str = "Samantha", rate: int = 185):
        self.voice_name = voice_name
        self.rate = rate
        print(f"[INFO] Voice: macOS say ({voice_name}, {rate})")

    def speak(self, text: str):
        print(f"\nSunday: {text}\n")
        safe = shell_escape_double_quotes(text)
        os.system(f'say -v "{self.voice_name}" -r {self.rate} "{safe}"')

    def pause(self, seconds: float = 0.45):
        time.sleep(seconds)


class LocalSummarizer:
    def __init__(self):
        print("[INFO] Loading local summarizer model (t5-small)...")
        self.pipe = pipeline("summarization", model="t5-small")

    def summarize(self, headline: str, article_text: str) -> str:
        txt = strip_noise(article_text)
        if not txt or len(txt) < 120:
            return f"Summary unavailable for this headline. Key update: {headline}."

        # guide with headline context
        prompt = "summarize: " + txt[:2000]
        try:
            out = self.pipe(
                prompt,
                max_length=120,
                min_length=55,
                do_sample=False
            )[0]["summary_text"].strip()
            out = strip_noise(out)
            return out
        except Exception:
            # fallback extractive
            sents = split_sentences(txt)
            return " ".join(sents[:3])[:650]


class NewsService:
    ALL_CATEGORIES = ["local", "world", "tech", "sports", "finance", "entertainment", "science", "health"]

    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.local_keywords = [k.lower() for k in config.get("local_keywords", [])]
        self.http_timeout = int(config.get("news_fetch_timeout_sec", 8))

    def parse_rss_datetime(self, value: Any) -> datetime:
        if not value:
            return datetime.min.replace(tzinfo=timezone.utc)
        try:
            return parsedate_to_datetime(str(value))
        except Exception:
            pass
        try:
            return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except Exception:
            return datetime.min.replace(tzinfo=timezone.utc)

    def sort_feed_items(self, items: List[Dict[str, str]]) -> List[Dict[str, str]]:
        return sorted(
            items,
            key=lambda item: self.parse_rss_datetime(
                item.get("published")
                or item.get("updated")
                or item.get("pubDate")
                or ""
            ),
            reverse=True,
        )

    def fetch_feed_items(self, url: str, limit: int = 10) -> List[Dict[str, str]]:
        try:
            feed = feedparser.parse(url)
            source = feed.feed.get("title", urlparse(url).netloc) if getattr(feed, "feed", None) else urlparse(url).netloc
            items = []
            for e in feed.entries:
                title = (getattr(e, "title", "") or "").strip()
                if not title:
                    continue
                link = canonicalize_url((getattr(e, "link", "") or "").strip())
                published = getattr(e, "published", "") or getattr(e, "updated", "") or getattr(e, "pubDate", "")
                rss_summary = clean_html_to_text((getattr(e, "summary", "") or "").strip())
                rss_content = ""
                if hasattr(e, "content") and e.content:
                    try:
                        rss_content = " ".join((c.get("value", "") or "").strip() for c in e.content if isinstance(c, dict))
                    except Exception:
                        pass
                rss_content = clean_html_to_text(rss_content)

                items.append({
                    "title": title,
                    "link": link,
                    "source": source,
                    "published": published,
                    "rss_summary": rss_summary,
                    "rss_content": rss_content
                })
            return self.sort_feed_items(items)[:limit]
        except Exception as ex:
            print(f"[WARN] Feed failed {url} | {ex}")
            return []

    def dedupe_items(self, items: List[Dict[str, str]]) -> List[Dict[str, str]]:
        seen, out = set(), []
        for it in items:
            key = normalize_text(it["title"])
            if key not in seen:
                seen.add(key)
                out.append(it)
        return out

    def filter_local_relevance(self, items: List[Dict[str, str]]) -> List[Dict[str, str]]:
        if not self.local_keywords:
            return items
        rel, rest = [], []
        for it in items:
            low = it["title"].lower()
            (rel if any(k in low for k in self.local_keywords) else rest).append(it)
        return rel + rest

    def get_category_news(self, category: str, max_items: int) -> List[Dict[str, str]]:
        feeds = self.config.get("feeds", {}).get(category, [])
        collected = []
        for u in feeds:
            collected.extend(self.fetch_feed_items(u, limit=max_items * 3))
        collected = self.dedupe_items(collected)
        if category == "local":
            collected = self.filter_local_relevance(collected)
        return collected[:max_items]

    def collect_news(self) -> Dict[str, List[Dict[str, str]]]:
        bcfg = self.config.get("briefing", {})
        default_limits = {
            "local": 5, "world": 5, "tech": 4, "sports": 4,
            "finance": 4, "entertainment": 4, "science": 3, "health": 3
        }
        user_limits = bcfg.get("limits_per_category", {})
        limits = {k: int(user_limits.get(k, v)) for k, v in default_limits.items()}
        max_total = int(bcfg.get("max_total_items", 30))

        data = {cat: self.get_category_news(cat, limits[cat]) for cat in self.ALL_CATEGORIES}

        ordered = []
        for cat in self.ALL_CATEGORIES:
            for item in data[cat]:
                ordered.append((cat, item))
        ordered = ordered[:max_total]

        out = {c: [] for c in self.ALL_CATEGORIES}
        for cat, item in ordered:
            out[cat].append(item)
        return out

    def fetch_article_text(self, link: str) -> str:
        if not link:
            return ""
        try:
            r = requests.get(link, timeout=self.http_timeout, headers={"User-Agent": "Mozilla/5.0 SundayNewsBot/1.0"})
            if r.status_code != 200:
                return ""
            soup = BeautifulSoup(r.text, "html.parser")
            for t in soup(["script", "style", "noscript", "header", "footer", "aside", "nav", "form"]):
                t.extract()

            cands = []
            article = soup.find("article")
            if article:
                cands.append(article.get_text(" ", strip=True))
            for sel in ['[itemprop="articleBody"]', '.article-body', '.story-body', '.entry-content', '.post-content', '.main-content']:
                node = soup.select_one(sel)
                if node:
                    cands.append(node.get_text(" ", strip=True))
            ps = soup.find_all("p")
            if ps:
                cands.append(" ".join(p.get_text(" ", strip=True) for p in ps[:40]))

            best = ""
            for c in cands:
                c = strip_noise(re.sub(r"\s+", " ", c).strip())
                if len(c) > len(best):
                    best = c
            return best[:10000]
        except Exception:
            return ""

    def get_best_text_for_item(self, item: Dict[str, str]) -> str:
        c = strip_noise(item.get("rss_content", ""))
        s = strip_noise(item.get("rss_summary", ""))
        if len(c) >= 180:
            return c
        if len(s) >= 160:
            return s
        fetched = self.fetch_article_text(item.get("link", ""))
        return fetched or s or c or item["title"]


class SundayAgent:
    def __init__(self):
        self.config = load_config()
        self.state = load_state()

        self.timezone = self.config.get("timezone", "Asia/Dhaka")
        self.assistant_name = self.config.get("assistant_name", "Sunday")
        self.wake_phrase = self.config.get("wake_phrase", "what's going on today").lower().strip()

        vcfg = self.config.get("voice", {})
        self.voice = Voice(vcfg.get("macos_voice", "Samantha"), int(vcfg.get("macos_rate", 185)))

        self.news = NewsService(self.config)
        self.summarizer = LocalSummarizer()

        model_name = self.config.get("stt", {}).get("model", "base")
        print(f"[INFO] Loading Whisper model ({model_name})...")
        self.whisper_model = whisper.load_model(model_name)

        self.scheduler = BackgroundScheduler(timezone=ZoneInfo(self.timezone))
        self.pending_prompt_response = False
        self.active_listening = True
        self.awaiting_command_after_wake = False
        self.max_summaries_per_run = int(self.config.get("briefing", {}).get("max_summaries_per_run", 12))

    def speak(self, text: str):
        self.voice.speak(text)

    def _save(self):
        save_state(self.state)

    def _set_last_briefing_today(self):
        self.state["last_briefing_date"] = today_str(self.timezone)
        self._save()

    def _set_last_prompt_today(self):
        self.state["last_prompt_date"] = today_str(self.timezone)
        self._save()

    def _set_snooze(self, minutes: int):
        until = now_tz(self.timezone) + dt.timedelta(minutes=minutes)
        self.state["snooze_until"] = until.isoformat()
        self._save()

    def _clear_snooze(self):
        self.state["snooze_until"] = None
        self._save()

    def _is_snoozed(self) -> bool:
        raw = self.state.get("snooze_until")
        if not raw:
            return False
        try:
            return now_tz(self.timezone) < dt.datetime.fromisoformat(raw)
        except Exception:
            return False

    def already_briefed_today(self) -> bool:
        return self.state.get("last_briefing_date") == today_str(self.timezone)

    def listen_once(self, seconds: int = 4) -> Optional[str]:
        try:
            fs = 16000
            audio = sd.rec(int(seconds * fs), samplerate=fs, channels=1, dtype="int16")
            sd.wait()
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                wav_write(tmp.name, fs, audio)
                p = tmp.name
            result = self.whisper_model.transcribe(p, language="en")
            try:
                os.remove(p)
            except Exception:
                pass
            text = (result.get("text") or "").strip()
            if text:
                print(f"[MIC] You said: {text}")
                return text
            return None
        except Exception as e:
            print(f"[MIC] Error: {e}")
            return None

    def summarize_item(self, item: Dict[str, str]) -> str:
        text = self.news.get_best_text_for_item(item)
        return self.summarizer.summarize(item["title"], text)

    def _speak_section(self, title: str, items: List[Dict[str, str]], full: bool):
        if not items:
            return
        self.speak(title)
        self.voice.pause(0.35)

        for i, it in enumerate(items, 1):
            self.speak(f"Headline {i}. {it['title']}")
            self.voice.pause(0.45)
            if full:
                summary = self.summarize_item(it)
                self.speak(f"Summary: {summary}")
                self.voice.pause(0.75)

    def morning_briefing(self, full: bool = False):
        news_map = self.news.collect_news()
        now_local = now_tz(self.timezone)
        greeting = day_greeting(now_local)
        date_label = now_local.strftime("%A, %d %B %Y")

        section_titles = {
            "local": "Bangladesh and nearby updates",
            "world": "World headlines",
            "tech": "Technology updates",
            "sports": "Sports updates",
            "finance": "Finance and markets",
            "entertainment": "Entertainment highlights",
            "science": "Science updates",
            "health": "Health updates",
        }

        self.speak(f"{greeting}. Today is {date_label}.")
        total_items = sum(len(news_map[c]) for c in self.news.ALL_CATEGORIES)
        if total_items == 0:
            self.speak("I could not fetch news right now. Please check your internet and try again.")
            return

        if full:
            self.speak("I will read headlines and provide refined summaries for each one.")
            cnt = 0
            for c in self.news.ALL_CATEGORIES:
                if cnt >= self.max_summaries_per_run:
                    break
                items = news_map[c][:self.max_summaries_per_run - cnt]
                if items:
                    self._speak_section(f"{section_titles[c]}.", items, full=True)
                    cnt += len(items)
        else:
            for c in self.news.ALL_CATEGORIES:
                if news_map[c]:
                    self.speak(f"{section_titles[c]}: {news_map[c][0]['title']}")
                    self.voice.pause(0.55)
            self.speak("Say news details for full headlines with summaries.")

        self._set_last_briefing_today()
        self.pending_prompt_response = False
        self._clear_snooze()

    def daily_reset(self):
        print("[INFO] New day started.")

    def nine_am_prompt(self):
        if self.already_briefed_today() or self._is_snoozed():
            return
        if self.state.get("last_prompt_date") == today_str(self.timezone):
            return
        self.speak(f"{day_greeting(now_tz(self.timezone))}. Do you want today's news briefing? Say yes or no.")
        self.pending_prompt_response = True
        self._set_last_prompt_today()

    def snooze_check_prompt(self):
        if self.already_briefed_today() or self._is_snoozed():
            return
        if self.state.get("last_prompt_date") == today_str(self.timezone) and not self.pending_prompt_response:
            self.speak("Would you like your news briefing now? Say yes or no.")
            self.pending_prompt_response = True

    def shutdown_assistant(self):
        self.speak("You're welcome. Looking forward to speaking with you again soon.")
        self.active_listening = False
        self.awaiting_command_after_wake = False
        self.pending_prompt_response = False

    def is_stop_phrase(self, n: str) -> bool:
        return n in {
            "stop", "stop now", "stop listening", "you may stop now", "please stop",
            "thank you", "thank you sunday", "thanks", "thanks sunday",
            "goodbye", "quit", "exit", "shutdown"
        }

    def handle_prompt_reply(self, text: str) -> bool:
        if not self.pending_prompt_response:
            return False
        n = normalize_text(text)
        if self.is_stop_phrase(n):
            self.shutdown_assistant()
            return True
        if is_yes(text):
            self.morning_briefing(full=False)
            return True
        if is_no(text):
            mins = int(self.config.get("snooze_minutes", 30))
            self._set_snooze(mins)
            self.pending_prompt_response = False
            self.speak(f"Okay. I will remind you again in about {mins} minutes.")
            return True
        self.speak("Please answer with yes or no.")
        return True

    def process_intent(self, text_raw: str):
        n = normalize_text(text_raw)
        if not n:
            return
        if self.is_stop_phrase(n):
            self.shutdown_assistant()
            return
        if self.handle_prompt_reply(text_raw):
            return

        if n in {"news", "briefing", "todays news", "today news"}:
            self.morning_briefing(full=False)
            return
        if n in {"news details", "full news", "full briefing", "details"}:
            self.morning_briefing(full=True)
            return

        assistant = self.assistant_name.lower()
        if n in {f"hey {assistant}", assistant, f"hello {assistant}"}:
            self.awaiting_command_after_wake = True
            self.speak("Yes, I am listening.")
            return

        wake_hit = (f"hey {assistant}" in n) or (assistant in n)
        if wake_hit and any(k in n for k in ["news", "briefing", "whats going on today", "what is going on today"]):
            self.morning_briefing(full=False)
            self.awaiting_command_after_wake = False
            return

        if self.awaiting_command_after_wake:
            if "details" in n or "full" in n:
                self.morning_briefing(full=True)
            elif "news" in n or "briefing" in n:
                self.morning_briefing(full=False)
            else:
                self.speak("Please say: news, or news details.")
            self.awaiting_command_after_wake = False

    def start(self):
        self.scheduler.add_job(self.daily_reset, trigger="cron", hour=0, minute=0)
        self.scheduler.add_job(self.nine_am_prompt, trigger="cron",
                               hour=int(self.config.get("morning_prompt_hour", 9)),
                               minute=int(self.config.get("morning_prompt_minute", 0)))
        self.scheduler.add_job(self.snooze_check_prompt, trigger="interval", minutes=2)
        self.scheduler.start()

        now_local = now_tz(self.timezone)
        self.speak(f"{day_greeting(now_local)}. {self.assistant_name} is online. Local time is {now_local.strftime('%H:%M')}.")
        self.speak("Hands free mode is active. Say Hey Sunday to begin. Say thank you Sunday to stop.")

        try:
            while self.active_listening:
                heard = self.listen_once(seconds=4)
                if heard:
                    self.process_intent(heard)
                time.sleep(0.12)
        except KeyboardInterrupt:
            print("\n[INFO] Keyboard interrupt received.")
        finally:
            print("[INFO] Shutting down Sunday...")
            self.scheduler.shutdown(wait=False)
            print("[INFO] Sunday stopped.")


def main():
    SundayAgent().start()


if __name__ == "__main__":
    main()