import os
import time
import requests
from playwright.sync_api import sync_playwright

WEBHOOK_URL = os.environ["APPS_SCRIPT_WEBHOOK_URL"].strip()
WEBHOOK_SECRET = os.environ["WEBHOOK_SECRET"].strip()
PAGE_URL = "https://www.facebook.com/SuzukiPakistan"


def main():
    posts = []
    seen_links = set()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": 1366, "height": 2000},
            locale="en-US",
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
        )
        page = context.new_page()
        page.goto(PAGE_URL, wait_until="networkidle", timeout=60000)
        page.wait_for_timeout(4000)

        # Dismiss or remove login modal overlay if present
        for selector in ['[aria-label="Close"]', 'div[role="dialog"] [aria-label="Close"]']:
            btn = page.locator(selector).first
            if btn.count() > 0:
                try:
                    btn.click(timeout=2000)
                    page.wait_for_timeout(1000)
                except Exception:
                    pass

        page.evaluate("""() => {
            document.querySelectorAll('div[role="dialog"]').forEach(el => el.remove());
            document.body.style.overflow = 'auto';
        }""")

        # Scroll down using window.scrollTo to trigger lazy-loading of older posts
        for _ in range(10):
            page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            page.wait_for_timeout(2500)

        # Expand "See more" links
        for btn in page.locator('div[role="button"]:has-text("See more")').all()[:25]:
            try:
                btn.click(timeout=1000)
            except Exception:
                pass

        articles = page.locator('[role="article"]').all()
        print(f"Found {len(articles)} article containers")

        for art in articles:
            try:
                hrefs = art.locator("a[href]").evaluate_all("els => els.map(e => e.href)")
                post_url = ""
                for h in hrefs:
                    if any(k in h for k in ["/posts/", "/videos/", "/reel/", "/photo", "fbid=", "story_fbid=", "permalink.php"]):
                        clean = h.split("&__cft__")[0].split("&__tn__")[0].split("?")[0].rstrip("/")
                        if any(k in h for k in ["photo.php", "permalink.php", "fbid=", "story_fbid="]):
                            clean = h.split("&__cft__")[0].split("&__tn__")[0]
                        post_url = clean
                        break

                if not post_url or post_url in seen_links:
                    continue
                seen_links.add(post_url)

                msg_loc = art.locator('[data-ad-preview="message"], [data-ad-comet-preview="message"]').first
                if msg_loc.count() > 0:
                    caption = msg_loc.inner_text().strip()
                else:
                    lines = [ln.strip() for ln in art.inner_text().splitlines() if len(ln.strip()) > 3]
                    caption = " ".join(lines[:4])[:250]

                posts.append({
                    "link": post_url,
                    "caption": caption or "(Media / Video Post)",
                    "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                })
            except Exception:
                continue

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
