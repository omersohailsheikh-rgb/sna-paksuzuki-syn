import json
import os
import time
import requests
from playwright.sync_api import sync_playwright

WEBHOOK_URL = os.environ["APPS_SCRIPT_WEBHOOK_URL"].strip()
WEBHOOK_SECRET = os.environ["WEBHOOK_SECRET"].strip()
FB_STORAGE_STATE = os.environ.get("FB_STORAGE_STATE", "").strip()
PAGE_URL = "https://www.facebook.com/SuzukiPakistan"


def extract_visible_posts(page, posts, seen_keys):
    # Hover over timestamp links inside feed units so Facebook populates full post URLs
    time_links = page.locator('[aria-posinset] a[role="link"], [role="article"] a[role="link"]').all()
    for tl in time_links[:40]:
        try:
            txt = (tl.inner_text() or "").strip()
            if any(u in txt for u in ["h", "d", "m", "Just now", "Yesterday", "January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]):
                tl.hover(timeout=400)
        except Exception:
            pass

    # Logged-in Facebook Page feeds use [aria-posinset]; fallback to [role="article"]
    containers = page.locator('[aria-posinset]').all()
    if not containers:
        containers = page.locator('[role="article"]').all()

    for box in containers:
        try:
            # 1. Extract caption
            msg_loc = box.locator('[data-ad-preview="message"], [data-ad-comet-preview="message"]').first
            if msg_loc.count() > 0:
                caption = msg_loc.inner_text().strip()
            else:
                lines = [
                    ln.strip()
                    for ln in box.inner_text().splitlines()
                    if len(ln.strip()) > 15
                    and ln.strip() not in ("Suzuki Pakistan", "Like", "Comment", "Share", "Send")
                ]
                caption = " ".join(lines[:3])[:250]

            # 2. Extract post permalink
            hrefs = box.locator("a[href]").evaluate_all("els => els.map(e => e.href)")
            post_url = ""
            for h in hrefs:
                if any(k in h for k in ["/posts/", "/videos/", "/reel/", "/photo", "fbid=", "story_fbid=", "permalink.php"]):
                    clean = h.split("&__cft__")[0].split("&__tn__")[0].split("?")[0].rstrip("/")
                    if any(k in h for k in ["photo.php", "permalink.php", "fbid=", "story_fbid="]):
                        clean = h.split("&__cft__")[0].split("&__tn__")[0]
                    post_url = clean
                    break

            dedupe_key = post_url or caption[:80].lower()
            if not dedupe_key or dedupe_key in seen_keys:
                continue
            seen_keys.add(dedupe_key)

            posts.append({
                "link": post_url or PAGE_URL,
                "caption": caption or "(Media / Video Post)",
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            })
        except Exception:
            continue


def main():
    posts = []
    seen_keys = set()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context_kwargs = {
            "viewport": {"width": 1366, "height": 2000},
            "locale": "en-US",
            "user_agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
        }
        if FB_STORAGE_STATE:
            context_kwargs["storage_state"] = json.loads(FB_STORAGE_STATE)

        context = browser.new_context(**context_kwargs)
        page = context.new_page()
        page.goto(PAGE_URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(5000)

        print("Page title:", page.title())
        print("Storage state loaded:", bool(FB_STORAGE_STATE))
        print("Initial aria-posinset count:", page.locator('[aria-posinset]').count())

        for _ in range(8):
            for btn in page.locator('div[role="button"]:has-text("See more")').all()[:12]:
                try:
                    btn.click(timeout=400)
                except Exception:
                    pass

            extract_visible_posts(page, posts, seen_keys)
            page.evaluate("window.scrollBy(0, 1600)")
            page.wait_for_timeout(2500)

        browser.close()

    print(f"Extracted {len(posts)} posts")
    for idx, pt in enumerate(posts, 1):
        print(f"  [{idx}] {pt['link']} -> {pt['caption'][:60]}")

    res = requests.post(
        WEBHOOK_URL,
        json={"secret": WEBHOOK_SECRET, "posts": posts},
        headers={"Content-Type": "text/plain;charset=utf-8"},
        timeout=30,
    )
    print("Apps Script response:", res.status_code, res.text)


if __name__ == "__main__":
    main()
