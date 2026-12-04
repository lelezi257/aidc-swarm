from base64 import b64encode
from io import BytesIO
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from aidc_swarm.agents.experience import ExperienceLibrary
from aidc_swarm.agents.experience_market import AssetContent, Conflict, ExperienceMarket
from aidc_swarm.agents.experience_packages import pack, parse_uploads


def lesson(**options):
    return AssetContent.model_validate({"kind":"skill", "name":"volume-check", "title":"容量排查", "summary":"容量异常排查",
        "source":"值班手册", "body":"读取当前可用空间。", "files":{"references/thresholds.md":"确认当前阈值"}} | options)


def test_catalog_revision_and_archive_keep_immutable_references(tmp_path):
    library = ExperienceLibrary(tmp_path)
    market = ExperienceMarket(library)
    initial = market.draft("one", lesson(), None)
    assert not library.index("one")
    assert not any(x["id"] == initial["id"] for x in market.index("two", manage=True))
    with pytest.raises(KeyError):
        market.detail("one",initial["id"],manage=False)
    first = market.change("one", initial["id"], "publish", initial["revision"])
    with pytest.raises(Conflict):
        market.draft("one",lesson(), initial["revision"])
    edited = market.draft("one",lesson(body="读取并计算可用比例。"),first["revision"])
    second = market.change("one", edited["id"], "publish", edited["revision"])
    assert second["version"] == 2
    assert "-读取当前可用空间。" in library.document("one",second["latest"], first["latest"])["changes"]
    assert library.document("one",first["latest"],attachment="references/thresholds.md")["document"] == "确认当前阈值"
    with pytest.raises(Conflict):
        market.change("one", second["id"],"archive",second["revision"],usages=lambda refs: first["latest"] in refs)
    archive = market.change("one",second["id"],"archive",second["revision"])
    with pytest.raises(ValueError):
        library.select("one",[first["latest"]])
    assert "读取当前可用空间。" in library.document("one",first["latest"])["document"]
    assert not market.change("one",archive["id"],"restore",archive["revision"])["archived"]


def test_pack_round_trip_unpacks_as_data_and_rejects_invalid_paths(tmp_path):
    sample = lesson(tags=["容量"], requires=["prometheus"])
    package = pack([sample,lesson(kind="memory", body="记录观测时间")])
    with ZipFile(BytesIO(package)) as zipped:
        assert zipped.read("skill/volume-check/SKILL.md").startswith(b"---\nname: volume-check\n")
    uploads = [SimpleNamespace(name="package.zip",content=b64encode(package).decode())]
    parsed = parse_uploads(uploads)
    assert parsed[0] == sample and len(parsed)==2
    market = ExperienceMarket(ExperienceLibrary(tmp_path))
    assert [r["status"] for r in market.preview("one", parsed)] == ["new","new"]
    imported = market.import_documents("one",[(item,"new",None) for item in parsed])
    assert {item["origin"] for item in imported} == {"import"}
    assert [item["status"] for item in market.preview("one", parsed)] == ["duplicate", "duplicate"]
    assert [item["status"] for item in market.preview("two", parsed)] == ["new", "new"]
    buffer = BytesIO()
    with ZipFile(buffer,"w") as zip_file:
        zip_file.writestr("../outside.md","not a valid asset member")
    with pytest.raises(ValueError,match="越界"):
        parse_uploads([SimpleNamespace(name="unsafe.zip",content=b64encode(buffer.getvalue()).decode())])


def test_import_batch_is_atomic_and_builtin_install_deduplicates_legacy_profile(tmp_path):
    library = ExperienceLibrary(tmp_path)
    market = ExperienceMarket(library)
    existing = market.draft("site",lesson(),None)
    duplicate = market.preview("site",[lesson(body="不同版本")])[0]
    with pytest.raises(Conflict):
        market.import_documents("site",[(lesson(name="sole-new"),"new",None),
                                        (lesson(body="不同版本"),"version",duplicate["revision"]+"old")])
    with pytest.raises(KeyError):
        market.detail("site","skill:sole-new",manage=True)
    assert market.detail("site",existing["id"],manage=True)["revision"] == existing["revision"]
    item = market.detail("site","skill:incident-triage",manage=True)
    installed = market.change("site",item["id"],"install",item["revision"])
    again = market.change("site",item["id"],"install",installed["revision"])
    assert installed["latest"] == again["latest"] and again["version"] == 1
