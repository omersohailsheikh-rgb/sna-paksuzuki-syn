import os
import time
import requests
from playwright.sync_api import sync_playwright

WEBHOOK_URL = os.environ["APPS_SCRIPT_WEBHOOK_URL"]
WEBHOOK_SECRET = os.environ["WEBHOOK_SECRET"]
PAGE_URL = "https://www.facebook.com/SuzukiPakistan"


def main():
    posts = []
    seen_links = set()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": 1280, "height": 900},
            locale="en-US",
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
        )
        page = context.new_page()
        page.goto(PAGE_URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(5000)

        # Dismiss login modal if shown
        for selector in ['[aria-label="Close"]', 'div[role="dialog"] [aria-label="Close"]']:
            btn = page.locator(selector).first
            if btn.count() > 0:
                try:
                    btn.click(timeout=2000)
                    page.wait_for_timeout(1000)
                except Exception:
                    pass

        # Scroll to load recent posts
        for _ in range(4):
            page.mouse.wheel(0, 1800)
            page.wait_for_timeout(2500)

        articles = page.locator('[role="article"]').all()
        for art in articles:
            try:
                hrefs = art.locator(
                    'a[href*="/posts/"], a[href*="/videos/"], a[href*="/reel/"], a[href*="story_fbid="]'
                ).evaluate_all("els => els.map(e => e.href)")

                post_url = ""
                for h in hrefs:
                    clean = h.split("?")[0].rstrip("/")
                    if "SuzukiPakistan" in clean or "/reel/" in clean:
                        post_url = clean
                        break

                if not post_url or post_url in seen_links:
                    continue
                seen_links.add(post_url)

                msg_loc = art.locator('[data-ad-preview="message"], [data-ad-comet-preview="message"]').first
                if msg_loc.count() > 0:
                    caption = msg_loc.inner_text().strip()
                else:
                    lines = [ln.strip() for ln in art.inner_text().splitlines() if ln.strip()]
                    caption = " ".join(lines[:3])[:250]

                posts.append({
                    "link": post_url,
                    "caption": caption or "(Media / Video Post)",
                    "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                })
            except Exception:
                continue

        browser.close()

    print(f"Extracted {len(posts)} posts")
    res = requests.post(
        WEBHOOK_URL,
        json={"secret": WEBHOOK_SECRET, "posts": posts},
        headers={"Content-Type": "text/plain;charset=utf-8"},
        timeout=30,
    )
    print("Apps Script response:", res.status_code, res.text)


if __name__ == "__main__":
    main()
