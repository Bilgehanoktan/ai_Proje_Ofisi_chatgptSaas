"""Compare live Atelier views to independent PNGs. Never bless a baseline automatically."""
import argparse
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageChops, ImageStat


def verify_reference_pair(reference_path: Path, candidate_path: Path) -> dict:
    if reference_path.samefile(candidate_path):
        raise ValueError("SELF_COMPARISON")
    with Image.open(reference_path) as ref, Image.open(candidate_path) as candidate:
        if ref.format != "PNG" or candidate.format != "PNG" or ref.size != candidate.size:
            return {"passed": False, "reason": "INVALID_FORMAT_OR_SIZE"}
        diff = ImageChops.difference(ref.convert("RGB"), candidate.convert("RGB"))
        channels = diff.split()
        peak = ImageChops.lighter(ImageChops.lighter(*channels[:2]), channels[2])
        changed = sum(peak.histogram()[1:])
        return {"passed": changed == 0, "different_pct": round(100*changed/(ref.width*ref.height), 3),
                "mean_delta": round(sum(ImageStat.Stat(diff).mean)/3, 3),
                "reference": sha256(reference_path.read_bytes()).hexdigest()[:16],
                "candidate": sha256(candidate_path.read_bytes()).hexdigest()[:16]}


def run(base, references, dest, authorization=None):
    from playwright.sync_api import sync_playwright
    errors = []
    passed = True
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width":1440, "height":960})
        def guard(route):
            url = route.request.url
            if not url.startswith(base+"/"):
                return route.abort()
            if authorization and url.startswith(base+"/api/office/"):
                return route.continue_(headers={**route.request.headers,"authorization":authorization})
            return route.continue_()
        page.route("**/*", guard)
        page.on("pageerror", lambda _: errors.append("JS"))
        page.on("response", lambda r: errors.append("HTTP") if r.status >= 500 else None)
        page.set_default_timeout(20000)
        page.emulate_media(reduced_motion="reduce")
        page.goto(base+("/office" if authorization else "/office?preview=atelier"), wait_until="domcontentloaded")
        canvas = page.get_by_test_id("office-3d-canvas")
        canvas.wait_for(state="visible")
        atelier = page.get_by_test_id("office-3d-theme-atelier-btn")
        if atelier.count() and atelier.get_attribute("aria-pressed") != "true":
            atelier.click()
        print("ATELIER_ACTIVE", bool(atelier.count() and atelier.get_attribute("aria-pressed")=="true"))
        passed &= bool(atelier.count() and atelier.get_attribute("aria-pressed")=="true")
        page.get_by_test_id("r05-route-button").click()
        page.get_by_test_id("multi-floor-route-summary").wait_for()
        page.evaluate("document.fonts.ready")
        frames = []
        for view,ref in zip(("single_floor","tower"),references):
            if view == "tower":
                page.get_by_test_id("office-3d-tower-btn").click()
            page.wait_for_timeout(650)
            target = dest / (view+".png")
            if target.exists():
                raise FileExistsError("OUTPUT_EXISTS")
            page.screenshot(path=target)
            frame = canvas.screenshot()
            if not authorization:
                (dest/(view+"_canvas.png")).write_bytes(frame)
            frames.append(sha256(frame).digest())
            result = verify_reference_pair(ref,target)
            print(view,result,flush=True)
            passed &= result["passed"]
        page.get_by_test_id("toggle-2d-office-btn").click()
        page.get_by_test_id("multi-floor-svg-map").wait_for()
        page.get_by_test_id("toggle-3d-office-btn").click()
        canvas.wait_for()
        print("SWITCH_OK", "distinct",frames[0]!=frames[1],"errors",len(errors))
        browser.close()
        return passed and not errors and frames[0]!=frames[1]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=3000)
    parser.add_argument("--references",type=Path,default=Path(__file__).resolve().parents[3])
    parser.add_argument("--output",type=Path)
    parser.add_argument("--atelier-candidate",action="store_true",
                        help="Compare a new capture with the unapproved Stage 2 preview, separately from Phase 20")
    args=parser.parse_args()
    refs=[args.references/f"faz20_office_3d_{k}_e2e.png" for k in ("single_floor","tower")]
    if args.atelier_candidate:
        print("ATELIER_STAGE2_CANDIDATE_ONLY")
        folder=Path(__file__).resolve().parents[1]/"evidence/stage2/atelier"
        refs=[folder/f"{k}.png" for k in ("single_floor","tower")]
    with TemporaryDirectory() as tmp:
        dest = args.output or Path(tmp)
        if args.output:
            dest.mkdir(exist_ok=False)
        passed=run(f"http://127.0.0.1:{args.port}",refs,dest)
        if args.atelier_candidate:
            for name in ("single_floor_canvas.png","tower_canvas.png"):
                result=verify_reference_pair(folder/name,dest/name)
                print(name,result)
                passed &= result["passed"]
        raise SystemExit(0 if passed else 1)
