from little_things.pipeline import Pipeline
from little_things.schemas import ImportRequest, Tier

from .conftest import ScriptedLLM

GOOD = {
    "categories": ["restaurant", "experience"],
    "title": "Lucali",
    "restaurant": {"name": "Lucali", "city": "Brooklyn", "neighbourhood": None, "address": None,
                   "cuisine": "pizza", "dishes": ["plain pie"], "price_hint": None, "tips": []},
    "experience": None,
    "missing_information": ["address"],
}
CAPTION = "Finally tried Lucali in Brooklyn, the plain pie is unreal. Cash only #pizza"


def test_caption_tier_end_to_end(settings):
    llm = ScriptedLLM([GOOD])
    res = Pipeline(settings, llm).run(ImportRequest(caption=CAPTION))
    assert res.tier == Tier.caption and res.output_valid
    assert res.categories == ["restaurant"]  # unsupported 'experience' pruned
    assert any("dropped" in w for w in res.warnings)
    assert res.completeness == 1.0
    assert len(res.map_links) == 3
    # rules were confident -> only the restaurant block was offered to the model
    assert set(llm.calls[0]["schema"]["properties"]) >= {"restaurant"}
    assert "fitness" not in llm.calls[0]["schema"]["properties"]


def test_retry_on_invalid_json_then_success(settings):
    llm = ScriptedLLM(["{not json", GOOD])
    res = Pipeline(settings, llm).run(ImportRequest(caption=CAPTION))
    assert res.output_valid and res.metrics.llm_calls == 2
    assert any("invalid output" in w for w in res.warnings)


def test_retries_are_bounded(settings):
    settings.llm_max_retries = 1
    llm = ScriptedLLM(["bad", "bad", GOOD])
    res = Pipeline(settings, llm).run(ImportRequest(caption=CAPTION))
    assert not res.output_valid and len(llm.calls) == 2


def test_llm_down_falls_back_to_rules(settings):
    res = Pipeline(settings, ScriptedLLM(unavailable=True)).run(ImportRequest(caption=CAPTION))
    assert res.classification_method == "rules" and res.categories == ["restaurant"]
    assert res.extraction is None and not res.output_valid


def test_bare_link_reports_missing_content(settings):
    llm = ScriptedLLM()
    res = Pipeline(settings, llm).run(ImportRequest(source_url="https://www.instagram.com/reel/A/"))
    assert llm.calls == [] and res.extraction is None
    assert any("needs user input" in w for w in res.warnings)


def test_hallucinated_field_removed(settings):
    bad = {**GOOD, "restaurant": {**GOOD["restaurant"], "address": "123 Court St"}}
    res = Pipeline(settings, ScriptedLLM([bad])).run(ImportRequest(caption=CAPTION))
    assert res.extraction.restaurant.address is None
    assert any("ungrounded" in w for w in res.warnings)


def test_cache_hit_is_tier0(settings):
    settings.cache_enabled = True
    Pipeline(settings, ScriptedLLM([GOOD])).run(ImportRequest(caption=CAPTION))
    llm2 = ScriptedLLM()
    res = Pipeline(settings, llm2).run(ImportRequest(caption=CAPTION))
    assert res.tier == Tier.cache and llm2.calls == []


def test_missing_whisper_is_reported_not_hidden(settings, tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"\x00")
    res = Pipeline(settings, ScriptedLLM()).run(ImportRequest(video_path=video))
    assert any("transcription skipped" in w for w in res.warnings)


def test_transcript_only_name_triggers_ocr_verification(settings, tmp_path, monkeypatch):
    from little_things import pipeline as pl
    from little_things.schemas import Evidence

    video = tmp_path / "v.mp4"
    video.write_bytes(b"\x00")
    monkeypatch.setattr(pl, "_transcribe", lambda *a, **k: [
        Evidence(source="transcript", text="best tacos in Austin at Veracruz Takeria", start_s=0)])
    monkeypatch.setattr(pl, "_ocr", lambda *a, **k: [
        Evidence(source="ocr", text="Veracruz Taqueria", start_s=0)])
    heard = {"categories": ["restaurant"], "title": None, "missing_information": [],
             "restaurant": {"name": "Veracruz Takeria", "city": "Austin", "neighbourhood": None,
                            "address": None, "cuisine": None, "dishes": ["tacos"],
                            "price_hint": None, "tips": []}}
    seen = {**heard, "restaurant": {**heard["restaurant"], "name": "Veracruz Taqueria"}}
    llm = ScriptedLLM([heard, seen])
    res = Pipeline(settings, llm).run(ImportRequest(caption="omg", video_path=video))
    assert res.tiers_attempted == [Tier.single_media, Tier.combined]
    assert res.extraction.restaurant.name == "Veracruz Taqueria"
    # OCR evidence is presented before the transcript in the prompt
    user = llm.calls[1]["user"]
    assert user.index("[OCR") < user.index("[TRANSCRIPT")
