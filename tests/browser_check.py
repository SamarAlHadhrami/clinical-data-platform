"""Click through CohortLens in a real browser and compare every number with the API. Works on a local or live server.

    pip install playwright && playwright install chromium
    python tests/browser_check.py http://localhost:8000 [folder for screenshots]

Not part of pytest, because it needs a browser and a running server.
"""
import json
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = sys.argv[1].rstrip("/")
SHOTS = Path(sys.argv[2]) if len(sys.argv) > 2 else None
VIEWS = ["overview", "workspace", "quality", "resilience", "privacy"]
failed = []


def check(name, ok, detail=""):
    print("ok  " if ok else "FAIL", name, "" if ok else detail, flush=True)
    if not ok:
        failed.append(name)


def shot(page, name):
    if SHOTS:
        SHOTS.mkdir(parents=True, exist_ok=True)
        page.wait_for_timeout(250)
        page.evaluate("scrollTo(0, 0)")
        page.screenshot(path=SHOTS / f"{name}.png", full_page=True)


def main(page):
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" and "422" not in m.text else None)

    def get(path):
        return page.request.get(f"{URL}/api/{path}").json()

    def go(view):
        page.click(f'#nav a[href="#{view}"]')
        page.wait_for_selector(f"#v-{view}:not([hidden])")

    def pick(kind, text, code):
        page.fill(f"input[data-kind={kind}]", text)
        page.locator(f"#list-{kind}:not(.busy) [role=option]", has_text=code).first.click()

    def run():
        with page.expect_response("**/api/count") as reply:
            page.click("#run")
        page.wait_for_function("document.querySelector('#run').textContent === 'Count patients'")
        return reply.value.json()

    page.goto(URL)
    page.wait_for_selector("#answer .big", timeout=90_000)  # a free server may need to wake up
    research, summary, quality, bad, prov = (get(p) for p in ("research-question", "summary", "quality", "bad-inputs", "provenance"))

    # Overview
    check("answer comes from the API", page.inner_text("#answer .big") == f"{research['count']:,}")
    check("funnel has every step", page.locator("#funnel li").count() == len(research["steps"]) + 1)
    page.select_option("#basis", "step")
    check("funnel can show share of previous step", "of prior" in page.inner_text("#funnel"))
    page.select_option("#basis", "all")
    check("dataset is named", prov["dataset"] in page.inner_text("#dataset"))
    check("run is traceable", prov["run_id"] in page.inner_text("#runid"))
    if get("meta")["hosted_demo"]:
        check("demo data is labelled", page.inner_text("#demo") == "Synthetic demo dataset · Official results in README.")
    else:
        check("official data has no demo label", page.is_hidden("#demo"))
    shot(page, "overview")

    # Workspace, built by hand
    go("workspace")
    check("empty question cannot be sent", page.is_disabled("#run") and page.is_disabled("#amin"))
    pick("diagnosis", "diabetes", "44054006")
    pick("drug", "metf", "metformin")
    pick("lab", "a1c", "4548-4")
    check("lab without a value cannot be sent", page.is_disabled("#run"))
    page.fill("#labs input[data-f=value]", "5.7")
    page.select_option("#labs select[data-f=when]", "after_first_drug")
    page.fill("#amin", "18")
    check("hand-built question gives the research answer", run()["count"] == research["count"])
    check("result shows the same number", page.inner_text("#result .big") == f"{research['count']:,}")
    with page.expect_response("**/api/compare") as reply:
        page.click("[data-by=sex]")
    parts = reply.value.json()
    page.wait_for_selector(".cmpout .bars, .cmpout .note")
    check("comparison matches the API", parts["status"] == "refused" or all(f"{p['count']:,}" in page.inner_text(".cmpout") for p in parts["parts"]))
    shot(page, "workspace")
    page.fill("#labs input[data-f=value]", "5.8")
    check("near copy is refused", run()["reason"] == "TOO_CLOSE_TO_EARLIER_QUERY" and page.is_visible("#result.refuse"))
    shot(page, "refusal")
    page.fill("#amin", "50"), page.fill("#amax", "40")
    check("impossible age range is explained", page.is_visible("#warn") and page.is_disabled("#run"))
    page.click("#reset")
    check("clear removes everything", page.locator(".chip, .lab").count() == 0 and page.is_disabled("#run"))
    pick("lab", "Systolic", "8480-6")
    page.fill("#labs input[data-f=value]", "120")
    page.locator("#sex label", has_text=re.compile("^Male$")).click()
    for sign in (">", ">=", "<", "<=", "="):
        page.select_option("#labs select[data-f=op]", sign)
        sent = json.loads(page.text_content("#json").split("\n", 1)[1])
        reply = run()
        shown = page.inner_text("#result")
        check(f"filter {sign} is sent and shown", sent["labs"][0]["op"] == sign and sent["sex"] == "M"
              and (f"{reply['count']:,}" if reply["status"] == "ok" else reply["message"]) in shown, shown)
    page.locator("#labs [data-del]").click()
    check("a filter can be removed", page.locator(".lab").count() == 0)
    page.focus("input[data-kind=drug]")
    page.keyboard.type("lisin")
    page.locator("#list-drug:not(.busy) [role=option]", has_text="lisinopril").wait_for()
    page.keyboard.press("ArrowDown"), page.keyboard.press("Enter")
    check("search works by keyboard", "lisinopril" in page.inner_text("#chips-drug"))
    for name in ("Research question", "Women with diabetes", "Small cohort"):
        page.click(f"#presets button:text('{name}')")
        page.wait_for_function("!document.querySelector('#run').disabled")
        page.wait_for_timeout(400)
        check(f"preset: {name}", run()["status"] == ("refused" if name == "Small cohort" else "ok"))

    # Quality
    go("quality")
    rules, rows = quality["rules"], page.locator("#rules tbody tr")
    check("every rule is listed", rows.count() == len(rules))
    page.select_option("#ra", "removed")
    check("rules filter by action", rows.count() == sum(r["action"] == "removed" for r in rules))
    page.select_option("#ra", ""), page.select_option("#rf", "medications")
    check("rules filter by file", rows.count() == sum(r["table"] == "medications" for r in rules))
    page.select_option("#rf", ""), page.fill("#rq", "globulin")
    check("rules can be searched", rows.count() == 1)
    page.fill("#rq", "")
    check("every unit change is explained", page.locator(".unit").count() == len(prov["unit_changes"]))
    check("input files are fingerprinted", all(f["sha256"] in page.inner_text("#trace") for f in prov["files"]))
    shot(page, "quality")

    # Resilience
    go("resilience")
    passed = sum(c["passed"] for c in bad["cases"])
    check("test score is real", page.inner_text("#score .n") == f"{passed} of {len(bad['cases'])}")
    check("every test is listed", page.locator("#cases tbody tr").count() == len(bad["cases"]))
    page.click("#runall")
    page.wait_for_function("!document.querySelector('#runall').disabled")
    for i in range(page.locator("[data-attack]").count()):
        check(f"live attack {i + 1} is blocked", "Attack blocked" in page.inner_text(f"#out-{i}"), page.inner_text(f"#out-{i}"))
    page.select_option("#cf", "0")
    check("tests filter by result", page.locator("#cases tbody tr").count() == len(bad["cases"]) - passed)
    page.select_option("#cf", "")
    shot(page, "resilience")

    # Privacy
    go("privacy")
    page.click("#smallrun")
    page.wait_for_selector("#smallout .tag")
    check("small cohort is refused", "SMALL_COUNT" in page.inner_text("#smallout"))
    check("question budget is shown", "used" in page.inner_text("#budget"))
    shot(page, "privacy")
    check("every control has a name", page.evaluate("""() => [...document.querySelectorAll('button,input,select,a')].every(e =>
        (e.innerText || e.getAttribute('aria-label') || e.closest('label')?.innerText || e.title || '').trim())"""))

    # Layout, then failures
    for width in (360, 390, 768, 1100, 1440):
        page.set_viewport_size({"width": width, "height": 844})
        for view in VIEWS:
            go(view)
            wide = page.evaluate("document.documentElement.scrollWidth")
            check(f"{view} fits {width}px", wide <= width, wide)
            if width == 390:
                shot(page, f"phone-{view}")
    check("no script errors", not errors, errors)
    page.route("**/api/**", lambda route: route.abort())
    page.reload()
    page.wait_for_selector("#offline:not([hidden])")
    check("a lost server is explained", page.locator("#v-privacy .err, #v-overview .err").count() > 0)
    page.unroute("**/api/**")
    page.click("#reconnect")
    page.wait_for_selector("#answer .big", state="attached")
    check("the page recovers", page.is_hidden("#offline"))
    page.route("**/api/count", lambda route: route.fulfill(status=429, json={"detail": "Too many questions. Try again in 9 seconds."}))
    go("workspace")
    page.click("#presets button:text('Women with diabetes')")
    page.wait_for_function("!document.querySelector('#run').disabled")
    page.click("#run")
    page.wait_for_selector("#result:has-text('Try again in 9 seconds')")
    check("rate limit is explained", True)


with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": 1440, "height": 900}, bypass_csp=True)
    page.set_default_timeout(10_000)
    main(page)
    browser.close()
print(f"\n{len(failed)} failed" + (f": {failed}" if failed else ""))
sys.exit(bool(failed))
