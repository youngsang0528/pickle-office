#!/usr/bin/env python3
"""헬스 탭 일괄 기록 개편 검증.

    python3 pickle-office/tools/verify_health.py [출력폴더]

- 유저가 실제로 보낸 긴 운동 텍스트를 그대로 붙여넣어 파싱(종목 24 · 124세트 · 87,413kg)과
  저장·조회·불러오기·복사·종목 추가·삭제까지 확인합니다.
- 형식 변형(20*15 / 12*3set / 12 per set, 3set / 7aet / 3세트 / 3s)도 함께 확인합니다.
- 콘솔 에러가 있으면 종료코드 1.
"""
import functools
import http.server
import json
import pathlib
import socketserver
import sys
import threading

PORT = 8953
ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "/workspace/downloads")
SAMPLE = (ROOT / "tools" / "health_sample.txt")

problems = []


def check(cond, msg):
    if not cond:
        problems.append(msg)
    return cond


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def serve():
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", PORT),
                                   functools.partial(Quiet, directory=str(ROOT)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def main() -> int:
    from playwright.sync_api import sync_playwright

    OUT.mkdir(parents=True, exist_ok=True)
    if not SAMPLE.exists():
        print("샘플 텍스트가 없습니다:", SAMPLE)
        return 2
    sample = SAMPLE.read_text(encoding="utf-8")
    httpd = serve()
    console = []

    with sync_playwright() as p:
        b = p.chromium.launch()

        def open_ctx(width=390, height=844, storage=None):
            ctx = b.new_context(viewport={"width": width, "height": height},
                                device_scale_factor=2,
                                permissions=["clipboard-read", "clipboard-write"])
            pg = ctx.new_page()
            pg.on("console", lambda m: console.append(m.type + ": " + m.text)
                  if m.type == "error" and "Failed to load resource" not in m.text else None)
            pg.on("pageerror", lambda e: console.append("pageerror: " + str(e)))
            if storage is not None:
                pg.add_init_script("localStorage.setItem('pickleOffice.v1', %s)"
                                   % json.dumps(json.dumps(storage)))
            pg.goto(f"http://127.0.0.1:{PORT}/index.html", wait_until="networkidle")
            pg.wait_for_timeout(600)
            pg.click('.tab[data-go="health"]')
            pg.wait_for_timeout(350)
            return ctx, pg

        def db(pg):
            return pg.evaluate("() => JSON.parse(localStorage.getItem('pickleOffice.v1') || '{}')")

        def preview(pg):
            return (pg.text_content("#healthPrev") or "").replace("\n", " ")

        # ---------- 1) 파싱 미리보기 ----------
        ctx, pg = open_ctx()
        parts = pg.eval_on_selector_all("#partRow .part", "els => els.map(e => e.textContent.trim())")
        print("[chips] 부위:", parts)
        check(parts == ["가슴", "등", "어깨", "하체", "팔", "코어", "유산소"], "부위 칩이 %s" % parts)
        exs = pg.eval_on_selector_all("#exChips .ex-chip[data-ex]", "els => els.map(e => e.textContent.trim())")
        print("[chips] 가슴 종목:", exs)
        check(exs == ["플라이", "인클 덤벨", "인클 프레스 머신", "체스트 프레스 머신", "어시 딥스"],
              "가슴 종목 칩이 %s" % exs)

        pg.fill("#healthPaste", sample)
        pg.wait_for_timeout(350)
        pv = preview(pg)
        print("[preview]", pv[:260])
        check("종목 24개" in pv, "미리보기 종목 수가 24가 아님")
        check("총 124세트" in pv, "미리보기 총 세트가 124가 아님")
        check("볼륨 87,413kg" in pv, "미리보기 볼륨이 87,413kg이 아님")
        items = pg.eval_on_selector_all("#healthPrev .hitem b", "els => els.map(e => e.textContent.trim())")
        print("[preview] 종목:", items)
        want = ["플라이", "인클 덤벨", "인클 프레스 머신", "체스트 프레스 머신", "어시 딥스",
                "스탠드트라이셉스익스텐션", "레그컬", "카프레이즈", "ohp", "사레레", "백 덱 플라이",
                "ab 슬라이드", "레그 익스텐션", "이너타이", "스쿼트", "레그프레스", "풀업",
                "바벨 로우", "와이드 풀다운", "어시풀업", "시티드 로우", "바벨컬", "케이블 푸시 다운", "라트익"]
        check(sorted(items) == sorted(want), "파싱된 종목이 예상과 다름: %s" % items)
        pg.screenshot(path=str(OUT / "2026-11-30_노영상비서실_헬스개편_미리보기.png"))

        # ---------- 2) 저장 ----------
        pg.click("#healthSave")
        pg.wait_for_timeout(500)
        d = db(pg)
        recs = [r for r in d.get("health", []) if not r.get("sample")]
        print("[save] records=%d (샘플 제외)" % len(recs))
        check(len(recs) == 24, "저장된 종목 레코드가 24개가 아님 (%d)" % len(recs))
        total_sets = sum(sum(s["n"] for s in (r.get("setsDetail") or [])) for r in recs)
        total_vol = sum(float(r.get("volume") or 0) for r in recs)
        check(total_sets == 124, "저장된 총 세트가 124가 아님 (%s)" % total_sets)
        check(round(total_vol) == 87413, "저장된 총 볼륨이 87,413이 아님 (%s)" % total_vol)
        by = {r["exercise"]: r for r in recs}
        for name, part in (("플라이", "가슴"), ("풀업", "등"), ("ohp", "어깨"),
                           ("스쿼트", "하체"), ("바벨컬", "팔"), ("ab 슬라이드", "코어")):
            check(name in by and by[name]["part"] == part,
                  "%s 부위가 %s가 아님" % (name, by.get(name, {}).get("part")))
        today = pg.evaluate("() => document.querySelector('#healthDate').value")
        check(all(r["date"] == today for r in recs), "저장 날짜가 %s 가 아님" % today)
        print("[save] 플라이:", json.dumps(by.get("플라이", {}), ensure_ascii=False))
        print("[save] 카프레이즈:", json.dumps(by.get("카프레이즈", {}), ensure_ascii=False))
        check(by["카프레이즈"]["sets"] == "31", "카프레이즈 총 세트가 31이 아님")
        check(by["ab 슬라이드"]["weight"] == "", "ab 슬라이드가 맨몸으로 저장되지 않음")

        head = pg.text_content("#healthToday")
        tot = pg.text_content("#dayTotals")
        print("[ui] 헤더=%r 날짜합계=%r" % (head, tot))
        check("24종목" in (head or "") and "124세트" in (head or ""), "헤더 요약이 틀림: %r" % head)
        check("87,413kg" in (tot or ""), "선택 날짜 합계가 틀림: %r" % tot)
        empty = pg.evaluate("() => document.querySelector('#healthPaste').value")
        check(empty == "", "저장 후 입력창이 비워지지 않음")

        # ---------- 3) 홈 연동 ----------
        pg.click('.tab[data-go="home"]')
        pg.wait_for_timeout(350)
        card = pg.text_content("#quickCards")
        pills = pg.text_content("#pills")
        print("[home] quick:", " | ".join(card.split("\n"))[-160:])
        check("오늘 124세트 · 24종목" in card.replace("\n", ""), "홈 퀵카드에 오늘 요약이 없음: %r" % card[:200])
        check("이번 주 헬스" in (pills or ""), "홈 pill 이번 주 헬스 없음")
        pg.click('.tab[data-go="health"]')
        pg.wait_for_timeout(350)
        lst = pg.text_content("#healthList")
        check("24종목" in (lst or "") and "124세트" in (lst or "") and "87,413kg" in (lst or ""), "기록 목록에 요약이 없음")
        check("외 21종목" in (lst or "") and "플라이" in (lst or ""), "기록 목록에 종목 요약이 없음")

        # ---------- 4) 불러오기 (왕복) ----------
        pg.click('#dayBody [data-act="h-load"]')
        pg.wait_for_timeout(400)
        loaded = pg.evaluate("() => document.querySelector('#healthPaste').value")
        print("[load]", loaded[:120].replace("\n", " / "))
        check("플라이\n47*12 3set" in loaded, "불러오기 텍스트에 플라이 3set이 없음")
        check("12 per set, 3set" in loaded, "불러오기 텍스트에 맨몸 세트가 없음")
        pv2 = preview(pg)
        check("종목 24개" in pv2 and "총 124세트" in pv2 and "볼륨 87,413kg" in pv2,
              "불러온 텍스트 재파싱이 원본과 다름: %r" % pv2[:200])
        pg.screenshot(path=str(OUT / "2026-11-30_노영상비서실_헬스개편.png"))

        # ---------- 5) 텍스트 복사 ----------
        pg.click('#dayBody [data-act="h-copy"]')
        pg.wait_for_timeout(500)
        try:
            clip = pg.evaluate("() => navigator.clipboard.readText()")
        except Exception as e:
            clip = ""
            print("[copy] 클립보드 읽기 실패:", e)
        print("[copy]", (clip or "")[:80].replace("\n", " / "))
        if clip:
            check("플라이" in clip and "12 per set, 3set" in clip, "복사된 텍스트가 기록과 다름")
        else:
            print("[copy] 클립보드 API가 막혀 내용 확인은 건너뜀(토스트만 확인)")
            check("복사했어요" in (pg.text_content("#toast") or ""), "복사 토스트가 없음")

        # ---------- 6) 종목 추가 ----------
        pg.click('#exChips [data-ex-add]')
        pg.wait_for_timeout(450)
        check((pg.text_content("#sheetTitle") or "").strip() == "종목 추가", "종목 추가 시트가 안 열림")
        pg.fill("#f_name", "케이블 크로스오버")
        pg.select_option("#f_part", "가슴")
        pg.click("#sheetSave")
        pg.wait_for_timeout(450)
        d = db(pg)
        exs = [e["name"] for e in d.get("exercises", [])]
        print("[add]", exs)
        check(exs == ["케이블 크로스오버"], "custom 종목이 저장되지 않음: %s" % exs)
        chips = pg.eval_on_selector_all("#exChips .ex-chip[data-ex]", "els => els.map(e => e.textContent.trim())")
        check("케이블 크로스오버" in chips, "추가한 종목 칩이 안 보임")
        ta = pg.evaluate("() => document.querySelector('#healthPaste').value")
        check("케이블 크로스오버" in ta, "추가한 종목이 입력창에 안 들어감")

        # ---------- 7) 삭제(종목 1건 / 날짜 전체) ----------
        pg.click('#dayBody .hrow [data-act="h-del"]')
        pg.wait_for_timeout(400)
        pg.click("#sheetYes")
        pg.wait_for_timeout(400)
        d = db(pg)
        left = [r for r in d.get("health", []) if not r.get("sample")]
        check(len(left) == 23, "종목 1건 삭제 후 23개가 아님 (%d)" % len(left))
        pg.click('#dayBody [data-act="h-del-day"]')
        pg.wait_for_timeout(400)
        pg.click("#sheetYes")
        pg.wait_for_timeout(400)
        d = db(pg)
        left = [r for r in d.get("health", []) if not r.get("sample")]
        check(len(left) == 0, "날짜 전체 삭제 후 0개가 아님 (%d)" % len(left))
        check("기록이 없어요" in (pg.text_content("#dayBody") or ""), "삭제 후 빈 상태 안내가 없음")
        ctx.close()

        # ---------- 8) 형식 변형 ----------
        ctx2, pg2 = open_ctx()
        variant = ("벤치프레스\n\n20*15\n30*12\n\n"
                   "스쿼트 100*10 3세트\n\n"
                   "풀업\n12*3set\n\n"
                   "카프레이즈 80*15 7aet\n\n"
                   "사레레 4*30 3s\n\n"
                   "ab 슬라이드\n\n12 per set, 3set\n\n"
                   "레그컬\n55*12 2set\n62*12 2set\n\n"
                   "레그프레스 60*10*4set")
        pg2.fill("#healthPaste", variant)
        pg2.wait_for_timeout(350)
        pv3 = preview(pg2)
        print("[variant]", pv3[:300])
        check("종목 8개" in pv3, "변형 입력 종목 수가 8이 아님: %r" % pv3[:120])
        # 벤치 2 + 스쿼트 3 + 풀업 3 + 카프레이즈 7 + 사레레 3 + ab 슬라이드 3 + 레그컬 4 + 레그프레스 4 = 29
        check("총 29세트" in pv3, "변형 입력 총 세트가 29가 아님: %r" % pv3[:160])
        rows = pg2.eval_on_selector_all("#healthPrev .hitem", "els => els.map(e => e.textContent.trim())")
        print("[variant rows]", rows)
        check(len(rows) == 8, "변형 입력 미리보기 행이 8개가 아님")
        check(any(r.startswith("벤치프레스") and "2세트" in r for r in rows), "벤치프레스 2세트 인식 실패")
        check(any(r.startswith("카프레이즈") and "80×15×7set" in r for r in rows), "7aet 인식 실패")
        check(any(r.startswith("ab 슬라이드") and "맨몸 12회×3set" in r for r in rows), "per set 맨몸 인식 실패")
        check(any(r.startswith("레그프레스") and "60×10×4set" in r for r in rows), "60*10*4set 인식 실패")
        ctx2.close()

        # ---------- 8-b) 모르는 종목 → 미리보기 '종목 등록' 태그 ----------
        ctx5, pg5 = open_ctx()
        pg5.fill("#healthPaste", "케이블 크로스오버\n20*10 3set")
        pg5.wait_for_timeout(350)
        tags = pg5.eval_on_selector_all("#healthPrev [data-new-ex]", "els => els.map(e => e.dataset.newEx)")
        print("[unknown]", tags)
        check(tags == ["케이블 크로스오버"], "모르는 종목에 등록 태그가 없음: %s" % tags)
        pg5.click('#healthPrev [data-new-ex]')
        pg5.wait_for_timeout(450)
        check((pg5.input_value("#f_name") or "") == "케이블 크로스오버", "등록 시트에 이름이 안 채워짐")
        pg5.select_option("#f_part", "가슴")
        pg5.click("#sheetSave")
        pg5.wait_for_timeout(400)
        d5 = db(pg5)
        check([e["name"] for e in d5.get("exercises", [])] == ["케이블 크로스오버"], "태그로 등록한 종목이 저장되지 않음")
        check(not pg5.eval_on_selector_all("#healthPrev [data-new-ex]", "els => els.length"), "등록 후에도 태그가 남음")
        ctx5.close()

        # ---------- 9) 빈 입력 ----------
        ctx3, pg3 = open_ctx()
        pg3.click("#healthSave")
        pg3.wait_for_timeout(300)
        toast = pg3.text_content("#toast") or ""
        print("[empty]", toast)
        check("못 찾았어요" in toast, "빈 입력 저장 시 안내가 없음: %r" % toast)
        check(len([r for r in db(pg3).get("health", []) if not r.get("sample")]) == 0, "빈 입력인데 기록이 생김")

        # ---------- 10) 320px ----------
        ctx3.close()
        ctx4, pg4 = open_ctx(width=320, height=568)
        pg4.fill("#healthPaste", sample)
        pg4.wait_for_timeout(300)
        dims = pg4.evaluate("""() => ({
          sw: document.documentElement.scrollWidth,
          cw: document.documentElement.clientWidth,
          row: (() => { const r = document.querySelector('#partRow'); return r ? [r.scrollWidth, r.clientWidth] : null; })(),
          paste: (() => { const r = document.querySelector('#healthPaste'); return r ? Math.round(r.getBoundingClientRect().width) : 0; })()
        })""")
        print("[320]", dims)
        check(dims["sw"] <= dims["cw"] + 1, "320px 에서 페이지가 가로로 넘침 (%s>%s)" % (dims["sw"], dims["cw"]))
        check(dims["row"] and dims["row"][0] > dims["row"][1], "320px 에서 부위 칩 줄이 스크롤되지 않음")
        pg4.screenshot(path=str(OUT / "2026-11-30_노영상비서실_헬스개편_320.png"), full_page=True)
        ctx4.close()

        b.close()
    httpd.shutdown()

    print("\n콘솔 에러:", console or "없음")
    if console:
        problems.append("콘솔 에러 %d건: %s" % (len(console), console[:3]))
    if problems:
        print("\n문제:", *problems, sep="\n- ")
        return 1
    print("\n모든 검증 통과")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
