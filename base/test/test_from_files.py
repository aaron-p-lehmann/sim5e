"""Tests of base/lib/from_files.py: units and attack rules made from data files, through a real
attack. The units are the test's own files in base/test/datafiles, which inherit base's unit
defaults."""

import pathlib

import pytest

import base.lib.datafiles
import base.lib.dice
import base.lib.fight
import base.lib.from_files
import base.test.building
import generated.base.attack_rules
import generated.base.unit

pytestmark = [pytest.mark.datafiles]

ROOT = pathlib.Path(__file__).parent.parent.parent


def data_files() -> base.lib.datafiles.DataFiles:
    """The repo's data files, checked against base's merged schemas."""
    loader = base.lib.datafiles.Loader(ROOT)
    schemas = base.lib.datafiles.merged_schemas(loader, "base/datafiles/schemas")
    return base.lib.datafiles.DataFiles(loader, schemas)


def test_a_unit_from_its_file_casts_shield_on_an_attack_from_another() -> None:
    """The swordsman's longsword (+5) and the caster's armor class 15 and Shield come from their
    files: 12 + 5 = 17 would hit 15, so the caster's file setting casts Shield, and 20 turns it
    into a miss. The attack rules are the book's, from base's file."""
    files = data_files()
    log = base.test.building.TestRecorder()
    core = base.test.building.new_core(log)
    swordsman_file = files.load_as("base/test/datafiles/swordsman.json", generated.base.unit.Unit)
    caster_file = files.load_as("base/test/datafiles/shield_caster.json", generated.base.unit.Unit)
    swordsman = base.lib.from_files.unit(core, swordsman_file, base.lib.dice.ScriptedDice([12]))
    caster = base.lib.from_files.unit(core, caster_file, base.lib.dice.ScriptedDice([]))
    rules_file = files.load_as(
        "base/datafiles/rules/attack_rules.json", generated.base.attack_rules.AttackRules
    )
    fight = base.lib.fight.Fight(
        core, base.lib.from_files.attack_rules(rules_file), [swordsman, caster]
    )
    longsword = base.lib.from_files.weapon(swordsman_file.weapons[0])
    swordsman.attack(fight, caster, longsword)
    assert log.kind_names() == base.test.building.MISS_EVENTS
    assert caster.stats.armor_class == 15
