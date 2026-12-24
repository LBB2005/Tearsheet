"""The methodology bundle and its hashes (design items 14 and 15)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from tearsheet import METHOD_CODE_VERSION, methodology
from tearsheet.methodology import HASHED_FILES, REFERENCE_FILES, MethodologyError, load

SHIPPED = Path(methodology.__file__).parent


def copy_bundle(tmp_path: Path) -> Path:
    target = tmp_path / "methodology"
    shutil.copytree(SHIPPED, target, ignore=shutil.ignore_patterns("*.py", "__pycache__"))
    return target


def test_the_shipped_bundle_loads():
    m = load()
    assert set(m.weights["factors"]) == {
        "profitability",
        "momentum",
        "valuation",
        "capital_discipline",
        "balance_sheet",
        "earnings_quality",
    }
    assert sum(f["weight"] for f in m.weights["factors"].values()) == pytest.approx(1.0)
    assert m.rating_lines["min_valued_peers"] == 15
    assert m.valuation["dcf"]["terminal_growth_cap"] == 0.025
    assert m.peers["peer_cap"] == 40
    assert len(m.methodology_hash) == 64 and len(m.reference_version) == 64
    assert isinstance(m.grading_version, int)


def test_the_hash_ignores_comments_and_key_order(tmp_path):
    bundle = copy_bundle(tmp_path)
    before = load(bundle).methodology_hash
    path = bundle / "weights.yaml"
    text = path.read_text()
    path.write_text("# a new comment\n" + text + "\n# another one\n")
    assert load(bundle).methodology_hash == before

    peers = bundle / "peers.yaml"
    lines = peers.read_text().splitlines()
    top = [i for i, line in enumerate(lines) if line and not line.startswith((" ", "#"))]
    first, second = top[0], top[1]
    # Move the first top-level key to the end of the file.
    block = lines[first:second]
    peers.write_text("\n".join(lines[:first] + lines[second:] + block) + "\n")
    assert load(bundle).methodology_hash == before


def test_the_hash_changes_with_any_value(tmp_path):
    bundle = copy_bundle(tmp_path)
    before = load(bundle)
    path = bundle / "valuation.yaml"
    path.write_text(
        path.read_text().replace("terminal_growth_cap: 0.025", "terminal_growth_cap: 0.02")
    )
    after = load(bundle)
    assert after.methodology_hash != before.methodology_hash
    assert after.reference_version == before.reference_version


def test_the_local_allowlist_changes_the_reference_version_only(tmp_path):
    before = load()
    local = tmp_path / "allowlist.local.yaml"
    local.write_text("news_outlets:\n  - example-news.com\n")
    after = load(local_allowlist=local)
    assert after.reference_version != before.reference_version
    assert after.methodology_hash == before.methodology_hash
    assert "example-news.com" in after.allowlist_sites()
    assert "reuters.com" in after.allowlist_sites()


def test_weights_that_do_not_add_up_are_refused(tmp_path):
    bundle = copy_bundle(tmp_path)
    path = bundle / "weights.yaml"
    path.write_text(path.read_text().replace("weight: 0.30", "weight: 0.40"))
    with pytest.raises(MethodologyError, match="add up"):
        load(bundle)


def test_stored_copies_round_trip(rawstore):
    m = load()
    hashes = m.store_copies(rawstore, "run-1")
    assert set(hashes) == {"methodology", "reference"}
    again = methodology.from_stored(
        rawstore.get(hashes["methodology"]), rawstore.get(hashes["reference"])
    )
    assert again.methodology_hash == m.methodology_hash
    assert again.reference_version == m.reference_version
    assert again.valuation == m.valuation


def test_file_groups():
    assert HASHED_FILES == ("weights", "rating_lines", "valuation", "peers")
    assert set(REFERENCE_FILES) == {"aliases", "allowlist", "fred", "names", "instruction_phrases"}


# --- the lock: the rule files' fingerprints (docs/how-we-will-judge-it.md) ----------------------


def test_the_shipped_rating_rules_match_the_table_for_this_method_version():
    m = load()
    methodology.check_fingerprints(m)  # fails with what to do about it
    assert m.methodology_hash == methodology.RATING_FINGERPRINTS[METHOD_CODE_VERSION]
    assert m.rating_rules_are_shipped


def test_the_shipped_grading_rules_match_the_table_for_their_own_version():
    m = load()
    assert m.grading_hash == methodology.GRADING_FINGERPRINTS[m.grading_version]


@pytest.mark.parametrize(
    "name, old, new",
    [
        ("valuation", "terminal_growth_cap: 0.025", "terminal_growth_cap: 0.02"),
        ("grading", "min_buys: 30", "min_buys: 20"),
    ],
)
def test_a_changed_rule_file_with_no_new_entry_fails_and_says_what_to_do(tmp_path, name, old, new):
    bundle = copy_bundle(tmp_path)
    path = bundle / f"{name}.yaml"
    assert old in path.read_text()
    path.write_text(path.read_text().replace(old, new))
    changed = load(bundle)
    with pytest.raises(MethodologyError) as failed:
        methodology.check_fingerprints(changed)
    assert str(failed.value) == (
        "The rule files changed but their version did not. For a rating rule file, raise the "
        "method version. For the grading rules file, raise its own version. Then add a new entry "
        "to the table of fingerprints. Never edit an old entry."
    )
    # Only the rating rules decide whether a report may log a prediction.
    assert changed.rating_rules_are_shipped == (name == "grading")


def test_a_missing_grading_file_has_no_entry(tmp_path):
    bundle = copy_bundle(tmp_path)
    (bundle / "grading.yaml").unlink()
    with pytest.raises(MethodologyError, match="their version did not"):
        methodology.check_fingerprints(load(bundle))


def test_rules_loaded_from_a_past_run_give_the_same_answer(rawstore):
    m = load()
    hashes = m.store_copies(rawstore, "run-1")
    again = methodology.from_stored(
        rawstore.get(hashes["methodology"]), rawstore.get(hashes["reference"])
    )
    assert again.rating_rules_are_shipped
