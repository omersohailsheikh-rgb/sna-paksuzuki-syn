import json
import os
import time
import requests
from playwright.sync_api import sync_playwright

WEBHOOK_URL = os.environ["APPS_SCRIPT_WEBHOOK_URL"].strip()
WEBHOOK_SECRET = os.environ["WEBHOOK_SECRET"].strip()
FB_STORAGE_STATE = os.environ.get("FB_STORAGE_STATE", "").strip()
PAGE_URL = "https://www.facebook.com/SuzukiPakistan"
MOBILE_URL = "https://m.facebook.com/SuzukiPakistan"


def collect_from_page(page, posts, seen_keys):
    # Hover timestamp links to hydrate permalinks
    for tl in page.locator('a[role="link"]').all()[:50]:
        try:
            txt = (tl.inner_text() or "").strip()
            if any(u in txt for u in ["h", "d", "m", "Just now", "Yesterday", "2026"]):
                tl.hover(timeout=300)
        except Exception:
            pass

    # Find every post message block directly rather than relying on outer wrapper attributes
    msg_blocks = page.locator('[data-ad-preview="message"], [data-ad-comet-preview="message"]').all()
    for msg in msg_blocks:
        try:
            caption = msg.inner_text().strip()
            if not caption:
                continue

            # Walk up 8 ancestor levels to find the enclosing post card and its permalink
            card = msg.locator("xpath=ancestor::div[8]").first
            hrefs = card.locator("a[href]").evaluate_all("els => els.map(e => e.href)") if card.count() > 0 else []

            post_url = ""
            for h in hrefs:
                if any(k in h for k in ["/posts/", "/videos/", "/reel/", "/photo", "fbid=", "story_fbid=", "permalink.php"]):
                    clean = h.split("&__cft__")[0].split("&__tn__")[0].split("?")[0].rstrip("/")
                    if any(k in h for k in ["photo.php", "permalink.php", "fbid=", "story_fbid="]):
                        clean = h.split("&__cft__")[0].split("&__tn__")[0]
                    post_url = clean
                    break

            dedupe_key = post_url or caption[:80].lower()
            if dedupe_key in seen_keys:
                continue
            seen_keys.add(dedupe_key)

            posts.append({
                "link": post_url or PAGE_URL,
                "caption": caption,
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
            "viewport": {"width": 1366, "height": 2400},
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

        print("Desktop URL:", page.url)
        print("Page title:", page.title())
        print("Logged-in cookie c_user present:", any(c["name"] == "c_user" for c in context.cookies()))

        for _ in range(8):
            for btn in page.locator('div[role="button"]:has-text("See more")').all()[:15]:
                try:
                    btn.click(timeout=400)
                except Exception:
                    pass
            collect_from_page(page, posts, seen_keys)
            page.keyboard.press("PageDown")
            page.keyboard.press("PageDown")
            page.wait_for_timeout(2500)

        # Fallback to mobile site if desktop only exposed 1 post
        if len(posts) <= 1:
            page.goto(MOBILE_URL, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(4000)
            print("Mobile URL:", page.url)
            for _ in range(5):
                for art in page.locator("article, div[data-ft]").all():
                    try:
                        txt = art.inner_text().strip()
                        if len(txt) < 20:
                            continue
                        hrefs = art.locator("a[href]").evaluate_all("els => els.map(e => e.href)")
                        post_url = next(
                            (
                                h.split("&__tn__")[0]
                                for h in hrefs
                                if any(k in h for k in ["story_fbid=", "/posts/", "/reel/", "/videos/", "photo.php"])
                            ),
                            "",
                        )
                        key = post_url or txt[:80].lower()
                        if key in seen_keys:
                            continue
                        seen_keys.add(key)
                        posts.append({
                            "link": post_url or PAGE_URL,
                            "caption": txt[:250],
                            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                        })
                    except Exception:
                        continue
                page.evaluate("window.scrollBy(0, 1500)")
                page.wait_for_timeout(2000)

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
