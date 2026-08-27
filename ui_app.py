import html
import json
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import urlparse

import feedparser
import requests
from bs4 import BeautifulSoup
from flask import Flask, jsonify, render_template, request


BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"


def load_config() -> Dict[str, Any]:
    with open(CONFIG_PATH, "r", encoding="utf-8") as file:
        return json.load(file)


def clean_html_to_text(raw_html: str) -> str:
    soup = BeautifulSoup(raw_html or "", "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.extract()
    txt = soup.get_text(" ", strip=True)
    txt = html.unescape(txt)
    return re.sub(r"\s+", " ", txt).strip()


def canonicalize_url(url: str) -> str:
    if not url:
        return url
    url = re.sub(r"([?&])(utm_[^=&]+|fbclid|gclid|mc_cid|mc_eid)=[^&]*", "", url)
    return re.sub(r"[?&]$", "", url)


def split_sentences(text: str) -> List[str]:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [part.strip() for part in parts if part.strip()]


def short_summary(text: str, fallback_title: str, max_sentences: int = 3) -> str:
    sentences = split_sentences(text)
    if not sentences:
        return f"Summary unavailable. Headline: {fallback_title}"
    return " ".join(sentences[:max_sentences])[:600]


class NewsService:
    ALL_CATEGORIES = [
        "local",
        "world",
        "tech",
        "sports",
        "finance",
        "entertainment",
        "science",
        "health",
    ]

    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.http_timeout = int(config.get("news_fetch_timeout_sec", 8))
        self.local_keywords = [k.lower() for k in config.get("local_keywords", [])]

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
        feed = feedparser.parse(url)
        source = feed.feed.get("title", urlparse(url).netloc) if getattr(feed, "feed", None) else urlparse(url).netloc
        items: List[Dict[str, str]] = []
        for entry in feed.entries:
            title = (getattr(entry, "title", "") or "").strip()
            if not title:
                continue
            link = canonicalize_url((getattr(entry, "link", "") or "").strip())
            published = getattr(entry, "published", "") or getattr(entry, "updated", "") or getattr(entry, "pubDate", "")
            rss_summary = clean_html_to_text((getattr(entry, "summary", "") or "").strip())
            rss_content = ""
            if hasattr(entry, "content") and entry.content:
                rss_content = " ".join(
                    (content.get("value", "") or "").strip()
                    for content in entry.content
                    if isinstance(content, dict)
                )
                rss_content = clean_html_to_text(rss_content)

            items.append(
                {
                    "title": title,
                    "link": link,
                    "source": source,
                    "published": published,
                    "rss_summary": rss_summary,
                    "rss_content": rss_content,
                }
            )
        return self.sort_feed_items(items)[:limit]

    def dedupe_items(self, items: List[Dict[str, str]]) -> List[Dict[str, str]]:
        seen = set()
        deduped: List[Dict[str, str]] = []
        for item in items:
            key = re.sub(r"[^\w\s]", "", item["title"].lower().strip())
            if key in seen:
                continue
            seen.add(key)
            deduped.append(item)
        return deduped

    def filter_local_relevance(self, items: List[Dict[str, str]]) -> List[Dict[str, str]]:
        if not self.local_keywords:
            return items
        relevant: List[Dict[str, str]] = []
        rest: List[Dict[str, str]] = []
        for item in items:
            title = item["title"].lower()
            if any(keyword in title for keyword in self.local_keywords):
                relevant.append(item)
            else:
                rest.append(item)
        return relevant + rest

    def fetch_article_text(self, link: str) -> str:
        if not link:
            return ""

        response = requests.get(
            link,
            timeout=self.http_timeout,
            headers={"User-Agent": "Mozilla/5.0 SundayNewsUI/1.0"},
        )
        if response.status_code != 200:
            return ""

        soup = BeautifulSoup(response.text, "html.parser")
        for tag in soup(["script", "style", "noscript", "header", "footer", "aside", "nav", "form"]):
            tag.extract()

        candidates: List[str] = []
        article = soup.find("article")
        if article:
            candidates.append(article.get_text(" ", strip=True))

        for selector in [
            '[itemprop="articleBody"]',
            ".article-body",
            ".story-body",
            ".entry-content",
            ".post-content",
            ".main-content",
        ]:
            node = soup.select_one(selector)
            if node:
                candidates.append(node.get_text(" ", strip=True))

        paragraphs = soup.find_all("p")
        if paragraphs:
            candidates.append(" ".join(paragraph.get_text(" ", strip=True) for paragraph in paragraphs[:40]))

        best = ""
        for candidate in candidates:
            text = re.sub(r"\s+", " ", candidate).strip()
            if len(text) > len(best):
                best = text
        return best[:10000]

    def category_news(self, category: str, max_items: int, full: bool) -> List[Dict[str, str]]:
        feeds = self.config.get("feeds", {}).get(category, [])
        collected: List[Dict[str, str]] = []
        for feed_url in feeds:
            collected.extend(self.fetch_feed_items(feed_url, limit=max_items * 3))
        collected = self.dedupe_items(collected)
        if category == "local":
            collected = self.filter_local_relevance(collected)

        output: List[Dict[str, str]] = []
        for item in collected[:max_items]:
            text = item["rss_content"] or item["rss_summary"]
            if full and len(text) < 180:
                try:
                    text = self.fetch_article_text(item["link"]) or text
                except requests.RequestException:
                    pass

            output.append(
                {
                    "title": item["title"],
                    "source": item["source"],
                    "link": item["link"],
                    "summary": short_summary(text, item["title"]),
                }
            )
        return output

    def collect_news(self, full: bool) -> Dict[str, List[Dict[str, str]]]:
        defaults = {
            "local": 5,
            "world": 5,
            "tech": 4,
            "sports": 4,
            "finance": 4,
            "entertainment": 4,
            "science": 2,
            "health": 2,
        }
        user_limits = self.config.get("briefing", {}).get("limits_per_category", {})
        limits = {key: int(user_limits.get(key, val)) for key, val in defaults.items()}
        return {
            category: self.category_news(category, limits[category], full)
            for category in self.ALL_CATEGORIES
        }


def create_app() -> Flask:
    app = Flask(__name__)
    config = load_config()
    news_service = NewsService(config)

    @app.get("/")
    def index():
        return render_template(
            "index.html",
            categories=NewsService.ALL_CATEGORIES,
            assistant_name=config.get("assistant_name", "Sunday"),
            wake_phrase=config.get("wake_phrase", "what's going on today"),
        )

    @app.get("/api/news")
    def api_news():
        full = request.args.get("full", "false").lower() == "true"
        try:
            data = news_service.collect_news(full=full)
            return jsonify({"ok": True, "data": data})
        except requests.RequestException as error:
            return jsonify({"ok": False, "error": f"Network error: {error}"}), 502

    return app


if __name__ == "__main__":
    application = create_app()
    application.run(host="127.0.0.1", port=5001, debug=True)
