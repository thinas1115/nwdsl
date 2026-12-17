"""playground サーバーの描画APIロジックのテスト (HTTPを介さず直接呼ぶ)。"""

from nwdsl.webapp import _MINIMAL_SAMPLE, handle_get, handle_render


def test_render_minimal_sample_without_d2():
    r = handle_render({"yaml": _MINIMAL_SAMPLE}, d2_bin=None)
    assert r["ok"] is True
    assert r["issues"] == []
    assert r["view"] == "physical"
    assert "direction: down" in r["d2"]
    assert r["mermaid"].startswith("flowchart TB")
    assert "## 回線一覧" in r["tables"]
    # D2バイナリが無くても内蔵SVGエンジンでプレビューが出る (ADR-0008)
    assert r["d2_available"] is False
    assert r["engine"] == "svg"
    assert r["svg"].startswith("<svg")


def test_render_engine_mermaid_is_client_side():
    r = handle_render({"yaml": _MINIMAL_SAMPLE, "engine": "mermaid"}, d2_bin=None)
    assert r["engine"] == "mermaid"
    assert r["svg"] is None                      # 描画はクライアント側
    assert r["mermaid"].startswith("flowchart")  # ソースは常に返す


def test_render_yaml_syntax_error():
    r = handle_render({"yaml": "nwdsl: [unclosed"}, d2_bin=None)
    assert r["ok"] is False
    assert any("YAML構文エラー" in e for e in r["errors"])


def test_render_schema_error():
    r = handle_render({"yaml": 'nwdsl: "0.1"\nnetwork: {name: x}\nbogus_field: 1\n'},
                      d2_bin=None)
    assert r["ok"] is False
    assert any("bogus_field" in e for e in r["errors"])


def test_render_semantic_error_blocks_diagram():
    src = ('nwdsl: "0.1"\nnetwork: {name: x}\n'
           "sites: [{id: hq, name: HQ}]\n"
           "devices: [{id: r1, site: nowhere}]\n"
           "views: [{id: v, title: t}]\n")
    r = handle_render({"yaml": src}, d2_bin=None)
    assert r["ok"] is True
    assert any(i["level"] == "error" for i in r["issues"])
    assert r["d2"] is None and r["tables"] is None


def test_render_view_selection():
    src = _MINIMAL_SAMPLE + (
        "  - id: second\n    title: 2つ目のビュー\n    layers: [wan-circuit]\n")
    r = handle_render({"yaml": src, "view": "second"}, d2_bin=None)
    assert r["view"] == "second"
    assert len(r["views"]) == 2


def test_render_client_d2_leaves_svg_to_browser():
    # Pages 版: D2 を選んだときは SVG 化をブラウザ側 (D2 WASM 版) に任せ、d2 ソースだけ返す
    r = handle_render({"yaml": _MINIMAL_SAMPLE, "engine": "d2"}, d2_bin=None, client_d2=True)
    assert r["d2_available"] is True
    assert r["engine"] == "d2"
    assert r["svg"] is None
    assert "direction: down" in r["d2"]


def test_render_defaults_to_builtin_svg_even_with_d2():
    # 内蔵SVGが正規の出力 (ADR-0010)。D2 があっても既定 (engine 省略 / auto) は内蔵SVG
    for engine in (None, "auto"):
        r = handle_render({"yaml": _MINIMAL_SAMPLE, "engine": engine}, d2_bin=None, client_d2=True)
        assert r["engine"] == "svg"
        assert r["svg"].startswith("<svg")


def test_render_client_d2_still_honors_builtin_svg():
    r = handle_render({"yaml": _MINIMAL_SAMPLE, "engine": "svg"}, d2_bin=None, client_d2=True)
    assert r["engine"] == "svg"
    assert r["svg"].startswith("<svg")


def test_handle_get_samples_and_docs():
    status, obj = handle_get("/api/samples", {})
    assert status == 200 and obj["samples"][0] == "minimal"
    assert "sample-corp" in obj["samples"]

    status, obj = handle_get("/api/sample", {"name": "no-such"})
    assert status == 200 and obj["yaml"] == _MINIMAL_SAMPLE

    status, obj = handle_get("/api/docs", {})
    assert status == 200 and any(d["name"] == "reference.md" for d in obj["docs"])

    status, obj = handle_get("/api/doc", {"name": "reference.md"})
    assert status == 200 and obj["markdown"].startswith("#")

    status, _ = handle_get("/api/doc", {"name": "../pyproject.toml"})
    assert status == 404
    status, _ = handle_get("/api/unknown", {})
    assert status == 404


def test_doc_image_serves_only_images_under_docs_and_examples(monkeypatch):
    from pathlib import Path

    from nwdsl.webapp import doc_image

    monkeypatch.chdir(Path(__file__).resolve().parents[1])
    assert doc_image("docs/tutorial/step1/generated-svg/physical.svg") is not None
    assert doc_image("examples/sample-corp/generated-svg/logical-all.svg") is not None
    assert doc_image("docs/tutorial.md") is None                  # 図以外は返さない
    assert doc_image("docs/../pyproject.toml") is None            # docs/ の外は返さない
    assert doc_image("docs/../src/nwdsl/static/x.svg") is None
