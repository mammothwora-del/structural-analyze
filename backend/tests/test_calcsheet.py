"""Thai calculation sheet report (calcsheet.py): every number shown comes from the analysis and design modules."""
import re

import pytest
from fastapi.testclient import TestClient

from structural.analysis import analyze
from structural.api import app
from structural.calcsheet import KG, build_calcsheet
from structural.generator import generate
from structural.serviceability import deflection_checks
from structural.steel_design import steel_design
from structural.structures import generate_truss2d, generate_warehouse


def pages(h):
    return h.count('<section class="pg')


@pytest.fixture(scope="module")
def warehouse():
    m = generate_warehouse({"spans": [7.5, 7.5], "bay": 5.0, "n_bays": 4, "standard": "TH", "long_truss": True})
    return m, build_calcsheet(m, {"title": "โกดังทดสอบ", "engineer": "วิศวกร ก", "license": "ภย.1", "owner": "เจ้าของ", "location": "กรุงเทพฯ"})


def test_structure_and_title_block(warehouse):
    m, h = warehouse
    assert h.startswith("<!doctype html>") and "@font-face" in h and "base64," in h
    for t in ("รายการคำนวณออกแบบโครงสร้าง", "สารบัญ", "สรุปผลการออกแบบ", "รายการข้อกำหนดในการออกแบบทางวิศวกรรม",
              "รายการน้ำหนักบรรทุกสำหรับออกแบบ", "แรงปฏิกิริยาที่ฐาน", "การแอ่นตัวและการเซ", "ตารางคุณสมบัติหน้าตัดที่ใช้",
              "วิศวกร ก", "ภย.1", "เจ้าของ", "กรุงเทพฯ", "PAGE : 1"):
        assert t in h, t
    text = re.sub(r"<style>.*?</style>", "", h, flags=re.S)
    assert not re.search(r"\bnan\b", text, re.I) and "None" not in text.replace("\"None\"", "") and "inf" not in text.split()
    # header block on every numbered page, page numbers consecutive
    nums = [int(x) for x in re.findall(r"PAGE : (\d+)", h)]
    assert nums == list(range(1, len(nums) + 1)) and pages(h) == len(nums) + 2


def test_summary_and_member_sheets_match_the_design(warehouse):
    m, h = warehouse
    d = steel_design(m)
    by_sec = {}
    for r in d["members"].values():
        s = next(e["section"] for e in m["elements"] if e["id"] == r["id"])
        if s not in by_sec or r["util"] > by_sec[s]["util"]:
            by_sec[s] = r
    for s, r in by_sec.items():
        assert f"Steel member {s} ({d['code_name']})" in h      # one sheet per section
        assert f"อัตราส่วนสูงสุด {r['util']:.2f}" in h
    col = by_sec["COL"]
    comp = next(c for c in col["checks"] if c["id"] == "compression")
    assert f"{comp['capacity'] * KG:,.0f}" in h and f"{comp['detail']['KL/r']:,.1f}" in h
    n_fail = d["summary"]["fail"]
    assert f"ไม่ผ่าน {n_fail:,}" in h


def test_reactions_balance_and_deflection(warehouse):
    m, h = warehouse
    res = analyze(m)
    tot = -sum(res["cases"][c]["equilibrium"]["applied"][2] for c in ("DL", "SDL", "LL")) * KG
    assert f"น้ำหนักที่กระทำ D+L = {tot:,.0f} กก." in h
    got = re.search(r"แรงปฏิกิริยาแนวดิ่ง D\+L = ([\d,]+) กก\.", h).group(1)
    assert abs(float(got.replace(",", "")) - tot) <= 1
    dc = deflection_checks(m, res)
    worst = max(dc["items"], key=lambda i: i["util"])
    assert f"{worst['delta'] * 1000:.1f}" in h
    assert "โครงถักแนว B" in h


def test_rc_building_and_model_without_grid():
    b = generate({"n_x": 2, "n_y": 2, "n_levels": 2, "standard": "TH"})
    h = build_calcsheet(b, {})
    assert "คสล." in h and "RC member" in h and "EIT 1008-38" in h
    t = generate_truss2d({})
    t.pop("grid", None)
    h2 = build_calcsheet(t, {"title": "truss"}, sheets="none")
    assert "สรุปผลการออกแบบ" in h2 and "Steel member" not in h2
    nums = [int(x) for x in re.findall(r"PAGE : (\d+)", h2)]
    assert nums == list(range(1, len(nums) + 1))


def test_long_tables_are_split_over_pages():
    m = generate({"x_spans": [5.0] * 5, "y_spans": [5.0] * 5, "story_heights": [4.0, 3.5], "standard": "TH", "slab_model": "tributary"})
    h = build_calcsheet(m, {}, sheets="none")
    assert "แรงปฏิกิริยาที่ฐาน (ต่อ)" in h    # 36 supports > 30 rows


def test_api_returns_html():
    m = generate_truss2d({})
    with TestClient(app) as c:
        r = c.post("/api/report/calcsheet", json={"model": m, "info": {"project": "P"}, "sheets": "none"})
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/html") and "สรุปผลการออกแบบ" in r.text
        assert c.post("/api/report/calcsheet", json={}).status_code == 400


def test_cover_names_the_regulation_only_when_the_wind_factor_follows_it():
    m = generate({"n_x": 1, "n_y": 1, "n_levels": 1, "standard": "TH"})
    assert "พ.ศ. 2566 (สมการน้ำหนักบรรทุก)" in build_calcsheet(m, {}, sheets="none")
    next(c for c in m["combinations"] if c["id"] == "TH2")["factors"]["WX"] = 1.275
    h = build_calcsheet(m, {}, sheets="none")
    assert "พ.ศ. 2566 (สมการน้ำหนักบรรทุก)" not in h and "สมการที่มีแรงลม 1 ชุดใช้ตัวคูณแรงลมต่ำกว่า 1.6" in h
