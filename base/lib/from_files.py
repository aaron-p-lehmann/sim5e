"""The event core's objects made from data files: each function takes the dataclass a file was
read as (base.lib.datafiles.DataFiles.load_as) and makes the object the rules code uses. The
dataclasses built from the schemas hold only data, so the objects with behavior, like a unit
with its board or attack rules that settle a hit, are made from them here."""

import base.lib.attacks
import base.lib.controller
import base.lib.damage
import base.lib.dice
import base.lib.effects
import base.lib.events
import base.lib.unit
import generated.base.attack_rules
import generated.base.shield
import generated.base.uncanny_dodge
import generated.base.unit
import generated.base.weapon


def attack_rules(
    settings: generated.base.attack_rules.AttackRules,
) -> base.lib.attacks.AttackRules:
    """The attack rules an attack rules file gives: the book's, or a campaign's house rules."""
    return base.lib.attacks.AttackRules(
        ties_hit=settings.ties_hit,
        critical_from=settings.critical_from,
        natural_one_misses=settings.natural_one_misses,
        critical_fumbles=settings.critical_fumbles,
    )


def weapon(settings: generated.base.weapon.Weapon) -> base.lib.attacks.Weapon:
    """A weapon from a unit's file, with its damage's parts."""
    damage = [
        base.lib.damage.DamagePart(part.damage_type, part.dice_count, part.dice_sides, part.flat)
        for part in settings.damage
    ]
    return base.lib.attacks.Weapon(settings.name, settings.melee, settings.attack_bonus, damage)


def reaction_option(
    settings: generated.base.shield.Shield | generated.base.uncanny_dodge.UncannyDodge,
) -> base.lib.effects.ReactionOption:
    """The reaction option a unit's file names, with the file's setting for it."""
    match settings:
        case generated.base.shield.Shield():
            option: base.lib.effects.ReactionOption = base.lib.effects.ShieldReaction(
                settings.use_when_hit
            )
        case generated.base.uncanny_dodge.UncannyDodge():
            option = base.lib.effects.UncannyDodge(settings.use_against_attacks)
    return option


def unit(
    core: base.lib.events.EventCore,
    settings: generated.base.unit.Unit,
    dice: base.lib.dice.Dice,
) -> base.lib.unit.Unit:
    """A unit from its file, with a reaction holding the options the file gives it, if any.

    Arguments:
        core: the event core the unit's board is made on.
        settings: the unit's file, read as a unit.
        dice: what the unit rolls with. It's given when the unit is made, not in its file, so the
            same file serves a simulation's random dice, a person's entered rolls and a test's
            scripted ones.
    """
    saving_throws = settings.saving_throw_bonuses
    stats = base.lib.unit.UnitStats(
        settings.name,
        settings.hit_point_maximum,
        settings.armor_class,
        {
            "strength": saving_throws.strength,
            "dexterity": saving_throws.dexterity,
            "constitution": saving_throws.constitution,
            "intelligence": saving_throws.intelligence,
            "wisdom": saving_throws.wisdom,
            "charisma": saving_throws.charisma,
        },
        base.lib.damage.Defenses(
            set(settings.resistances), set(settings.vulnerabilities), set(settings.immunities)
        ),
    )
    made = base.lib.unit.Unit(core, stats, base.lib.controller.Controller(), dice)
    if settings.reactions:
        options = [reaction_option(option) for option in settings.reactions]
        made.add_subscription(base.lib.effects.Reaction(made, options))
    return made
